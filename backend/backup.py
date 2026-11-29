"""Backups.

Every backup is saved in two places:
  1. backend/backups on this computer (always)
  2. BACKUP_DIR from backend/.env, e.g. E:\\StockbookBackups on ANOTHER drive (second disk,
     other partition or USB). If that drive isn't available, the local copy is still made
     and the problem is reported (Settings page shows it).
Medicine photos are copied into a "photos" folder next to the backups.
"""
import json
import os
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).parent
STATUS_FILE = "last_backup.json"


def local_dir() -> Path:
    return ROOT / "backups"


def extra_dir() -> Optional[Path]:
    value = (os.environ.get("BACKUP_DIR") or "").strip()
    return Path(value) if value else None


def keep_count() -> int:
    try:
        return int(os.environ.get("KEEP_BACKUPS", "60") or 60)
    except ValueError:
        return 60


def _prune(folder: Path, keep: int):
    if keep <= 0:
        return
    for f in sorted(folder.glob("stockbook-*.db"))[:-keep]:
        try:
            f.unlink()
        except OSError:
            pass


def _sync_photos(src: Path, dst: Path) -> int:
    copied = 0
    if src.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
        for f in src.iterdir():
            if f.is_file() and not (dst / f.name).exists():
                shutil.copy2(str(f), str(dst / f.name))
                copied += 1
    return copied


def _drive_missing(path: Path) -> bool:
    anchor = path.anchor or "/"
    return not Path(anchor).exists()


def run_backup(db_path: Path, photos_dir: Path, data_dir: Path) -> dict:
    now = datetime.now()
    name = f"stockbook-{now:%Y-%m-%d_%H%M%S}.db"
    local = local_dir()
    local.mkdir(parents=True, exist_ok=True)
    dest = local / name
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(dest))
    with dst:
        src.backup(dst)  # safe even while the app is running
    src.close()
    dst.close()
    keep = keep_count()
    _prune(local, keep)
    photos = _sync_photos(photos_dir, local / "photos")

    status = {"time": now.isoformat(timespec="seconds"), "file": name, "local_dir": str(local),
              "photos_copied": photos, "extra_dir": "", "extra_ok": None, "extra_error": ""}
    extra = extra_dir()
    if extra and extra.resolve() != local.resolve():
        status["extra_dir"] = str(extra)
        try:
            if _drive_missing(extra):
                raise OSError(f"Drive {extra.anchor} not found — is that drive connected?")
            extra.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(dest), str(extra / name))
            _prune(extra, keep)
            _sync_photos(photos_dir, extra / "photos")
            status["extra_ok"] = True
        except OSError as e:
            status["extra_ok"] = False
            status["extra_error"] = str(e)
    try:
        (data_dir / STATUS_FILE).write_text(json.dumps(status))
    except OSError:
        pass
    return status


def read_status(data_dir: Path) -> dict:
    try:
        return json.loads((data_dir / STATUS_FILE).read_text())
    except (OSError, ValueError):
        return {}


def normalize_backup_dir(value: str) -> Path:
    """'E', 'E:' or 'E:\\' -> E:\\StockbookBackups; anything else is used as a folder path."""
    v = value.strip().strip('"')
    if len(v) == 1 and v.isalpha():
        v = f"{v}:"
    if len(v) == 2 and v[1] == ":":
        return Path(v + "\\StockbookBackups")
    if len(v) == 3 and v[1:] in (":\\", ":/"):
        return Path(v[:2] + "\\StockbookBackups")
    return Path(v)


def set_env_value(env_path: Path, key: str, value: str):
    """Set KEY=value in .env, replacing an existing (or commented-out) line."""
    lines = env_path.read_text().splitlines() if env_path.exists() else []
    out, done = [], False
    for line in lines:
        bare = line.lstrip("# ").strip()
        if bare.startswith(key + "="):
            if not done:
                out.append(f"{key}={value}")
                done = True
            continue
        out.append(line)
    if not done:
        out.append(f"{key}={value}")
    env_path.write_text("\n".join(out) + "\n")
