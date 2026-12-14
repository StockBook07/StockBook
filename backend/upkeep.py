"""Looking after the server by itself (every few hours, and from Settings):

- Phone app: copies the newest Stockbook.apk from GitHub (branch "apk-files", made by the
  "Build Stockbook APK" action) onto this server, so phones can download and update the app from
  here even while the code on GitHub is private.
- Disk: removes what isn't needed (old update files, the Python download cache, unused space in
  the data file) and reports what uses the disk.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path
from typing import Optional

import updater

APK_BRANCH = "apk-files"
APK_BETA_BRANCH = "apk-files-beta"  # published by the owner for beta / internal servers
_APK_REF = "refs/stockbook/apk"  # only while copying; deleted right after
CLEAN_EVERY = 7 * 24 * 3600  # the bigger clean-up runs once a week by itself

state = {"apk_error": "", "apk_checked_at": 0.0, "apk_built": None}  # apk_built: None = unknown, False = no app built yet


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


# ---------- Phone app ----------
# The shops' app, and Stockbook Master (the server owner's app): built together, copied together.
APPS = {"shop": ("Stockbook.apk", "version.json"), "master": ("StockbookMaster.apk", "master-version.json")}


def apk_info(apk_dir: Path, app: str = "shop") -> dict:
    """Version of the app copy on this server ({} if there is none)."""
    apk_name, version_name = APPS[app]
    apk = apk_dir / apk_name
    info = _read_json(apk_dir / version_name)
    if not apk.exists() or not info.get("versionCode"):
        return {}
    return {"versionCode": info["versionCode"], "versionName": info.get("versionName", ""),
            "size": apk.stat().st_size}


def apk_branch() -> str:
    """Phone apps follow the server's channel: a stable server only ever offers the stable app."""
    return APK_BRANCH if updater.channel == "stable" else APK_BETA_BRANCH


def refresh_apk(apk_dir: Path) -> dict:
    """Copy the newest app from GitHub when it changed. Returns {"changed": bool, ...}."""
    state["apk_checked_at"] = time.time()
    try:
        branch = apk_branch()
        line = updater._from_github("ls-remote", "{src}", f"refs/heads/{branch}", timeout=30)
        if not line and branch != APK_BRANCH:  # nothing published for beta yet: the stable app
            branch = APK_BRANCH
            line = updater._from_github("ls-remote", "{src}", f"refs/heads/{branch}", timeout=30)
    except Exception as e:
        state["apk_error"] = str(e)
        raise
    if not line:
        state.update(apk_error="", apk_built=False)  # the app hasn't been built since this was added
        return {"changed": False, "built": False}
    state["apk_built"] = True
    commit = line.split()[0]
    stamp = apk_dir / "commit"
    if apk_info(apk_dir) and stamp.exists() and stamp.read_text().strip() == commit:
        state["apk_error"] = ""
        return {"changed": False}
    apk_dir.mkdir(parents=True, exist_ok=True)
    try:
        updater._from_github("fetch", "--depth", "1", "--no-tags", "{src}", f"+refs/heads/{branch}:{_APK_REF}", timeout=600)
        for app, (apk_name, version_name) in APPS.items():
            got = True
            for name in (version_name, apk_name):
                tmp = apk_dir / (name + ".part")
                with open(tmp, "wb") as f:
                    out = subprocess.run(["git", "-C", str(updater.APP_DIR), "show", f"{_APK_REF}:{name}"],
                                         stdout=f, stderr=subprocess.PIPE, timeout=120)
                if out.returncode != 0:
                    tmp.unlink(missing_ok=True)
                    if app == "master":  # older builds have no Master app: keep going with the shops' app
                        got = False
                        break
                    raise RuntimeError(f"{name} missing on the {branch} branch")
            if not got:
                continue
            if not json.loads((apk_dir / (version_name + ".part")).read_text()).get("versionCode"):
                raise RuntimeError(f"{version_name} has no versionCode")
            # version file last in place: phones only see a whole app
            os.replace(apk_dir / (apk_name + ".part"), apk_dir / apk_name)
            os.replace(apk_dir / (version_name + ".part"), apk_dir / version_name)
        stamp.write_text(commit)
        state["apk_error"] = ""
        return {"changed": True, **apk_info(apk_dir)}
    except Exception as e:
        state["apk_error"] = str(e)
        raise
    finally:
        for apk_name, version_name in APPS.values():
            for name in (version_name, apk_name):
                (apk_dir / (name + ".part")).unlink(missing_ok=True)
        try:
            updater._git("update-ref", "-d", _APK_REF)  # its files are removed by the next clean-up
        except Exception:
            pass


# ---------- Disk ----------
def dir_size(path: Path) -> int:
    total = 0
    if path.is_file():
        return path.stat().st_size
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                st = os.lstat(os.path.join(root, f))
                total += st.st_size
            except OSError:
                pass
    return total


def _photo_backup_extra(photos: Path, backup_photos: Path) -> int:
    """Bytes the backup photo folder really adds (copies sharing the disk with the original count 0)."""
    total = 0
    if not backup_photos.is_dir():
        return 0
    for f in backup_photos.iterdir():
        try:
            st = f.stat()
            orig = photos / f.name
            if orig.exists() and os.path.samefile(orig, f):
                continue
            total += st.st_size
        except OSError:
            pass
    return total


def storage(data_dir: Path, db_path: Path, photos_dir: Path, backups_dir: Path, apk_dir: Path) -> dict:
    try:
        du = shutil.disk_usage(str(data_dir))
        disk = {"total": du.total, "used": du.used, "free": du.free}
    except OSError:
        disk = {"total": 0, "used": 0, "free": 0}
    db = sum(p.stat().st_size for p in (db_path, Path(str(db_path) + "-wal")) if p.exists())
    backup_files = dir_size(backups_dir) - dir_size(backups_dir / "photos") if backups_dir.exists() else 0
    parts = [
        {"key": "data", "label": "Your data (medicines, lists, history)", "bytes": db},
        {"key": "photos", "label": "Photos", "bytes": dir_size(photos_dir) if photos_dir.exists() else 0},
        {"key": "backups", "label": "Backups on this server", "bytes": backup_files + _photo_backup_extra(photos_dir, backups_dir / "photos")},
        {"key": "app", "label": "Stockbook app files and updates", "bytes": dir_size(updater.APP_DIR / ".git")},
        {"key": "phone_app", "label": "Phone app (for downloads)", "bytes": dir_size(apk_dir) if apk_dir.exists() else 0},
    ]
    return {"disk": disk, "parts": parts, "last_clean": _read_json(data_dir / "upkeep.json").get("cleaned_at", "")}


def _vacuum(db_path: Path) -> int:
    """Give the data file's unused space back to the disk (only when it is worth it). Returns bytes freed."""
    conn = sqlite3.connect(str(db_path), timeout=5)
    try:
        page = conn.execute("PRAGMA page_size").fetchone()[0]
        free = conn.execute("PRAGMA freelist_count").fetchone()[0] * page
        pages = conn.execute("PRAGMA page_count").fetchone()[0] * page
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        if free < 4 * 2**20 or free < pages * 0.2:
            return 0
        conn.execute("VACUUM")
        return free
    except sqlite3.Error:
        return 0  # busy: next time
    finally:
        conn.close()


def clean(data_dir: Path, db_path: Path, server_only: bool = True) -> dict:
    """The clean-up. server_only: the parts that only make sense on the Stockbook server
    (old update files, Python download cache) are skipped on other computers."""
    done = []
    if _vacuum(db_path):
        done.append("data file made smaller")
    if server_only:
        try:
            updater._git("reflog", "expire", "--expire=now", "--all", timeout=120)
            updater._git("gc", "--prune=now", "--quiet", timeout=600)
            done.append("old update files removed")
        except Exception:
            pass
        for cache in {Path.home() / ".cache" / "pip", updater.APP_DIR / ".cache" / "pip"}:
            if cache.is_dir():
                shutil.rmtree(cache, ignore_errors=True)
                done.append("download cache removed")
    try:
        (data_dir / "upkeep.json").write_text(json.dumps({"cleaned_at": time.strftime("%Y-%m-%d %H:%M"), "ts": time.time()}))
    except OSError:
        pass
    return {"done": done}


def clean_due(data_dir: Path) -> bool:
    return time.time() - float(_read_json(data_dir / "upkeep.json").get("ts", 0) or 0) > CLEAN_EVERY


def last_apk_problem() -> Optional[str]:
    """A real problem copying the phone app ('' / None when fine or nothing built yet)."""
    if state["apk_built"] is False:
        return None
    return state["apk_error"] or None
