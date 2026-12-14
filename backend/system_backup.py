"""Full, encrypted, verified backups of the whole Stockbook server (disaster recovery).

What one system backup holds (a .sbk file):
  - accounts.db: the shop list, plans / paid-until, Stockbook Master login, devices, feedback
  - every shop's database (consistent copies made with SQLite's online backup, safe while running)
  - optionally every shop's photos
  - manifest.json: when, which app version, which shops, every file's size and SHA-256, every
    database's tables and columns (schema), and the result of SQLite's integrity check
What it never holds: the server's secret files (jwt_secret.txt, the GitHub access key, .env, the backup
key itself). Those are not needed to restore the data; see docs/RUNBOOK_RELEASE_AND_RECOVERY.md.

Encryption: AES-256-GCM. The key comes from the owner's backup password (scrypt, salt in the file
header), so a .sbk file can be restored on a brand-new server with that password alone. The server keeps
only the derived key (data/backup-key/, outside every backup) so that nightly backups run by themselves.

File format: b"SBK1" | 16-byte salt | 12-byte nonce | ciphertext+tag of a zip.
"""
import base64
import hashlib
import io
import json
import os
import secrets
import sqlite3
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Optional, Tuple

MAGIC = b"SBK1"
FORMAT = 1
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}
STATUS_FILE = "system_backup_status.json"
FOLDER = "system-backups"
KEY_DIR = "backup-key"
MIN_PASSWORD = 12


class BackupError(RuntimeError):
    pass


# ---------- key ----------
def _aes():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as e:  # pragma: no cover - only on a server without the package
        raise BackupError("Encrypted backups need the 'cryptography' package (pip install -r requirements.txt)") from e
    return AESGCM


def derive_key(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, dklen=32, maxmem=128 * 1024 * 1024, **SCRYPT)


def key_file(data_dir: Path) -> Path:
    return Path(data_dir) / KEY_DIR / "key.json"


def set_password(data_dir: Path, password: str) -> dict:
    """Owner sets (or changes) the backup password. Only the derived key and its salt are kept."""
    if len(password or "") < MIN_PASSWORD:
        raise BackupError(f"The backup password needs at least {MIN_PASSWORD} letters or numbers")
    salt = secrets.token_bytes(16)
    key = derive_key(password, salt)
    f = key_file(data_dir)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"salt": base64.b64encode(salt).decode(), "key": base64.b64encode(key).decode(),
                               "check": hashlib.sha256(key).hexdigest()[:12], "set_at": _now()}))
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, f)
    return key_info(data_dir)


def _load_key(data_dir: Path) -> Optional[Tuple[bytes, bytes]]:
    try:
        d = json.loads(key_file(data_dir).read_text())
        return base64.b64decode(d["salt"]), base64.b64decode(d["key"])
    except (OSError, ValueError, KeyError):
        return None


def key_info(data_dir: Path) -> dict:
    """Safe to show: whether a password is set, when, and a short fingerprint (not the key)."""
    try:
        d = json.loads(key_file(data_dir).read_text())
        return {"set": True, "set_at": d.get("set_at", ""), "fingerprint": d.get("check", "")}
    except (OSError, ValueError):
        return {"set": False, "set_at": "", "fingerprint": ""}


def encrypt(plain: bytes, salt: bytes, key: bytes) -> bytes:
    nonce = secrets.token_bytes(12)
    return MAGIC + salt + nonce + _aes()(key).encrypt(nonce, plain, MAGIC)


def decrypt(blob: bytes, password: Optional[str] = None, key: Optional[bytes] = None) -> bytes:
    if blob[:4] != MAGIC or len(blob) < 4 + 16 + 12 + 16:
        raise BackupError("This is not a Stockbook system backup (.sbk) file")
    salt, nonce, body = blob[4:20], blob[20:32], blob[32:]
    if key is None:
        if not password:
            raise BackupError("The backup password is needed to open this backup")
        key = derive_key(password, salt)
    try:
        return _aes()(key).decrypt(nonce, body, MAGIC)
    except Exception as e:  # InvalidTag: wrong password, or the file was changed / damaged
        raise BackupError("Wrong backup password, or the file is damaged") from e


# ---------- making ----------
def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _snapshot(src: Path, dst: Path):
    a = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=30)
    b = sqlite3.connect(str(dst))
    try:
        with b:
            a.backup(b)
    finally:
        b.close()
        a.close()


def _check(db: Path) -> Tuple[str, dict]:
    """(integrity result, schema: {table: [columns]})"""
    c = sqlite3.connect(str(db))
    try:
        ok = c.execute("PRAGMA integrity_check").fetchone()[0]
        schema = {}
        for (name,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            schema[name] = [r[1] for r in c.execute(f'PRAGMA table_info("{name}")')]
        return ok, schema
    finally:
        c.close()


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_archive(accounts_db: Path, shop_dbs: Iterable[Tuple[int, str, Path, Optional[Path]]],
                  app_version: str = "", photos: bool = False) -> Tuple[bytes, dict]:
    """shop_dbs: (shop id, shop name, database file, photos folder). Returns (zip bytes, manifest)."""
    manifest = {"format": FORMAT, "kind": "stockbook-system-backup", "created_at": _now(),
                "app_version": app_version, "photos": photos, "files": {}, "shops": []}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        items = [("accounts.db", accounts_db)] + [(f"shops/{sid}/stockbook.db", db) for sid, _n, db, _p in shop_dbs]
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for arc, src in items:
                if not Path(src).exists():
                    raise BackupError(f"Database missing: {arc}")
                out = tmp / arc.replace("/", "_")
                _snapshot(Path(src), out)
                ok, schema = _check(out)
                if ok != "ok":
                    raise BackupError(f"{arc} failed SQLite's integrity check: {ok}")
                manifest["files"][arc] = {"size": out.stat().st_size, "sha256": _sha(out), "integrity": ok,
                                          "schema": schema}
                z.write(out, arc)
            for sid, name, _db, pdir in shop_dbs:
                n_photos = 0
                if photos and pdir and Path(pdir).is_dir():
                    for f in sorted(Path(pdir).iterdir()):
                        if f.is_file():
                            arc = f"shops/{sid}/photos/{f.name}"
                            z.write(f, arc)
                            manifest["files"][arc] = {"size": f.stat().st_size, "sha256": _sha(f)}
                            n_photos += 1
                manifest["shops"].append({"id": sid, "name": name, "photos": n_photos})
            z.writestr("manifest.json", json.dumps(manifest, indent=1))
        return buf.getvalue(), manifest


def make(data_dir: Path, accounts_db: Path, shop_dbs, app_version: str = "", photos: bool = False,
         out_dir: Optional[Path] = None) -> dict:
    """Make, encrypt, write, read back and verify one system backup; keep the smart retention plan.
    Records the result in data/system_backup_status.json (also when it fails) and returns it."""
    data_dir = Path(data_dir)
    out_dir = Path(out_dir or data_dir / FOLDER)
    status = {"attempt_at": _now(), "ok": False, "error": "", "file": "", "size": 0, "sha256": "",
              "shops": 0, "encrypted": False, "verified": False}
    prev = read_status(data_dir)
    status["last_ok_at"] = prev.get("last_ok_at", "")
    try:
        k = _load_key(data_dir)
        if not k:
            raise BackupError("No backup password set yet (Stockbook Master → Backups). "
                              "Full encrypted backups start once it is set.")
        salt, key = k
        plain, manifest = build_archive(accounts_db, shop_dbs, app_version, photos)
        blob = encrypt(plain, salt, key)
        out_dir.mkdir(parents=True, exist_ok=True)
        name = f"stockbook-system-{datetime.now():%Y-%m-%d_%H%M%S}.sbk"
        target = out_dir / name
        tmp = out_dir / (name + ".part")
        tmp.write_bytes(blob)
        os.replace(tmp, target)
        verify(target.read_bytes(), key=key)  # read back from disk: what we wrote can be opened
        digest = hashlib.sha256(blob).hexdigest()
        (out_dir / (name + ".sha256")).write_text(f"{digest}  {name}\n")
        prune(out_dir)
        status.update(ok=True, file=name, size=len(blob), sha256=digest, shops=len(manifest["shops"]),
                      encrypted=True, verified=True, last_ok_at=status["attempt_at"], folder=str(out_dir))
    except Exception as e:
        status["error"] = str(e) or e.__class__.__name__
    _write_status(data_dir, status)
    return status


def prune(folder: Path):
    """Same plan as the daily backups: the last 14, one a week for 8 weeks, one a month for a year."""
    import backup as plain_backup
    files = sorted(Path(folder).glob("stockbook-system-*.sbk"))
    # backup._to_keep reads the date at name[10:20]; give it names in that shape
    as_plain = {f"stockbook-{f.name[len('stockbook-system-'):]}": f for f in files}
    keep = plain_backup._to_keep(list(as_plain))
    for alias, f in as_plain.items():
        if alias not in keep:
            for g in (f, f.with_name(f.name + ".sha256")):
                try:
                    g.unlink()
                except OSError:
                    pass


# ---------- checking and restoring ----------
def verify(blob: bytes, password: Optional[str] = None, key: Optional[bytes] = None) -> dict:
    """Decrypt, open, and check every file against the manifest and every database's integrity.
    Returns the manifest. Raises BackupError on any problem."""
    plain = decrypt(blob, password=password, key=key)
    try:
        z = zipfile.ZipFile(io.BytesIO(plain))
    except zipfile.BadZipFile as e:
        raise BackupError("The backup opened but its contents are damaged") from e
    with z:
        try:
            manifest = json.loads(z.read("manifest.json"))
        except KeyError as e:
            raise BackupError("The backup has no manifest") from e
        if manifest.get("kind") != "stockbook-system-backup":
            raise BackupError("Not a Stockbook system backup")
        names = set(z.namelist()) - {"manifest.json"}
        if names != set(manifest["files"]):
            raise BackupError("Files in the backup don't match its manifest")
        with tempfile.TemporaryDirectory() as tmp:
            for arc, meta in manifest["files"].items():
                data = z.read(arc)
                if hashlib.sha256(data).hexdigest() != meta["sha256"] or len(data) != meta["size"]:
                    raise BackupError(f"{arc} does not match its checksum")
                if arc.endswith(".db"):
                    p = Path(tmp) / arc.replace("/", "_")
                    p.write_bytes(data)
                    ok, _schema = _check(p)
                    if ok != "ok":
                        raise BackupError(f"{arc} failed SQLite's integrity check: {ok}")
    return manifest


def restore(blob: bytes, target_dir: Path, password: str, main_layout: Callable[[int], Path]) -> dict:
    """Unpack a system backup into an EMPTY data folder (a new or spare server). Never over live data.
    main_layout(shop id) -> where that shop's database belongs inside target_dir (shops.py decides:
    the owner's shop keeps target_dir/stockbook.db, the others target_dir/shops/<id>/...)."""
    target_dir = Path(target_dir)
    if target_dir.exists() and any(target_dir.iterdir()):
        raise BackupError(f"{target_dir} is not empty. Restore only into a new, empty data folder "
                          "(stop Stockbook and move the old folder away first).")
    manifest = verify(blob, password=password)
    plain = decrypt(blob, password=password)
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(plain)) as z:
        for arc in manifest["files"]:
            if arc == "accounts.db":
                dest = target_dir / "accounts.db"
            else:
                parts = arc.split("/")  # shops/<id>/stockbook.db or shops/<id>/photos/<name>
                ok_db = len(parts) == 3 and parts[2] == "stockbook.db"
                ok_photo = (len(parts) == 4 and parts[2] == "photos" and parts[3] not in ("", ".", "..")
                            and "\\" not in parts[3])
                if parts[0] != "shops" or not parts[1].isdigit() or not (ok_db or ok_photo):
                    raise BackupError(f"Unexpected file in the backup: {arc}")
                db_dest = main_layout(int(parts[1]))
                dest = db_dest if ok_db else db_dest.parent / "photos" / parts[3]
            if target_dir.resolve() not in dest.resolve().parents:
                raise BackupError(f"Unexpected file in the backup: {arc}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read(arc))
    return manifest


# ---------- status ----------
def read_status(data_dir: Path) -> dict:
    try:
        return json.loads((Path(data_dir) / STATUS_FILE).read_text())
    except (OSError, ValueError):
        return {}


def _write_status(data_dir: Path, status: dict):
    try:
        (Path(data_dir) / STATUS_FILE).write_text(json.dumps(status))
    except OSError:
        pass


def latest(data_dir: Path) -> Optional[Path]:
    files = sorted((Path(data_dir) / FOLDER).glob("stockbook-system-*.sbk"))
    return files[-1] if files else None


def age_hours(status: dict, now: Optional[float] = None) -> Optional[float]:
    when = status.get("last_ok_at")
    if not when:
        return None
    try:
        return ((now or time.time()) - datetime.fromisoformat(when).timestamp()) / 3600
    except ValueError:
        return None
