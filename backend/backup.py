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
import hashlib
import json
import os
import shutil
import sqlite3
import time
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


def _into(src_path: Path, dst_path: Path):
    """All of src (with what is still in its -wal file) into dst, as one step: all or nothing."""
    src = sqlite3.connect(str(src_path), timeout=30)
    try:
        dst = sqlite3.connect(str(dst_path), timeout=30)
        try:
            with dst:
                src.backup(dst, pages=PAGES, progress=on_pages)  # safe even while the app is running
        finally:
            dst.close()
    finally:
        src.close()


def copy_db(src: Path, dest: Path):
    """A private copy that gets its name only when it is complete and on the disk."""
    part = dest.with_name(f".{dest.name}.part")
    try:
        _new_private(part)
        _into(src, part)
        _flush(part)
        os.replace(part, dest)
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


def _sum(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def keep_exact(db_path: Path) -> Path:
    """The data files exactly as they are (for data too damaged for a normal backup), compared after copying."""
    kept = db_path.with_name(f"stockbook-before-restore-{datetime.now():%Y-%m-%d_%H%M%S_%f}.db")
    for _ in range(3):
        same = True
        for end in ("-wal", ""):  # the main file last: once it is there, the copy is complete
            src, dst = Path(str(db_path) + end), Path(str(kept) + end)
            if not src.exists():
                dst.unlink(missing_ok=True)
                continue
            before = _sum(src)
            _new_private(dst)
            with open(src, "rb") as a, open(dst, "r+b") as b:
                shutil.copyfileobj(a, b)
            _flush(dst)
            same = same and before == _sum(dst) == _sum(src)
        if same:
            return kept
    for end in ("-wal", ""):
        Path(str(kept) + end).unlink(missing_ok=True)
    raise NotKept("The data kept changing while it was copied")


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


def _version(conn) -> Optional[int]:
    try:
        return conn.execute("PRAGMA data_version").fetchone()[0]
    except sqlite3.DatabaseError:
        return None  # not readable at all


def replace_data(db_path: Path, new: Path, keep) -> Optional[Path]:
    """Put the database `new` in place of the current one, after keep() has put the current one aside.
    Stopped at any moment, the data is either all old or all new. Returns where the old data is."""
    kept = None
    if db_path.exists():
        watch = sqlite3.connect(str(db_path), timeout=30)
        try:
            for _ in range(5):
                before = _version(watch)
                try:
                    kept = keep()
                except NotKept:
                    raise
                except Exception as e:
                    raise NotKept(str(e)) from e
                if _version(watch) == before:
                    break  # nothing was saved meanwhile, so nothing is missing in the copy
            else:
                raise NotKept("The data kept changing. Stop the app first")
        finally:
            watch.close()
    try:
        _into(new, db_path)
    except sqlite3.DatabaseError as e:
        if not any(t in str(e) for t in ("not a database", "malformed")):  # the error's number needs Python 3.11
            raise
        # Too damaged to be written into: the new file takes its place. Its old -wal goes first (it is in the kept
        # copy), so it can never be mixed into the new data.
        fresh = db_path.with_name("stockbook-restoring.db")
        try:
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
    return kept


def run_backup(db_path: Path, photos_dir: Path, data_dir: Path, local: Optional[Path] = None) -> dict:
    """local: where the copies go (another shop on the same server keeps its own in its own folder)."""
    now = datetime.now()
    name = f"stockbook-{now:%Y-%m-%d_%H%M%S}.db"
    own_folder = local is not None
    local = local or local_dir()
    local.mkdir(parents=True, exist_ok=True)
    dest = local / name
    copy_db(db_path, dest)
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
