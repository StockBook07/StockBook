"""Backups.

Every backup is saved in two places:
  1. backend/backups on this computer (always)
  2. BACKUP_DIR from backend/.env, e.g. E:\\StockbookBackups on ANOTHER drive (second disk,
     other partition or USB). If that drive isn't available, the local copy is still made
     and the problem is reported (Settings page shows it).
Medicine photos are copied into a "photos" folder next to the backups. On the same disk the
copy is a second name for the same file (a hard link), so it takes no extra space but still
keeps the photo when it is deleted from the app.

Which backups are kept (unless KEEP_BACKUPS sets a plain number): every backup of the last
14, then one a week for 8 weeks, then one a month for a year — a long history in ~30 files.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta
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
    """0 = the smart plan (see the top of this file); a number = keep exactly that many."""
    try:
        return int(os.environ.get("KEEP_BACKUPS", "0") or 0)
    except ValueError:
        return 0


RECENT, WEEKS, MONTHS = 14, 8, 12


def _to_keep(names: list) -> set:
    """The smart plan. names: backup file names (stockbook-YYYY-MM-DD_HHMMSS.db)."""
    names = sorted(names, reverse=True)  # newest first
    keep = set(names[:RECENT])
    weeks, months = {}, {}
    for n in names[RECENT:]:
        try:
            d = datetime.strptime(n[10:20], "%Y-%m-%d")
        except ValueError:
            keep.add(n)  # not ours: leave it
            continue
        week, month = d.strftime("%G-%V"), d.strftime("%Y-%m")
        if len(weeks) < WEEKS and week not in weeks:
            weeks[week] = n
        elif week not in weeks and len(months) < MONTHS and month not in months:
            months[month] = n
    return keep | set(weeks.values()) | set(months.values())


def _prune(folder: Path, keep: int):
    files = sorted(folder.glob("stockbook-*.db"))
    if keep < 0:
        return
    wanted = set(f.name for f in files[-keep:]) if keep > 0 else _to_keep([f.name for f in files])
    for f in files:
        if f.name not in wanted:
            try:
                f.unlink()
            except OSError:
                pass


ORPHAN_DAYS = 60  # a photo deleted from the app stays in the backup this long


def _sync_photos(src: Path, dst: Path, link: bool = False) -> int:
    """Copy new photos into the backup folder. link: same disk, use a second name instead of a copy
    (and turn earlier copies into links, freeing their space)."""
    copied = 0
    if not src.is_dir():
        return 0
    dst.mkdir(parents=True, exist_ok=True)
    names = set()
    for f in src.iterdir():
        if not f.is_file():
            continue
        names.add(f.name)
        target = dst / f.name
        try:
            if target.exists():
                if link and not os.path.samefile(f, target) and target.stat().st_size == f.stat().st_size:
                    tmp = dst / (f.name + ".link")
                    os.link(f, tmp)
                    os.replace(tmp, target)
                continue
            if link:
                try:
                    os.link(f, target)
                except OSError:
                    shutil.copy2(str(f), str(target))
            else:
                shutil.copy2(str(f), str(target))
            copied += 1
        except OSError:
            pass
    _prune_orphans(dst, names)
    return copied


def _prune_orphans(dst: Path, names: set):
    """Photos deleted from the app: remove their backup copy ORPHAN_DAYS after they were first missed."""
    book = dst / ".deleted.json"
    try:
        seen = json.loads(book.read_text())
    except (OSError, ValueError):
        seen = {}
    now = time.time()
    still = {}
    for f in dst.iterdir():
        if not f.is_file() or f.name.startswith(".") or f.name in names:
            continue
        first = float(seen.get(f.name, now))
        if now - first > ORPHAN_DAYS * 86400:
            try:
                f.unlink()
            except OSError:
                still[f.name] = first
        else:
            still[f.name] = first
    try:
        if still or book.exists():
            book.write_text(json.dumps(still))
    except OSError:
        pass


def _drive_missing(path: Path) -> bool:
    anchor = path.anchor or "/"
    return not Path(anchor).exists()


# ---------- Safe copies ----------
PAGES, on_pages = -1, None  # tests stop a copy in the middle with these


class NotKept(RuntimeError):
    """The current data could not be put aside safely, so it was not replaced."""


def _private(path: Path):
    try:
        os.chmod(path, 0o600)  # a copy holds customers' names and the shop's logins: only the app's own user may read it
    except OSError:
        pass


def _flush(path: Path):
    """Wait until the file is really on the disk (also after a power cut)."""
    fd = os.open(str(path), os.O_RDWR)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    if os.name != "nt":
        d = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(d)
        finally:
            os.close(d)


def _new_private(path: Path):
    path.unlink(missing_ok=True)
    os.close(os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))


WAIT_FOR_LOCK = 30  # seconds
FIRST_STEP_ONLY = 1  # page


def _into(src_path: Path, dst_path: Path, when_locked=None):
    """All of src (with what is still in its -wal file) into dst, as one step: all or nothing.
    when_locked(): called once, after SQLite has given this copy the write lock on dst and before anything is replaced.
    From then until the new data is in place nobody can save there: no phone, no Tally upload, no background job,
    no other program. They wait, or are told that nothing was saved. If when_locked fails, dst stays as it was."""
    src = sqlite3.connect(str(src_path), timeout=30)
    try:
        if when_locked and src.execute("PRAGMA page_count").fetchone()[0] < 3:
            raise NotKept("The backup is empty")  # it would be copied in one go, before when_locked
        dst = sqlite3.connect(str(dst_path), timeout=1)
        state = {"locked": when_locked is None, "since": time.monotonic()}

        def progress(status, remaining, total):
            if on_pages:
                on_pages(status, remaining, total)
            if status != 0:  # someone else is saving just now
                if time.monotonic() - state["since"] > WAIT_FOR_LOCK:
                    raise NotKept("The database stayed busy")
            elif not state["locked"]:
                state["locked"] = True
                when_locked()

        try:
            with dst:
                src.backup(dst, pages=FIRST_STEP_ONLY if when_locked else PAGES, progress=progress, sleep=0.05)
        finally:
            dst.close()
    finally:
        src.close()


def _name_it(part: Path, dest: Path):
    """Give the finished copy its name. FileExistsError if there is one with that name: it is never written over."""
    if os.name == "nt":
        os.rename(part, dest)  # refuses by itself there
    else:
        os.link(part, dest)
        os.unlink(part)


def copy_db(src: Path, dest: Path):
    """A private copy that gets its name only when it is complete and on the disk."""
    part = dest.with_name(f".{dest.name}.{os.getpid()}-{time.monotonic_ns()}.part")
    try:
        _new_private(part)
        _into(src, part)
        _flush(part)
        _name_it(part, dest)
    except BaseException:
        for end in ("", "-journal", "-wal", "-shm"):
            Path(str(part) + end).unlink(missing_ok=True)
        raise


def problem_in(path: Path) -> str:
    """What is wrong with this database file ("" = whole)."""
    from migrations import damage
    try:
        conn = sqlite3.connect(str(path), timeout=30)
        try:
            return damage(conn)
        finally:
            conn.close()
    except sqlite3.Error as e:
        return str(e)


# Runs as its own program: when a program closes a file, the system drops all locks that same program has on it,
# also the ones SQLite holds for the restore.
_COPY = """
import hashlib, sys
def digest(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.digest()
src, dst = sys.argv[1:]
before = digest(src)
with open(src, "rb") as a, open(dst, "r+b") as b:
    for x in iter(lambda: a.read(1 << 20), b""):
        b.write(x)
sys.exit(0 if before == digest(dst) == digest(src) else 7)
"""


def keep_exact(db_path: Path) -> Path:
    """The data files exactly as they are (for data too damaged for a normal backup), compared after copying."""
    kept = db_path.with_name(f"stockbook-before-restore-{datetime.now():%Y-%m-%d_%H%M%S_%f}.db")
    try:
        for end in ("-wal", ""):  # the main file last: once it is there, the copy is complete
            src, dst = Path(str(db_path) + end), Path(str(kept) + end)
            if src.exists():
                _new_private(dst)
                r = subprocess.run([sys.executable, "-I", "-c", _COPY, str(src), str(dst)], capture_output=True, text=True)
                if r.returncode:
                    raise NotKept("The exact copy is not the same" if r.returncode == 7 else r.stderr.strip()[-200:])
                _flush(dst)
        return kept
    except BaseException:
        for end in ("-wal", ""):
            Path(str(kept) + end).unlink(missing_ok=True)
        raise


def keep_current(db_path: Path, photos_dir: Path, data_dir: Path, local: Optional[Path] = None) -> Path:
    """Before a restore: a normal backup that was opened and checked; if that is not possible, an exact copy."""
    try:
        st = run_backup(db_path, photos_dir, data_dir, local=local)
        saved = Path(st["local_dir"]) / st["file"]
        if not problem_in(saved):
            return saved
    except (OSError, sqlite3.Error):
        pass
    return keep_exact(db_path)


def replace_data(db_path: Path, new: Path, keep) -> Optional[Path]:
    """Put the database `new` in place of the current one. keep() puts the current one aside, and runs while nobody
    can save (see _into), so nothing can be saved between that copy and the replacement.
    Stopped at any moment, the data is either all old or all new. Returns where the old data is."""
    kept = []

    def keep_now():
        try:
            kept.append(keep())
        except NotKept:
            raise
        except Exception as e:
            raise NotKept(str(e)) from e

    try:
        _into(new, db_path, keep_now if db_path.exists() else None)
    except sqlite3.DatabaseError as e:
        if "not a database" not in str(e) or kept:
            raise
        # The file is no database any more: nobody can save into it, and it can't be written into either. The new file
        # takes its place. Its old -wal goes first (it is in the kept copy), so it is never mixed into the new data.
        keep_now()
        fresh = db_path.with_name("stockbook-restoring.db")
        try:
            fresh.unlink(missing_ok=True)  # left over from a restore that was stopped
            copy_db(new, fresh)
            for end in ("-wal", "-shm"):
                Path(str(db_path) + end).unlink(missing_ok=True)
            os.replace(fresh, db_path)
            _flush(db_path)
        finally:
            fresh.unlink(missing_ok=True)
    _private(db_path)
    problem = problem_in(db_path)
    if problem:
        raise RuntimeError(f"The restored data is not whole ({problem}). The data from before is kept: {kept}")
    return kept[0] if kept else None


def run_backup(db_path: Path, photos_dir: Path, data_dir: Path, local: Optional[Path] = None) -> dict:
    """local: where the copies go (another shop on the same server keeps its own in its own folder)."""
    now = datetime.now()
    own_folder = local is not None
    local = local or local_dir()
    local.mkdir(parents=True, exist_ok=True)
    for f in local.glob(".stockbook-*.part"):  # left over from a backup that was stopped
        if time.time() - f.stat().st_mtime > 86400:
            f.unlink(missing_ok=True)
    at = now
    while True:
        name = f"stockbook-{at:%Y-%m-%d_%H%M%S}.db"
        dest = local / name
        try:
            if dest.exists():
                raise FileExistsError(name)
            copy_db(db_path, dest)
            break
        except FileExistsError:  # two backups in the same second: both are kept
            at += timedelta(seconds=1)
    for f in local.glob("stockbook-*.db"):  # earlier versions left them readable for others on the server
        _private(f)
    keep = keep_count()
    _prune(local, keep)
    photos = _sync_photos(photos_dir, local / "photos", link=True)

    status = {"time": now.isoformat(timespec="seconds"), "file": name, "local_dir": str(local),
              "photos_copied": photos, "extra_dir": "", "extra_ok": None, "extra_error": ""}
    extra = extra_dir()
    if extra and not own_folder and extra.resolve() != local.resolve():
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
        (Path(data_dir) / FAILED_FILE).unlink(missing_ok=True)
    except OSError:
        pass
    return status


FAILED_FILE = "backup_failed.json"


def record_failure(data_dir: Path, error: str):
    """The nightly backup of this shop did not work: kept so Stockbook Master can show it (no secrets in it)."""
    try:
        (Path(data_dir) / FAILED_FILE).write_text(json.dumps(
            {"time": datetime.now().isoformat(timespec="seconds"), "error": str(error)[:200]}))
    except OSError:
        pass


def read_failure(data_dir: Path) -> dict:
    try:
        return json.loads((Path(data_dir) / FAILED_FILE).read_text())
    except (OSError, ValueError):
        return {}


def state(data_dir: Path, hours: int = 36) -> str:
    """What is measured about this shop's last nightly backup:
    ok (a copy from the last `hours`, and the file is really there), failed (the last try did not work),
    missing (no backup ever), old (the last good one is older than `hours`), unverifiable (it says a copy was
    made but the file can't be found or read here)."""
    st, bad = read_status(data_dir), read_failure(data_dir)
    if not st:
        return "failed" if bad else "missing"
    try:
        when = datetime.fromisoformat(st.get("time", ""))
    except (TypeError, ValueError):
        return "unverifiable"
    if bad:
        try:
            if datetime.fromisoformat(bad.get("time", "")) >= when:
                return "failed"
        except (TypeError, ValueError):
            pass
    try:
        f = Path(st.get("local_dir") or "") / (st.get("file") or "")
        if not st.get("file") or not f.is_file() or f.stat().st_size == 0:
            return "unverifiable"
    except OSError:
        return "unverifiable"
    return "ok" if (datetime.now() - when).total_seconds() < hours * 3600 else "old"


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
