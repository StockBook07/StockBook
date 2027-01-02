"""Many shops on one Stockbook server.

Every shop has its own data folder (its own database, photos and backups), so one shop never sees
another's data. Shop 1 is the first shop on this server (the owner's): its data stays where it always
was (DATA_DIR). Shop 2, 3, ... live in DATA_DIR/shops/<number>/.

Which shop a request belongs to is decided once, at the start of the request (see server.py
_pick_shop), from the login (the shop number is inside it), a key ("5.xxxx") or a supplier link
("5.xxxx"). Everything that opens the database then uses that shop's file.

accounts.db (in DATA_DIR) is shared by all shops and holds only:
  shops   — name, owner, contact, free trial / plan, paused or not
  logins  — every login name (mobile number, email or username) -> its shop and user, so a person
            logs in with just their mobile number or email, without choosing a shop
  codes   — email codes for sign-up and forgotten passwords (only a hash of the code is kept)
  masters — the Stockbook Master login (the server owner's own login, apart from every shop)
  owner_settings, feedback — the owner's name/phone for the brochure, and what shops wrote to the owner
"""
import entry_times
import contextvars
import hashlib
import hmac
import json
import re
import secrets
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

MAIN = 1  # the owner's shop
TRIAL_DAYS = 30
CODE_MINUTES = 15
CODE_TRIES = 5
KEEP_DELETED_DAYS = 30  # a deleted shop can be brought back for this long

CURRENT: contextvars.ContextVar = contextvars.ContextVar("stockbook_shop", default=MAIN)
BASE: Path = Path(".")
_lock = threading.Lock()
_cache: dict = {}  # shop id -> (time read, row)
CACHE_SECONDS = 20

SCHEMA = """
CREATE TABLE IF NOT EXISTS shops (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    owner_name TEXT NOT NULL DEFAULT '',
    mobile TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'trial',      -- trial / active / paused
    trial_ends TEXT,                            -- ISO date (trial only)
    paid_until TEXT,                            -- ISO date, empty = no end
    plan TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_seen TEXT
);
CREATE TABLE IF NOT EXISTS logins (
    login TEXT PRIMARY KEY COLLATE NOCASE,
    shop_id INTEGER NOT NULL,
    user_id TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logins_user ON logins(shop_id, user_id);
CREATE TABLE IF NOT EXISTS codes (
    email TEXT NOT NULL COLLATE NOCASE,
    purpose TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    data TEXT NOT NULL DEFAULT '{}',
    expires REAL NOT NULL,
    tries INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    PRIMARY KEY (email, purpose)
);
CREATE TABLE IF NOT EXISTS masters (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    token_version INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS master_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    who TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS owner_settings (     -- the server owner's own, the same for every shop
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback (           -- what shops wrote to the server owner
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    shop_id INTEGER NOT NULL,                   -- the shop whose login sent it
    sent_by TEXT NOT NULL DEFAULT '',
    shop TEXT NOT NULL,                         -- shop name and phone as typed in the form
    phone TEXT NOT NULL,
    text TEXT NOT NULL,
    read_at TEXT
);
"""


def configure(data_dir: Path, main_name: str = "My shop"):
    """Called once at start-up: where the data lives. Makes accounts.db and the owner's shop row."""
    global BASE
    BASE = Path(data_dir)
    with accounts() as conn:
        conn.executescript(SCHEMA)
        have = {r["name"] for r in conn.execute("PRAGMA table_info(shops)")}
        if "deleted_at" not in have:
            conn.execute("ALTER TABLE shops ADD COLUMN deleted_at TEXT")
        if not conn.execute("SELECT 1 FROM shops WHERE id = ?", (MAIN,)).fetchone():
            conn.execute("INSERT INTO shops (id, name, status, created_at) VALUES (?, ?, 'active', ?)",
                         (MAIN, main_name or "My shop", _now()))
    _cache.clear()
    _has_master["at"] = 0.0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


on_saved = lambda: None  # noqa: E731  server.py puts its own here: a request that saved something is never repeated by itself


@contextmanager
def accounts():
    conn = sqlite3.connect(str(BASE / "accounts.db"), timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        changed = conn.total_changes
        conn.commit()
        if changed:
            on_saved()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------- Which shop ----------
def current() -> int:
    return CURRENT.get()


@contextmanager
def use(shop_id: int):
    """Work on this shop's data inside the with-block (background jobs, sign-up, login)."""
    token = CURRENT.set(int(shop_id))
    try:
        yield
    finally:
        CURRENT.reset(token)


# Stockbook Master looking after a paused / ended shop (its logins and devices): only Master's own routes turn this
# on, so the shop's own staff, keys and supplier links stay stopped while Master can still see and log them out.
CARETAKER: contextvars.ContextVar = contextvars.ContextVar("stockbook_caretaker", default=False)


@contextmanager
def care_for(shop_id: int):
    """Like use(), but works on a paused / ended shop too. Only for Stockbook Master's routes."""
    t1, t2 = CURRENT.set(int(shop_id)), CARETAKER.set(True)
    try:
        yield
    finally:
        CARETAKER.reset(t2)
        CURRENT.reset(t1)


def folder(shop_id: Optional[int] = None) -> Path:
    sid = current() if shop_id is None else int(shop_id)
    return BASE if sid == MAIN else BASE / "shops" / str(sid)


def db_path(shop_id: Optional[int] = None) -> Path:
    return folder(shop_id) / "stockbook.db"


def photos_dir(shop_id: Optional[int] = None) -> Path:
    return folder(shop_id) / "photos"


def exists(shop_id: int) -> bool:
    try:
        sid = int(shop_id)
    except (TypeError, ValueError):
        return False
    return sid == MAIN or (get(sid) is not None and folder(sid).is_dir())


def all_ids() -> list:
    """Every shop that has its data folder (owner's shop first)."""
    with accounts() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM shops WHERE deleted_at IS NULL OR id = ? ORDER BY id", (MAIN,))]
    return [i for i in ids if i == MAIN or folder(i).is_dir()]


# ---------- Keys and links carry their shop: "5.Ab3x..." ----------
def tag(value: str, shop_id: Optional[int] = None) -> str:
    """A new key or link for the current shop. The owner's shop keeps plain values (old ones still work)."""
    sid = current() if shop_id is None else int(shop_id)
    return value if sid == MAIN else f"{sid}.{value}"


def shop_of_tag(value: Optional[str]) -> Optional[int]:
    m = re.match(r"^(\d{1,7})\.", (value or "").strip())
    return int(m.group(1)) if m else None


# ---------- Shop details, trial and plans ----------
def get(shop_id: int, fresh: bool = False) -> Optional[dict]:
    sid = int(shop_id)
    hit = _cache.get(sid)
    if hit and not fresh and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    with accounts() as conn:
        r = conn.execute("SELECT * FROM shops WHERE id = ?", (sid,)).fetchone()
    found = dict(r) if r else None
    _cache[sid] = (time.time(), found)
    return found


def _day(value: Optional[str]):
    try:
        return datetime.fromisoformat(value).date() if value else None
    except ValueError:
        return None


def days_left(shop: dict) -> Optional[int]:
    """Days of free trial (or paid plan) left; None = no end."""
    today = entry_times.shop_now().date()
    if shop["status"] == "trial":
        end = _day(shop.get("trial_ends"))
    else:
        end = _day(shop.get("paid_until"))
    return None if end is None else (end - today).days


def problem(shop_id: int) -> str:
    """Why this shop can't be used right now ('' = it can)."""
    if int(shop_id) == MAIN:
        return ""
    s = get(shop_id)
    if not s or s.get("deleted_at"):
        return "This shop is not on Stockbook any more."
    if s["status"] == "paused":
        return "This shop is paused. Please contact Stockbook to start it again."
    left = days_left(s)
    if left is not None and left < 0:
        if s["status"] == "trial":
            return "Your free trial has ended. Please contact Stockbook to continue."
        return "Your Stockbook plan has ended. Please contact Stockbook to continue."
    return ""


def seen(shop_id: int):
    """Remember when a shop was last used (at most once an hour)."""
    s = get(shop_id)
    if not s:
        return
    last = s.get("last_seen") or ""
    now = _now()
    if last[:13] == now[:13]:
        return
    with accounts() as conn:
        conn.execute("UPDATE shops SET last_seen = ? WHERE id = ?", (now, int(shop_id)))
    _cache.pop(int(shop_id), None)


def create(name: str, owner_name: str, mobile: str, email: str) -> int:
    """A new shop on a free trial: its row and its (empty) data folder. Returns its number."""
    trial_ends = (entry_times.shop_now().date() + timedelta(days=TRIAL_DAYS)).isoformat()
    with _lock, accounts() as conn:
        cur = conn.execute(
            "INSERT INTO shops (name, owner_name, mobile, email, status, trial_ends, created_at) VALUES (?, ?, ?, ?, 'trial', ?, ?)",
            (name, owner_name, mobile, email, trial_ends, _now()))
        sid = cur.lastrowid
    folder(sid).mkdir(parents=True, exist_ok=True)
    photos_dir(sid).mkdir(parents=True, exist_ok=True)
    _cache.pop(sid, None)
    return sid


def update(shop_id: int, **values):
    allowed = {"name", "owner_name", "mobile", "email", "status", "trial_ends", "paid_until", "plan", "note"}
    values = {k: v for k, v in values.items() if k in allowed}
    if not values:
        return
    with accounts() as conn:
        conn.execute(f"UPDATE shops SET {', '.join(k + ' = ?' for k in values)} WHERE id = ?",
                     (*values.values(), int(shop_id)))
    _cache.pop(int(shop_id), None)


def delete(shop_id: int):
    """Delete a shop: its logins stop at once. Its data is kept KEEP_DELETED_DAYS days (restore()), then removed."""
    sid = int(shop_id)
    if sid == MAIN:
        raise ValueError("The owner's shop can't be deleted")
    with accounts() as conn:
        conn.execute("UPDATE shops SET deleted_at = ? WHERE id = ?", (_now(), sid))
    _cache.pop(sid, None)


def restore(shop_id: int):
    with accounts() as conn:
        conn.execute("UPDATE shops SET deleted_at = NULL WHERE id = ?", (int(shop_id),))
    _cache.pop(int(shop_id), None)


def purge(shop_id: int):
    """Remove a deleted shop for good: its row, its login names and its data folder."""
    sid = int(shop_id)
    if sid == MAIN:
        raise ValueError("The owner's shop can't be deleted")
    with _lock, accounts() as conn:
        conn.execute("DELETE FROM logins WHERE shop_id = ?", (sid,))
        conn.execute("DELETE FROM shops WHERE id = ?", (sid,))
    _cache.pop(sid, None)
    path = BASE / "shops" / str(sid)
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)


def purge_old_deleted(days: int = KEEP_DELETED_DAYS) -> list:
    """Shops deleted more than `days` days ago are removed for good. Returns their numbers."""
    limit = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with accounts() as conn:
        old = [r["id"] for r in conn.execute("SELECT id FROM shops WHERE deleted_at IS NOT NULL AND deleted_at < ? AND id != ?", (limit, MAIN))]
    for sid in old:
        purge(sid)
    return old


def delete_days_left(shop: dict) -> Optional[int]:
    """Days until a deleted shop is removed for good."""
    try:
        gone = datetime.fromisoformat(shop["deleted_at"]) + timedelta(days=KEEP_DELETED_DAYS)
    except (TypeError, ValueError, KeyError):
        return None
    return max(0, -(-int((gone - datetime.now(timezone.utc)).total_seconds()) // 86400))  # whole days, rounded up


def list_all() -> list:
    with accounts() as conn:
        found = [dict(r) for r in conn.execute("SELECT * FROM shops ORDER BY id")]
        counts = {r["shop_id"]: r["n"] for r in conn.execute("SELECT shop_id, COUNT(DISTINCT user_id) AS n FROM logins GROUP BY shop_id")}
    for s in found:
        s["days_left"] = days_left(s)
        s["problem"] = problem(s["id"]) if s["id"] != MAIN else ""
        s["logins"] = counts.get(s["id"], 0)
        s["delete_days_left"] = delete_days_left(s) if s.get("deleted_at") else None
    return found


# ---------- Logins: mobile number, email or username -> shop ----------
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def clean_mobile(value: str) -> str:
    """'+91 98765-43210' / '09876543210' -> '9876543210' ('' if it isn't a mobile number)."""
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    return digits if len(digits) == 10 and digits[0] in "6789" else ""


def clean_email(value: str) -> str:
    v = (value or "").strip().lower()
    return v if EMAIL_RE.match(v) and len(v) <= 120 else ""


def clean_person(value: str) -> str:
    """A person's name: letters of any language, spaces, dots, hyphens ('' if it has a digit, an @ or no letters)."""
    v = " ".join((value or "").split())[:60]
    if len(v) < 2 or re.search(r"[\d@]", v) or not any(ch.isalpha() for ch in v):
        return ""
    return v


def clean_shop_name(value: str) -> str:
    """A shop's name ('' if it is an email or has no letters)."""
    v = " ".join((value or "").split())[:80]
    return v if len(v) >= 2 and "@" not in v and any(ch.isalpha() for ch in v) else ""


USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._]{2,29}$")
RESERVED_USERNAMES = {"admin"}  # the first thing a stranger tries


def clean_username(value: str) -> str:
    """A username starts with a letter, so it can never be mistaken for a mobile number or an email."""
    v = (value or "").strip().lower()
    return v if USERNAME_RE.match(v) and v not in RESERVED_USERNAMES else ""


def login_key(value: str) -> str:
    """How a login name is looked up: mobile numbers and emails in one form, other names as typed."""
    v = (value or "").strip()
    if re.fullmatch(r"[+\d][\d\s\-]{8,15}", v) and clean_mobile(v):
        return clean_mobile(v)
    if "@" in v:
        return v.lower()
    return v


def find_login(value: str) -> Optional[tuple]:
    key = login_key(value)
    if not key:
        return None
    with accounts() as conn:
        r = conn.execute("SELECT shop_id, user_id FROM logins WHERE login = ?", (key,)).fetchone()
    return (r["shop_id"], r["user_id"]) if r else None


def login_taken(value: str, shop_id: int, user_id: Optional[str] = None) -> bool:
    """Someone else (another shop, or another person) already logs in with this name."""
    found = find_login(value)
    return bool(found) and (found[0] != int(shop_id) or (user_id is not None and found[1] != user_id))


def add_login(value: str, shop_id: int, user_id: str, replace: bool = False):
    key = login_key(value)
    if not key:
        return
    with accounts() as conn:
        if replace:
            conn.execute("INSERT OR REPLACE INTO logins (login, shop_id, user_id) VALUES (?, ?, ?)", (key, int(shop_id), user_id))
        else:
            conn.execute("INSERT OR IGNORE INTO logins (login, shop_id, user_id) VALUES (?, ?, ?)", (key, int(shop_id), user_id))


def logins_missing(names) -> list:
    """Those of these login names that are not in the shared list yet."""
    with accounts() as conn:
        return [n for n in names if login_key(n) and not conn.execute("SELECT 1 FROM logins WHERE login = ?", (login_key(n),)).fetchone()]


def remove_logins(shop_id: int, user_id: str, keep: tuple = ()):
    keep_keys = {login_key(k) for k in keep if k}
    with accounts() as conn:
        for r in conn.execute("SELECT login FROM logins WHERE shop_id = ? AND user_id = ?", (int(shop_id), user_id)).fetchall():
            if r["login"] not in keep_keys:
                conn.execute("DELETE FROM logins WHERE login = ?", (r["login"],))


def set_logins(shop_id: int, user_id: str, values: list):
    """This person logs in with exactly these names from now on: all of them or, if one belongs to someone else, none."""
    keys = [k for k in (login_key(v) for v in values) if k]
    with _lock, accounts() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for k in keys:
            r = conn.execute("SELECT shop_id, user_id FROM logins WHERE login = ?", (k,)).fetchone()
            if r and (r["shop_id"], r["user_id"]) != (int(shop_id), user_id):
                raise ValueError(k)
        conn.execute("DELETE FROM logins WHERE shop_id = ? AND user_id = ?", (int(shop_id), user_id))
        conn.executemany("INSERT OR REPLACE INTO logins (login, shop_id, user_id) VALUES (?, ?, ?)",
                         [(k, int(shop_id), user_id) for k in keys])


def contacts_of(shop_id: int) -> dict:
    """user id -> {"mobile", "email"} among the names each person of this shop logs in with."""
    out: dict = {}
    with accounts() as conn:
        for r in conn.execute("SELECT login, user_id FROM logins WHERE shop_id = ? ORDER BY login", (int(shop_id),)):
            kind = "email" if "@" in r["login"] else "mobile" if clean_mobile(r["login"]) else ""
            if kind:
                out.setdefault(r["user_id"], {})[kind] = r["login"]
    return out


def logins_of(shop_id: int, user_id: str) -> list:
    with accounts() as conn:
        return [r["login"] for r in conn.execute("SELECT login FROM logins WHERE shop_id = ? AND user_id = ?", (int(shop_id), user_id))]


# ---------- Email codes (sign-up, forgot password) ----------
def _hash(code: str, email: str) -> str:
    return hashlib.sha256(f"{email.lower()}:{code}".encode()).hexdigest()


def new_code(email: str, purpose: str, data: dict) -> str:
    """A fresh 6-digit code for this email (replaces an older one). Raises ValueError if asked too often."""
    email = email.lower()
    now = time.time()
    with accounts() as conn:
        old = conn.execute("SELECT created FROM codes WHERE email = ? AND purpose = ?", (email, purpose)).fetchone()
        if old and now - old["created"] < 45:
            raise ValueError("Please wait a minute before asking for a new code.")
        conn.execute("DELETE FROM codes WHERE expires < ?", (now,))
        code = f"{secrets.randbelow(1_000_000):06d}"
        conn.execute("INSERT OR REPLACE INTO codes (email, purpose, code_hash, data, expires, tries, created) VALUES (?, ?, ?, ?, ?, 0, ?)",
                     (email, purpose, _hash(code, email), json.dumps(data), now + CODE_MINUTES * 60, now))
    return code


def check_code(email: str, purpose: str, code: str) -> dict:
    """The data saved with the code if it is right (the code is then used up). Raises ValueError otherwise."""
    email = (email or "").strip().lower()
    wrong = ""
    with accounts() as conn:
        r = conn.execute("SELECT * FROM codes WHERE email = ? AND purpose = ?", (email, purpose)).fetchone()
        if not r or r["expires"] < time.time():
            wrong = "This code has expired. Please ask for a new one."
        elif r["tries"] >= CODE_TRIES:
            wrong = "Too many wrong codes. Please ask for a new one."
        elif not hmac.compare_digest(r["code_hash"], _hash(re.sub(r"\D", "", code or ""), email)):
            conn.execute("UPDATE codes SET tries = tries + 1 WHERE email = ? AND purpose = ?", (email, purpose))
            wrong = "That code isn't right. Please check the email and try again."
        else:
            conn.execute("DELETE FROM codes WHERE email = ? AND purpose = ?", (email, purpose))
            return json.loads(r["data"] or "{}")
    raise ValueError(wrong)


# ---------- Stockbook Master (the server owner's own login) ----------
_has_master = {"at": 0.0, "value": False}


def has_master() -> bool:
    """True once Stockbook Master is set up: from then on, server settings and all shops are managed
    only from Master, not from any shop's login (not even the owner's own shop)."""
    now = time.time()
    if now - _has_master["at"] > CACHE_SECONDS:
        with accounts() as conn:
            _has_master["value"] = conn.execute("SELECT 1 FROM masters LIMIT 1").fetchone() is not None
        _has_master["at"] = now
    return _has_master["value"]


def get_master(master_id: int) -> Optional[dict]:
    with accounts() as conn:
        r = conn.execute("SELECT * FROM masters WHERE id = ?", (int(master_id),)).fetchone()
    return dict(r) if r else None


def master_by_username(username: str) -> Optional[dict]:
    with accounts() as conn:
        r = conn.execute("SELECT * FROM masters WHERE username = ?", ((username or "").strip(),)).fetchone()
    return dict(r) if r else None


def add_master(username: str, name: str, password_hash: str) -> int:
    """Only one Master login, made once (see server.py master_setup)."""
    with _lock, accounts() as conn:
        if conn.execute("SELECT 1 FROM masters LIMIT 1").fetchone():
            raise ValueError("Stockbook Master is already set up")
        mid = conn.execute("INSERT INTO masters (username, name, password_hash, created_at) VALUES (?, ?, ?, ?)",
                           (username.strip(), name.strip(), password_hash, _now())).lastrowid
    _has_master["at"] = 0.0
    return mid


def set_master_password(master_id: int, password_hash: str):
    """New password: signs Master out on every other phone / computer."""
    with accounts() as conn:
        conn.execute("UPDATE masters SET password_hash = ?, token_version = token_version + 1 WHERE id = ?",
                     (password_hash, int(master_id)))


# ---------- What Stockbook Master did (kept a year; never holds passwords, codes or keys) ----------
def master_log(who: str, action: str, detail: str = ""):
    now = datetime.now(timezone.utc)
    with accounts() as conn:
        conn.execute("INSERT INTO master_log (at, who, action, detail) VALUES (?, ?, ?, ?)",
                     (now.isoformat(), (who or "")[:60], action[:80], (detail or "")[:300]))
        conn.execute("DELETE FROM master_log WHERE at < ?", ((now - timedelta(days=366)).isoformat(),))


def master_log_list(limit: int = 200) -> list:
    with accounts() as conn:
        return [dict(r) for r in conn.execute("SELECT at, who, action, detail FROM master_log ORDER BY id DESC LIMIT ?",
                                              (int(limit),))]


# ---------- The server owner's own settings (name and phone on the Features page, reviews) ----------
def owner_setting(key: str) -> Optional[str]:
    """None = never saved (an empty text means it was cleared on purpose)."""
    with accounts() as conn:
        r = conn.execute("SELECT value FROM owner_settings WHERE key = ?", (key,)).fetchone()
    return r["value"] if r else None


def set_owner_setting(key: str, value: str):
    with accounts() as conn:
        conn.execute("INSERT INTO owner_settings (key, value) VALUES (?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


# ---------- Feedback from shops ----------
FEEDBACK_A_DAY = 10  # from one shop


def add_feedback(shop_id: int, sent_by: str, shop: str, phone: str, text: str) -> bool:
    """False = this shop already sent FEEDBACK_A_DAY in the last 24 hours."""
    now = datetime.now(timezone.utc)
    with _lock, accounts() as conn:
        n = conn.execute("SELECT COUNT(*) FROM feedback WHERE shop_id = ? AND at > ?",
                         (int(shop_id), (now - timedelta(days=1)).isoformat())).fetchone()[0]
        if n >= FEEDBACK_A_DAY:
            return False
        conn.execute("INSERT INTO feedback (at, shop_id, sent_by, shop, phone, text) VALUES (?, ?, ?, ?, ?, ?)",
                     (now.isoformat(), int(shop_id), sent_by, shop, phone, text))
    return True


def feedback_list(limit: int = 500) -> list:
    """Newest first. account = the sending shop's name in the shop list (empty when the shop is gone)."""
    with accounts() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT f.id, f.at, f.shop_id, f.sent_by, f.shop, f.phone, f.text, f.read_at, COALESCE(s.name, '') AS account "
            "FROM feedback f LEFT JOIN shops s ON s.id = f.shop_id ORDER BY f.id DESC LIMIT ?", (int(limit),))]


def feedback_unread() -> int:
    with accounts() as conn:
        return conn.execute("SELECT COUNT(*) FROM feedback WHERE read_at IS NULL").fetchone()[0]


def feedback_read(up_to: int):
    """Everything up to this id has been seen (newer ones that came meanwhile stay unread)."""
    with accounts() as conn:
        conn.execute("UPDATE feedback SET read_at = ? WHERE read_at IS NULL AND id <= ?", (_now(), int(up_to)))


def delete_feedback(feedback_id: int) -> bool:
    with accounts() as conn:
        return conn.execute("DELETE FROM feedback WHERE id = ?", (int(feedback_id),)).rowcount > 0
