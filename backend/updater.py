"""Update Stockbook from the admin's Settings page (phone or computer), without ssh.

Works when Stockbook runs as the Linux server service made by server-setup/install.sh:
the app folder is a git checkout owned by the service user, and systemd restarts the
service when it exits. Steps: safety backup -> get the newest version from GitHub ->
install the new Python packages (the old version keeps running) -> switch files -> restart
in place, so phones and computers only wait a second or two.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Optional

APP_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = APP_DIR / "backend"

_lock = threading.Lock()
status = {"running": False, "step": "", "error": "", "finished_at": ""}


def _git(*args: str, timeout: int = 60) -> str:
    out = subprocess.run(["git", "-C", str(APP_DIR), *args], capture_output=True, text=True, timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError((out.stderr or out.stdout or "git failed").strip().splitlines()[-1])
    return out.stdout.strip()


def can_update() -> tuple:
    """(True, "") or (False, reason shown to the admin)."""
    if not (APP_DIR / ".git").exists() or not shutil.which("git"):
        return False, ("This copy of Stockbook was not installed with the server installer. "
                       "On a Windows computer, download the new zip from GitHub instead.")
    if not os.environ.get("INVOCATION_ID") and not os.environ.get("STOCKBOOK_SELF_UPDATE"):
        # INVOCATION_ID is set by systemd; without a service manager nobody would start the app again
        return False, "Updating from here only works on the Stockbook server (it restarts the app by itself)."
    return True, ""


def current_version() -> dict:
    info = {"commit": "", "date": "", "subject": ""}
    if (APP_DIR / ".git").exists() and shutil.which("git"):
        try:
            info["commit"], info["date"], info["subject"] = _git("log", "-1", "--format=%h%n%cs%n%s").split("\n", 2)
        except Exception:
            pass
    ok, reason = can_update()
    info.update({"can_update": ok, "reason": reason})
    return info


def latest_commit() -> str:
    """Short commit id of the newest version on GitHub ('' if it can't be checked)."""
    try:
        line = _git("ls-remote", "origin", "refs/heads/main", timeout=20)
        return line.split()[0][:7] if line else ""
    except Exception:
        return ""


def _run(make_backup: Callable[[], object], exit_after: bool):
    try:
        status["step"] = "Making a safety backup"
        make_backup()
        status["step"] = "Getting the new version"
        _git("fetch", "--depth", "1", "origin", "main", timeout=300)
        # Install the new version's packages while the old version keeps serving everyone,
        # then switch the files and restart in one quick step (a second or two).
        status["step"] = "Installing parts"
        req_text = _git("show", "origin/main:backend/requirements.txt")
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write(req_text + "\n")
            req = f.name
        try:
            out = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "-r", req],
                                 capture_output=True, text=True, timeout=900)
        finally:
            os.unlink(req)
        if out.returncode != 0:
            raise RuntimeError("Installing parts failed: " + (out.stderr or out.stdout).strip().splitlines()[-1])
        status["step"] = "Switching to the new version"
        _git("reset", "--hard", "origin/main")
        status["step"] = "Restarting"
        status["finished_at"] = time.strftime("%Y-%m-%d %H:%M")
        if exit_after:
            time.sleep(1.0)  # let the last status request finish
            _restart()
    except Exception as e:  # shown to the admin
        status["error"] = str(e) or e.__class__.__name__
    finally:
        status["running"] = False
        _lock.release()


def _restart():
    """Start the new version in this same process right away (no 3-second systemd wait).
    If that isn't possible, exit and systemd (Restart=always) starts it."""
    argv = getattr(sys, "orig_argv", None)
    if argv:
        try:
            os.execv(sys.executable, [sys.executable] + list(argv[1:]))
        except Exception:
            pass
    os._exit(0)


def start(make_backup: Callable[[], object], exit_after: bool = True) -> Optional[str]:
    """Start the update in the background. Returns an error message, or None when started."""
    ok, reason = can_update()
    if not ok:
        return reason
    if not _lock.acquire(blocking=False):
        return "An update is already running."
    status.update({"running": True, "step": "Starting", "error": "", "finished_at": ""})
    threading.Thread(target=_run, args=(make_backup, exit_after), daemon=True).start()
    return None
