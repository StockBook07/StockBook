"""Update Stockbook from the admin's Settings page (phone or computer), without ssh.

Works when Stockbook runs as the Linux server service made by server-setup/install.sh:
the app folder is a git checkout owned by the service user, and systemd restarts the
service when it exits. Steps: safety backup -> get the newest version from GitHub ->
install the new Python packages (the old version keeps running) -> switch files -> restart
in place, so phones and computers only wait a second or two.
"""
import os
import re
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

# A private GitHub repository: the server reads it with its own "access key" (an SSH deploy key,
# read-only). The secret half never leaves the server; the admin adds the public half on GitHub once.
KEY_DIR = Path(os.environ.get("STOCKBOOK_DATA_DIR") or (APP_DIR / "data")) / "github-access"
needs_access = False  # the last check was refused by GitHub (private repository, no key yet)


def _git(*args: str, timeout: int = 60, env: Optional[dict] = None) -> str:
    full_env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})}  # never wait for a password
    out = subprocess.run(["git", "-C", str(APP_DIR), *args], capture_output=True, text=True, timeout=timeout, env=full_env)
    if out.returncode != 0:
        raise RuntimeError((out.stderr or out.stdout or "git failed").strip().splitlines()[-1])
    return out.stdout.strip()


def repo_name() -> str:
    """'owner/name' of the GitHub repository this copy came from ('' if unknown)."""
    try:
        url = _git("remote", "get-url", "origin", timeout=10)
    except Exception:
        return ""
    m = re.search(r"github\.com[/:]([^/]+)/([^/]+?)(?:\.git)?/?$", url)
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def _key_file() -> Path:
    return KEY_DIR / "id_ed25519"


def access_key() -> str:
    """The public half of the server's GitHub access key ('' if not made yet)."""
    pub = KEY_DIR / "id_ed25519.pub"
    return pub.read_text().strip() if pub.exists() and _key_file().exists() else ""


def make_access_key() -> str:
    if access_key():
        return access_key()
    if not shutil.which("ssh-keygen"):
        raise RuntimeError("This server has no ssh-keygen (package openssh-client)")
    KEY_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(KEY_DIR, 0o700)
    for f in (_key_file(), KEY_DIR / "id_ed25519.pub"):
        f.unlink(missing_ok=True)
    out = subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "stockbook-server", "-f", str(_key_file())],
                         capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise RuntimeError((out.stderr or "ssh-keygen failed").strip())
    return access_key()


def access_info() -> dict:
    repo = repo_name()
    return {"needs_key": needs_access, "public_key": access_key(), "repo": repo,
            "add_url": f"https://github.com/{repo}/settings/keys/new" if repo else ""}


def _sources() -> list:
    """Where to get new versions from, in order: (git source, extra environment)."""
    found = []
    repo = repo_name()
    if access_key() and repo:
        ssh = (f"ssh -i '{_key_file()}' -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=15 "
               f"-o StrictHostKeyChecking=accept-new -o UserKnownHostsFile='{KEY_DIR / 'known_hosts'}'")
        found.append((f"git@github.com:{repo}.git", {"GIT_SSH_COMMAND": ssh}))
        found.append((f"ssh://git@ssh.github.com:443/{repo}.git", {"GIT_SSH_COMMAND": ssh}))  # port 22 blocked
    found.append(("origin", {}))
    return found


_REFUSED = ("could not read username", "authentication failed", "permission denied", "repository not found",
            "terminal prompts disabled", "access denied", "could not read from remote")


def _from_github(*args: str, timeout: int = 60) -> str:
    """Run a git command against GitHub (ls-remote / fetch), trying each source in turn."""
    global needs_access
    errors = []
    for src, env in _sources():
        try:
            out = _git(*[src if a == "{src}" else a for a in args], timeout=timeout, env=env)
            needs_access = False
            return out
        except Exception as e:
            errors.append(str(e))
    needs_access = any(any(r in e.lower() for r in _REFUSED) for e in errors)
    if needs_access:
        raise RuntimeError("GitHub refused: this server needs an access key (Settings → Update Stockbook)")
    raise RuntimeError(errors[-1] if errors else "Couldn't reach GitHub")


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


_newest = {"commit": ""}  # full commit id seen by the last look at GitHub


def latest_commit() -> str:
    """Short commit id of the newest version on GitHub ('' if it can't be checked)."""
    try:
        line = _from_github("ls-remote", "{src}", "refs/heads/main", timeout=20)
        _newest["commit"] = line.split()[0] if line else ""
        return _newest["commit"][:7]
    except Exception:
        return ""


def newest_details(short: str) -> dict:
    """What the owner approves: full commit id, date and plain name of the version latest_commit() just
    found ({} if unknown). Kept apart from FETCH_HEAD, which a running update is using."""
    full = _newest["commit"]
    if not short or not full.startswith(short):
        return {}
    info = {"commit": full, "date": "", "title": ""}
    try:
        try:
            _git("cat-file", "-e", full + "^{commit}", timeout=10)  # already here from an earlier look
        except Exception:
            _from_github("fetch", "--depth", "1", "--no-tags", "--no-write-fetch-head", "{src}",
                         "+refs/heads/main:refs/stockbook/newest", timeout=60)
        info["date"], subject, body = (_git("log", "-1", "--format=%cs%n%s%n%b", full) + "\n\n").split("\n", 2)
        # GitHub's merge commits: the name of the change is the first line below "Merge pull request ..."
        name = next((x.strip() for x in body.splitlines() if x.strip()), "")
        info["title"] = name if subject.startswith("Merge pull request") and name else subject
    except Exception:
        pass  # the id alone is enough to approve
    return info


def _run(make_backup: Callable[[], object], exit_after: bool, approved: str = ""):
    try:
        status["step"] = "Getting the new version"
        _from_github("fetch", "--depth", "1", "{src}", "main", timeout=300)  # -> FETCH_HEAD
        # From here on by its id: another fetch (the phone app's) can change FETCH_HEAD meanwhile
        head = _git("rev-parse", "FETCH_HEAD")
        if approved:  # controlled release: only the exact version the owner approved is put in
            if head.lower() != approved.lower():
                raise RuntimeError(f"The newest version on GitHub ({head[:7]}) is not the approved release "
                                   f"({approved[:7]}). Nothing was changed.")
        status["step"] = "Making a safety backup"
        make_backup()
        # Install the new version's packages while the old version keeps serving everyone,
        # then switch the files and restart in one quick step (a second or two).
        status["step"] = "Installing parts"
        req_text = _git("show", f"{head}:backend/requirements.txt")
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write(req_text + "\n")
            req = f.name
        try:
            out = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-cache-dir", "-r", req],
                                 capture_output=True, text=True, timeout=900)
        finally:
            os.unlink(req)
        if out.returncode != 0:
            raise RuntimeError("Installing parts failed: " + (out.stderr or out.stdout).strip().splitlines()[-1])
        status["step"] = "Switching to the new version"
        _git("reset", "--hard", head)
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


def start(make_backup: Callable[[], object], exit_after: bool = True, approved: str = "") -> Optional[str]:
    """Start the update in the background. Returns an error message, or None when started."""
    ok, reason = can_update()
    if not ok:
        return reason
    if not _lock.acquire(blocking=False):
        return "An update is already running."
    status.update({"running": True, "step": "Starting", "error": "", "finished_at": ""})
    threading.Thread(target=_run, args=(make_backup, exit_after, approved), daemon=True).start()
    return None
