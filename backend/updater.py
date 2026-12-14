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

# Release channels. The server never follows `main` directly: the owner moves a release branch with the
# "Release" workflow on GitHub (it refuses a version whose checks failed). Rolling back = releasing the
# previous version again. A channel whose branch doesn't exist yet means: stay on this version.
CHANNELS = {
    "stable": "release/stable",  # every shop
    "beta": "release/beta",      # a test server / a few trial shops
    "internal": "main",          # the owner's own test server only
}
channel = (os.environ.get("STOCKBOOK_UPDATE_CHANNEL") or "stable").strip().lower()
if channel not in CHANNELS:
    channel = "stable"
DATA_DIR = Path(os.environ.get("STOCKBOOK_DATA_DIR") or (APP_DIR / "data"))  # set by server.py
HISTORY_FILE = DATA_DIR / "update_history.json"


def set_channel(name: str) -> str:
    global channel
    name = (name or "").strip().lower()
    if name not in CHANNELS:
        raise ValueError("Choose stable, beta or internal")
    channel = name
    return channel


def branch() -> str:
    return CHANNELS.get(channel, CHANNELS["stable"])


def history() -> list:
    """The last updates on this server, newest first: [{"from", "to", "branch", "at", "result"}]."""
    try:
        import json
        return json.loads(HISTORY_FILE.read_text())
    except Exception:
        return []


def _remember(entry: dict):
    import json
    try:
        HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        HISTORY_FILE.write_text(json.dumps(([entry] + history())[:20], indent=1))
    except Exception:
        pass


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
    import staging
    if staging.ON:
        return False, "This is a test server (staging): it is moved to a new version by hand on the server, never by itself."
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
    """Short commit id of the version released on this server's channel ('' if it can't be checked,
    or nothing has been released on that channel yet)."""
    try:
        line = _from_github("ls-remote", "{src}", f"refs/heads/{branch()}", timeout=20)
        return line.split()[0][:7] if line else ""
    except Exception:
        return ""


def _run(make_backup: Callable[[], object], exit_after: bool):
    try:
        status["step"] = "Making a safety backup"
        make_backup()
        status["step"] = "Getting the new version"
        _from_github("fetch", "--depth", "1", "{src}", branch(), timeout=300)  # -> FETCH_HEAD
        before = _git("rev-parse", "--short", "HEAD").strip()
        target = _git("rev-parse", "--short", "FETCH_HEAD").strip()
        # Install the new version's packages while the old version keeps serving everyone,
        # then switch the files and restart in one quick step (a second or two).
        status["step"] = "Installing parts"
        req_text = _git("show", "FETCH_HEAD:backend/requirements.txt")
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
        status["step"] = "Checking the new version starts"
        preflight("FETCH_HEAD")
        status["step"] = "Switching to the new version"
        _git("reset", "--hard", "FETCH_HEAD")
        _remember({"from": before, "to": target, "branch": branch(), "at": time.strftime("%Y-%m-%d %H:%M"),
                   "result": "switched"})
        status["step"] = "Restarting"
        status["finished_at"] = time.strftime("%Y-%m-%d %H:%M")
        if exit_after:
            time.sleep(1.0)  # let the last status request finish
            _restart()
    except Exception as e:  # shown to the admin
        msg = str(e) or e.__class__.__name__
        if "couldn't find remote ref" in msg.lower():
            msg = (f"Nothing has been released on the {channel} channel yet. "
                   "The owner releases a version on GitHub: Actions → Release.")
        status["error"] = msg
    finally:
        status["running"] = False
        _lock.release()


def preflight(ref: str = "FETCH_HEAD", timeout: int = 300):
    """Before switching: start the new version once in a separate folder with an empty test data folder,
    and ask it for /api/health. A version that can't even start is never switched to, so the shops keep
    working on the old one. Raises RuntimeError with the reason."""
    work = Path(tempfile.mkdtemp(prefix="stockbook-check-"))
    tree, data = work / "app", work / "data"
    try:
        data.mkdir()
        copied = _copy_databases(DATA_DIR, data)
        _git("worktree", "add", "--detach", str(tree), ref, timeout=120)
        # Start-up runs every database change (new columns...) on the copies, then a health check
        code = ("import server\n"
                "server.on_startup()\n"
                "r = server.health()\n"
                "assert r.get('ok'), r\n")
        env = dict(os.environ, STOCKBOOK_DATA_DIR=str(data), STOCKBOOK_NO_BACKGROUND="1",
                   STOCKBOOK_PREFLIGHT="1", PYTHONDONTWRITEBYTECODE="1")
        env.pop("INVOCATION_ID", None)
        out = subprocess.run([sys.executable, "-c", code], cwd=str(tree / "backend"), env=env,
                             capture_output=True, text=True, timeout=timeout)
        if out.returncode != 0:
            last = (out.stderr or out.stdout or "it stopped").strip().splitlines()[-1:]
            raise RuntimeError("The new version didn't start, so this server stays on the current one: "
                               + (last[0] if last else "unknown error"))
    finally:
        try:
            _git("worktree", "remove", "--force", str(tree), timeout=120)
        except Exception:
            pass
        shutil.rmtree(work, ignore_errors=True)


def _copy_databases(src: Path, dst: Path) -> int:
    """Consistent copies of every live database (not backups, photos or keys) for preflight()."""
    import sqlite3
    n = 0
    if not src.exists():
        return 0
    for f in src.rglob("*.db"):
        rel = f.relative_to(src)
        if any(part.startswith("backup") or part in ("photos", "github-access", "phone-app") for part in rel.parts[:-1]):
            continue
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        a = sqlite3.connect(f"file:{f}?mode=ro", uri=True, timeout=30)
        b = sqlite3.connect(str(out))
        try:
            a.backup(b)
            n += 1
        finally:
            b.close()
            a.close()
    return n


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
