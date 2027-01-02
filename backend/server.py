"""Stockbook backend.

Self-hosted: all data lives in one SQLite file on this computer
(data/stockbook.db by default). No external database or cloud service is used.
The built React app is served from ./static, so one program runs everything.
"""
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

import functools
import os
import io
import re
import json
import csv
import difflib
import uuid
import secrets
import shutil
import sqlite3
import logging
import threading
import time
import zipfile
import hmac
import hashlib
import heapq
import ctypes
import math
import base64
import gzip
import asyncio
import contextvars
from concurrent.futures import ThreadPoolExecutor
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from typing import List, Optional, Sequence

import bcrypt
import isolation
import money
isolation.install()  # restore / test copy: no internet, no background jobs
import jwt
from fastapi.concurrency import run_in_threadpool
from fastapi import FastAPI, APIRouter, HTTPException, Depends, Request, Response, UploadFile, File, Form
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from xml.sax.saxutils import escape as xml_escape

from tally_import import parse_purchase_bills, clean_med_name
import backup
import gmail_backup
import monitor
import updater
import app_features
import export_data
import upkeep
import pharmacy
import desk
import return_links
import devices
import rates
import credit
import challan
import soft_import
import notebook
import shops
import secretbox
import backup_lock
import med_form
import med_forms
import migrations
import entry_times
import conflicts
import tally_choice
import master_auth
import master_phone
from collections import OrderedDict, deque

JWT_ALGORITHM = "HS256"
UNASSIGNED = "unassigned"

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("stockbook")


class _QuietAccessLog(logging.Filter):
    """Only failed requests go to the server's log: every phone asks for changes every few seconds,
    and logging all of that would slowly fill the disk."""
    def filter(self, record):
        try:
            return int(record.args[4]) >= 400
        except Exception:
            return True


logging.getLogger("uvicorn.access").addFilter(_QuietAccessLog())

# ---------- Storage ----------
DATA_DIR = Path(os.environ.get("STOCKBOOK_DATA_DIR") or (ROOT_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
APK_DIR = DATA_DIR / "phone-app"  # the server's copy of Stockbook.apk (see upkeep.py)
updater.KEY_DIR = DATA_DIR / "github-access"  # the server's GitHub access key (not in backups)
DB_PATH = DATA_DIR / "stockbook.db"
PHOTOS_DIR = DATA_DIR / "photos"  # medicine photos attached to noted items
PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
shops.configure(DATA_DIR)  # many shops on one server: see shops.py (the first shop keeps the files above)
devices.configure()  # which phones / computers each person is logged in on
master_auth.configure()  # Master's 2-step login (authenticator app) and recovery codes
master_phone.configure()  # Master's phone app opened with the phone's fingerprint or face


def shop_dir() -> Path:
    """The data folder of the shop this request (or background job) is working for."""
    sid = shops.current()
    if sid == shops.MAIN:
        return DATA_DIR
    f = shops.folder(sid)
    if not f.is_dir() or not shops.get(sid):
        raise HTTPException(status_code=401, detail="This shop is not on Stockbook any more.")
    stop = shops.problem(sid)
    if stop and not (shops.CARETAKER.get() and not shops.get(sid).get("deleted_at")):
        raise HTTPException(status_code=401, detail=stop)
    return f


def shop_db() -> Path:
    return DB_PATH if shops.current() == shops.MAIN else shop_dir() / "stockbook.db"


def shop_photos() -> Path:
    return PHOTOS_DIR if shops.current() == shops.MAIN else shop_dir() / "photos"


MAX_PHOTO_BYTES = 8 * 1024 * 1024
PHOTO_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
# Sections on the employee screen
CATEGORIES = ("ethical", "generic", "ayurvedic", "veterinary", "homeopathy", "surgical", "milk")
# Other ways of writing a section, all kept as one section
CATEGORY_ALIASES = {"vet": "veterinary", "veterinery": "veterinary", "ayurveda": "ayurvedic", "ayurvedic": "ayurvedic",
                    "homeo": "homeopathy", "homoeo": "homeopathy", "homeopathic": "homeopathy", "homoeopathic": "homeopathy",
                    "homoeopathy": "homeopathy", "homeopathy": "homeopathy",
                    "surgical": "surgical", "surgicals": "surgical", "surgery": "surgical", "surg": "surgical",
                    # one section: Powder milk & cereals (baby food)
                    "milk": "milk", "milks": "milk", "milkcereal": "milk", "milkcereals": "milk", "milkandcereal": "milk",
                    "milkandcereals": "milk", "powdermilk": "milk", "milkpowder": "milk", "powdermilkcereals": "milk",
                    "powdermilkandcereals": "milk", "cereal": "milk", "cereals": "milk", "babyfood": "milk", "babymilk": "milk"}
CATEGORY_HELP = "Ethical, Generic, Ayurvedic, Veterinary, Homeopathic, Surgical or Milk & Cereals"
SECTION_LABELS = {"homeopathy": "Homeopathic", "milk": "Milk & Cereals"}


def section_label(section: Optional[str]) -> str:
    """How a section is written for people: 'homeopathy' -> 'Homeopathic', None -> 'None'."""
    return SECTION_LABELS.get(section) or (section or "none").title()


def _category(value: Optional[str]) -> Optional[str]:
    """'Homeo' / 'Homoeopathic' -> 'homeopathy'; '' -> None; unknown stays as typed (then refused)."""
    v = (value or "").strip().lower()
    squeezed = re.sub(r"[^a-z]", "", v)  # "Powder Milk & Cereals" -> "powdermilkcereals"
    return CATEGORY_ALIASES.get(v) or CATEGORY_ALIASES.get(squeezed) or v or None
FRONTEND_DIR = Path(os.environ.get("STOCKBOOK_FRONTEND_DIR") or (ROOT_DIR / "static"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'employee', 'desk')),
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS suppliers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
-- Old names of renamed (or merged) suppliers, so Tally bills and typed party names still find them.
CREATE TABLE IF NOT EXISTS supplier_aliases (
    name_key TEXT PRIMARY KEY,
    supplier_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS medicines (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    company TEXT NOT NULL DEFAULT '',
    default_supplier_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_medicines_name ON medicines(name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_medicines_supplier ON medicines(default_supplier_id);
CREATE TABLE IF NOT EXISTS logs (
    id TEXT PRIMARY KEY,
    medicine_id TEXT,
    medicine_name TEXT NOT NULL,
    company TEXT NOT NULL DEFAULT '',
    quantity TEXT NOT NULL DEFAULT '',
    supplier_id TEXT,
    date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    added_by_id TEXT NOT NULL,
    added_by_name TEXT NOT NULL,
    status TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logs_date ON logs(date);
CREATE INDEX IF NOT EXISTS idx_logs_supplier ON logs(supplier_id);
CREATE INDEX IF NOT EXISTS idx_logs_medicine ON logs(medicine_id);
-- Every supplier a medicine can come from (one medicine may have several).
-- bills = number of Tally purchase bills seen; the default stays in medicines.default_supplier_id.
CREATE TABLE IF NOT EXISTS medicine_suppliers (
    medicine_id TEXT NOT NULL,
    supplier_id TEXT NOT NULL,
    bills INTEGER NOT NULL DEFAULT 0,
    last_date TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (medicine_id, supplier_id)
);
CREATE INDEX IF NOT EXISTS idx_medsup_supplier ON medicine_suppliers(supplier_id);
-- Which supplier lists a noted item appears in (an item can be in several lists).
-- position 0 = first/default supplier. No rows = Unassigned.
CREATE TABLE IF NOT EXISTS log_suppliers (
    log_id TEXT NOT NULL,
    supplier_id TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (log_id, supplier_id)
);
CREATE INDEX IF NOT EXISTS idx_logsup_supplier ON log_suppliers(supplier_id);
-- Simple key/value settings (Tally connection etc.)
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);
-- Barcodes learnt from scans: the next scan of the same pack fills in the medicine name.
CREATE TABLE IF NOT EXISTS barcodes (
    code TEXT PRIMARY KEY,
    medicine_id TEXT,
    medicine_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);
-- Who did what, when (shown to admins under Activity).
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    user_name TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_activity_at ON activity(at);
-- What each activity changed (the rows as they were before), so the admin can undo any activity.
-- op: I = row added (undo deletes it), U / D = row changed / deleted (undo puts the old row back).
CREATE TABLE IF NOT EXISTS undo_rows (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id INTEGER,
    tbl TEXT NOT NULL,
    op TEXT NOT NULL,
    rid INTEGER NOT NULL,
    data TEXT
);
CREATE INDEX IF NOT EXISTS idx_undo_activity ON undo_rows(activity_id);
CREATE INDEX IF NOT EXISTS idx_undo_row ON undo_rows(tbl, rid);
-- Goes up whenever a medicine is added, renamed or deleted, so the search list kept in memory is renewed.
CREATE TABLE IF NOT EXISTS med_version (k INTEGER PRIMARY KEY CHECK (k = 1), n INTEGER NOT NULL DEFAULT 0);
INSERT OR IGNORE INTO med_version (k, n) VALUES (1, 0);
CREATE TRIGGER IF NOT EXISTS med_version_i AFTER INSERT ON medicines BEGIN UPDATE med_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS med_version_u AFTER UPDATE OF name, company, default_supplier_id ON medicines BEGIN UPDATE med_version SET n = n + 1; END;
CREATE TRIGGER IF NOT EXISTS med_version_d AFTER DELETE ON medicines BEGIN UPDATE med_version SET n = n + 1; END;
-- Every MRP a medicine has had (newest = medicines.mrp), so old MRPs are kept when prices change.
CREATE TABLE IF NOT EXISTS medicine_mrps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    medicine_id TEXT NOT NULL,
    mrp TEXT NOT NULL,
    set_at TEXT NOT NULL,
    by_name TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_mrps_medicine ON medicine_mrps(medicine_id);
-- Deleted noted items, kept 30 days so an admin can bring them back.
CREATE TABLE IF NOT EXISTS deleted_logs (
    id TEXT PRIMARY KEY,
    deleted_at TEXT NOT NULL,
    deleted_by TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL
);
-- Medicines the admin deleted (e.g. duplicates). Tally sync and imports don't add these names
-- again, and the admin can bring a delete back (by batch) at any time.
CREATE TABLE IF NOT EXISTS deleted_medicines (
    id TEXT PRIMARY KEY,
    name_key TEXT NOT NULL,
    name TEXT NOT NULL,
    batch TEXT NOT NULL,
    deleted_at TEXT NOT NULL,
    deleted_by TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL,
    merged_into TEXT NOT NULL DEFAULT ''  -- set when it was merged into another medicine
);
CREATE INDEX IF NOT EXISTS idx_delmed_name ON deleted_medicines(name_key);
CREATE INDEX IF NOT EXISTS idx_delmed_batch ON deleted_medicines(batch);
-- Items to give back to a party (Item Return List): quantity, item, MRP, grouped by supplier.
-- status: pending (still to return) / returned / deleted (kept so a delete can be undone)
CREATE TABLE IF NOT EXISTS returns (
    id TEXT PRIMARY KEY,
    supplier_id TEXT,
    supplier_name TEXT NOT NULL DEFAULT '',
    medicine_id TEXT,
    medicine_name TEXT NOT NULL,
    quantity TEXT NOT NULL DEFAULT '',
    mrp TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    added_by_id TEXT NOT NULL,
    added_by_name TEXT NOT NULL DEFAULT '',
    returned_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_returns_status ON returns(status);
-- Item Return List → "Unsorted items": noted without knowing the supplier. The admin sorts them
-- (supplier_id / supplier_name = the supplier chosen so far, nothing saved yet); only "Save" puts the
-- sorted items on the suppliers' return lists and into the Medicine Database.
CREATE TABLE IF NOT EXISTS return_pool (
    id TEXT PRIMARY KEY,
    medicine_id TEXT,
    medicine_name TEXT NOT NULL,
    quantity TEXT NOT NULL DEFAULT '',
    mrp TEXT NOT NULL DEFAULT '',
    supplier_id TEXT,
    supplier_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    added_by_id TEXT NOT NULL,
    added_by_name TEXT NOT NULL DEFAULT ''
);
-- Tally bills already imported, so importing the same file twice doesn't double-count.
CREATE TABLE IF NOT EXISTS tally_bills (
    key TEXT PRIMARY KEY,
    imported_at TEXT NOT NULL
);
"""


_NOT_KEY = re.compile(r"[\W_]+")  # all but letters and digits: the same as str.isalnum() for every letter, twice as fast


@functools.lru_cache(maxsize=200_000)
def search_key(text: Optional[str]) -> str:
    """Letters and digits only, small letters: "ARIP-MT 2 (TAB)" -> "aripmt2tab".
    Remembered, so searching 20,000 names again on the next key press is quick."""
    return _NOT_KEY.sub("", (text or "").lower())


TABLET_WORDS = re.compile(r"\b(TAB|TABS|TABLET|TABLETS|CAP|CAPS|CAPSULE|CAPSULES)\b", re.I)


def loose_key(name: Optional[str]) -> str:
    """Like search_key, without tablet/capsule words: "STROMAXX-500 (TAB)" ~ "STROMAXX 500".
    Only used to SHOW possible duplicates for checking; never merged by itself."""
    return search_key(TABLET_WORDS.sub(" ", name or ""))


class MedicineKeys:
    """Find a medicine by its letters and digits ("ARIP MT 2" = "ARIP-MT 2 "), quickly, when many
    names are looked up at once (imports, Tally). The one with a supplier is preferred."""
    def __init__(self, conn: sqlite3.Connection):
        self.conn, self.map = conn, None

    def get(self, name: str) -> Optional[str]:
        if self.map is None:
            self.map = {}
            for r in self.conn.execute("SELECT id, name FROM medicines ORDER BY default_supplier_id IS NULL, rowid"):
                self.map.setdefault(search_key(r[1]), r[0])
        k = search_key(name)
        return self.map.get(k) if k else None

    def add(self, name: str, mid: str):
        if self.map is not None:
            self.map.setdefault(search_key(name), mid)


def same_key_medicine(conn: sqlite3.Connection, name: str) -> Optional[sqlite3.Row]:
    """The medicine whose name has the same letters and digits, if there is one."""
    k = search_key(name)
    if not k:
        return None
    return conn.execute("SELECT id, name, company, default_supplier_id FROM medicines WHERE sbkey(name) = ? "
                        "ORDER BY default_supplier_id IS NULL, rowid LIMIT 1", (k,)).fetchone() or _same_title(conn, name)


def _same_title(conn: sqlite3.Connection, name: str, pack: str = "") -> Optional[sqlite3.Row]:
    """"Rosuvas 10mg TAB" typed = "ROSUVAS-10MG (10TAB)" in the list: the same name and form, when only one fits."""
    s = med_form.split(name)
    if not s.form or not med_form.ready(conn):
        return None
    pack = pack or s.pack
    found = conn.execute("SELECT * FROM medicines WHERE form = ? AND sbkey(title) = ?", (s.form, search_key(s.title))).fetchall()
    found = [m for m in found if not pack or not m["pack"] or m["pack"] == pack]
    return found[0] if len(found) == 1 else None


_NUM_RE = re.compile(r"\d+|[^\W\d_]+")  # runs of digits / of letters (spaces, dashes, brackets don't count)


def natural_key(text: Optional[str]) -> tuple:
    """Sort "number-wise" A to Z: numbers first and by their value ("DOLO 250" before "DOLO 1000"),
    capitals, spaces, dashes and brackets don't matter ("ARIP-MT 2 (TAB)" before "ARIP MT 20 TAB")."""
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in _NUM_RE.findall((text or "").lower()))


def search_words(q: Optional[str]) -> list:
    """The words typed, as search keys: "Arip Mt-2" -> ["arip", "mt", "2"]."""
    return [w for w in (search_key(p) for p in re.split(r"[\W_]+", q or "")) if w]


def smart_match(column: str, q: str) -> tuple:
    """SQL that finds a name however it is typed: spaces, dashes, brackets and capitals don't
    matter, and every typed word must be somewhere in the name ("Arip Mt 2" finds "ARIP-MT 2 (TAB)")."""
    words = search_words(q)
    if not words:
        return "0", []
    return " AND ".join(f"instr(sbkey({column}), ?) > 0" for _ in words), words


class StockConn(sqlite3.Connection):
    """A database connection that remembers the last activity it logged (to attach what changed to it)."""
    last_activity: Optional[int] = None
    file: Optional[str] = None

    def commit(self):
        changed = self.total_changes
        super().commit()
        if changed:  # also a part saved in the middle of a request: it must never be sent again by itself
            _something_saved()


_SHOPS_WAITING: set = set()  # shops not brought up to date yet since the start (see _start_shops)
_prepare_lock = threading.RLock()
_preparing = threading.local()


def connect() -> sqlite3.Connection:
    if _SHOPS_WAITING and shops.current() in _SHOPS_WAITING and getattr(_preparing, "sid", None) != shops.current():
        _prepare_shop(shops.current())
    file = str(shop_db())
    conn = sqlite3.connect(file, timeout=15, check_same_thread=False, factory=StockConn)
    conn.file = file
    # INSERT OR REPLACE also records the row it replaced (for Undo)
    conn.execute("PRAGMA recursive_triggers=ON")
    conn.row_factory = sqlite3.Row
    conn.create_function("sbkey", 1, search_key, deterministic=True)
    # Faster, still safe with WAL: fewer disk syncs, more of the file kept in memory
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA cache_size=-20000")
    conn.execute("PRAGMA temp_store=MEMORY")
    return conn


# Set while a request that saves something (POST / PUT / DELETE) is being handled: once its changes are
# written to disk, open screens on every phone and computer are told to update (see Live updates).
_SAVING_REQUEST: contextvars.ContextVar = contextvars.ContextVar("saving_request", default=None)


@contextmanager
def open_db():
    conn = connect()
    try:
        yield conn
        _settle_undo(conn)
        changed = conn.total_changes
        conn.commit()
        req = _SAVING_REQUEST.get()
        if changed and req is not None and not req.get("quiet"):
            req["told"] = True
            _changed()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _something_saved():
    req = _SAVING_REQUEST.get()
    if req is not None:
        req["saved"] = True


shops.on_saved = _something_saved


def _quiet_request():
    """This request only saves bookkeeping (e.g. "the Tally computer checked in"): open screens
    don't need to fetch their lists again for it."""
    req = _SAVING_REQUEST.get()
    if req is not None:
        req["quiet"] = True


class AlreadyDone(Exception):
    """This change was done before: only its answer got lost on the way."""


TOO_OLD = ("This was written more than a year ago, so Stockbook can't tell whether it was already saved. It was NOT sent. "
           "Look in the book first: if it is missing, try again; if it is there, remove this entry.")
OTHER_CHANGE = ("Stockbook already saved something else under this entry's number. This one was NOT saved. "
                "Check the book, then try again or remove this entry.")
CHANGE_MAX_DAYS = 365  # shorter than CHANGE_KEYS_KEEP_DAYS, so a key is never forgotten while its change could still come
_COMPARED = re.compile(r"^/api/(returns|customer-orders|credit|logs|medicines)/")  # compared with what is saved (conflicts.py)


def _maker(request: Request) -> str:
    """Who sends this change, from the login itself ("" = not logged in). Whether the login still counts is checked later."""
    p = _token_payload(request)
    return f"{p.get('shop') or shops.MAIN}:{p['sub']}" if p.get("type") == "access" and p.get("sub") else ""


def _key_age_days(key: str) -> float:
    """The app's keys carry the moment they were made: "q-<time>-<random>"."""
    m = re.match(r"^[a-z]-([0-9a-z]{7,9})-", key)
    return (time.time() - int(m[1], 36) / 1000) / 86400 if m else 0


def _body_hash(request: Request) -> str:
    """What is in this change, whatever the order of its fields. (The body was read before the dependencies run.)"""
    raw = getattr(request, "_body", b"") or b""
    try:
        raw = json.dumps(json.loads(raw), sort_keys=True, ensure_ascii=False).encode()
    except ValueError:
        pass
    return hashlib.sha256(raw + b"?" + str(request.url.query).encode()).hexdigest()


def _same_change(conn: sqlite3.Connection, key: str, this: tuple, bound: bool):
    """Nothing when the key is new. AlreadyDone when it is this very change again; refused when it is another one."""
    r = conn.execute(f"SELECT {'user_id, action, body_hash' if bound else 'NULL, NULL, NULL'} FROM done_changes WHERE key = ?", (key,)).fetchone()
    if not r:
        return
    if r[0] is not None and tuple(r) != this:  # (rows from before this check have only the key)
        raise HTTPException(status_code=409, detail=OTHER_CHANGE, headers={"X-Stockbook-Other-Change": "1"})
    raise AlreadyDone()


def get_db(request: Request):
    """Used with scope="function": the changes are on the disk BEFORE the answer goes out, so "saved" is always true.
    A change from a phone's waiting list carries its own key (offlineQueue.js). The key is saved together with the
    change, so the same change arriving again is recognised and not done twice."""
    key = "" if request.method == "GET" else request.headers.get("X-Stockbook-Change", "").strip()[:80]
    maker = _maker(request) if key else ""
    if not maker:
        key = ""  # nobody is logged in: the login check answers
    if key and _key_age_days(key) > CHANGE_MAX_DAYS and request.headers.get("X-Stockbook-Checked") != "1":
        raise HTTPException(status_code=409, detail=TOO_OLD)
    with open_db() as conn:
        if request.method in ("PUT", "PATCH", "DELETE") and (request.headers.get(conflicts.HEADER) or _COMPARED.match(request.url.path)):
            conn.execute("BEGIN IMMEDIATE")  # comparing with what is saved, and saving, are one step (conflicts.py)
        if key and not migrations.columns(conn, "done_changes"):  # a database that could not be updated: it can't tell
            if request.headers.get("X-Stockbook-Again"):
                raise HTTPException(status_code=409, detail="This may be saved already. Please check before doing it again.")
            key = ""
        this = (maker, f"{request.method} {request.url.path}"[:300], _body_hash(request)) if key else ()
        bound = bool(key) and "body_hash" in migrations.columns(conn, "done_changes")
        if key:
            _same_change(conn, key, this, bound)
        yield conn
        if key and conn.total_changes:
            at = datetime.now(timezone.utc).isoformat()
            try:
                if bound:
                    conn.execute("INSERT INTO done_changes (key, done_at, user_id, action, body_hash) VALUES (?, ?, ?, ?, ?)", (key, at, *this))
                else:
                    conn.execute("INSERT INTO done_changes (key, done_at) VALUES (?, ?)", (key, at))
            except sqlite3.IntegrityError:  # sent twice at the same moment: the other one was quicker, this one is undone
                _same_change(conn, key, this, bound)
                raise AlreadyDone()


ACCOUNTS = -1  # accounts.db in NOT_UPDATED
NOT_UPDATED: dict = {}  # shop -> why its database could not be brought to this version (it works on as it was)


def _refuse_update(reason):
    NOT_UPDATED[shops.current()] = str(reason)[:300]
    logger.error("The database of shop %s was NOT updated and stays as it was: %s", shops.current(), reason)


def _update_accounts():
    """The list of shops and logins has a version and a history too (see migrations.py)."""
    try:
        with shops.accounts() as conn:
            migrations.run(conn, BUILD_ID, steps=migrations.ACCOUNT_STEPS)
        NOT_UPDATED.pop(ACCOUNTS, None)
    except Exception as e:  # undone as a whole: everyone can still log in
        NOT_UPDATED[ACCOUNTS] = str(e)[:300]
        logger.error("The list of shops and logins was NOT updated and stays as it was: %s", e)


def _damage_before_update() -> str:
    """A database waiting for an update is checked before anything at all is changed in it."""
    conn = connect()
    try:
        if not migrations.columns(conn, "logs") or not migrations.waiting(conn):
            return ""  # a new shop, or nothing to update
        return migrations.damage(conn)
    except sqlite3.DatabaseError as e:
        return str(e) or "The database can't be read"
    finally:
        conn.close()


def init_db():
    problem = _damage_before_update()
    if problem:
        return _refuse_update(f"The database is damaged: {problem}")
    with open_db() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        # Columns added in later versions (existing shop databases get them automatically)
        user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
        if "token_version" not in user_cols:
            conn.execute("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0")
        for col, kind in (("must_change", "INTEGER NOT NULL DEFAULT 0"),  # must set a new password at next login
                          ("temp_until", "TEXT"),       # a temporary password works until then (UTC)
                          ("blocked_at", "TEXT"),       # the owner blocked this login
                          ("password_set_at", "TEXT")):
            if col not in user_cols:
                conn.execute(f"ALTER TABLE users ADD COLUMN {col} {kind}")
        _forget_readable_passwords(conn, user_cols)
        _lock_saved_secrets(conn)
        _share_gmail_login(conn)
        # The Desk login (shop phone for visiting suppliers) is a third role: older databases only allow two
        users_sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'").fetchone()[0]
        if "'desk'" not in users_sql and "CHECK (role IN ('admin', 'employee'))" in users_sql:
            cols = ", ".join(f'"{r["name"]}"' for r in conn.execute("PRAGMA table_info(users)"))
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")  # all of it or none: stopping half-way must never leave an empty login list
            conn.execute("ALTER TABLE users RENAME TO users_before_desk")
            conn.execute(users_sql.replace("CHECK (role IN ('admin', 'employee'))", "CHECK (role IN ('admin', 'employee', 'desk'))"))
            conn.execute(f"INSERT INTO users (rowid, {cols}) SELECT rowid, {cols} FROM users_before_desk")
            conn.execute("DROP TABLE users_before_desk")
            conn.commit()
        delmed_cols = {r["name"] for r in conn.execute("PRAGMA table_info(deleted_medicines)")}
        if "merged_into" not in delmed_cols:
            conn.execute("ALTER TABLE deleted_medicines ADD COLUMN merged_into TEXT NOT NULL DEFAULT ''")
        med_cols = {r["name"] for r in conn.execute("PRAGMA table_info(medicines)")}
        if "default_manual" not in med_cols:
            # 1 = the admin chose this default by hand: imports and Tally sync never change it
            conn.execute("ALTER TABLE medicines ADD COLUMN default_manual INTEGER NOT NULL DEFAULT 0")
        log_cols = {r["name"] for r in conn.execute("PRAGMA table_info(logs)")}
        for col in ("ordered_supplier_id", "ordered_at", "ordered_by_name", "category", "photo", "client_id"):
            if col not in log_cols:
                conn.execute(f"ALTER TABLE logs ADD COLUMN {col} TEXT")
        if "order_qty" not in log_cols:
            # How much to order (the admin fills it in; it goes into the WhatsApp list for the supplier)
            conn.execute("ALTER TABLE logs ADD COLUMN order_qty TEXT NOT NULL DEFAULT ''")
        if "urgent" not in log_cols:
            conn.execute("ALTER TABLE logs ADD COLUMN urgent INTEGER NOT NULL DEFAULT 0")
        # An entry saved while offline is sent again until it arrives: never twice
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_logs_client ON logs(client_id) WHERE client_id IS NOT NULL")
        sup_cols = {r["name"] for r in conn.execute("PRAGMA table_info(suppliers)")}
        if "phone" not in sup_cols:
            conn.execute("ALTER TABLE suppliers ADD COLUMN phone TEXT NOT NULL DEFAULT ''")
        if "deals_in" not in sup_cols:
            # Board sections the supplier deals in, e.g. "ethical,generic" ('' = not set)
            conn.execute("ALTER TABLE suppliers ADD COLUMN deals_in TEXT NOT NULL DEFAULT ''")
        act_cols = {r["name"] for r in conn.execute("PRAGMA table_info(activity)")}
        if "undone_at" not in act_cols:
            conn.execute("ALTER TABLE activity ADD COLUMN undone_at TEXT")
        if "undo_of" not in act_cols:
            conn.execute("ALTER TABLE activity ADD COLUMN undo_of INTEGER")
        med_cols = {r["name"] for r in conn.execute("PRAGMA table_info(medicines)")}
        for col in ("pack", "mrp"):  # remembered packing and current MRP (edited in Medicine Database)
            if col not in med_cols:
                conn.execute(f"ALTER TABLE medicines ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
        ret_cols = {r["name"] for r in conn.execute("PRAGMA table_info(returns)")}
        if "list_id" not in ret_cols:
            # Which list an item is on (an employee's new list has no supplier until the admin picks one)
            conn.execute("ALTER TABLE returns ADD COLUMN list_id TEXT")
        for t in ("returns", "return_pool"):  # the Company box next to the item name
            if "company" not in {r["name"] for r in conn.execute(f"PRAGMA table_info({t})")}:
                conn.execute(f"ALTER TABLE {t} ADD COLUMN company TEXT NOT NULL DEFAULT ''")
        # Items not ordered by the end of a day move to the next day's board (only from this version on)
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('carry_forward', '1')")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('carry_forward_since', ?)", (today_str(),))
        # Older entries had a single supplier: put it in the supplier list
        conn.execute(
            "INSERT OR IGNORE INTO log_suppliers (log_id, supplier_id, position) "
            "SELECT id, supplier_id, 0 FROM logs WHERE supplier_id IS NOT NULL "
            "AND id NOT IN (SELECT log_id FROM log_suppliers)"
        )
        # Make sure every existing default supplier is also in the supplier list
        conn.execute(
            "INSERT OR IGNORE INTO medicine_suppliers (medicine_id, supplier_id) "
            "SELECT id, default_supplier_id FROM medicines WHERE default_supplier_id IS NOT NULL"
        )
        pharmacy.migrate(conn)  # customer orders, refills, expiry, H1 register, two-way Tally...
        desk.migrate(conn)  # Desk login: the shop phone visiting suppliers tick on
        return_links.migrate(conn)  # QR code on a return list: opens that list without a login
        rates.migrate(conn)  # rate & scheme memory
        credit.migrate(conn)  # credit book (udhaar khata)
        notebook.migrate(conn)  # paid plans for notebook photo (owner's server)
        _give_return_lists_ids(conn)
        _install_undo_triggers(conn)
        _protect_security_records(conn)
        _forget_readable_passwords_in_undo(conn)
        conn.execute("DELETE FROM undo_rows WHERE activity_id IS NULL")  # start-up fixes are not undoable activities
        _prune_activity(conn)
        _prune_undo(conn)
        _remove_hash_from_names(conn)
        _seed_supplier_sections_once(conn)
        _seed_homeopathy_once(conn)
        _seed_surgical_once(conn)
        _learn_old_returns_once(conn)
    conn = connect()
    try:
        migrations.run(conn, BUILD_ID, finish=_install_undo_triggers)  # see migrations.py; the undo triggers list every column
        NOT_UPDATED.pop(shops.current(), None)
    except Exception as e:  # the step was undone as a whole: better a shop on the old structure than a closed one
        _refuse_update(e)
    finally:
        conn.close()
    _flush_wal()


def _flush_wal():
    """After start-up changes (e.g. wiping old readable copies), copy the WAL file into the database and
    empty it, so old page images don't stay in it."""
    try:
        conn = connect()
        try:
            conn.execute("PRAGMA secure_delete = ON")
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()
    except Exception:
        logger.warning("Could not flush the database log at start", exc_info=True)


# The owner's sections for the shop's suppliers (set once; changeable later in Settings)
SECTION_SEED = (
    ("ayurvedic", ("Rama Ayurvedic", "Ved Prakash and Sons")),
    ("generic", ("Monu", "N Gee Pharma", "Kiran Medicine Traders")),
    ("veterinary", ("Durga Medical Hall",)),
)


def _name_words(name: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", (name or "").lower().replace("&", " and "))


def _supplier_name_matches(name: str, wanted: str) -> bool:
    """'Ved Prakash & Sons (NEW)' matches 'Ved Prakash and Sons'; 'KIRAN MEDICINES TRADERS' matches
    'Kiran Medicine Traders'; 'N.GEE PHARMA' / 'NGEE PHARMA' match 'N Gee Pharma'."""
    have, want = _name_words(name), _name_words(wanted)
    if not want:
        return False
    if all(any(h == w or (len(w) >= 3 and h.startswith(w)) for h in have) for w in want):
        return True
    compact = "".join(want)
    return len(compact) >= 6 and compact in "".join(have)


def _seed_supplier_sections_once(conn: sqlite3.Connection):
    if conn.execute("SELECT 1 FROM settings WHERE key = 'deals_seed_v1'").fetchone():
        return
    conn.execute("INSERT INTO settings (key, value) VALUES ('deals_seed_v1', ?)", (today_str(),))
    sups = rows(conn.execute("SELECT id, name, deals_in FROM suppliers"))
    if not sups:
        return
    chosen, notes = {}, []
    for section, names in SECTION_SEED:
        for wanted in names:
            found = [x for x in sups if _supplier_name_matches(x["name"], wanted)]
            for x in found:
                chosen[x["id"]] = section
            notes.append(f"{wanted} → {section_label(section)}: " + (", ".join(x["name"] for x in found) or "no supplier with this name"))
    rest = 0
    for x in sups:
        deals = chosen.get(x["id"]) or (x["deals_in"] or "ethical")
        if x["id"] not in chosen and not x["deals_in"]:
            rest += 1
        if deals != x["deals_in"]:
            conn.execute("UPDATE suppliers SET deals_in = ? WHERE id = ?", (deals, x["id"]))
            _fit_supplier_items(conn, x["id"])
    notes.append(f"{rest} other suppliers → Ethical")
    log_activity(conn, None, "Set supplier sections", "; ".join(notes))


HOMEO_WORDS = re.compile(r"homo?eo|hom(o)?eopath|\bsbl\b|schwabe|reckeweg|bakson|allen\s+lab|bjain|b\.?\s*jain|adel\b|wheezal", re.I)


def _seed_homeopathy_once(conn: sqlite3.Connection):
    """New Homeopathic section: suppliers that are clearly homeopathic (name says Homeo / SBL / Schwabe /
    Reckeweg ...) get it added to the sections they already deal in (nothing is taken away)."""
    if conn.execute("SELECT 1 FROM settings WHERE key = 'deals_seed_homeo_v1'").fetchone():
        return
    conn.execute("INSERT INTO settings (key, value) VALUES ('deals_seed_homeo_v1', ?)", (today_str(),))
    found = []
    for x in rows(conn.execute("SELECT id, name, deals_in FROM suppliers")):
        if not HOMEO_WORDS.search(x["name"] or ""):
            continue
        have = [d for d in (x["deals_in"] or "").split(",") if d]
        if "homeopathy" in have:
            continue
        # A homeopathic shop marked only "Ethical" by the first setup becomes Homeopathic only
        deals = _deals_text(["homeopathy"] if have in ([], ["ethical"]) else have + ["homeopathy"])
        conn.execute("UPDATE suppliers SET deals_in = ? WHERE id = ?", (deals, x["id"]))
        _fit_supplier_items(conn, x["id"])
        found.append(x["name"])
    if found:
        log_activity(conn, None, "Added suppliers to Homeopathic", ", ".join(found))


SURGICAL_WORDS = re.compile(r"surgic|\bsurgi\b|surgery", re.I)


def _seed_surgical_once(conn: sqlite3.Connection):
    """New Surgical section: suppliers whose name says Surgical get it added to the sections they already
    deal in (nothing is taken away); one marked only "Ethical" by the first setup becomes Surgical only."""
    if conn.execute("SELECT 1 FROM settings WHERE key = 'deals_seed_surgical_v1'").fetchone():
        return
    conn.execute("INSERT INTO settings (key, value) VALUES ('deals_seed_surgical_v1', ?)", (today_str(),))
    found = []
    for x in rows(conn.execute("SELECT id, name, deals_in FROM suppliers")):
        if not SURGICAL_WORDS.search(x["name"] or ""):
            continue
        have = [d for d in (x["deals_in"] or "").split(",") if d]
        if "surgical" in have:
            continue
        deals = _deals_text(["surgical"] if have in ([], ["ethical"]) else have + ["surgical"])
        conn.execute("UPDATE suppliers SET deals_in = ? WHERE id = ?", (deals, x["id"]))
        _fit_supplier_items(conn, x["id"])
        found.append(x["name"])
    if found:
        log_activity(conn, None, "Added suppliers to Surgical", ", ".join(found))


def _merge_medicine(conn: sqlite3.Connection, old_id: str, keep_id: str):
    """Move everything of one medicine onto another (same medicine, two names) and remove it."""
    old = conn.execute("SELECT * FROM medicines WHERE id = ?", (old_id,)).fetchone()
    keep = conn.execute("SELECT * FROM medicines WHERE id = ?", (keep_id,)).fetchone()
    if not old or not keep or old_id == keep_id:
        return
    for ms in conn.execute("SELECT supplier_id, bills, last_date FROM medicine_suppliers WHERE medicine_id = ?", (old_id,)).fetchall():
        if conn.execute("SELECT 1 FROM medicine_suppliers WHERE medicine_id = ? AND supplier_id = ?", (keep_id, ms["supplier_id"])).fetchone():
            conn.execute("UPDATE medicine_suppliers SET bills = bills + ?, last_date = MAX(COALESCE(last_date, ''), ?) "
                         "WHERE medicine_id = ? AND supplier_id = ?", (ms["bills"] or 0, ms["last_date"] or "", keep_id, ms["supplier_id"]))
        else:
            conn.execute("UPDATE medicine_suppliers SET medicine_id = ? WHERE medicine_id = ? AND supplier_id = ?",
                         (keep_id, old_id, ms["supplier_id"]))
    conn.execute("DELETE FROM medicine_suppliers WHERE medicine_id = ?", (old_id,))
    if not keep["default_supplier_id"] and old["default_supplier_id"]:
        conn.execute("UPDATE medicines SET default_supplier_id = ?, default_manual = ? WHERE id = ?",
                     (old["default_supplier_id"], old["default_manual"] or 0, keep_id))
    if not (keep["company"] or "").strip() and (old["company"] or "").strip():
        conn.execute("UPDATE medicines SET company = ? WHERE id = ?", (old["company"], keep_id))
    for col in ("pack", "mrp"):  # packing and MRP memory
        if not (keep[col] or "") and (old[col] or ""):
            conn.execute(f"UPDATE medicines SET {col} = ? WHERE id = ?", (old[col], keep_id))
    conn.execute("UPDATE medicine_mrps SET medicine_id = ? WHERE medicine_id = ?", (keep_id, old_id))
    conn.execute("UPDATE returns SET medicine_id = ? WHERE medicine_id = ?", (keep_id, old_id))
    conn.execute("UPDATE logs SET medicine_id = ? WHERE medicine_id = ?", (keep_id, old_id))
    conn.execute("UPDATE barcodes SET medicine_id = ?, medicine_name = ? WHERE medicine_id = ?", (keep_id, keep["name"], old_id))
    conn.execute("DELETE FROM medicines WHERE id = ?", (old_id,))


def _remove_hash_from_names(conn: sqlite3.Connection):
    """Medicine names without "#": "##DOLO 650" becomes "DOLO 650". If "DOLO 650" already
    exists, the two are joined (suppliers, entries and barcodes kept)."""
    found = conn.execute("SELECT id, name FROM medicines WHERE name LIKE '%#%'").fetchall()
    if not found:
        return
    renamed = merged = 0
    for m in found:
        new = clean_med_name(m["name"])
        if not new:
            continue
        other = conn.execute("SELECT id FROM medicines WHERE name = ? COLLATE NOCASE AND id != ?", (new, m["id"])).fetchone()
        if other:
            _merge_medicine(conn, m["id"], other["id"])
            merged += 1
        else:
            conn.execute("UPDATE medicines SET name = ? WHERE id = ?", (new, m["id"]))
            renamed += 1
    for table in ("logs", "barcodes"):
        for r in conn.execute(f"SELECT rowid, medicine_name FROM {table} WHERE medicine_name LIKE '%#%'").fetchall():
            new = clean_med_name(r["medicine_name"])
            if new:
                conn.execute(f"UPDATE {table} SET medicine_name = ? WHERE rowid = ?", (new, r["rowid"]))
    log_activity(conn, {"name": "Stockbook"}, "Removed # from medicine names",
                 f"{renamed} renamed, {merged} joined with the same medicine without #")
    logger.info("Removed # from medicine names: %s renamed, %s joined", renamed, merged)


def row(r: Optional[sqlite3.Row]) -> Optional[dict]:
    return dict(r) if r is not None else None


def rows(rs) -> List[dict]:
    return [dict(r) for r in rs]


def log_activity(conn: sqlite3.Connection, user: Optional[dict], action: str, details: str = "", undo_of: Optional[int] = None):
    """Record who did what (Settings > Activity). Kept for 90 days. The rows this change touched
    (recorded by the undo triggers) are attached to it, so it can be undone from Activity."""
    name = "Stockbook" if (user or {}).get("role") == "master" else (user or {}).get("name", "")  # shops never see Master
    cur = conn.execute("INSERT INTO activity (at, user_name, action, details, undo_of) VALUES (?, ?, ?, ?, ?)",
                       (datetime.now(timezone.utc).isoformat(), name, action, (details or "")[:1000], undo_of))
    aid = cur.lastrowid
    conn.execute("UPDATE undo_rows SET activity_id = ? WHERE activity_id IS NULL", (aid,))
    global _activity_pruned_at
    if time.time() - _activity_pruned_at > 6 * 3600:  # at most every few hours
        _activity_pruned_at = time.time()
        _prune_activity(conn)
    if isinstance(conn, StockConn):
        conn.last_activity = aid
    return aid


# Older rows (security records can't be rewritten) may still name Stockbook Master: shops see these words instead
_ACTIVITY_WORDS = {
    "action": "replace({0}, 'Set up Stockbook Master', 'Changed server settings')",
    "details": "replace({0}, '(Stockbook Master)', '(by Stockbook)')",
    "user_name": "replace({0}, 'Stockbook Master', 'Stockbook')",
}


def _activity_col(name: str, table: str = "") -> str:
    return _ACTIVITY_WORDS[name].format(table + name)


# ---------- Undo any activity ----------
# Tables whose changes can be undone (settings / activity are not: they change by themselves all the time)
UNDO_TABLES = ("users", "suppliers", "medicines", "logs", "medicine_suppliers", "log_suppliers", "barcodes",
               "deleted_logs", "deleted_medicines", "returns", "tally_bills", "medicine_mrps", "return_pool",
               "supplier_rates", "supplier_aliases") + credit.TABLES + pharmacy.UNDO_TABLES
UNDO_KEEP_DAYS = 30
# Login columns of users that Undo never changes (see _apply_undo)
USER_LOGIN_COLUMNS = ("password_hash", "token_version", "must_change", "temp_until", "blocked_at", "password_set_at")
ACTIVITY_KEEP_DAYS = 90  # older Activity rows are deleted to keep the app small and fast
_activity_pruned_at = 0.0


# Security records (logins, passwords, keys, blocks): nobody can delete them from the app, and they are kept a year
SECURITY_ACTIONS = (
    "Set the backup password", "Removed the backup password",
    "Added user", "Deleted user", "Reset password", "Changed password", "Changed own password",
    "Blocked login", "Unblocked login", "Blocked a device", "Unblocked a device", "Logged out a device",
    "Logged out everywhere", "Looked at a computer key", "Made a new computer key", "Removed a computer key",
    "Made the GitHub access key", "Set the Gmail app password", "Removed the Gmail app password",
    "Changed Gmail backup", "Changed alert email settings", "Set up Stockbook Master", "Restored a backup",
    "Exported the shop's data", "Exported the shop's data with customers' phone numbers",
)
SECURITY_KEEP_DAYS = 366


CHANGE_KEYS_KEEP_DAYS = 400  # a phone can lie in a drawer for months and then send what waited on it


def _clear_old_changes(conn: sqlite3.Connection, now: str):
    """Forget the keys of changes (see get_db) that no phone can still be holding."""
    if migrations.columns(conn, "done_changes"):
        before = (datetime.fromisoformat(now) - timedelta(days=CHANGE_KEYS_KEEP_DAYS)).isoformat()
        conn.execute("DELETE FROM done_changes WHERE done_at < ?", (before,))


def _prune_activity(conn: sqlite3.Connection):
    now = datetime.now(timezone.utc)
    _clear_old_changes(conn, now.isoformat())
    marks = ",".join("?" * len(SECURITY_ACTIONS))
    conn.execute(f"DELETE FROM activity WHERE at < ? AND action NOT IN ({marks})",
                 ((now - timedelta(days=ACTIVITY_KEEP_DAYS)).isoformat(), *SECURITY_ACTIONS))
    conn.execute(f"DELETE FROM activity WHERE at < ? AND action IN ({marks})",
                 ((now - timedelta(days=SECURITY_KEEP_DAYS)).isoformat(), *SECURITY_ACTIONS))


def _protect_security_records(conn: sqlite3.Connection):
    """In the database itself: a security record (SECURITY_ACTIONS) can't be changed (refused), and a delete
    before it is SECURITY_KEEP_DAYS old is skipped. Only "undone" may be marked on it. Rebuilt at every start."""
    marks = ", ".join("'" + a.replace("'", "''") + "'" for a in SECURITY_ACTIONS)
    conn.execute("DROP TRIGGER IF EXISTS keep_security_update")
    conn.execute("DROP TRIGGER IF EXISTS keep_security_delete")
    conn.execute(f"CREATE TRIGGER keep_security_update BEFORE UPDATE OF at, user_name, action, details ON activity "
                 f"WHEN OLD.action IN ({marks}) BEGIN SELECT RAISE(ABORT, 'security records can not be changed'); END")
    conn.execute(f"CREATE TRIGGER keep_security_delete BEFORE DELETE ON activity "
                 f"WHEN OLD.action IN ({marks}) AND substr(OLD.at, 1, 10) > date('now', '-{SECURITY_KEEP_DAYS} days') "
                 f"BEGIN SELECT RAISE(IGNORE); END")  # skipped quietly, so an older app copy's clean-up still runs


def _install_undo_triggers(conn: sqlite3.Connection):
    """Each change to these tables writes the old row into undo_rows (rebuilt at start, so new columns are included)."""
    for t in UNDO_TABLES:
        cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({t})") if r["name"] != "password_view"]
        if not cols:
            continue
        old = "json_object(" + ", ".join(f"'{c}', OLD.\"{c}\"" for c in cols) + ")"
        for op in ("insert", "update", "delete"):
            conn.execute(f"DROP TRIGGER IF EXISTS undo_{t}_{op}")
        conn.execute(f"CREATE TRIGGER undo_{t}_insert AFTER INSERT ON {t} BEGIN "
                     f"INSERT INTO undo_rows (tbl, op, rid) VALUES ('{t}', 'I', NEW.rowid); END")
        conn.execute(f"CREATE TRIGGER undo_{t}_update AFTER UPDATE ON {t} BEGIN "
                     f"INSERT INTO undo_rows (tbl, op, rid, data) VALUES ('{t}', 'U', OLD.rowid, {old}); END")
        conn.execute(f"CREATE TRIGGER undo_{t}_delete AFTER DELETE ON {t} BEGIN "
                     f"INSERT INTO undo_rows (tbl, op, rid, data) VALUES ('{t}', 'D', OLD.rowid, {old}); END")


def _settle_undo(conn: sqlite3.Connection):
    """Before saving: changes made after the last activity of this request belong to it; changes
    with no activity at all (background jobs) are not kept."""
    if not conn.total_changes:
        return
    last = getattr(conn, "last_activity", None)
    if last:
        conn.execute("UPDATE undo_rows SET activity_id = ? WHERE activity_id IS NULL", (last,))
    else:
        conn.execute("DELETE FROM undo_rows WHERE activity_id IS NULL")


def _prune_undo(conn: sqlite3.Connection):
    cutoff = (datetime.now(timezone.utc) - timedelta(days=UNDO_KEEP_DAYS)).isoformat()
    conn.execute("DELETE FROM undo_rows WHERE activity_id IS NULL OR activity_id IN (SELECT id FROM activity WHERE at < ?) "
                 "OR activity_id NOT IN (SELECT id FROM activity)", (cutoff,))


def _undo_conflicts(conn: sqlite3.Connection, aid: int, limit: int = 50) -> List[dict]:
    """Later activities (not undone) that changed the same rows — and the ones after them that changed
    rows of those — which have to be undone first, newest first."""
    found, todo = {}, [aid]
    while todo and len(found) <= limit:
        x = todo.pop()
        for r in rows(conn.execute(
                "SELECT DISTINCT a.id, a.action, a.details, a.user_name, a.at FROM undo_rows u JOIN activity a ON a.id = u.activity_id "
                "WHERE u.activity_id > ? AND a.undone_at IS NULL "
                "AND EXISTS (SELECT 1 FROM undo_rows m WHERE m.activity_id = ? AND m.tbl = u.tbl AND m.rid = u.rid)", (x, x))):
            if r["id"] not in found:
                found[r["id"]] = r
                todo.append(r["id"])
    return sorted(found.values(), key=lambda r: r["id"])


def _apply_undo(conn: sqlite3.Connection, aid: int) -> int:
    """Puts every row the activity changed back as it was (newest change first)."""
    have = {}
    n = 0
    for it in rows(conn.execute("SELECT * FROM undo_rows WHERE activity_id = ? ORDER BY seq DESC", (aid,))):
        t = it["tbl"]
        if t not in UNDO_TABLES:
            continue
        if t not in have:
            have[t] = {r["name"] for r in conn.execute(f"PRAGMA table_info({t})")}
        if it["op"] == "I":
            n += conn.execute(f"DELETE FROM {t} WHERE rowid = ?", (it["rid"],)).rowcount
        else:
            d = {k: v for k, v in json.loads(it["data"] or "{}").items() if k in have[t] and k != "password_view"}
            if t == "users":
                if it["op"] == "U":  # undo never puts back an old password, a lifted block or ended logins
                    d = {k: v for k, v in d.items() if k not in USER_LOGIN_COLUMNS}
                else:  # a deleted login comes back, but its old logins stay ended
                    d["token_version"] = int(d.get("token_version") or 0) + 1
            if not d:
                continue
            cols = list(d)
            if t == "users" and it["op"] == "U":  # the login columns it leaves out stay as they are now
                n += conn.execute(f"UPDATE users SET {', '.join(chr(34) + c + chr(34) + ' = ?' for c in cols)} WHERE rowid = ?",
                                  [d[c] for c in cols] + [it["rid"]]).rowcount
                continue
            conn.execute(f"INSERT OR REPLACE INTO {t} (rowid, {', '.join(chr(34) + c + chr(34) for c in cols)}) "
                         f"VALUES (?, {', '.join('?' * len(cols))})", [it["rid"]] + [d[c] for c in cols])
            n += 1
    return n


def like_pattern(q: str) -> str:
    q = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{q}%"


# ---------- Helpers ----------
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def _load_jwt_secret() -> str:
    env = os.environ.get("JWT_SECRET")
    if env:
        return env
    f = DATA_DIR / "jwt_secret.txt"
    if f.exists():
        return f.read_text().strip()
    s = secrets.token_hex(32)
    f.touch(mode=0o600)
    f.write_text(s)
    return s


JWT_SECRET = _load_jwt_secret()


# Secrets Stockbook itself must use later (Gmail app password, Gemini key, Tally / backup computer keys) are
# kept locked in the settings (secretbox.py) and never sent whole to a browser. Login passwords are NEVER kept
# readable: only their bcrypt hash is kept, so nobody can read them.
secretbox.configure(JWT_SECRET)


def _forget_readable_passwords(conn: sqlite3.Connection, user_cols: set):
    """Earlier versions also kept a readable (sealed) copy of passwords set by an admin. It is wiped and its
    column removed; SQLite overwrites the freed space (secure_delete). Logins keep working (the hash stays)."""
    if "password_view" not in user_cols:
        return
    conn.execute("PRAGMA secure_delete = ON")
    # this clean-up is not an undoable change; the old undo triggers also name the column, so SQLite
    # can't drop it while they exist (they are made again, without it, later in start-up)
    for op in ("insert", "update", "delete"):
        conn.execute(f"DROP TRIGGER IF EXISTS undo_users_{op}")
    conn.execute("UPDATE users SET password_view = NULL WHERE password_view IS NOT NULL")
    try:
        conn.execute("ALTER TABLE users DROP COLUMN password_view")
    except sqlite3.OperationalError:
        pass  # older SQLite: the column stays, always empty


def _lock_saved_secrets(conn: sqlite3.Connection):
    """Secrets saved by earlier versions (old seal, or as typed) are locked in the current format."""
    found = {r["key"]: r["value"] for r in conn.execute(
        f"SELECT key, value FROM settings WHERE key IN ({','.join('?' * len(secretbox.SECRET_SETTINGS))})",
        list(secretbox.SECRET_SETTINGS))}
    for k, v in found.items():
        if v and not secretbox.is_sealed(v):
            plain = secretbox.plain_of(k, v)
            conn.execute("UPDATE settings SET value = ? WHERE key = ?", (secretbox.seal(plain) if plain else "", k))


def _forget_readable_passwords_in_undo(conn: sqlite3.Connection):
    """Undo records of logins made by earlier versions may hold the readable copy too: remove it."""
    conn.execute("PRAGMA secure_delete = ON")
    conn.execute("UPDATE undo_rows SET data = json_remove(data, '$.password_view') "
                 "WHERE tbl = 'users' AND data IS NOT NULL AND json_extract(data, '$.password_view') IS NOT NULL")


MIN_PASSWORD = 6           # new passwords (older, shorter ones keep working)


def set_user_password(conn: sqlite3.Connection, user_id: str, password: str, must_change: bool = False) -> int:
    """New password (signs that person out everywhere). Only its hash is kept. must_change: a shop owner chooses
    their own at the next login (staff never do, see _must_change). Returns rows changed."""
    return conn.execute(
        "UPDATE users SET password_hash = ?, must_change = ?, temp_until = NULL, password_set_at = ?, "
        "token_version = token_version + 1 WHERE id = ?",
        (hash_password(password), 1 if must_change else 0, datetime.now(timezone.utc).isoformat(), user_id)).rowcount


OWNER_SETS_PASSWORD = "Only the shop owner can set your password. Please ask the shop owner."


def _must_change(user: dict) -> bool:
    """Staff log in with the password the shop owner gave them, and never choose their own (the owner's rule).
    Only a shop owner's login can be asked for a new password (after Stockbook set one for them)."""
    return bool(user.get("must_change")) and user.get("role") == "admin"
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "false").lower() == "true"
# A login stays valid until that person's password is changed (or the user is deleted):
# both sign them out on every phone/computer straight away (token_version check).
# Optional SESSION_DAYS=<n> in .env makes logins expire after n days instead.
SESSION_DAYS = max(0, int(os.environ.get("SESSION_DAYS", "0") or 0))
SHOP_IDLE_DAYS = max(1, int(os.environ.get("SHOP_IDLE_DAYS", "60") or 60))  # unused this long: log in again
COOKIE_MAX_AGE = (SESSION_DAYS or 3650) * 86400


def create_access_token(user_id: str, role: str, token_version: int = 0, sid: Optional[str] = None) -> str:
    payload = {"sub": user_id, "role": role, "tv": token_version, "type": "access"}
    if sid:
        payload["sid"] = sid  # this device's login (see devices.py)
    if shops.current() != shops.MAIN:
        payload["shop"] = shops.current()  # the shop this login belongs to (see _pick_shop)
    if SESSION_DAYS:
        payload["exp"] = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def today_str() -> str:
    # India's day, whatever time zone the server is set to
    return entry_times.shop_now().strftime("%Y-%m-%d")


def new_id() -> str:
    return str(uuid.uuid4())


def get_current_user(request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")) -> dict:
    auth_header = request.headers.get("Authorization", "")
    token = auth_header[7:] if auth_header.startswith("Bearer ") else request.cookies.get("access_token")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")
    if payload.get("type") != "access" or int(payload.get("shop") or shops.MAIN) != shops.current():
        raise HTTPException(status_code=401, detail="Invalid token")
    user = row(conn.execute(
        "SELECT id, username, name, role, created_at, token_version, blocked_at, must_change FROM users WHERE id = ?",
        (payload["sub"],)).fetchone())
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    if payload.get("tv", 0) != (user.pop("token_version") or 0):
        raise HTTPException(status_code=401, detail="Signed out — please log in again")
    if user.pop("blocked_at"):
        raise HTTPException(status_code=401, detail=BLOCKED_MESSAGE)
    user["must_change"] = _must_change(user)
    entry_of = request.headers.get("X-Stockbook-For")  # whose entry this is, as the phone wrote it down (offlineQueue.js)
    if entry_of and entry_of != f"{shops.current()}:{user['id']}":
        # 401: the login on the phone changed on the way; it keeps the entry for its maker
        raise HTTPException(status_code=401, detail="This was written under another login. It waits for that person.")
    if user["must_change"] and request.url.path not in MUST_CHANGE_OPEN:
        # 401 (not 403): entries saved on the phone wait for this person instead of being refused
        raise HTTPException(status_code=401, detail=MUST_CHANGE_MESSAGE)
    sid = payload.get("sid")
    if sid:
        if not devices.valid(sid, shops.current(), user["id"]):
            raise HTTPException(status_code=401, detail="Signed out — please log in again")
        if devices.idle_days(sid) > SHOP_IDLE_DAYS:  # a phone not used for months logs in again
            devices.end(sid)
            raise HTTPException(status_code=401, detail="Signed out after a long time without use — please log in again")
        devices.seen(sid, _client_address(request), devices.clean_id(request.headers.get("X-Device-Id")),
                     _device_label(request))
    request.state.sid = sid
    if user["role"] == "desk" and not desk.desk_allowed(request.url.path):
        raise HTTPException(status_code=403, detail="The Desk login only opens the supplier list")
    if shops.current() != shops.MAIN:
        shops.seen(shops.current())
    return user


BLOCKED_MESSAGE = "This login is blocked. Please ask the shop owner."
MUST_CHANGE_MESSAGE = "Please set your own new password first."
MUST_CHANGE_OPEN = ("/api/auth/me", "/api/auth/logout", "/api/auth/password")  # all a must-change login may use


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin only")
    return user


# ---------- Stockbook Master: the server owner's own login, apart from every shop ----------
MASTER_HOURS = 24        # a Master login lasts at most this long, then asks for the password (and code) again
MASTER_IDLE_MINUTES = 30  # ... or after this long without use
MASTER_SHOP_ID = 0       # Master's own logins in the sessions / login history tables (shops start at 1)
MASTER_2STEP_MINUTES = 5 # time to type the 6-digit code after the password


def _master_uid(master_id) -> str:
    return f"master-{int(master_id)}"


def create_master_token(master: dict, sid: str = "") -> str:
    payload = {"sub": str(master["id"]), "type": "master", "tv": master.get("token_version") or 0, "sid": sid,
               "exp": datetime.now(timezone.utc) + timedelta(hours=MASTER_HOURS)}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def _master_session_ok(sid: str, master_id: int) -> bool:
    """A Master login is good while not logged out, younger than MASTER_HOURS and used in the last MASTER_IDLE_MINUTES."""
    s = devices.get(sid) if sid else None
    if not s or s["ended_at"] or s["shop_id"] != MASTER_SHOP_ID or s["user_id"] != _master_uid(master_id):
        return False
    now = time.time()
    created = devices._ts(s["created_at"])
    seen = max(devices._ts(s["last_seen"]), s.get("_seen") or 0)
    return now - created < MASTER_HOURS * 3600 and now - seen < MASTER_IDLE_MINUTES * 60


def _master_of(request: Request) -> Optional[dict]:
    """The Master login of this request (X-Master-Token header), or None. Never a shop login."""
    token = request.headers.get("X-Master-Token")
    if not token:
        return None
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "master":
            return None
        m = shops.get_master(int(payload["sub"]))
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        return None
    if not m or (payload.get("tv") or 0) != (m.get("token_version") or 0):
        return None
    # Every Master login is a session that can be ended and that expires (older keys without one: log in again)
    sid = payload.get("sid") or ""
    if not _master_session_ok(sid, m["id"]):
        return None
    devices.seen(sid, _client_address(request), label=_device_label(request))
    return {"id": f"master-{m['id']}", "username": m["username"], "name": m["name"] or "Stockbook Master", "role": "master",
            "sid": sid}


def require_master(request: Request) -> dict:
    m = _master_of(request)
    if not m:
        raise HTTPException(status_code=401, detail="Please log in to Stockbook Master")
    return m


def master_log(who: dict, action: str, detail: str = ""):
    """Stockbook Master's own record of security steps. Never holds passwords, codes or keys."""
    try:
        shops.master_log((who or {}).get("username") or (who or {}).get("name") or "", action, detail)
    except Exception:
        logger.exception("Could not write the Master log")


def require_owner(request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")) -> dict:
    """The server's own settings (updates, disk, health alerts, all shops). Once Stockbook Master is
    set up: only Master. Before that: the admins of the server owner's shop (shop 1).
    Other shops' admins manage only their own shop."""
    m = _master_of(request)
    if m:
        return m
    if shops.has_master():
        if request.headers.get("X-Master-Token"):  # a Master login that ran out or was ended: log in again
            raise HTTPException(status_code=401, detail="Please log in to Stockbook Master")
        raise HTTPException(status_code=403, detail="Only Stockbook can change this")
    user = get_current_user(request, conn)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin only")
    if shops.current() != shops.MAIN:
        raise HTTPException(status_code=403, detail="Only Stockbook can change this")
    return user


def is_owner(request: Request, user: Optional[dict] = None) -> bool:
    """Has the server owner's powers: Master, or (until Master is set up) an admin of shop 1."""
    if _master_of(request):
        return True
    return (not shops.has_master() and shops.current() == shops.MAIN and bool(user) and user.get("role") == "admin")


def _admin_or_master(request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")) -> dict:
    """A shop's admin, or Master (Master works on shop 1's settings, e.g. the photo-reading key)."""
    return _master_of(request) or require_admin(get_current_user(request, conn))


# ---------- Models ----------
class LoginIn(BaseModel):
    username: str
    password: str


class UserCreate(BaseModel):
    username: str
    name: str = ""
    mobile: Optional[str] = None  # sent by the form with a box each for number, username and password
    password: str
    role: str = "employee"


class PasswordReset(BaseModel):
    password: str
    admin_password: Optional[str] = None  # the owner's own password, typed again


class UserResetIn(BaseModel):
    admin_password: str
    new_password: Optional[str] = None


class MyPasswordIn(BaseModel):
    current_password: str
    new_password: str


class AdminRecheckIn(BaseModel):
    admin_password: str


class UserOut(BaseModel):
    id: str
    username: str
    name: str
    role: str
    created_at: str
    must_change: bool = False
    temp_until: Optional[str] = None
    temp_expired: bool = False
    blocked: bool = False
    last_login: Optional[str] = None
    password_set_at: Optional[str] = None
    mobile: str = ""  # what they can log in with, besides the username
    email: str = ""


class SupplierIn(BaseModel):
    name: str
    phone: Optional[str] = None
    deals_in: Optional[List[str]] = None


class SupplierUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    deals_in: Optional[List[str]] = None


class SupplierMerge(BaseModel):
    into_id: str  # the supplier to keep


class SupplierOut(BaseModel):
    id: str
    name: str
    phone: Optional[str] = ""
    deals_in: List[str] = []


def _deals_text(sections: Optional[List[str]]) -> str:
    """Board sections a supplier deals in, kept in the fixed section order."""
    want = {_category(x) for x in (sections or [])}
    return ",".join(c for c in CATEGORIES if c in want)


def _supplier_out(r) -> dict:
    d = dict(r)
    d["deals_in"] = [x for x in (d.get("deals_in") or "").split(",") if x]
    return d


class MedicineIn(BaseModel):
    name: str
    company: Optional[str] = ""
    default_supplier_id: Optional[str] = None
    # The "also from" suppliers. Omitted = leave them as they are; a list = exactly these.
    other_supplier_ids: Optional[List[str]] = None
    pack: Optional[str] = None  # packing, e.g. "15" (None = leave as it is)
    mrp: Optional[str] = None   # new MRP; the old one stays in the MRP history (None = leave as it is)
    # The name without its form, and the form (TAB, SYRUP...). None = an older app, which knows only the full name.
    title: Optional[str] = None
    form: Optional[str] = None


class MedicineOut(BaseModel):
    id: str
    name: str  # the full name, as Tally has it
    title: Optional[str] = None  # shown instead of it, with the form apart (None = not split yet)
    form: Optional[str] = None
    company: Optional[str] = ""
    default_supplier_id: Optional[str] = None
    default_supplier_name: Optional[str] = None
    # Other suppliers this medicine is also bought from (names), e.g. from Tally bills
    other_suppliers: List[str] = []
    other_supplier_ids: List[str] = []
    pack: Optional[str] = ""
    mrp: Optional[str] = ""
    mrp_count: int = 0  # MRPs remembered (current + old)
    salt: Optional[str] = ""  # e.g. "Paracetamol 650" (for substitutes)
    h1: bool = False  # Schedule H1 (sales go in the H1 register)
    undo: Optional[str] = None  # token to take back the change just made
    board_moved: int = 0  # items on today's board that moved to the new supplier


class LogCreate(BaseModel):
    medicine_id: Optional[str] = None  # if selected from suggestions
    medicine_name: str  # fallback if new / unknown
    quantity: str
    # ethical / generic / ayurvedic / veterinary (required for employees)
    category: Optional[str] = None
    urgent: bool = False
    # Made by the phone for an entry saved while offline; the same entry is never added twice
    client_id: Optional[str] = None
    barcode: Optional[str] = None  # scanned pack: remember which medicine it is
    company: Optional[str] = None  # company name typed with the item (remembered for the medicine if it has none)
    order_qty: Optional[str] = None  # quantity required (how much to order) — shows in the admin's Order box
    # "Add item" on a supplier's card (admin only): it goes in this list, and this supplier becomes the medicine's default
    supplier_id: Optional[str] = None
    # When it was written, for entries that arrive later than that (see entry_times.py)
    noted_at: Optional[str] = None
    sent_at: Optional[str] = None
    seen_server: Optional[str] = None
    seen_phone: Optional[str] = None


class LogAssignSupplier(BaseModel):
    supplier_id: Optional[str] = None  # destination; None = Unassigned
    # The list the card was dragged out of. Omitted = put the item only in the
    # destination list (used when assigning an Unassigned item).
    from_supplier_id: Optional[str] = None
    # Off by default: moving a card never changes the medicine database.
    # When True, the chosen supplier is also saved as the medicine's default
    # (creating the medicine if it was a brand-new, unknown item).
    remember: bool = False
    # "Send to" on a card (it was in the wrong list): with remember, the list it came from is also
    # taken off the medicine, so it never goes there again (not even under "Also available from").
    forget_from: bool = False


class LogSupplierAdd(BaseModel):
    supplier_id: str


class LogOrder(BaseModel):
    # Supplier the item was ordered to; None = not ordered (untick)
    supplier_id: Optional[str] = None


class LogUpdate(BaseModel):
    medicine_name: Optional[str] = None
    quantity: Optional[str] = None
    category: Optional[str] = None   # move the item to another section ("" = no section)
    order_qty: Optional[str] = None  # quantity required / how much to order


class PasteImport(BaseModel):
    text: str
    delimiter: str = ","


# No public list of the API (/docs, /openapi.json): shops never need it
app = FastAPI(title="Stockbook", docs_url=None, redoc_url=None, openapi_url=None)
api_router = APIRouter(prefix="/api")


def _build_id(page: str = "index.html") -> str:
    """Name of the app's main script (changes with every new version), so open screens can
    see that a new version is running and refresh by themselves."""
    try:
        m = re.search(r"main\.([0-9a-f]+)\.js", (FRONTEND_DIR / page).read_text(encoding="utf-8"))
        return m.group(1) if m else ""
    except OSError:
        return ""


BUILD_ID = _build_id()
MASTER_BUILD_ID = _build_id("master/index.html")  # Stockbook Master is built apart, with its own number


@api_router.get("/health")
def health(request: Request = None):
    master = request is not None and request.headers.get("X-Master-Token")
    out = {"ok": True, "build": MASTER_BUILD_ID if master else BUILD_ID}
    if isolation.ON:
        out["isolated"] = True  # a restore / test copy, not the real shop
    return out


# ---------- Auth ----------
# ---------- Login protection (important when the server is on the internet) ----------
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_PER_USER = 8      # wrong passwords for one username from one address
LOGIN_MAX_PER_ADDRESS = 30  # wrong passwords from one address, any username
_login_failures = {}
_failed_logins = deque(maxlen=5000)  # (time, address, username) for the threat monitor
_server_errors = deque(maxlen=2000)  # times of unexpected server errors
_login_lock = threading.Lock()


def _client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _device_label(request: Request) -> str:
    return devices.label_of(request.headers.get("User-Agent", ""), request.headers.get("X-Device-Model", ""))


def _new_session(user: dict, request: Request) -> str:
    """This device's login: blocked devices can't log in to this shop."""
    device_id = devices.clean_id(request.headers.get("X-Device-Id"))
    if devices.is_blocked(shops.current(), device_id):
        raise HTTPException(status_code=403, detail="This phone or computer is blocked from this shop. "
                                                    "Please ask the shop owner.")
    return devices.start(shops.current(), user["id"], user.get("token_version") or 0, device_id,
                         _device_label(request), _client_address(request))


def _login_check(address: str, username: str):
    now = time.time()
    keys = ((address, username.lower()), (address, "*"))
    with _login_lock:
        for k in keys:
            _login_failures[k] = [t for t in _login_failures.get(k, []) if now - t < LOGIN_WINDOW_SECONDS]
        user_f, addr_f = _login_failures[keys[0]], _login_failures[keys[1]]
        if len(user_f) >= LOGIN_MAX_PER_USER or len(addr_f) >= LOGIN_MAX_PER_ADDRESS:
            oldest = min((user_f if len(user_f) >= LOGIN_MAX_PER_USER else addr_f))
            minutes = max(1, int((LOGIN_WINDOW_SECONDS - (now - oldest)) // 60) + 1)
            _failed_logins.append((now, address, (username or "")[:40]))  # blocked tries count too
            raise HTTPException(status_code=429, detail=f"Too many wrong passwords. Try again in {minutes} minutes.")


def _login_failed(address: str, username: str):
    now = time.time()
    _failed_logins.append((now, address, (username or "")[:40]))
    with _login_lock:
        for k in ((address, username.lower()), (address, "*")):
            _login_failures.setdefault(k, []).append(now)


def _login_ok(address: str, username: str):
    with _login_lock:
        _login_failures.pop((address, username.lower()), None)


def _set_login_cookie(response: Response, token: str):
    response.set_cookie(
        key="access_token", value=token, httponly=True, secure=COOKIE_SECURE,
        samesite="lax", max_age=COOKIE_MAX_AGE, path="/",
    )


def _login_reply(user: dict, response: Response, request: Request) -> dict:
    """Logs this person in on this device (current shop). The reply also carries the token."""
    sid = _new_session(user, request)
    token = create_access_token(user["id"], user["role"], user.get("token_version") or 0, sid)
    _set_login_cookie(response, token)
    devices.login_event(shops.current(), user["id"], True, "", _device_label(request), _client_address(request))
    return {"id": user["id"], "username": user["username"], "name": user["name"], "role": user["role"],
            "token": token, "shop": _shop_info(user), "must_change": _must_change(user)}


def _shop_info(user: dict) -> dict:
    sid = shops.current()
    s = shops.get(sid) or {}
    main_admin = sid == shops.MAIN and user.get("role") == "admin"
    info = {"id": sid, "name": s.get("name") or "", "owner": main_admin and not shops.has_master()}
    if sid != shops.MAIN:
        info["status"] = s.get("status")
        info["days_left"] = shops.days_left(s) if s else None
    return info


@api_router.post("/auth/login")
def login(payload: LoginIn, request: Request, response: Response):
    """Log in with a mobile number, email or username. The login itself tells which shop it is."""
    username = payload.username.strip()
    address = _client_address(request)
    _login_check(address, username)
    found = shops.find_login(username)
    sid = found[0] if found and shops.exists(found[0]) else shops.MAIN
    user = None
    with shops.use(sid):
        if sid == shops.MAIN or not shops.problem(sid):
            with open_db() as conn:
                if found and found[0] == sid:
                    user = row(conn.execute("SELECT * FROM users WHERE id = ?", (found[1],)).fetchone())
                if not user and sid == shops.MAIN:
                    user = row(conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone())
        elif found:  # a paused shop: say so, but only to someone who knows the password
            conn = sqlite3.connect(str(shops.db_path(sid)))
            conn.row_factory = sqlite3.Row
            try:
                user = row(conn.execute("SELECT * FROM users WHERE id = ?", (found[1],)).fetchone())
            finally:
                conn.close()
        if not user or not verify_password(payload.password, user["password_hash"]):
            _login_failed(address, username)
            if user:
                devices.login_event(sid, user["id"], False, "Wrong password", _device_label(request), address)
            raise HTTPException(status_code=401, detail="Wrong mobile number / email or password")
        if user.get("blocked_at"):
            devices.login_event(sid, user["id"], False, "Login is blocked", _device_label(request), address)
            raise HTTPException(status_code=403, detail=BLOCKED_MESSAGE)
        if user.get("temp_until") and user["temp_until"] < datetime.now(timezone.utc).isoformat():
            devices.login_event(sid, user["id"], False, "Temporary password expired", _device_label(request), address)
            raise HTTPException(status_code=401, detail="This temporary password has expired. "
                                                        "Please ask the shop owner for a new one.")
        _login_ok(address, username)
        stop = shops.problem(sid)
        if stop:
            raise HTTPException(status_code=403, detail=stop)
        return _login_reply(user, response, request)


def _token_payload(request: Request) -> dict:
    auth = request.headers.get("Authorization", "")
    token = auth[7:] if auth.startswith("Bearer ") else request.cookies.get("access_token")
    try:
        return jwt.decode(token or "", JWT_SECRET, algorithms=[JWT_ALGORITHM], options={"verify_exp": False})
    except jwt.InvalidTokenError:
        return {}


@api_router.post("/auth/logout")
def logout(request: Request, response: Response):
    sid = _token_payload(request).get("sid")
    if sid:
        devices.end(sid, shops.current())  # this device is logged out
    response.delete_cookie("access_token", path="/")
    return {"ok": True}


@api_router.get("/auth/me")
def me(request: Request, response: Response, user: dict = Depends(get_current_user),
       conn: sqlite3.Connection = Depends(get_db, scope="function")):
    out = {"id": user["id"], "username": user["username"], "name": user["name"], "role": user["role"],
           "shop": _shop_info(user), "must_change": user.get("must_change", False)}
    if not getattr(request.state, "sid", None):
        # Logged in before devices were listed: this device gets its own login now (a new key)
        tv = conn.execute("SELECT token_version FROM users WHERE id = ?", (user["id"],)).fetchone()[0] or 0
        sid = _new_session({**user, "token_version": tv}, request)
        out["token"] = create_access_token(user["id"], user["role"], tv, sid)
        _set_login_cookie(response, out["token"])
    return out


# ---------- New shops sign up; forgotten passwords (email codes) ----------
# Any shop can make its own account (free trial of shops.TRIAL_DAYS days): the email gets a 6-digit
# code, and once it is typed the shop gets its own empty Stockbook with this person as its admin.
# Emails go out through the server owner's email settings (Settings → Health check → alert email).
_code_sends: dict = {}  # address -> times a code email was asked for (at most CODE_SENDS_PER_HOUR)
CODE_SENDS_PER_HOUR = 6


def _code_limit(request: Request):
    address, now = _client_address(request), time.time()
    with _login_lock:
        times = [t for t in _code_sends.get(address, []) if now - t < 3600]
        if len(times) >= CODE_SENDS_PER_HOUR:
            raise HTTPException(status_code=429, detail="Too many codes asked for. Please try again in an hour.")
        times.append(now)
        _code_sends[address] = times


def _send_code(to: str, subject: str, body: str):
    with shops.use(shops.MAIN):
        with open_db() as conn:
            st = _get_settings(conn, MONITOR_KEYS)
    if not st["smtp_host"]:
        raise HTTPException(status_code=503, detail="Email codes are not set up on this server yet. Please contact Stockbook.")
    try:
        monitor.send_email({**_email_cfg(st), "to": to}, subject, body)
    except Exception as e:
        logger.warning("Code email failed: %s", e)
        raise HTTPException(status_code=502, detail="Couldn't send the email. Check the email address and try again.")


def _mask_email(email: str) -> str:
    name, _, domain = email.partition("@")
    return (name[:2] + "•" * max(1, len(name) - 2) + "@" + domain) if domain else email


def _signup_open() -> bool:
    with shops.use(shops.MAIN):
        with open_db() as conn:
            return _get_settings(conn, ["signup_open"])["signup_open"] != "0"


BAD_PERSON = "Please write your name in letters only (no number or email)"
BAD_SHOP = "Please write your shop's name"
BAD_MOBILE = "Please write a 10-digit mobile number (numbers only)"
BAD_EMAIL = "Please write a correct email address, like name@gmail.com"
BAD_USERNAME = ("Please choose another username: 3 to 30 letters or numbers, starting with a letter, no spaces "
                "(\"admin\" can't be used)")


class SignupIn(BaseModel):
    shop_name: str
    owner_name: str
    mobile: str
    email: str
    password: str
    username: Optional[str] = None  # older app screens don't ask for one: they log in with the mobile number


class CodeIn(BaseModel):
    email: str
    code: str


class ForgotIn(BaseModel):
    login: str


class ForgotDoneIn(BaseModel):
    login: str
    code: str
    password: str


@api_router.get("/auth/signup")
def signup_state():
    return {"open": _signup_open(), "trial_days": shops.TRIAL_DAYS}


@api_router.post("/auth/signup/start")
def signup_start(p: SignupIn, request: Request):
    """Step 1: check the details and email a code."""
    if not _signup_open():
        raise HTTPException(status_code=403, detail="New accounts are closed right now. Please contact Stockbook.")
    shop_name, owner = " ".join(p.shop_name.split())[:80], " ".join(p.owner_name.split())[:60]
    mobile, email = shops.clean_mobile(p.mobile), shops.clean_email(p.email)
    if len(shop_name) < 2:
        raise HTTPException(status_code=400, detail="Please write your shop's name")
    if len(owner) < 2:
        raise HTTPException(status_code=400, detail="Please write your name")
    username = ""
    if p.username is not None:
        shop_name, owner = shops.clean_shop_name(p.shop_name), shops.clean_person(p.owner_name)
        username = shops.clean_username(p.username)
        for ok, wrong in ((shop_name, BAD_SHOP), (owner, BAD_PERSON), (username, BAD_USERNAME)):
            if not ok:
                raise HTTPException(status_code=400, detail=wrong)
    if not mobile:
        raise HTTPException(status_code=400, detail=BAD_MOBILE)
    if not email:
        raise HTTPException(status_code=400, detail=BAD_EMAIL)
    if len(p.password) < 6:
        raise HTTPException(status_code=400, detail="The password needs at least 6 letters or numbers")
    if username and shops.find_login(username):
        raise HTTPException(status_code=400, detail="This username is taken. Please choose another one.")
    for v, what in ((mobile, "mobile number"), (email, "email")):
        if shops.find_login(v):
            # 409: the app shows a Log in button with this message
            raise HTTPException(status_code=409, detail=f"This {what} already has a Stockbook account. Please log in.")
    _code_limit(request)
    try:
        code = shops.new_code(email, "signup", {"shop_name": shop_name, "owner_name": owner, "mobile": mobile, "email": email,
                                                "username": username, "password_hash": hash_password(p.password)})
    except ValueError as e:
        raise HTTPException(status_code=429, detail=str(e))
    _send_code(email, f"Your Stockbook code: {code}",
               f"Hello {owner},\n\nYour code to make the Stockbook account for {shop_name} is:\n\n    {code}\n\n"
               f"It works for {shops.CODE_MINUTES} minutes. If you didn't ask for this, you can ignore this email.\n\n— Stockbook")
    return {"sent": True, "to": _mask_email(email)}


@api_router.post("/auth/signup/verify")
def signup_verify(p: CodeIn, request: Request, response: Response):
    """Step 2: the right code makes the shop (empty, on a free trial) and logs its owner in."""
    try:
        d = shops.check_code(p.email, "signup", p.code)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if shops.find_login(d["mobile"]) or shops.find_login(d["email"]):
        raise HTTPException(status_code=400, detail="This mobile number or email already has a Stockbook account. Please log in.")
    username = d.get("username") or d["mobile"]
    if shops.find_login(username):
        raise HTTPException(status_code=400, detail="This username was just taken. Please go back and choose another one.")
    sid = shops.create(d["shop_name"], d["owner_name"], d["mobile"], d["email"])
    with shops.use(sid):
        init_db()
        user = {"id": new_id(), "username": username, "name": d["owner_name"], "role": "admin", "token_version": 0}
        with open_db() as conn:
            conn.execute(
                "INSERT INTO users (id, username, name, role, password_hash, created_at) VALUES (?, ?, ?, 'admin', ?, ?)",
                (user["id"], user["username"], user["name"], d["password_hash"], datetime.now(timezone.utc).isoformat()))
            _put_settings(conn, {"shop_name": d["shop_name"]})
            log_activity(conn, user, "Shop created", f"{d['shop_name']} — free trial of {shops.TRIAL_DAYS} days")
        shops.add_login(username, sid, user["id"])
        shops.add_login(d["mobile"], sid, user["id"])
        shops.add_login(d["email"], sid, user["id"])
        logger.info("New shop %s: %s", sid, d["shop_name"])
        return _login_reply(user, response, request)


def _owner_by_alert_email(email: str) -> Optional[tuple]:
    """The owner's shop from before logins had an email: its alert email finds its admin (when there is only one)."""
    email = shops.clean_email(email)
    if not email:
        return None
    with shops.use(shops.MAIN), open_db() as conn:
        first = shops.clean_email((_get_settings(conn, ["alert_email"])["alert_email"] or "").replace(";", ",").split(",")[0])
        admins = conn.execute("SELECT id FROM users WHERE role = 'admin'").fetchall()
    if email != first or len(admins) != 1 or any("@" in x for x in shops.logins_of(shops.MAIN, admins[0]["id"])):
        return None
    return shops.MAIN, admins[0]["id"]


def _person_of(sid: int, uid: str) -> tuple:
    """(username, role) of a login."""
    conn = sqlite3.connect(f"file:{shops.db_path(sid)}?mode=ro", uri=True, timeout=15)  # a paused shop too
    try:
        r = conn.execute("SELECT username, role FROM users WHERE id = ?", (uid,)).fetchone()
    finally:
        conn.close()
    return tuple(r) if r else ("", "")


def _reset_target(login: str) -> tuple:
    """(email, shop, user id) a forgotten-password code goes to, for this login."""
    found = shops.find_login(login) or _owner_by_alert_email(login)
    if not found or not shops.exists(found[0]):
        raise HTTPException(status_code=404, detail="No account with this mobile number / email. Check it, or create a new account.")
    sid, uid = found
    if _person_of(sid, uid)[1] != "admin":
        raise HTTPException(status_code=400, detail=OWNER_SETS_PASSWORD)
    emails = [x for x in shops.logins_of(sid, uid) if "@" in x]
    if not emails and sid == shops.MAIN:
        with shops.use(shops.MAIN), open_db() as conn:  # the owner's shop: its admins get the code on the alert email
            st = _get_settings(conn, ["alert_email"])
            admin = conn.execute("SELECT 1 FROM users WHERE id = ? AND role = 'admin'", (uid,)).fetchone()
        first = shops.clean_email((st["alert_email"] or "").replace(";", ",").split(",")[0])
        if admin and first:
            emails = [first]
    if not emails:
        raise HTTPException(status_code=400, detail="No email is saved for this login. Ask your shop owner to set a new password (Settings → Team accounts).")
    return emails[0], sid, uid


@api_router.post("/auth/forgot/start")
def forgot_start(p: ForgotIn, request: Request):
    email, sid, uid = _reset_target(p.login)
    _code_limit(request)
    try:
        code = shops.new_code(email, "reset", {"shop": sid, "user": uid})
    except ValueError as e:
        raise HTTPException(status_code=429, detail=str(e))
    _send_code(email, f"Your Stockbook code: {code}",
               f"Your Stockbook username is:\n\n    {_person_of(sid, uid)[0]}\n\n"
               f"If you also forgot your password, use this code to set a new one:\n\n    {code}\n\n"
               f"It works for {shops.CODE_MINUTES} minutes. If you didn't ask for this, you can ignore this email — "
               f"your password stays the same.\n\n— Stockbook")
    return {"sent": True, "to": _mask_email(email)}


@api_router.post("/auth/forgot/verify")
def forgot_verify(p: ForgotDoneIn, request: Request, response: Response):
    if len(p.password) < 6:
        raise HTTPException(status_code=400, detail="The password needs at least 6 letters or numbers")
    email, sid, uid = _reset_target(p.login)
    try:
        d = shops.check_code(email, "reset", p.code)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if d.get("shop") != sid or d.get("user") != uid:
        raise HTTPException(status_code=400, detail="That code isn't right. Please ask for a new one.")
    stop = shops.problem(sid)
    if stop:
        raise HTTPException(status_code=403, detail=stop)
    with shops.use(sid):
        with open_db() as conn:
            if not set_user_password(conn, uid, p.password):  # signs them out everywhere else
                raise HTTPException(status_code=404, detail="No account with this mobile number / email.")
            user = row(conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone())
            log_activity(conn, user, "Changed password", f"{user['name']} (forgot password, email code)")
            if user["role"] == "admin" and sid == shops.MAIN:
                monitor_poke()
        return _login_reply(user, response, request)


# ---------- The shop owner's own details (Settings → Team accounts → Shop owner) ----------
# The owner's login is changed where it is: the same person (id), so the shop's data, settings and history stay.
# A new email is saved only after the code sent to it is typed, so a mistyped one can never lock the owner out.
class ShopOwnerIn(BaseModel):
    name: str
    mobile: str
    shop_name: str
    email: str
    username: str
    current_password: str
    new_password: str = ""  # empty = the password stays


class ShopOwnerCodeIn(BaseModel):
    code: str
    email: str


def _owner_details(conn: sqlite3.Connection, uid: str) -> dict:
    u = conn.execute("SELECT username, name FROM users WHERE id = ?", (uid,)).fetchone()
    mine = shops.contacts_of(shops.current()).get(uid, {})
    return {"name": u["name"], "username": u["username"], "mobile": mine.get("mobile", ""), "email": mine.get("email", ""),
            "shop_name": _get_settings(conn, ["shop_name"])["shop_name"]}


def _login_free(conn: sqlite3.Connection, value: str, uid: str) -> bool:
    """Nobody else, in any shop, logs in with this. (A left-over of a deleted login of this shop doesn't count.)"""
    if conn.execute("SELECT 1 FROM users WHERE username = ? AND id != ?", (value, uid)).fetchone():
        return False
    found = shops.find_login(value)
    if not found or found == (shops.current(), uid):
        return True
    if found[0] == shops.current() and not conn.execute("SELECT 1 FROM users WHERE id = ?", (found[1],)).fetchone():
        shops.remove_logins(*found)
        return True
    return False


def _check_logins_free(conn: sqlite3.Connection, uid: str, username: str, mobile: str, email: str = ""):
    for value, what in ((username, "username"), (mobile, "mobile number"), (email, "email")):
        if value and not _login_free(conn, value, uid):
            raise HTTPException(status_code=400, detail=f"Someone else already logs in with this {what}. Please use another one.")


def _save_owner(conn: sqlite3.Connection, admin: dict, d: dict, request: Request, response: Response) -> dict:
    uid, sid = admin["id"], getattr(request.state, "sid", None)
    _check_logins_free(conn, uid, d["username"], d["mobile"], d["email"])
    conn.execute("UPDATE users SET name = ?, username = ? WHERE id = ?", (d["name"], d["username"], uid))
    if d.get("password_hash"):
        conn.execute("UPDATE users SET password_hash = ?, must_change = 0, temp_until = NULL, password_set_at = ?, "
                     "token_version = token_version + 1 WHERE id = ?",
                     (d["password_hash"], datetime.now(timezone.utc).isoformat(), uid))
    _put_settings(conn, {"shop_name": d["shop_name"]})
    log_activity(conn, {**admin, "name": d["name"]}, "Changed the shop owner's details", d["name"])
    try:
        shops.set_logins(shops.current(), uid, [d["username"], d["mobile"], d["email"]])
    except ValueError:  # taken a moment ago: nothing is saved
        raise HTTPException(status_code=400, detail="Someone else just took this username, number or email. Please use another one.")
    shops.update(shops.current(), owner_name=d["name"], mobile=d["mobile"], email=d["email"])
    out = {"saved": True, "owner": {k: d[k] for k in ("name", "username", "mobile", "email", "shop_name")}}
    if d.get("password_hash"):  # other phones and computers are logged out; this one stays
        tv = conn.execute("SELECT token_version FROM users WHERE id = ?", (uid,)).fetchone()[0] or 0
        devices.end_user(shops.current(), uid, sid or "")
        if sid:
            devices.set_tv(sid, tv)
        out["token"] = create_access_token(uid, "admin", tv, sid)
        _set_login_cookie(response, out["token"])
    if shops.current() == shops.MAIN:
        monitor_poke()
    return out


@api_router.get("/shop-owner")
def shop_owner(admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    return _owner_details(conn, admin["id"])


@api_router.post("/shop-owner")
def change_shop_owner(p: ShopOwnerIn, request: Request, response: Response, admin: dict = Depends(require_admin),
                      conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Saves at once when the email is already theirs; otherwise a code goes to the new email first."""
    d = {"name": shops.clean_person(p.name), "mobile": shops.clean_mobile(p.mobile), "shop_name": shops.clean_shop_name(p.shop_name),
         "email": shops.clean_email(p.email), "username": shops.clean_username(p.username)}
    for key, wrong in (("name", BAD_PERSON), ("mobile", BAD_MOBILE), ("shop_name", BAD_SHOP), ("email", BAD_EMAIL),
                       ("username", BAD_USERNAME)):
        if not d[key]:
            raise HTTPException(status_code=400, detail=wrong)
    if p.new_password and len(p.new_password) < MIN_PASSWORD:
        raise HTTPException(status_code=400, detail=f"Password must be at least {MIN_PASSWORD} characters")
    _check_admin_password(request, admin, p.current_password, conn)
    _check_logins_free(conn, admin["id"], d["username"], d["mobile"], d["email"])
    if p.new_password:
        d["password_hash"] = hash_password(p.new_password)
    if d["email"] == _owner_details(conn, admin["id"])["email"]:
        return _save_owner(conn, admin, d, request, response)
    _code_limit(request)
    try:
        code = shops.new_code(d["email"], f"owner:{shops.current()}:{admin['id']}", d)
    except ValueError as e:
        raise HTTPException(status_code=429, detail=str(e))
    _send_code(d["email"], f"Your Stockbook code: {code}",
               f"Hello {d['name']},\n\nYour code to save this email for {d['shop_name']} on Stockbook is:\n\n    {code}\n\n"
               f"It works for {shops.CODE_MINUTES} minutes. If you didn't ask for this, you can ignore this email.\n\n— Stockbook")
    return {"saved": False, "to": d["email"]}


@api_router.post("/shop-owner/verify")
def verify_shop_owner(p: ShopOwnerCodeIn, request: Request, response: Response, admin: dict = Depends(require_admin),
                      conn: sqlite3.Connection = Depends(get_db, scope="function")):
    try:
        d = shops.check_code(p.email, f"owner:{shops.current()}:{admin['id']}", p.code)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _save_owner(conn, admin, d, request, response)


# ---------- All shops on this server (the server owner only) ----------
class ShopChange(BaseModel):
    action: str  # pause / resume / extend / plan / note
    days: int = 0
    plan: str = ""
    note: str = ""


def _shop_numbers(sid: int) -> dict:
    """A quick look inside one shop: people, medicines, items noted lately, size."""
    path = shops.db_path(sid)
    out = {"users": 0, "medicines": 0, "items_7d": 0, "last_item": None, "size": 0}
    if not path.is_file():
        return out
    out["size"] = path.stat().st_size + upkeep.dir_size(shops.photos_dir(sid))
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        out["users"] = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        out["medicines"] = conn.execute("SELECT COUNT(*) FROM medicines").fetchone()[0]
        week = (entry_times.shop_now() - timedelta(days=7)).strftime("%Y-%m-%d")
        out["items_7d"] = conn.execute("SELECT COUNT(*) FROM logs WHERE date >= ?", (week,)).fetchone()[0]
        out["last_item"] = conn.execute("SELECT MAX(date) FROM logs").fetchone()[0]
    except sqlite3.Error:
        pass
    finally:
        conn.close()
    return out


@api_router.get("/owner/shops")
def owner_shops(_: dict = Depends(require_owner)):
    found = []
    for s in shops.list_all():
        found.append({**s, **_shop_numbers(s["id"]), "main": s["id"] == shops.MAIN})
    return {"shops": found, "signup_open": _signup_open(), "trial_days": shops.TRIAL_DAYS}


class SignupOpenIn(BaseModel):
    open: bool


@api_router.put("/owner/signup")
def owner_signup_open(p: SignupOpenIn, admin: dict = Depends(require_owner), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    _put_settings(conn, {"signup_open": "1" if p.open else "0"})
    log_activity(conn, admin, "New shop sign-up", "open" if p.open else "closed")
    return {"open": p.open}


@api_router.put("/owner/shops/{sid}")
def owner_change_shop(sid: int, p: ShopChange, admin: dict = Depends(require_owner), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    s = shops.get(sid, fresh=True)
    if not s:
        raise HTTPException(status_code=404, detail="Shop not found")
    if sid == shops.MAIN:
        raise HTTPException(status_code=400, detail="This is your own shop")
    if s.get("deleted_at"):
        raise HTTPException(status_code=400, detail="This shop is deleted. Restore it first.")
    today = entry_times.shop_now().date()

    def _later(start: Optional[str], days: int) -> str:
        try:
            base = max(today, datetime.fromisoformat(start).date()) if start else today
        except ValueError:
            base = today
        return (base + timedelta(days=days)).isoformat()

    if p.action == "pause":
        shops.update(sid, status="paused")
        what = "paused"
    elif p.action == "resume":
        shops.update(sid, status="active" if (s["plan"] or s["paid_until"]) else "trial")
        what = "started again"
    elif p.action == "extend":
        days = max(1, min(p.days or 30, 3660))
        if s["status"] == "trial" or (s["status"] == "paused" and not (s["plan"] or s["paid_until"])):
            shops.update(sid, trial_ends=_later(s["trial_ends"], days))
        else:
            shops.update(sid, paid_until=_later(s["paid_until"], days))
        what = f"{days} more days"
    elif p.action == "plan":
        days = max(0, min(p.days, 3660))
        shops.update(sid, status="active", plan=p.plan.strip()[:40] or "Paid",
                     paid_until=_later(None, days) if days else "")
        what = f"plan {p.plan.strip() or 'Paid'}" + (f" for {days} days" if days else "")
    elif p.action == "note":
        shops.update(sid, note=p.note.strip()[:300])
        what = "note saved"
    else:
        raise HTTPException(status_code=400, detail="Unknown change")
    if admin.get("role") == "master":  # only in Master's own record, never in a shop's Activity
        master_log(admin, "Changed a shop", f"{s['name']}: {what}")
    else:
        log_activity(conn, admin, "Shop changed", f"{s['name']}: {what}")
    return {**shops.get(sid, fresh=True), "days_left": shops.days_left(shops.get(sid)), "problem": shops.problem(sid)}


# ---------- Stockbook Master: login and set-up ----------
class MasterSetupIn(BaseModel):
    username: str
    name: str = ""
    password: str


class MasterLoginIn(BaseModel):
    username: str
    password: str


class MasterPasswordIn(BaseModel):
    old_password: str
    new_password: str


def _master_reply(m: dict, request: Request, how: str = "", full: bool = True) -> dict:
    """Logs Master in on this device: a new session (listed in Master → Account → Logged-in devices)."""
    sid = devices.start(MASTER_SHOP_ID, _master_uid(m["id"]), m.get("token_version") or 0,
                        devices.clean_id(request.headers.get("X-Device-Id")), _device_label(request), _client_address(request))
    devices.login_event(MASTER_SHOP_ID, _master_uid(m["id"]), True, how, _device_label(request), _client_address(request))
    out = {"token": create_master_token(m, sid), "username": m["username"], "name": m["name"] or "Stockbook Master"}
    if full:  # a full login just now: the phone app may turn on its fingerprint without asking for everything again
        out["phone_ticket"] = _phone_question("ticket", m, MASTER_PHONE_TICKET_MINUTES * 60, sid=sid)
    return out


def _master_2step_ticket(m: dict) -> dict:
    """Password right, 2-step on: a short-lived ticket that only the 6-digit code can turn into a login."""
    t = jwt.encode({"sub": str(m["id"]), "type": "master-2step", "tv": m.get("token_version") or 0,
                    "jti": secrets.token_urlsafe(8),
                    "exp": datetime.now(timezone.utc) + timedelta(minutes=MASTER_2STEP_MINUTES)},
                   JWT_SECRET, algorithm=JWT_ALGORITHM)
    return {"two_step": True, "ticket": t, "minutes": MASTER_2STEP_MINUTES}


def _master_password_ok(m: dict, request: Request, how: str) -> dict:
    """After the right password: logged in, or (2-step on) asked for the code."""
    if master_auth.is_on(m["id"]):
        return _master_2step_ticket(m)
    return _master_reply(m, request, how)


def _two_step_check(request: Request, master_id: int, code: str) -> str:
    """A code from the authenticator app or a recovery code. Wrong codes count like wrong passwords,
    from each address and from everywhere together (so guessing from many places doesn't help)."""
    address = _client_address(request)
    key = f"2step:{master_id}"
    _login_check(address, key)
    _login_check("everywhere", key)
    how = master_auth.check(master_id, code, verify_password)
    if not how:
        _login_failed(address, key)
        _login_failed("everywhere", key)
        devices.login_event(MASTER_SHOP_ID, _master_uid(master_id), False, "wrong 2-step code",
                            _device_label(request), address)
        raise HTTPException(status_code=401, detail="That code is not right (or was already used). Try the newest code.")
    _login_ok(address, key)
    _login_ok("everywhere", key)
    if how == "recovery":
        master_log({"username": (shops.get_master(master_id) or {}).get("username", "")}, "Logged in with a recovery code")
    return how


@api_router.get("/master/setup")
def master_setup_state():
    return {"exists": shops.has_master()}


@api_router.post("/master/setup")
def master_setup(p: MasterSetupIn, request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Made once, by an admin of the owner's shop (shop 1). From then on the server and all shops
    are managed only from Stockbook Master."""
    user = get_current_user(request, conn)
    if shops.current() != shops.MAIN or user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Only the server owner can set up Stockbook Master")
    if shops.has_master():
        raise HTTPException(status_code=400, detail="Stockbook Master is already set up")
    username = p.username.strip()
    if not re.fullmatch(r"[A-Za-z0-9._@+-]{3,60}", username):
        raise HTTPException(status_code=400, detail="Choose a login name of 3 or more letters or numbers, without spaces")
    if len(p.password) < 8:
        raise HTTPException(status_code=400, detail="The Master password needs at least 8 letters or numbers")
    if any(verify_password(p.password, r["password_hash"]) for r in conn.execute(
            "SELECT password_hash FROM users WHERE id = ?", (user["id"],))):
        raise HTTPException(status_code=400, detail="Use a different password from your shop login")
    try:
        mid = shops.add_master(username, p.name.strip()[:60] or "Stockbook Master", hash_password(p.password))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    master_log({"username": username}, "Set up Stockbook Master")
    return _master_reply(shops.get_master(mid), request, "set up")


@api_router.post("/master/login")
def master_login(p: MasterLoginIn, request: Request):
    address = _client_address(request)
    key = "master:" + p.username.strip()
    _login_check(address, key)
    m = shops.master_by_username(p.username)
    if not m or not verify_password(p.password, m["password_hash"]):
        _login_failed(address, key)
        if m:
            devices.login_event(MASTER_SHOP_ID, _master_uid(m["id"]), False, "wrong password",
                                _device_label(request), address)
        raise HTTPException(status_code=401, detail="Wrong login name or password")
    _login_ok(address, key)
    return _master_password_ok(m, request, "password")


class MasterCodeIn(BaseModel):
    ticket: str
    code: str


@api_router.post("/master/login/code")
def master_login_code(p: MasterCodeIn, request: Request):
    """Second step: the 6-digit code from the authenticator app, or a recovery code."""
    try:
        t = jwt.decode(p.ticket, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        if t.get("type") != "master-2step":
            raise ValueError
        m = shops.get_master(int(t["sub"]))
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Please log in again (the 5 minutes for the code are over)")
    if not m or (t.get("tv") or 0) != (m.get("token_version") or 0) or not master_auth.is_on(m["id"]):
        raise HTTPException(status_code=401, detail="Please log in again")
    how = _two_step_check(request, m["id"], p.code)
    return _master_reply(m, request, "password + " + ("recovery code" if how == "recovery" else "app code"))


# ---------- Master's phone app: fingerprint / face instead of the password (after one full login) ----------
MASTER_PHONE_TICKET_MINUTES = 10  # after a full login, this long to say yes to "Use your fingerprint next time?"


def _phone_question(purpose: str, m: dict, seconds: int = master_phone.SECONDS, **about) -> str:
    """What the phone signs: good for one purpose, a short time, and once."""
    return jwt.encode({"type": "master-phone-" + purpose, "sub": str(m["id"]), "tv": m.get("token_version") or 0,
                       "jti": secrets.token_urlsafe(12), "exp": int(time.time()) + seconds, **about},
                      JWT_SECRET, algorithm=JWT_ALGORITHM)


def _phone_read(text: str, purpose: str) -> dict:
    """Our own question, still good; "master" is added. Otherwise 400."""
    try:
        t = jwt.decode(text or "", JWT_SECRET, algorithms=[JWT_ALGORITHM])
        m = shops.get_master(int(t["sub"])) if t.get("type") == "master-phone-" + purpose else None
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        m = None
    if not m or t.get("tv") != (m.get("token_version") or 0):
        raise HTTPException(status_code=400, detail="That took too long. Please try again.")
    return {**t, "master": m}


class PhoneStartIn(BaseModel):
    ticket: str = ""    # from a full login a moment ago, or ...
    password: str = ""  # ... the Master password and 2-step code again
    code: str = ""


class PhoneFinishIn(BaseModel):
    challenge: str
    signature: str
    public_key: str


class PhoneIdIn(BaseModel):
    phone_id: str


class PhoneProofIn(BaseModel):
    challenge: str
    signature: str


class PhoneApproveIn(BaseModel):
    phone_id: str
    commit: str


def _phone_proof(request: Request, p: PhoneProofIn, purpose: str) -> tuple:
    """The phone's signed answer: (the question, the phone). Wrong answers count like wrong passwords."""
    t = _phone_read(p.challenge, purpose)
    address, key = _client_address(request), f"phone:{t['master']['id']}"
    _login_check(address, key)
    phone = master_phone.get(t.get("phone"))
    if not phone or phone["master_id"] != t["master"]["id"]:
        raise HTTPException(status_code=403, detail="This phone needs a full login again")
    if not master_phone.signed(phone["public_key"], p.challenge, p.signature) or not master_phone.use_once(t["jti"], t["exp"]):
        _login_failed(address, key)
        devices.login_event(MASTER_SHOP_ID, _master_uid(phone["master_id"]), False, "wrong phone key", _device_label(request), address)
        raise HTTPException(status_code=400, detail="The fingerprint check didn't work. Try again or use the password.")
    _login_ok(address, key)
    return t, phone


@api_router.post("/master/phone/start")
def master_phone_start(p: PhoneStartIn, request: Request, m: dict = Depends(require_master)):
    """Turning it on, step 1. A login made with the fingerprint can't add a phone by itself."""
    if p.ticket:
        if _phone_read(p.ticket, "ticket").get("sid") != m["sid"]:
            raise HTTPException(status_code=400, detail="Please log in again")
    else:
        _master_big_step(request, m, p.password, p.code)
    return {"challenge": _phone_question("add", shops.get_master(_mid(m)), sid=m["sid"])}


@api_router.post("/master/phone/finish")
def master_phone_finish(p: PhoneFinishIn, request: Request, m: dict = Depends(require_master)):
    """Step 2: the phone's new public key, and proof that the fingerprint works with it."""
    t = _phone_read(p.challenge, "add")
    if t.get("sid") != m["sid"]:
        raise HTTPException(status_code=400, detail="Please log in again")
    if not master_phone.signed(p.public_key, p.challenge, p.signature) or not master_phone.use_once(t["jti"], t["exp"]):
        raise HTTPException(status_code=400, detail="The fingerprint check didn't work. Please try again.")
    label = _device_label(request)
    pid = master_phone.add(t["master"], devices.get(m["sid"]), label, p.public_key)
    master_log(m, "Turned on fingerprint unlock on a phone", label)
    return {"phone_id": pid}


@api_router.post("/master/phone/login/start")
def master_phone_login_start(p: PhoneIdIn):
    phone = master_phone.get(p.phone_id)
    if not phone:
        raise HTTPException(status_code=403, detail="This phone needs a full login again")
    return {"challenge": _phone_question("login", shops.get_master(phone["master_id"]), phone=phone["id"])}


@api_router.post("/master/phone/login")
def master_phone_login(p: PhoneProofIn, request: Request):
    t, phone = _phone_proof(request, p, "login")
    out = _master_reply(t["master"], request, "phone fingerprint or face", full=False)
    master_phone.used(phone["id"], jwt.decode(out["token"], JWT_SECRET, algorithms=[JWT_ALGORITHM])["sid"])
    return out


@api_router.post("/master/phone/approve/start")
def master_phone_approve_start(p: PhoneApproveIn, m: dict = Depends(require_master)):
    """Approving an update with the fingerprint: the question names the exact version and this login."""
    phone = master_phone.get(p.phone_id)
    if not phone or phone["master_id"] != _mid(m):
        raise HTTPException(status_code=403, detail="This phone needs a full login again")
    return {"challenge": _phone_question("approve", shops.get_master(_mid(m)), phone=phone["id"], sid=m["sid"],
                                         commit=p.commit.strip().lower())}


@api_router.post("/master/phone/{pid}/remove")
def master_phone_remove(pid: str, m: dict = Depends(require_master)):
    phone = master_phone.get(pid)
    if not phone or not master_phone.end(pid, _mid(m)):
        raise HTTPException(status_code=404, detail="Not found")
    master_log(m, "Turned off fingerprint unlock on a phone", phone["label"])
    return {"ok": True}


@api_router.get("/master/me")
def master_me(m: dict = Depends(require_master)):
    return {k: v for k, v in m.items() if k != "sid"}


# ---------- Master → Account → Security: 2-step login, logged-in devices, login history ----------
class MasterRecheckIn(BaseModel):
    password: str
    code: Optional[str] = None


class MasterCodeOnlyIn(BaseModel):
    code: str


def _mid(m: dict) -> int:
    return int(m["id"].split("-", 1)[1])


def _master_recheck(request: Request, m: dict, p: MasterRecheckIn, need_code: bool = True):
    """Big security changes: the Master password again, and (2-step on) a fresh code too."""
    _master_check_password(request, m, p.password)
    if need_code and master_auth.is_on(_mid(m)):
        _two_step_check(request, _mid(m), p.code or "")


def _security_checks(mid: int, logins: list) -> list:
    """Master's short security checklist: what is fine and what needs a look. No secrets in it."""
    out = []
    on = master_auth.is_on(mid)
    out.append({"ok": on, "text": "2-step login is on" if on else "Turn on 2-step login (below)"})
    failed = sum(1 for x in logins if not x.get("ok") and time.time() - devices._ts(x.get("at")) < 86400)
    out.append({"ok": failed == 0, "text": "No failed Master logins in the last 24 hours" if not failed
                else f"{failed} failed Master login tries in the last 24 hours"})
    by = {"failed": [], "missing": [], "old": [], "unverifiable": []}
    for sid in shops.all_ids():
        s = shops.get(sid) or {}
        if s.get("deleted_at"):
            continue
        st = backup.state(DATA_DIR if sid == shops.MAIN else shops.folder(sid))
        if st in by:
            by[st].append(s.get("name") or f"shop {sid}")

    def names(xs):
        return ", ".join(xs[:5]) + (" …" if len(xs) > 5 else "")
    if not any(by.values()):
        out.append({"ok": True, "text": "Every shop has a nightly backup from the last 36 hours (the file was found)"})
    if by["failed"]:
        out.append({"ok": False, "text": "Nightly backup failed: " + names(by["failed"])})
    if by["missing"]:
        out.append({"ok": False, "text": "No nightly backup yet: " + names(by["missing"])})
    if by["old"]:
        out.append({"ok": False, "text": "Last nightly backup is older than 36 hours: " + names(by["old"])})
    if by["unverifiable"]:
        out.append({"ok": None, "text": "Backup said done, but the file can't be checked here: " + names(by["unverifiable"])})
    unlocked, broken = [], []
    for sid in shops.all_ids():
        s = shops.get(sid) or {}
        if s.get("deleted_at"):
            continue
        try:
            with shops.care_for(sid), open_db() as conn:
                if _backup_lock_broken(conn):
                    broken.append(s.get("name") or f"shop {sid}")
                elif _backup_lock(conn) is None:
                    unlocked.append(s.get("name") or f"shop {sid}")
        except Exception:
            unlocked.append((s.get("name") or f"shop {sid}") + " (can't check)")
    out.append({"ok": True, "text": "Every shop locks its Gmail / downloaded backups with a backup password"} if not unlocked
               else {"ok": None, "text": "No backup password yet (backups not locked): " + names(unlocked)})
    if broken:
        out.append({"ok": False, "text": "Backup password must be set again (Gmail backups and downloads are stopped until then): " + names(broken)})
    off = _offsite_status()
    if not off:
        out.append({"ok": None, "text": "Off-site backup (outside this server) is not set up yet"})
    elif off.get("_state"):
        f = monitor.check_offsite(off)[1][0]
        out.append({"ok": False, "text": f["title"] + ": " + f["detail"]})
    else:
        name, found = monitor.check_offsite(off)
        out.append({"ok": False, "text": found[0]["title"] + ": " + found[0]["detail"]} if found
                   else {"ok": True, "text": "Off-site backup worked in the last 36 hours (" + (off.get("object") or "") + ")"})
    with shops.use(shops.MAIN), open_db() as conn:
        g = _get_settings(conn, ["gbackup_on", "gbackup_last_ok", "gbackup_error"])
    if g["gbackup_on"] != "1":
        out.append({"ok": None, "text": "Gmail backup of your shop is not set up"})
    else:
        try:
            ok = time.time() - datetime.fromisoformat(g["gbackup_last_ok"]).timestamp() < 36 * 3600
        except (TypeError, ValueError):
            ok = False
        if ok:
            out.append({"ok": True, "text": "Gmail backup of your shop worked in the last 36 hours"})
        elif g["gbackup_error"]:
            out.append({"ok": False, "text": "Gmail backup of your shop failed: " + g["gbackup_error"][:120]})
        else:
            out.append({"ok": False, "text": "Gmail backup of your shop has not worked in the last 36 hours"})
    with shops.use(shops.MAIN), open_db() as conn:
        mst = _get_settings(conn, MONITOR_KEYS)
    out.append(_search_speed_line())
    out.append(_health_check_line(mst))
    out.append(_alert_email_line(mst))
    return out


def _when(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%d %b %I:%M %p")
    except (TypeError, ValueError):
        return "never"


def _alert_email_line(st: dict) -> dict:
    """Master checklist: can the alert emails really be sent? (the one problem an email can't report)"""
    if not (st["alert_email"] and st["smtp_host"]):
        return {"ok": None, "text": "Alert emails are not set up (Server → Health & alerts, below)"}
    times = f"last sent {_when(st['monitor_email_at'])}, last checked {_when(st['alert_check_at'])}"
    checked = monitor._parse_time(st["alert_check_at"])
    if st["alert_check_ok"] == "0":
        return {"ok": False, "text": "ALERT EMAILS CAN'T BE SENT — the mail login check failed: "
                + (st["alert_check_error"] or "")[:120] + f" ({times}). If the login was refused, save the Gmail app "
                "password again (shop Settings → Team accounts → Gmail app password); if the mail server can't be reached, check the server's internet."}
    if st["monitor_email_error"]:
        return {"ok": False, "text": "Last alert email failed: " + st["monitor_email_error"][:120] + f" ({times})"}
    if checked and time.time() - checked > ALERT_LOGIN_STALE_HOURS * 3600:
        return {"ok": False, "text": f"Alert email login not checked for {int((time.time() - checked) // 3600)} hours: "
                f"the automatic health check may not be running ({times})"}
    if st["alert_check_ok"] != "1":
        return {"ok": None, "text": f"Alert emails are set up, not checked yet ({times})"}
    return {"ok": True, "text": f"Alert emails work ({times})"}


def _health_check_line(st: dict) -> dict:
    """Master checklist: is the automatic health check (which sends the alerts) itself running?"""
    if st["monitor_auto"] == "0":
        return {"ok": None, "text": "Automatic health check is turned off (Server → Health & alerts)"}
    last = monitor._parse_time(json.loads(st["monitor_last"] or "{}").get("checked_at"))
    if not last:
        return {"ok": None, "text": "Automatic health check has not run yet"}
    if time.time() - last > MONITOR_STALE_HOURS * 3600:
        return {"ok": False, "text": f"AUTOMATIC HEALTH CHECK IS NOT RUNNING: last run {_when(json.loads(st['monitor_last']).get('checked_at'))}"
                " — no alerts can be sent. Ask for help to restart the Stockbook service."}
    return {"ok": True, "text": f"Automatic health check is running (last run {_when(json.loads(st['monitor_last']).get('checked_at'))})"}


@api_router.get("/master/security")
def master_security(m: dict = Depends(require_master)):
    mid = _mid(m)
    uid = _master_uid(mid)
    with shops.accounts() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT id, label, ip, created_at, last_seen FROM sessions "
            "WHERE shop_id = ? AND user_id = ? AND ended_at IS NULL ORDER BY last_seen DESC", (MASTER_SHOP_ID, uid))]
    devs = [{"id": r["id"], "label": r["label"] or "Phone or computer", "ip": r["ip"], "since": r["created_at"],
             "last_seen": r["last_seen"], "this": r["id"] == m["sid"]}
            for r in rows if _master_session_ok(r["id"], mid)]
    logins = devices.login_history(MASTER_SHOP_ID, uid, 30)
    here = devices.get(m["sid"])
    phones = [{"id": x["id"], "label": x["label"] or "Phone", "since": x["created_at"], "last_used": x["last_used"],
               "this": master_phone.belongs(x, here)} for x in master_phone.of_master(mid)]
    return {"two_step": master_auth.status(mid), "devices": devs, "phones": phones, "logins": logins,
            "failed_24h": sum(1 for x in logins if not x.get("ok") and time.time() - devices._ts(x.get("at")) < 86400),
            "rules": {"hours": MASTER_HOURS, "idle_minutes": MASTER_IDLE_MINUTES},
            "steps": shops.master_log_list(10),
            "checks": _security_checks(mid, logins)}


@api_router.post("/master/2step/start")
def master_2step_start(p: MasterRecheckIn, request: Request, m: dict = Depends(require_master)):
    """Step 1 of turning 2-step on: a new secret for the authenticator app (QR code). Not on until confirmed."""
    _master_check_password(request, m, p.password)
    if master_auth.is_on(_mid(m)):
        raise HTTPException(status_code=400, detail="2-step login is already on")
    secret = master_auth.start_setup(_mid(m))
    return {"secret": secret, "uri": master_auth.uri(secret, m["username"])}


@api_router.post("/master/2step/confirm")
def master_2step_confirm(p: MasterCodeOnlyIn, request: Request, m: dict = Depends(require_master)):
    """Step 2: the code the app shows now. 2-step is then on; recovery codes are shown this once."""
    address = _client_address(request)
    key = f"2step:{_mid(m)}"
    _login_check(address, key)
    codes = master_auth.confirm_setup(_mid(m), p.code, hash_password)
    if not codes:
        _login_failed(address, key)
        raise HTTPException(status_code=400, detail="That code is not right. Check the phone's time and type the newest code.")
    # Logins made before with the password alone end now: from here on every login needs the code too
    devices.end_user(MASTER_SHOP_ID, _master_uid(_mid(m)), keep=m["sid"])
    master_phone.end_all(_mid(m), keep=devices.get(m["sid"]))
    master_log(m, "Turned on 2-step login", "other devices logged out")
    return {"recovery_codes": codes, "status": master_auth.status(_mid(m))}


@api_router.post("/master/2step/recovery-codes")
def master_2step_new_codes(p: MasterRecheckIn, request: Request, m: dict = Depends(require_master)):
    _master_recheck(request, m, p)
    if not master_auth.is_on(_mid(m)):
        raise HTTPException(status_code=400, detail="2-step login is off")
    codes = master_auth.new_recovery_codes(_mid(m), hash_password)
    master_log(m, "Made new recovery codes (the old ones stop working)")
    return {"recovery_codes": codes, "status": master_auth.status(_mid(m))}


@api_router.post("/master/2step/off")
def master_2step_off(p: MasterRecheckIn, request: Request, m: dict = Depends(require_master)):
    _master_recheck(request, m, p)
    master_auth.turn_off(_mid(m))
    master_log(m, "Turned off 2-step login")
    return master_auth.status(_mid(m))


@api_router.post("/master/devices/{sid}/logout")
def master_device_logout(sid: str, m: dict = Depends(require_master)):
    with shops.accounts() as c:
        r = c.execute("SELECT label FROM sessions WHERE id = ? AND shop_id = ? AND user_id = ?",
                      (sid, MASTER_SHOP_ID, _master_uid(_mid(m)))).fetchone()
    if not r:
        raise HTTPException(status_code=404, detail="Not found")
    master_phone.end_session(_mid(m), devices.get(sid))
    devices.end(sid, MASTER_SHOP_ID)
    master_log(m, "Logged Master out on a device", r["label"] or "")
    return {"ok": True}


@api_router.get("/master/activity")
def master_activity(_: dict = Depends(require_master)):
    """Master's own security record (2-step on/off, recovery codes, logouts, shop deletes). Read only."""
    return {"items": shops.master_log_list()}


@api_router.post("/master/devices/logout-others")
def master_logout_others(m: dict = Depends(require_master)):
    devices.end_user(MASTER_SHOP_ID, _master_uid(_mid(m)), keep=m["sid"])
    master_phone.end_all(_mid(m), keep=devices.get(m["sid"]))
    master_log(m, "Logged Master out on all other devices")
    return {"ok": True}


@api_router.post("/master/logout-everywhere")
def master_logout_everywhere(m: dict = Depends(require_master)):
    """Emergency: end every Master login, this one too (someone else may have the password)."""
    devices.end_user(MASTER_SHOP_ID, _master_uid(_mid(m)))
    master_phone.end_all(_mid(m))
    master_log(m, "Emergency: logged Master out everywhere")
    return {"ok": True}


@api_router.post("/master/logout")
def master_logout(m: dict = Depends(require_master)):
    master_phone.end_session(_mid(m), devices.get(m["sid"]))  # logged out by hand: a full login next time
    devices.end(m["sid"], MASTER_SHOP_ID)
    return {"ok": True}


@api_router.put("/master/password")
def master_password(p: MasterPasswordIn, request: Request, m: dict = Depends(require_master)):
    mid = int(m["id"].split("-", 1)[1])
    row_ = shops.get_master(mid)
    address = _client_address(request)
    key = "master:" + m["username"]
    _login_check(address, key)
    if not verify_password(p.old_password, row_["password_hash"]):
        _login_failed(address, key)
        raise HTTPException(status_code=400, detail="The old password is wrong")
    if len(p.new_password) < 8:
        raise HTTPException(status_code=400, detail="The new password needs at least 8 letters or numbers")
    shops.set_master_password(mid, hash_password(p.new_password))
    devices.end_user(MASTER_SHOP_ID, _master_uid(mid), keep=m["sid"])
    devices.set_tv(m["sid"], shops.get_master(mid)["token_version"])
    master_phone.keep_after_password(mid, row_.get("token_version") or 0, shops.get_master(mid)["token_version"], devices.get(m["sid"]))
    master_log(m, "Changed the Master password")
    new = shops.get_master(mid)  # this device stays logged in; others are signed out
    return {"token": create_master_token(new, m["sid"]), "username": new["username"], "name": new["name"] or "Stockbook Master"}


class MasterForgotIn(BaseModel):
    code: str
    password: str


def _master_email() -> str:
    """Master's forgotten-password code goes to the first health-alert email (set in Master)."""
    with shops.use(shops.MAIN), open_db() as conn:
        st = _get_settings(conn, ["alert_email"])
    first = shops.clean_email((st["alert_email"] or "").replace(";", ",").split(",")[0])
    if not first or not shops.has_master():
        raise HTTPException(status_code=400, detail="No email is saved for Stockbook Master. Ask for help on WhatsApp.")
    return first


@api_router.post("/master/forgot/start")
def master_forgot_start(request: Request):
    email = _master_email()
    _code_limit(request)
    try:
        code = shops.new_code(email, "master", {})
    except ValueError as e:
        raise HTTPException(status_code=429, detail=str(e))
    _send_code(email, f"Your Stockbook Master code: {code}",
               f"Your code to set a new Stockbook Master password is:\n\n    {code}\n\n"
               f"It works for {shops.CODE_MINUTES} minutes. If you didn't ask for this, someone may be trying to "
               f"get into Stockbook Master: your password stays the same.\n\n— Stockbook")
    return {"sent": True, "to": _mask_email(email)}


@api_router.post("/master/forgot/verify")
def master_forgot_verify(p: MasterForgotIn, request: Request):
    if len(p.password) < 8:
        raise HTTPException(status_code=400, detail="The Master password needs at least 8 letters or numbers")
    email = _master_email()
    try:
        shops.check_code(email, "master", p.code)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    with shops.accounts() as c:
        r = c.execute("SELECT id FROM masters ORDER BY id LIMIT 1").fetchone()
    shops.set_master_password(r["id"], hash_password(p.password))
    devices.end_user(MASTER_SHOP_ID, _master_uid(r["id"]))
    master_phone.end_all(r["id"])
    master_log({"username": shops.get_master(r["id"])["username"]}, "Set a new Master password with an email code")
    # A new password never skips the 2-step code: with 2-step on, the code is still asked
    return _master_password_ok(shops.get_master(r["id"]), request, "email code")


@api_router.get("/master/shops/{sid}/backup")
def master_shop_backup(sid: int, m: dict = Depends(require_master)):
    """Download one shop's full backup (.zip), even when the shop is paused."""
    s = shops.get(sid, fresh=True)
    if not s or not shops.db_path(sid).exists():
        raise HTTPException(status_code=404, detail="Shop not found")
    data = _full_backup_zip(shop_id=sid)
    master_log(m, "Downloaded a shop's backup", s["name"])
    safe = re.sub(r"[^A-Za-z0-9]+", "-", s["name"]).strip("-")[:40] or f"shop-{sid}"
    name = f"stockbook-{safe}-{entry_times.shop_now():%Y-%m-%d_%H%M}.zip"
    return Response(content=data, media_type="application/zip",
                    headers={"Content-Disposition": f"attachment; filename={name}"})


class MasterDeleteShopIn(BaseModel):
    password: str
    name: str = ""  # the shop's name, typed again (for delete)
    code: str = ""  # 2-step code, when Master has 2-step on


def _master_check_password(request: Request, m: dict, password: str):
    """Big steps (deleting a shop) need Master's password again."""
    mid = int(m["id"].split("-", 1)[1])
    row_ = shops.get_master(mid)
    address = _client_address(request)
    key = "master:" + m["username"]
    _login_check(address, key)
    if not row_ or not verify_password(password or "", row_["password_hash"]):
        _login_failed(address, key)
        raise HTTPException(status_code=400, detail="The Master password is wrong")


def _master_big_step(request: Request, m: dict, password: str, code: str):
    """Big steps: the Master password again, and a fresh 2-step code when 2-step is on."""
    _master_check_password(request, m, password)
    if master_auth.is_on(_mid(m)):
        _two_step_check(request, _mid(m), code or "")


def _other_shop(sid: int) -> dict:
    s = shops.get(sid, fresh=True)
    if not s:
        raise HTTPException(status_code=404, detail="Shop not found")
    if sid == shops.MAIN:
        raise HTTPException(status_code=400, detail="Your own shop can't be deleted")
    return s


def _squash(v: str) -> str:
    return re.sub(r"\s+", " ", (v or "").strip()).casefold()


@api_router.post("/master/shops/{sid}/delete")
def master_delete_shop(sid: int, p: MasterDeleteShopIn, request: Request, m: dict = Depends(require_master)):
    """Delete a shop: its logins stop at once; its data is kept 30 days (Restore), then removed."""
    s = _other_shop(sid)
    if s.get("deleted_at"):
        raise HTTPException(status_code=400, detail="This shop is already deleted")
    if _squash(p.name) != _squash(s["name"]):
        raise HTTPException(status_code=400, detail="Type the shop's name exactly as shown")
    _master_big_step(request, m, p.password, p.code)
    shops.delete(sid)
    _forget_index(shops.BASE / "shops" / str(sid))
    logger.info("Master deleted shop %s (%s)", sid, s["name"])
    master_log(m, "Deleted a shop (kept 30 days)", s["name"])
    return {"ok": True, "keep_days": shops.KEEP_DELETED_DAYS}


@api_router.post("/master/shops/{sid}/restore")
def master_restore_shop(sid: int, m: dict = Depends(require_master)):
    s = _other_shop(sid)
    if not s.get("deleted_at"):
        raise HTTPException(status_code=400, detail="This shop is not deleted")
    if not shops.folder(sid).is_dir():
        raise HTTPException(status_code=400, detail="This shop's data is gone; it can't be brought back")
    shops.restore(sid)
    logger.info("Master restored shop %s (%s)", sid, s["name"])
    master_log(m, "Brought back a deleted shop", s["name"])
    return {"ok": True}


@api_router.post("/master/shops/{sid}/delete-forever")
def master_purge_shop(sid: int, p: MasterDeleteShopIn, request: Request, m: dict = Depends(require_master)):
    """Remove an already deleted shop for good, now (its mobile/email can then sign up again)."""
    s = _other_shop(sid)
    if not s.get("deleted_at"):
        raise HTTPException(status_code=400, detail="Delete the shop first")
    _master_big_step(request, m, p.password, p.code)
    shops.purge(sid)
    _forget_index(shops.BASE / "shops" / str(sid))
    devices.forget_shop(sid)
    logger.info("Master removed shop %s (%s) for good", sid, s["name"])
    master_log(m, "Removed a shop for good", s["name"])
    return {"ok": True}


# ---------- Logged-in devices: see them, log one out, block it (devices.py) ----------
class DeviceBlockIn(BaseModel):
    device_id: str


class UserPasswordIn(BaseModel):
    password: str
    must_change: bool = False  # a shop owner chooses their own at the next login (staff never do)


def _devices_view(shop_id: int, this_sid: Optional[str] = None) -> dict:
    """Everyone in the shop with the phones / computers they are logged in on, and blocked devices."""
    with shops.use(shop_id):
        with open_db() as conn:
            users = rows(conn.execute("SELECT id, name, username, role, token_version FROM users "
                                      "ORDER BY role != 'admin', name COLLATE NOCASE"))
    tv = {u["id"]: u.pop("token_version") for u in users}
    by_user: dict = {}
    for d in devices.of_shop(shop_id, tv):
        d["this"] = bool(this_sid and d["id"] == this_sid)
        by_user.setdefault(d.pop("user_id"), []).append(d)
    for u in users:
        u["devices"] = by_user.get(u["id"], [])
    return {"users": users, "blocked": devices.blocked_of(shop_id)}


def _shop_user(shop_id: int, user_id: str) -> dict:
    with shops.use(shop_id):
        with open_db() as conn:
            u = row(conn.execute("SELECT id, name, role, token_version FROM users WHERE id = ?", (user_id,)).fetchone())
    if not u:
        raise HTTPException(status_code=404, detail="User not found")
    return u


def _session_user_name(shop_id: int, sid: str) -> str:
    s = devices.get(sid)
    if not s or s["shop_id"] != shop_id:
        raise HTTPException(status_code=404, detail="This login is not there any more")
    try:
        return _shop_user(shop_id, s["user_id"])["name"]
    except HTTPException:
        return ""


def _logout_everywhere(shop_id: int, user_id: str, actor: dict, keep: Optional[str] = None) -> int:
    """Log this person out on every phone and computer (keep: this device stays logged in). Returns the new
    token_version."""
    with shops.use(shop_id):
        with open_db() as conn:
            conn.execute("UPDATE users SET token_version = token_version + 1 WHERE id = ?", (user_id,))
            u = conn.execute("SELECT name, token_version FROM users WHERE id = ?", (user_id,)).fetchone()
            log_activity(conn, actor, "Logged out everywhere", u["name"] if u else "")
    devices.end_user(shop_id, user_id, keep or "")
    if keep:
        devices.set_tv(keep, u["token_version"])
    return u["token_version"] if u else 0


def _block_device(shop_id: int, sid: str, actor: dict) -> dict:
    name = _session_user_name(shop_id, sid)
    done = devices.block(shop_id, sid, name)
    if done is None:
        raise HTTPException(status_code=404, detail="This login is not there any more")
    with shops.use(shop_id):
        with open_db() as conn:
            log_activity(conn, actor, "Blocked a device", f"{done['label']} ({name})")
    return {"ok": True, "blocked": bool(done["device_id"])}


@api_router.get("/devices")
def my_shop_devices(request: Request, _: dict = Depends(require_admin)):
    return _devices_view(shops.current(), getattr(request.state, "sid", None))


@api_router.post("/devices/{sid}/logout")
def my_shop_device_logout(sid: str, request: Request, admin: dict = Depends(require_admin)):
    name = _session_user_name(shops.current(), sid)
    if sid == getattr(request.state, "sid", None):
        raise HTTPException(status_code=400, detail="This is the device you are using. Use Log out instead.")
    devices.end(sid, shops.current())
    with open_db() as conn:
        log_activity(conn, admin, "Logged out a device", name)
    return {"ok": True}


@api_router.post("/devices/{sid}/block")
def my_shop_device_block(sid: str, request: Request, admin: dict = Depends(require_admin)):
    if sid == getattr(request.state, "sid", None):
        raise HTTPException(status_code=400, detail="You can't block the device you are using")
    return _block_device(shops.current(), sid, admin)


@api_router.post("/devices/unblock")
def my_shop_device_unblock(p: DeviceBlockIn, admin: dict = Depends(require_admin)):
    if not devices.unblock(shops.current(), p.device_id):
        raise HTTPException(status_code=404, detail="This device is not blocked")
    with open_db() as conn:
        log_activity(conn, admin, "Unblocked a device", "")
    return {"ok": True}


@api_router.post("/users/{user_id}/logout-all")
def my_shop_user_logout_all(user_id: str, request: Request, response: Response, admin: dict = Depends(require_admin)):
    u = _shop_user(shops.current(), user_id)
    keep = getattr(request.state, "sid", None) if user_id == admin["id"] else None
    tv = _logout_everywhere(shops.current(), user_id, admin, keep)
    out = {"ok": True}
    if user_id == admin["id"]:  # yourself: this device stays logged in
        out["token"] = create_access_token(user_id, u["role"], tv, keep)
        _set_login_cookie(response, out["token"])
    return out


def _master_shop(shop_id: int) -> dict:
    s = shops.get(shop_id, fresh=True)
    if not s:
        raise HTTPException(status_code=404, detail="Shop not found")
    return s


@api_router.get("/master/shops/{shop_id}/devices")
def master_shop_devices(shop_id: int, _: dict = Depends(require_master)):
    with shops.care_for(shop_id):  # works on a paused shop too
        _master_shop(shop_id)
        return _devices_view(shop_id)


@api_router.post("/master/shops/{shop_id}/devices/{sid}/logout")
def master_device_logout(shop_id: int, sid: str, m: dict = Depends(require_master)):
    with shops.care_for(shop_id):  # works on a paused shop too
        _master_shop(shop_id)
        name = _session_user_name(shop_id, sid)
        devices.end(sid, shop_id)
        with shops.use(shop_id):
            with open_db() as conn:
                log_activity(conn, m, "Logged out a device", name)
        master_log(m, "Logged out a shop's device", f"{_master_shop(shop_id)['name']}: {name}")
        return {"ok": True}


@api_router.post("/master/shops/{shop_id}/devices/{sid}/block")
def master_device_block(shop_id: int, sid: str, m: dict = Depends(require_master)):
    with shops.care_for(shop_id):  # works on a paused shop too
        s = _master_shop(shop_id)
        out = _block_device(shop_id, sid, m)
        master_log(m, "Blocked a shop's device", s["name"])
        return out


@api_router.post("/master/shops/{shop_id}/devices/unblock")
def master_device_unblock(shop_id: int, p: DeviceBlockIn, m: dict = Depends(require_master)):
    with shops.care_for(shop_id):  # works on a paused shop too
        s = _master_shop(shop_id)
        if not devices.unblock(shop_id, p.device_id):
            raise HTTPException(status_code=404, detail="This device is not blocked")
        master_log(m, "Unblocked a shop's device", s["name"])
        return {"ok": True}


@api_router.post("/master/shops/{shop_id}/users/{user_id}/logout-all")
def master_user_logout_all(shop_id: int, user_id: str, m: dict = Depends(require_master)):
    with shops.care_for(shop_id):  # works on a paused shop too
        s = _master_shop(shop_id)
        _shop_user(shop_id, user_id)
        _logout_everywhere(shop_id, user_id, m)
        master_log(m, "Logged a shop login out everywhere", s["name"])
        return {"ok": True}


@api_router.post("/master/shops/{shop_id}/users/{user_id}/password")
def master_user_password(shop_id: int, user_id: str, p: UserPasswordIn, m: dict = Depends(require_master)):
    """A new password for someone in a shop: they are logged out everywhere and log in with the new one."""
    with shops.care_for(shop_id):  # works on a paused shop too
        _master_shop(shop_id)
        if len(p.password) < MIN_PASSWORD:
            raise HTTPException(status_code=400, detail=f"Password must be at least {MIN_PASSWORD} characters")
        with shops.use(shop_id):
            with open_db() as conn:
                if not set_user_password(conn, user_id, p.password, must_change=p.must_change):
                    raise HTTPException(status_code=404, detail="User not found")
                u = conn.execute("SELECT name, role FROM users WHERE id = ?", (user_id,)).fetchone()
                log_activity(conn, m, "Changed password", f"{u['name']} (by Stockbook)")
                master_log(m, "Set a shop login's password", f"{_master_shop(shop_id)['name']}: {u['name']}")
                if u["role"] == "admin" and shop_id == shops.MAIN:
                    monitor_poke()
        devices.end_user(shop_id, user_id)
        return {"ok": True}


# ---------- Users (Admin) ----------
# Nobody can see a password: only its hash is kept. Staff use the password the owner gives them; to help
# someone who forgot it, the owner sets a new one.
def _check_admin_password(request: Request, admin: dict, password: str, conn: sqlite3.Connection):
    """The owner types their own password again before changing someone else's login."""
    address = _client_address(request)
    key = f"recheck:{admin['id']}"
    _login_check(address, key)
    r = conn.execute("SELECT password_hash FROM users WHERE id = ?", (admin["id"],)).fetchone()
    if not r or not verify_password(password or "", r["password_hash"]):
        _login_failed(address, key)
        raise HTTPException(status_code=403, detail="Your own password is not right")
    _login_ok(address, key)


def _other_user(conn: sqlite3.Connection, user_id: str, admin: dict) -> dict:
    if user_id == admin["id"]:
        raise HTTPException(status_code=400, detail="For your own login use Change my password")
    u = row(conn.execute("SELECT id, name, username, role FROM users WHERE id = ?", (user_id,)).fetchone())
    if not u:
        raise HTTPException(status_code=404, detail="User not found")
    return u


@api_router.get("/users", response_model=List[UserOut])
def list_users(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    last = devices.last_logins(shops.current())
    contacts = shops.contacts_of(shops.current())
    now = datetime.now(timezone.utc).isoformat()
    out = []
    for u in rows(conn.execute(
            "SELECT id, username, name, role, created_at, must_change, temp_until, blocked_at, password_set_at "
            "FROM users ORDER BY name COLLATE NOCASE")):
        until = u.pop("temp_until")
        u["temp_until"] = until if until and u["must_change"] else None  # made before temporary passwords ended
        u["must_change"] = _must_change(u)
        u["temp_expired"] = bool(u["temp_until"] and u["temp_until"] < now)
        u["blocked"] = bool(u.pop("blocked_at"))
        u["last_login"] = last.get(u["id"])
        u.update(contacts.get(u["id"], {}))
        out.append(u)
    return out


@api_router.post("/users", response_model=UserOut)
def create_user(payload: UserCreate, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    username, mobile = payload.username.strip(), ""
    if payload.mobile is not None:  # the form with a box each: number, username and password, nothing mixed
        mobile, username = shops.clean_mobile(payload.mobile), shops.clean_username(username)
        if not mobile:
            raise HTTPException(status_code=400, detail=BAD_MOBILE)
        if not username:
            raise HTTPException(status_code=400, detail=BAD_USERNAME)
        if payload.role not in ("employee", "desk"):
            raise HTTPException(status_code=400, detail="Invalid role")
        payload.name = payload.name.strip() or username  # entries show the username
        _check_logins_free(conn, "", username, mobile)
    if not username or not payload.name.strip() or not payload.password:
        raise HTTPException(status_code=400, detail="Name, username and password are required")
    if len(payload.password) < MIN_PASSWORD:
        raise HTTPException(status_code=400, detail=f"Password must be at least {MIN_PASSWORD} characters")
    if payload.role not in ("admin", "employee", "desk"):
        raise HTTPException(status_code=400, detail="Invalid role")
    username = shops.login_key(username)  # "+91 98765 43210" -> "9876543210"
    if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        raise HTTPException(status_code=400, detail="Username already exists")
    taken = shops.find_login(username)
    if taken and (taken[0] != shops.current()
                  or conn.execute("SELECT 1 FROM users WHERE id = ?", (taken[1],)).fetchone()):
        raise HTTPException(status_code=400, detail="Someone else already logs in with this. Use the person's own mobile number.")
    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "id": new_id(),
        "username": username,
        "name": payload.name.strip(),
        "role": payload.role,
        "created_at": now,
    }
    conn.execute(
        "INSERT INTO users (id, username, name, role, password_hash, password_set_at, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (doc["id"], doc["username"], doc["name"], doc["role"], hash_password(payload.password), now, doc["created_at"]),
    )
    if mobile:
        try:
            shops.set_logins(shops.current(), doc["id"], [username, mobile])
        except ValueError:
            raise HTTPException(status_code=400, detail="Someone else just took this username or number. Please use another one.")
        doc["mobile"] = mobile
    else:
        shops.add_login(username, shops.current(), doc["id"], replace=True)
    log_activity(conn, admin, "Added user", f"{doc['name']} ({doc['username']}, {doc['role']})")
    if doc["role"] == "admin":
        monitor_poke()
    return doc


@api_router.post("/users/{user_id}/reset-password")
def reset_user_password(user_id: str, p: UserResetIn, request: Request, admin: dict = Depends(require_admin),
                        conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The owner sets a new password for someone, who then logs in with exactly that one. They are logged out everywhere; entries waiting on their phone stay theirs and are sent after they
    log in again."""
    _check_admin_password(request, admin, p.admin_password, conn)
    u = _other_user(conn, user_id, admin)
    if len(p.new_password or "") < MIN_PASSWORD:
        raise HTTPException(status_code=400, detail=f"Type a new password with at least {MIN_PASSWORD} characters")
    set_user_password(conn, user_id, p.new_password)
    devices.end_user(shops.current(), user_id)
    log_activity(conn, admin, "Reset password", f"{u['name']} — new password set")
    if u["role"] == "admin":
        monitor_poke()
    return {"ok": True}


@api_router.post("/auth/password")
def change_my_password(p: MyPasswordIn, request: Request, response: Response, user: dict = Depends(get_current_user),
                       conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The shop owner changes their own password. Other devices are logged out; this one stays logged in."""
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail=OWNER_SETS_PASSWORD)
    address = _client_address(request)
    key = f"recheck:{user['id']}"
    _login_check(address, key)
    r = conn.execute("SELECT password_hash, role FROM users WHERE id = ?", (user["id"],)).fetchone()
    if not verify_password(p.current_password or "", r["password_hash"]):
        _login_failed(address, key)
        raise HTTPException(status_code=403, detail="Your current password is not right")
    _login_ok(address, key)
    if len(p.new_password) < MIN_PASSWORD:
        raise HTTPException(status_code=400, detail=f"Password must be at least {MIN_PASSWORD} characters")
    if p.new_password == p.current_password:
        raise HTTPException(status_code=400, detail="Please choose a password different from the old one")
    set_user_password(conn, user["id"], p.new_password)
    tv = conn.execute("SELECT token_version FROM users WHERE id = ?", (user["id"],)).fetchone()[0] or 0
    sid = getattr(request.state, "sid", None)
    devices.end_user(shops.current(), user["id"], sid or "")
    if sid:
        devices.set_tv(sid, tv)
    log_activity(conn, user, "Changed own password", user["name"])
    if r["role"] == "admin":
        monitor_poke()
    token = create_access_token(user["id"], r["role"], tv, sid)
    _set_login_cookie(response, token)
    return {"ok": True, "token": token}


@api_router.put("/users/{user_id}/password")
def reset_password(user_id: str, payload: PasswordReset, request: Request, response: Response,
                   admin: dict = Depends(require_admin),
                   conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Older app screens: a new password for someone, now only with the owner's own password typed again."""
    if user_id == admin["id"]:
        return change_my_password(MyPasswordIn(current_password=payload.admin_password or "", new_password=payload.password),
                                  request, response, admin, conn)
    return reset_user_password(user_id, UserResetIn(admin_password=payload.admin_password or "",
                                                    new_password=payload.password),
                               request, admin, conn)


@api_router.post("/users/{user_id}/block")
def block_user(user_id: str, p: AdminRecheckIn, request: Request, admin: dict = Depends(require_admin),
               conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The login can't be used (on any device) until unblocked. Its entries and history stay."""
    _check_admin_password(request, admin, p.admin_password, conn)
    u = _other_user(conn, user_id, admin)
    conn.execute("UPDATE users SET blocked_at = ?, token_version = token_version + 1 WHERE id = ?",
                 (datetime.now(timezone.utc).isoformat(), user_id))
    devices.end_user(shops.current(), user_id)
    log_activity(conn, admin, "Blocked login", u["name"])
    return {"ok": True}


@api_router.post("/users/{user_id}/unblock")
def unblock_user(user_id: str, request: Request, admin: dict = Depends(require_admin),
                 conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Unblocks the login and clears the wait after too many wrong passwords."""
    u = _other_user(conn, user_id, admin)
    conn.execute("UPDATE users SET blocked_at = NULL WHERE id = ?", (user_id,))
    with _login_lock:
        for k in [k for k in _login_failures if k[1] == (u["username"] or "").lower()]:
            _login_failures.pop(k, None)
    log_activity(conn, admin, "Unblocked login", u["name"])
    return {"ok": True}


@api_router.get("/users/{user_id}/history")
def user_history(user_id: str, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Logins (right and wrong passwords) and password changes of one person. Never shows a password."""
    u = row(conn.execute("SELECT id, name FROM users WHERE id = ?", (user_id,)).fetchone())
    if not u:
        raise HTTPException(status_code=404, detail="User not found")
    pw = rows(conn.execute(
        f"SELECT at, {_activity_col('user_name')} AS by_name, action, {_activity_col('details')} AS details FROM activity WHERE action IN "
        "('Reset password', 'Changed password', 'Changed own password', 'Blocked login', 'Unblocked login', "
        "'Logged out everywhere') AND (details = ? OR details LIKE ?) ORDER BY id DESC LIMIT 50",
        (u["name"], u["name"] + " %")))
    return {"logins": devices.login_history(shops.current(), user_id), "password_changes": pw}


@api_router.delete("/users/{user_id}")
def delete_user(user_id: str, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    if user_id == admin["id"]:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")
    who = conn.execute("SELECT name, username FROM users WHERE id = ?", (user_id,)).fetchone()
    cur = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="User not found")
    shops.remove_logins(shops.current(), user_id)
    log_activity(conn, admin, "Deleted user", f"{who['name']} ({who['username']})")
    return {"ok": True}


# ---------- Suppliers ----------
@api_router.get("/suppliers", response_model=List[SupplierOut])
def list_suppliers(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    found = conn.execute("SELECT id, name, phone, deals_in FROM suppliers").fetchall()
    return [_supplier_out(r) for r in sorted(found, key=lambda r: natural_key(r["name"]))]


def _link_supplier(conn: sqlite3.Connection, medicine_id: Optional[str], supplier_id: Optional[str]):
    if medicine_id and supplier_id:
        conn.execute(
            "INSERT OR IGNORE INTO medicine_suppliers (medicine_id, supplier_id) VALUES (?, ?)",
            (medicine_id, supplier_id),
        )


def _alias_key(name: str) -> str:
    return " ".join((name or "").split()).lower()


def _aliased_supplier(conn: sqlite3.Connection, name: str) -> Optional[str]:
    """The supplier that used to be called this (renamed or merged), if it still exists."""
    row = conn.execute("SELECT a.supplier_id FROM supplier_aliases a JOIN suppliers s ON s.id = a.supplier_id "
                       "WHERE a.name_key = ?", (_alias_key(name),)).fetchone()
    return row["supplier_id"] if row else None


def _remember_old_name(conn: sqlite3.Connection, old_name: str, supplier_id: str):
    conn.execute("INSERT OR REPLACE INTO supplier_aliases (name_key, supplier_id) VALUES (?, ?)", (_alias_key(old_name), supplier_id))


def _known_supplier(conn: sqlite3.Connection, name: str) -> Optional[str]:
    """The supplier with exactly this name, or one that was called this before (renamed or merged)."""
    name = " ".join((name or "").split())
    if not name:
        return None
    existing = conn.execute("SELECT id FROM suppliers WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
    return existing["id"] if existing else _aliased_supplier(conn, name)  # e.g. a Tally bill still using the old name


def _get_or_create_supplier(conn: sqlite3.Connection, name: str) -> Optional[str]:
    name = " ".join((name or "").split())
    if not name:
        return None
    known = _known_supplier(conn, name)
    if known:
        return known
    sid = new_id()
    conn.execute("INSERT INTO suppliers (id, name) VALUES (?, ?)", (sid, name))
    return sid


@api_router.post("/suppliers", response_model=SupplierOut)
def create_supplier(payload: SupplierIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name required")
    sid = _get_or_create_supplier(conn, name)
    if payload.phone is not None:
        conn.execute("UPDATE suppliers SET phone = ? WHERE id = ?", (_clean_phone(payload.phone), sid))
    if payload.deals_in is not None:
        conn.execute("UPDATE suppliers SET deals_in = ? WHERE id = ?", (_deals_text(payload.deals_in), sid))
    log_activity(conn, admin, "Added supplier", name)
    return _supplier_out(conn.execute("SELECT id, name, phone, deals_in FROM suppliers WHERE id = ?", (sid,)).fetchone())


def _clean_phone(phone: str) -> str:
    """Digits only, with India's 91 in front of a 10-digit mobile number (for WhatsApp links)."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        digits = "91" + digits
    return digits


def _deals_list(text: Optional[str]) -> List[str]:
    return [x for x in (text or "").split(",") if x]


@api_router.put("/suppliers/{supplier_id}", response_model=SupplierOut)
def update_supplier(supplier_id: str, payload: SupplierUpdate, admin: dict = Depends(require_admin), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    cur = conn.execute("SELECT id, name, phone, deals_in FROM suppliers WHERE id = ?", (supplier_id,)).fetchone()
    if not cur:
        raise HTTPException(status_code=404, detail="Supplier not found")
    new = {}
    if payload.name is not None:
        new["name"] = " ".join(payload.name.split())
    if payload.phone is not None:
        new["phone"] = _clean_phone(payload.phone)
    if payload.deals_in is not None:
        new["deals_in"] = _deals_list(_deals_text(payload.deals_in))
    now = {**dict(cur), "deals_in": _deals_list(cur["deals_in"])}
    new = conflicts.combine(conn, log_activity, admin, saw, cur["name"], now, new, {"name": "Name", "phone": "Phone", "deals_in": "Deals in"})
    name = new.get("name", cur["name"])
    if not name:
        raise HTTPException(status_code=400, detail="Name required")
    clash = conn.execute("SELECT 1 FROM suppliers WHERE name = ? COLLATE NOCASE AND id != ?", (name, supplier_id)).fetchone()
    if clash:
        raise HTTPException(status_code=400, detail="Another supplier already has this name. Use Merge instead.")
    phone = new.get("phone", cur["phone"])
    deals = _deals_text(new["deals_in"]) if "deals_in" in new else cur["deals_in"]
    conn.execute("UPDATE suppliers SET name = ?, phone = ?, deals_in = ? WHERE id = ?", (name, phone, deals, supplier_id))
    if name != cur["name"]:
        # Renamed: the old name still finds this supplier (Tally bills keep using it), and the
        # return lists / unsorted items show the new name.
        if _alias_key(name) != _alias_key(cur["name"]):
            _remember_old_name(conn, cur["name"], supplier_id)
        conn.execute("DELETE FROM supplier_aliases WHERE name_key = ?", (_alias_key(name),))
        conn.execute("UPDATE returns SET supplier_name = ? WHERE supplier_id = ?", (name, supplier_id))
        conn.execute("UPDATE return_pool SET supplier_name = ? WHERE supplier_id = ?", (name, supplier_id))
    if deals != cur["deals_in"]:
        _fit_supplier_items(conn, supplier_id)
    log_activity(conn, admin, "Changed supplier", f"{cur['name']}" + (f" → {name}" if name != cur["name"] else "")
                 + (f", phone {phone}" if phone != cur["phone"] else "")
                 + (f", deals in {deals.replace(',', ', ') or 'nothing set'}" if deals != cur["deals_in"] else ""))
    return _supplier_out({"id": supplier_id, "name": name, "phone": phone, "deals_in": deals})


@api_router.delete("/suppliers/{supplier_id}")
def delete_supplier(supplier_id: str, admin: dict = Depends(require_admin), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    who = conn.execute("SELECT name, phone FROM suppliers WHERE id = ?", (supplier_id,)).fetchone()
    if who:
        conflicts.still_same(conn, log_activity, admin, saw, who["name"], dict(who), {"name": "Name", "phone": "Phone"})
    cur = conn.execute("DELETE FROM suppliers WHERE id = ?", (supplier_id,))
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Supplier not found")
    conn.execute("UPDATE medicines SET default_supplier_id = NULL WHERE default_supplier_id = ?", (supplier_id,))
    conn.execute("DELETE FROM medicine_suppliers WHERE supplier_id = ?", (supplier_id,))
    # Take the supplier out of every item's lists; items left in no list become Unassigned.
    affected = [r["log_id"] for r in conn.execute("SELECT log_id FROM log_suppliers WHERE supplier_id = ?", (supplier_id,))]
    for log_id in affected:
        _set_log_suppliers(conn, log_id, [s for s in _log_supplier_ids(conn, log_id) if s != supplier_id])
    conn.execute("UPDATE logs SET supplier_id = NULL, status = 'unassigned' WHERE supplier_id = ?", (supplier_id,))
    conn.execute("DELETE FROM supplier_aliases WHERE supplier_id = ?", (supplier_id,))
    log_activity(conn, admin, "Deleted supplier", who["name"] if who else "")
    return {"ok": True}


@api_router.post("/suppliers/{supplier_id}/merge")
def merge_supplier(supplier_id: str, payload: SupplierMerge, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Merge two suppliers that are really the same (e.g. an old and a '(NEW)' Tally ledger).
    Everything under supplier_id moves to into_id, then supplier_id is deleted."""
    keep = payload.into_id
    if keep == supplier_id:
        raise HTTPException(status_code=400, detail="Choose two different suppliers")
    names = {r["id"]: r["name"] for r in conn.execute(
        "SELECT id, name FROM suppliers WHERE id IN (?, ?)", (supplier_id, keep))}
    if supplier_id not in names or keep not in names:
        raise HTTPException(status_code=404, detail="Supplier not found")

    moved_medicines = conn.execute(
        "UPDATE medicines SET default_supplier_id = ? WHERE default_supplier_id = ?", (keep, supplier_id)).rowcount
    # Medicine links: combine bill counts where a medicine was linked to both
    for r in rows(conn.execute("SELECT medicine_id, bills, last_date FROM medicine_suppliers WHERE supplier_id = ?", (supplier_id,))):
        if conn.execute("SELECT 1 FROM medicine_suppliers WHERE medicine_id = ? AND supplier_id = ?", (r["medicine_id"], keep)).fetchone():
            conn.execute(
                "UPDATE medicine_suppliers SET bills = bills + ?, last_date = MAX(last_date, ?) WHERE medicine_id = ? AND supplier_id = ?",
                (r["bills"], r["last_date"], r["medicine_id"], keep))
        else:
            conn.execute("INSERT INTO medicine_suppliers (medicine_id, supplier_id, bills, last_date) VALUES (?, ?, ?, ?)",
                         (r["medicine_id"], keep, r["bills"], r["last_date"]))
    conn.execute("DELETE FROM medicine_suppliers WHERE supplier_id = ?", (supplier_id,))
    # Noted items: the merged supplier's list becomes the kept one's (no duplicates)
    conn.execute("UPDATE logs SET ordered_supplier_id = ? WHERE ordered_supplier_id = ?", (keep, supplier_id))
    log_ids = [r["log_id"] for r in conn.execute("SELECT log_id FROM log_suppliers WHERE supplier_id = ?", (supplier_id,))]
    for log_id in log_ids:
        _set_log_suppliers(conn, log_id, [keep if s == supplier_id else s for s in _log_supplier_ids(conn, log_id)])
    # The kept supplier deals in the sections of both
    deals = [r["deals_in"] for r in conn.execute("SELECT deals_in FROM suppliers WHERE id IN (?, ?)", (supplier_id, keep))]
    conn.execute("UPDATE suppliers SET deals_in = ? WHERE id = ?", (_deals_text(",".join(deals).split(",")), keep))
    _fit_supplier_items(conn, keep)
    conn.execute("DELETE FROM suppliers WHERE id = ?", (supplier_id,))
    # Its name (and its old names) now find the kept supplier, so Tally doesn't add it again
    conn.execute("UPDATE supplier_aliases SET supplier_id = ? WHERE supplier_id = ?", (keep, supplier_id))
    _remember_old_name(conn, names[supplier_id], keep)
    log_activity(conn, admin, "Merged suppliers", f"{names[supplier_id]} → {names[keep]}")
    return {"kept": names[keep], "removed": names[supplier_id], "medicines_moved": moved_medicines, "items_moved": len(log_ids)}


# ---------- Medicines ----------
MEDICINE_SELECT = """
SELECT m.id, m.name, {form} m.company, m.default_supplier_id, s.name AS default_supplier_name, m.pack, m.mrp, m.salt, m.h1,
       (SELECT COUNT(*) FROM medicine_mrps h WHERE h.medicine_id = m.id) AS mrp_count
FROM medicines m LEFT JOIN suppliers s ON s.id = m.default_supplier_id
"""


def _medicine_select(conn: sqlite3.Connection) -> str:
    return MEDICINE_SELECT.replace("{form}", "m.title, m.form," if med_form.ready(conn) else "NULL AS title, NULL AS form,")


def _supplier_links(conn: sqlite3.Connection, medicine_ids: List[str]) -> dict:
    """medicine_id -> [{id, name}] of every linked supplier, most-bought first."""
    out = {}
    ids = list({i for i in medicine_ids if i})
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        q = ("SELECT ms.medicine_id, s.id, s.name FROM medicine_suppliers ms "
             "JOIN suppliers s ON s.id = ms.supplier_id "
             f"WHERE ms.medicine_id IN ({','.join('?' * len(chunk))}) "
             "ORDER BY ms.bills DESC, ms.last_date DESC, s.name COLLATE NOCASE")
        for r in conn.execute(q, chunk):
            out.setdefault(r["medicine_id"], []).append({"id": r["id"], "name": r["name"]})
    return out


def _with_other_suppliers(conn: sqlite3.Connection, meds: List[dict]) -> List[dict]:
    links = _supplier_links(conn, [m["id"] for m in meds])
    for m in meds:
        others = [s for s in links.get(m["id"], []) if s["id"] != m.get("default_supplier_id")]
        m["other_suppliers"] = [s["name"] for s in others]
        m["other_supplier_ids"] = [s["id"] for s in others]
    return meds


def _set_other_suppliers(conn: sqlite3.Connection, medicine_id: str, default_id: Optional[str], other_ids: List[str]):
    """Make the medicine's supplier links exactly: the default + these "also from" suppliers."""
    known = {r[0] for r in conn.execute("SELECT id FROM suppliers")}
    bad = [i for i in other_ids if i not in known]
    if bad:
        raise HTTPException(status_code=400, detail="Supplier not found")
    keep = list(dict.fromkeys([i for i in [default_id] + list(other_ids) if i]))
    marks = ",".join("?" * len(keep))
    if keep:
        conn.execute(f"DELETE FROM medicine_suppliers WHERE medicine_id = ? AND supplier_id NOT IN ({marks})", [medicine_id] + keep)
    else:
        conn.execute("DELETE FROM medicine_suppliers WHERE medicine_id = ?", (medicine_id,))
    for sid in keep:
        _link_supplier(conn, medicine_id, sid)


def _board_logs_of(conn: sqlite3.Connection, medicine_ids: List[str]) -> List[str]:
    """Items of these medicines on today's board (or later) that aren't ordered yet."""
    out = []
    for mid in medicine_ids:
        name = conn.execute("SELECT name FROM medicines WHERE id = ?", (mid,)).fetchone()
        out += [r[0] for r in conn.execute(
            "SELECT id FROM logs WHERE date >= ? AND ordered_supplier_id IS NULL "
            "AND (medicine_id = ? OR (medicine_id IS NULL AND medicine_name = ? COLLATE NOCASE))",
            (today_str(), mid, name["name"] if name else ""))]
    return list(dict.fromkeys(out))


def _medicine_links(conn: sqlite3.Connection, mid: str) -> set:
    d = conn.execute("SELECT default_supplier_id FROM medicines WHERE id = ?", (mid,)).fetchone()
    return {r[0] for r in conn.execute("SELECT supplier_id FROM medicine_suppliers WHERE medicine_id = ?", (mid,))} | (
        {d[0]} if d and d[0] else set())


def _board_follows_medicine(conn: sqlite3.Connection, mid: str, old_default: Optional[str], old_links: set) -> int:
    """The medicine's suppliers were changed in the Medicine Database: its items on today's board follow at once.
    An item in the old default supplier's list moves to the new default; it leaves the lists of suppliers taken off
    the medicine ("Also from" ✕); an item in no list gets the new default. Ordered items stay as they are.
    Returns how many items moved."""
    new_default = conn.execute("SELECT default_supplier_id FROM medicines WHERE id = ?", (mid,)).fetchone()[0]
    drop = old_links - _medicine_links(conn, mid)
    if old_default and old_default != new_default:
        drop.add(old_default)
    moved = 0
    for lid in _board_logs_of(conn, [mid]):
        conn.execute("UPDATE logs SET medicine_id = ? WHERE id = ? AND medicine_id IS NULL", (mid, lid))
        have = [r[0] for r in conn.execute("SELECT supplier_id FROM log_suppliers WHERE log_id = ? ORDER BY position", (lid,))]
        keep = [x for x in have if x not in drop]
        if new_default and new_default not in keep and (len(keep) < len(have) or not keep):
            at = have.index(old_default) if old_default in have else 0
            keep.insert(min(at, len(keep)), new_default)
        if keep != have:
            _set_log_suppliers(conn, lid, keep)
            moved += 1
    return moved


def _get_medicine(conn: sqlite3.Connection, medicine_id: str) -> Optional[dict]:
    m = row(conn.execute(_medicine_select(conn) + " WHERE m.id = ?", (medicine_id,)).fetchone())
    return _with_other_suppliers(conn, [m])[0] if m else None


def _medicine_where(q: Optional[str], show: Optional[str], forms: bool = False) -> tuple:
    """WHERE clause for the medicine list: search text and All / Unassigned / With supplier."""
    parts, params = [], []
    if q and search_words(q):
        by_name, p1 = smart_match("m.name || ' ' || COALESCE(m.title, '') || ' ' || COALESCE(m.form, '')" if forms else "m.name", q)
        by_company, p2 = smart_match("m.company", q)
        parts.append(f"(({by_name}) OR ({by_company}))")
        params += p1 + p2
    elif q and q.strip():
        pat = like_pattern(q)
        parts.append("(m.name LIKE ? ESCAPE '\\' OR m.company LIKE ? ESCAPE '\\')")
        params += [pat, pat]
    if show == "unassigned":
        parts.append("m.default_supplier_id IS NULL")
    elif show == "assigned":
        parts.append("m.default_supplier_id IS NOT NULL")
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


@api_router.get("/medicines", response_model=List[MedicineOut])
def list_medicines(response: Response, q: Optional[str] = None, show: Optional[str] = None, limit: int = 500, offset: int = 0,
                   _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    where, params = _medicine_where(q, show, med_form.ready(conn))
    total = conn.execute("SELECT COUNT(*) FROM medicines m" + where, params).fetchone()[0]
    response.headers["X-Total-Count"] = str(total)
    sql = _medicine_select(conn) + where + " ORDER BY m.name COLLATE NOCASE LIMIT ? OFFSET ?"
    return _with_other_suppliers(conn, rows(conn.execute(sql, params + [max(1, min(limit, 20000)), max(0, offset)])))


@api_router.get("/medicines/counts")
def medicine_counts(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    r = conn.execute("SELECT COUNT(*), SUM(default_supplier_id IS NULL) FROM medicines").fetchone()
    return {"total": r[0] or 0, "unassigned": r[1] or 0, "assigned": (r[0] or 0) - (r[1] or 0)}


class MedicineSelection(BaseModel):
    """Either a list of ids, or every medicine matching a search/filter (Select all)."""
    ids: List[str] = []
    all_matching: bool = False
    q: Optional[str] = None
    show: Optional[str] = None
    supplier_id: Optional[str] = None  # for bulk supplier change


def _selected_ids(conn: sqlite3.Connection, sel: MedicineSelection) -> List[str]:
    if sel.all_matching:
        where, params = _medicine_where(sel.q, sel.show, med_form.ready(conn))
        return [r[0] for r in conn.execute("SELECT m.id FROM medicines m" + where, params)]
    return list(dict.fromkeys(i for i in sel.ids if i))


def _name_key(name: Optional[str]) -> str:
    return clean_med_name(name).lower()


def _is_deleted_name(conn: sqlite3.Connection, name: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM deleted_medicines WHERE name_key = ? LIMIT 1", (_name_key(name),)).fetchone())


def _forget_medicines(conn: sqlite3.Connection, ids: List[str], admin: dict) -> tuple:
    """Delete medicines for good: Tally sync and imports won't add them back. Kept (with their
    suppliers) so the delete can be undone later. Returns (batch, [names])."""
    batch = secrets.token_urlsafe(12)
    now = datetime.now(timezone.utc).isoformat()
    names = []
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        marks = ",".join("?" * len(chunk))
        links = {}
        for l in rows(conn.execute(f"SELECT * FROM medicine_suppliers WHERE medicine_id IN ({marks})", chunk)):
            links.setdefault(l["medicine_id"], []).append(l)
        for m in rows(conn.execute(f"SELECT * FROM medicines WHERE id IN ({marks})", chunk)):
            names.append(m["name"])
            conn.execute("INSERT OR REPLACE INTO deleted_medicines (id, name_key, name, batch, deleted_at, deleted_by, data) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (m["id"], _name_key(m["name"]), m["name"], batch, now, admin.get("name", ""),
                          json.dumps({"medicine": m, "links": links.get(m["id"], [])})))
        conn.execute(f"DELETE FROM medicine_suppliers WHERE medicine_id IN ({marks})", chunk)
        conn.execute(f"DELETE FROM medicines WHERE id IN ({marks})", chunk)
    return batch, names


def _put_medicine_back(conn: sqlite3.Connection, m: dict, links: list):
    """Make this medicine row and its supplier links exactly as saved."""
    conn.execute("DELETE FROM medicines WHERE id = ?", (m["id"],))
    conn.execute("DELETE FROM medicine_suppliers WHERE medicine_id = ?", (m["id"],))
    cols = list(m.keys())
    conn.execute(f"INSERT INTO medicines ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [m[c] for c in cols])
    for l in links:
        lc = list(l.keys())
        conn.execute(f"INSERT OR IGNORE INTO medicine_suppliers ({','.join(lc)}) VALUES ({','.join('?' * len(lc))})", [l[c] for c in lc])


def _restore_deleted(conn: sqlite3.Connection, batch: str) -> int:
    saved = rows(conn.execute("SELECT data FROM deleted_medicines WHERE batch = ? ORDER BY rowid DESC", (batch,)))
    for r in saved:
        d = json.loads(r["data"])
        if d.get("merged_into"):
            # Undo a merge: the kept medicine as it was, this one back, and its entries/barcodes back
            keep = d["keep_before"]
            _put_medicine_back(conn, keep["medicine"], keep["links"])
            _put_medicine_back(conn, d["medicine"], d["links"])
            for lid in d.get("logs", []):
                conn.execute("UPDATE logs SET medicine_id = ? WHERE id = ?", (d["medicine"]["id"], lid))
            for b in d.get("barcodes", []):
                conn.execute("UPDATE barcodes SET medicine_id = ?, medicine_name = ? WHERE code = ?",
                             (b["medicine_id"], b["medicine_name"], b["code"]))
            continue
        m = d["medicine"]
        cols = list(m.keys())
        conn.execute(f"INSERT OR IGNORE INTO medicines ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [m[c] for c in cols])
        for l in d.get("links", []):
            lc = list(l.keys())
            conn.execute(f"INSERT OR IGNORE INTO medicine_suppliers ({','.join(lc)}) VALUES ({','.join('?' * len(lc))})", [l[c] for c in lc])
    conn.execute("DELETE FROM deleted_medicines WHERE batch = ?", (batch,))
    return len(saved)


def _sample(names: List[str]) -> str:
    return ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")


@api_router.post("/medicines/bulk-delete")
def bulk_delete_medicines(sel: MedicineSelection, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    batch, names = _forget_medicines(conn, _selected_ids(conn, sel), admin)
    log_activity(conn, admin, f"Deleted {len(names)} medicines", _sample(names))
    return {"deleted": len(names), "undo_token": batch}


class UndoIn(BaseModel):
    undo_token: str


@api_router.post("/medicines/undo-delete")
def undo_delete_medicines(payload: UndoIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    n = _restore_deleted(conn, payload.undo_token)
    if not n:
        raise HTTPException(status_code=404, detail="Already brought back")
    log_activity(conn, admin, f"Brought back {n} deleted medicines")
    return {"restored": n}


@api_router.get("/medicines/deleted")
def recently_deleted_medicines(limit: int = 30, _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Deletes that can be brought back, newest first: one entry per delete."""
    out = rows(conn.execute(
        "SELECT batch, MAX(deleted_at) AS deleted_at, MAX(deleted_by) AS deleted_by, COUNT(*) AS count, "
        "MAX(merged_into != '') AS merged "
        "FROM deleted_medicines GROUP BY batch ORDER BY MAX(deleted_at) DESC LIMIT ?", (max(1, min(limit, 200)),)))
    for b in out:
        b["names"] = [r[0] for r in conn.execute(
            "SELECT name FROM deleted_medicines WHERE batch = ? ORDER BY name COLLATE NOCASE LIMIT 6", (b["batch"],))]
    total = conn.execute("SELECT COUNT(*) FROM deleted_medicines").fetchone()[0]
    return {"total": total, "batches": out}


# ---------- Duplicates: the same medicine under names that differ only in spaces, dashes, brackets ----------
def _medicine_weight(conn: sqlite3.Connection, ids: List[str]) -> dict:
    out = {i: {"bills": 0, "links": 0, "entries": 0} for i in ids}
    marks = ",".join("?" * len(ids))
    for r in conn.execute(f"SELECT medicine_id, COUNT(*) n, COALESCE(SUM(bills), 0) b FROM medicine_suppliers "
                          f"WHERE medicine_id IN ({marks}) GROUP BY medicine_id", ids):
        out[r[0]].update(links=r[1], bills=r[2])
    for r in conn.execute(f"SELECT medicine_id, COUNT(*) FROM logs WHERE medicine_id IN ({marks}) GROUP BY medicine_id", ids):
        out[r[0]]["entries"] = r[1]
    return out


def _ranked_group(conn: sqlite3.Connection, ids: List[str]) -> tuple:
    """(medicines with the best one to keep first, different companies?)"""
    meds = _with_other_suppliers(conn, rows(conn.execute(
        _medicine_select(conn) + f" WHERE m.id IN ({','.join('?' * len(ids))})", ids)))
    w = _medicine_weight(conn, [m["id"] for m in meds])
    for m in meds:
        m.update(w[m["id"]])
    meds.sort(key=lambda m: (bool(m["default_supplier_id"]), m["bills"], m["links"], m["entries"], -len(m["name"])), reverse=True)
    companies = {(m["company"] or "").strip().lower() for m in meds} - {""}
    return meds, len(companies) > 1


def _duplicate_keys(conn: sqlite3.Connection) -> tuple:
    """({exact key: ids}, {loose key: ids}) — exact: same letters and digits; loose (only to check):
    differ just by TAB / CAP words and not already one exact group."""
    exact, loose = {}, {}
    for r in conn.execute("SELECT id, name FROM medicines"):
        exact.setdefault(search_key(r[1]), []).append(r[0])
        loose.setdefault(loose_key(r[1]), []).append((search_key(r[1]), r[0]))
    exact = {k: ids for k, ids in exact.items() if k and len(ids) > 1}
    similar = {}
    for k, pairs in loose.items():
        if k and len({ek for ek, _ in pairs}) > 1:
            similar[k] = [mid for _, mid in pairs]
    return exact, similar


@api_router.get("/medicines/duplicates")
def find_duplicates(limit: int = 100, offset: int = 0, _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Groups of medicines whose names have the same letters and digits ("ARIP-MT 2" / "ARIP MT 2"),
    then groups that differ only by TAB / CAP ("STROMAXX-500 (TAB)" / "STROMAXX 500") — those are
    marked similar: check before merging. The suggested one to keep comes first."""
    exact, similar = _duplicate_keys(conn)
    keys = [(k, False) for k in sorted(exact)] + [(k, True) for k in sorted(similar)]
    groups = []
    for k, is_similar in keys[max(0, offset):max(0, offset) + max(1, min(limit, 500))]:
        meds, diff = _ranked_group(conn, similar[k] if is_similar else exact[k])
        groups.append({"key": ("~" if is_similar else "") + k, "medicines": meds,
                       "different_companies": diff, "similar": is_similar})
    return {"total": len(keys), "exact": len(exact), "similar_total": len(similar), "groups": groups}


class MergeGroup(BaseModel):
    keep_id: str
    merge_ids: List[str]


class MergeIn(BaseModel):
    groups: List[MergeGroup]


def _merge_groups(conn: sqlite3.Connection, groups: list, actor: str, batch: str) -> int:
    """groups: [(keep_id, [merge ids])]. Each merged medicine is kept in Recently deleted (batch) for undo."""
    now = datetime.now(timezone.utc).isoformat()
    merged = 0
    for keep_id, merge_ids in groups:
        if not conn.execute("SELECT 1 FROM medicines WHERE id = ?", (keep_id,)).fetchone():
            continue
        for mid in dict.fromkeys(merge_ids):
            if mid == keep_id:
                continue
            old = row(conn.execute("SELECT * FROM medicines WHERE id = ?", (mid,)).fetchone())
            if not old:
                continue
            data = {
                "medicine": old, "merged_into": keep_id,
                "links": rows(conn.execute("SELECT * FROM medicine_suppliers WHERE medicine_id = ?", (mid,))),
                "logs": [r[0] for r in conn.execute("SELECT id FROM logs WHERE medicine_id = ?", (mid,))],
                "barcodes": rows(conn.execute("SELECT code, medicine_id, medicine_name FROM barcodes WHERE medicine_id = ?", (mid,))),
                "keep_before": {"medicine": row(conn.execute("SELECT * FROM medicines WHERE id = ?", (keep_id,)).fetchone()),
                                "links": rows(conn.execute("SELECT * FROM medicine_suppliers WHERE medicine_id = ?", (keep_id,)))},
            }
            _merge_medicine(conn, mid, keep_id)
            conn.execute("INSERT OR REPLACE INTO deleted_medicines (id, name_key, name, batch, deleted_at, deleted_by, data, merged_into) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                         (mid, _name_key(old["name"]), old["name"], batch, now, actor, json.dumps(data), keep_id))
            merged += 1
    return merged


@api_router.post("/medicines/merge")
def merge_medicines(payload: MergeIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Merge duplicates into the one kept: their suppliers, board entries and barcodes move to it, and
    their names are not added again by Tally sync. Can be undone (Recently deleted)."""
    batch = secrets.token_urlsafe(12)
    merged = _merge_groups(conn, [(g.keep_id, g.merge_ids) for g in payload.groups], admin.get("name", ""), batch)
    if merged:
        log_activity(conn, admin, f"Merged {merged} duplicate medicines", f"{len(payload.groups)} groups")
    return {"merged": merged, "undo_token": batch if merged else None}


AUTO_DEDUPE_FLAG = "auto_dedupe_v1"


def auto_merge_exact_duplicates(conn: sqlite3.Connection) -> int:
    """Once: merge medicines whose names have exactly the same letters and digits ("ARIP-MT 2" and
    "Arip MT 2") and no different companies. Kept in Recently deleted as one batch, so one
    "Bring back" undoes it. Names that only look alike are left for the admin (Find duplicates)."""
    exact, _ = _duplicate_keys(conn)
    groups = []
    for ids in exact.values():
        meds, diff = _ranked_group(conn, ids)
        if not diff:
            groups.append((meds[0]["id"], [m["id"] for m in meds[1:]]))
    merged = _merge_groups(conn, groups, "Stockbook (automatic)", secrets.token_urlsafe(12)) if groups else 0
    if merged:
        log_activity(conn, {"name": "Stockbook"}, f"Merged {merged} duplicate medicines automatically",
                     f"{len(groups)} names written two ways (same letters and digits). Undo: Medicine Database > Recently deleted")
    return merged


_switched_off: dict = {}  # (job, shop) -> how its database files looked when the job found nothing switched on


def _files_mark(sid: int) -> tuple:
    """Changes whenever anything is saved in this shop. Much cheaper than opening its database."""
    mark = []
    for end in ("", "-wal"):
        try:
            st = os.stat(str(DB_PATH if sid == shops.MAIN else shops.db_path(sid)) + end)
            mark.append((st.st_mtime_ns, st.st_size) if st.st_size else None)
        except OSError:
            mark.append(None)
    return tuple(mark)


def _each_shop(job, *args, remember_off: bool = False):
    """Run a background job once for every shop that is in use (the owner's shop first).
    remember_off: a job that answers False (it is switched off here) leaves the shop alone until something is
    saved in it. Opening 10,000 databases every minute would keep half a processor busy for nothing."""
    for sid in shops.all_ids():
        mark = _files_mark(sid) if remember_off else None
        if mark and _switched_off.get((job.__name__, sid)) == mark:
            continue
        if sid != shops.MAIN and shops.problem(sid):
            continue  # paused / trial over: nothing runs for it
        with shops.use(sid):
            off = job(*args) is False
        if off and mark:
            _switched_off[(job.__name__, sid)] = mark
        else:
            _switched_off.pop((job.__name__, sid), None)


def _auto_dedupe_once():
    _each_shop(_auto_dedupe_shop)


def _auto_dedupe_shop():
    try:
        with open_db() as conn:
            if _get_settings(conn, [AUTO_DEDUPE_FLAG]).get(AUTO_DEDUPE_FLAG):
                return
            n = auto_merge_exact_duplicates(conn)
            _put_settings(conn, {AUTO_DEDUPE_FLAG: datetime.now(timezone.utc).isoformat() + f" ({n})"})
            logger.info("Automatic duplicate merge: %s medicines", n)
    except Exception:
        logger.exception("Automatic duplicate merge failed")


@api_router.post("/medicines/bulk-supplier")
def bulk_set_supplier(sel: MedicineSelection, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Set the default supplier of many medicines at once (kept by later Tally syncs)."""
    if sel.supplier_id and not conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (sel.supplier_id,)).fetchone():
        raise HTTPException(status_code=404, detail="Supplier not found")
    ids = _selected_ids(conn, sel)
    snap = _snapshot(conn, log_ids=_board_logs_of(conn, ids), medicine_ids=ids)
    moved = 0
    for mid in ids:
        old = conn.execute("SELECT default_supplier_id FROM medicines WHERE id = ?", (mid,)).fetchone()
        old_links = _medicine_links(conn, mid)
        conn.execute("UPDATE medicines SET default_supplier_id = ?, default_manual = ? WHERE id = ?",
                     (sel.supplier_id, 1 if sel.supplier_id else 0, mid))
        _link_supplier(conn, mid, sel.supplier_id)
        moved += _board_follows_medicine(conn, mid, old[0] if old else None, old_links)
    sup = conn.execute("SELECT name FROM suppliers WHERE id = ?", (sel.supplier_id,)).fetchone() if sel.supplier_id else None
    log_activity(conn, admin, f"Set supplier of {len(ids)} medicines", sup["name"] if sup else "Unassigned")
    return {"updated": len(ids), "board_moved": moved, "undo": _save_undo(conn, snap, f"Set supplier of {len(ids)} medicines")}


_QTY_PACK_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*[x×*]\s*\d+\s*$|^\s*(\d+(?:\.\d+)?\s+[a-z]+)\s*×\s*\d.*$", re.I)


def qty_of(quantity: str) -> str:
    """The QTY box part of a saved quantity: "2×10" -> "2"; "2 strips×10" -> "2 strips"; "2pc" -> "2pc"."""
    m = _QTY_PACK_RE.match(quantity or "")
    return (m.group(1) or m.group(2)) if m else re.sub(r"\s+", " ", (quantity or "").strip())


# Each QTY box has its own memory: "left" = Quantity left (noting short items),
# "return" = Quantity on return lists, "order" = how much to order (board).
_QTY_SOURCES = {
    "return": ["SELECT quantity AS q, created_at AS at FROM (SELECT quantity, created_at FROM returns WHERE status != 'deleted' ORDER BY created_at DESC LIMIT 3000)",
               "SELECT quantity, created_at FROM (SELECT quantity, created_at FROM return_pool ORDER BY created_at DESC LIMIT 3000)"],
    "left": ["SELECT quantity AS q, created_at AS at FROM (SELECT quantity, created_at FROM logs ORDER BY created_at DESC LIMIT 3000)"],
    "order": ["SELECT order_qty AS q, created_at AS at FROM (SELECT order_qty, created_at FROM logs WHERE order_qty != '' ORDER BY created_at DESC LIMIT 3000)"],
}


def _qty_hidden(conn: sqlite3.Connection) -> dict:
    """{kind: {lower-case quantity: when it was removed}} (suggestions removed with ×)."""
    r = conn.execute("SELECT value FROM settings WHERE key = 'qty_hidden'").fetchone()
    try:
        return json.loads(r["value"]) if r and r["value"] else {}
    except ValueError:
        return {}


@api_router.get("/quantities")
def quantity_memory(kind: Optional[str] = None, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """A QTY box's own memory: quantities typed before in that kind of box, not tied to any item.
    Most used first, then most recent. A removed suggestion only comes back if it's typed again later."""
    kinds = [kind] if kind in _QTY_SOURCES else list(_QTY_SOURCES)
    hidden = {}
    for k in kinds:
        for q, at in _qty_hidden(conn).get(k, {}).items():
            hidden[q] = max(hidden.get(q, ""), at) if len(kinds) > 1 else at
    seen = {}  # lower-case -> [text, uses, newest]
    sql = " UNION ALL ".join(part for k in kinds for part in _QTY_SOURCES[k])
    for r in conn.execute(sql):
        q = qty_of(r["q"])
        if not q or len(q) > 40:
            continue
        k = q.lower()
        if k in hidden and (r["at"] or "") <= hidden[k]:
            continue
        hit = seen.get(k)
        if hit:
            hit[1] += 1
            hit[2] = max(hit[2], r["at"] or "")
        else:
            seen[k] = [q, 1, r["at"] or ""]
    best = sorted(seen.values(), key=lambda x: x[2], reverse=True)
    best.sort(key=lambda x: x[1], reverse=True)
    return [x[0] for x in best[:2000]]


def _company_hidden(conn: sqlite3.Connection) -> dict:
    """{lower-case company: when it was removed} (suggestions removed with ×)."""
    r = conn.execute("SELECT value FROM settings WHERE key = 'company_hidden'").fetchone()
    try:
        return json.loads(r["value"]) if r and r["value"] else {}
    except ValueError:
        return {}


@api_router.get("/companies")
def company_memory(user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The Company boxes' own memory: company names from the Medicine Database and every company typed
    before (noted items, return lists, unsorted items). Most used first, then most recent."""
    hidden = _company_hidden(conn)
    seen = {}  # lower-case -> [text, uses, newest]
    for r in conn.execute(
            "SELECT company AS c, '' AS at FROM medicines WHERE company != '' "
            "UNION ALL SELECT company, created_at FROM (SELECT company, created_at FROM logs WHERE company != '' ORDER BY created_at DESC LIMIT 5000) "
            "UNION ALL SELECT company, created_at FROM returns WHERE company != '' AND status != 'deleted' "
            "UNION ALL SELECT company, created_at FROM return_pool WHERE company != ''"):
        c = " ".join((r["c"] or "").split())
        if not c or len(c) > 80:
            continue
        k = c.lower()
        if k in hidden and (r["at"] or "") <= hidden[k]:
            continue
        hit = seen.get(k)
        if hit:
            hit[1] += 1
            hit[2] = max(hit[2], r["at"] or "")
        else:
            seen[k] = [c, 1, r["at"] or ""]
    best = sorted(seen.values(), key=lambda x: x[2], reverse=True)
    best.sort(key=lambda x: x[1], reverse=True)
    return [x[0] for x in best[:5000]]


class CompanyHideIn(BaseModel):
    company: str


@api_router.post("/companies/hide")
def hide_company(payload: CompanyHideIn, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Remove a suggestion (×) from the Company boxes' memory (the Medicine Database keeps the company)."""
    k = " ".join((payload.company or "").split()).lower()
    if not k:
        raise HTTPException(status_code=400, detail="Nothing to remove")
    hidden = _company_hidden(conn)
    hidden[k] = datetime.now(timezone.utc).isoformat()
    _put_settings(conn, {"company_hidden": json.dumps(hidden)})
    return {"ok": True}


_COMPANY_TABLES = ("medicines", "logs", "returns", "return_pool")  # every table with a Company


def _company_key(name: Optional[str]) -> str:
    return " ".join((name or "").split()).lower()


@api_router.get("/companies/all")
def all_companies(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Settings > Companies: every company name in use, with how many medicines / items have it,
    number-wise A to Z. Spellings that differ only in capitals or spaces are one company."""
    found: dict = {}  # key -> {"name", "count", "spellings": {text: count}}
    for t in _COMPANY_TABLES:
        for r in conn.execute(f"SELECT company, COUNT(*) AS n FROM {t} WHERE company != '' GROUP BY company"):
            k = _company_key(r["company"])
            if not k:
                continue
            c = found.setdefault(k, {"count": 0, "spellings": {}})
            c["count"] += r["n"]
            text = " ".join(r["company"].split())
            c["spellings"][text] = c["spellings"].get(text, 0) + r["n"]
    out = [{"name": max(c["spellings"].items(), key=lambda x: x[1])[0], "count": c["count"]} for c in found.values()]
    return sorted(out, key=lambda c: natural_key(c["name"]))


class CompanyRenameIn(BaseModel):
    old: str
    new: str


@api_router.post("/companies/rename")
def rename_company(payload: CompanyRenameIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Correct a company name everywhere: Medicine Database, noted items, return lists and unsorted items.
    Renaming to a name already in use joins the two."""
    old_k = _company_key(payload.old)
    new = " ".join((payload.new or "").split())
    if not old_k:
        raise HTTPException(status_code=400, detail="Which company?")
    if not new:
        raise HTTPException(status_code=400, detail="Type the new name")
    if len(new) > 80:
        raise HTTPException(status_code=400, detail="The name is too long")
    changed = 0
    for t in _COMPANY_TABLES:
        spellings = [r[0] for r in conn.execute(f"SELECT DISTINCT company FROM {t} WHERE company != ''") if _company_key(r[0]) == old_k]
        for start in range(0, len(spellings), 500):
            chunk = spellings[start:start + 500]
            marks = ",".join("?" * len(chunk))
            changed += conn.execute(f"UPDATE {t} SET company = ? WHERE company IN ({marks}) AND company != ?",
                                    [new] + chunk + [new]).rowcount
    # the new name shows in the Company boxes again even if it was removed with × before
    hidden = _company_hidden(conn)
    if hidden.pop(_company_key(new), None) is not None:
        _put_settings(conn, {"company_hidden": json.dumps(hidden)})
    log_activity(conn, admin, "Renamed company", f"{' '.join(payload.old.split())} → {new} ({changed} changed)")
    return {"ok": True, "changed": changed, "name": new}


class QtyHideIn(BaseModel):
    kind: str
    quantity: str


@api_router.post("/quantities/hide")
def hide_quantity(payload: QtyHideIn, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Remove a suggestion (×) from one QTY box's memory."""
    if payload.kind not in _QTY_SOURCES:
        raise HTTPException(status_code=400, detail="Unknown box")
    q = qty_of(payload.quantity).lower()
    if not q:
        raise HTTPException(status_code=400, detail="Nothing to remove")
    hidden = _qty_hidden(conn)
    hidden.setdefault(payload.kind, {})[q] = datetime.now(timezone.utc).isoformat()
    _put_settings(conn, {"qty_hidden": json.dumps(hidden)})
    return {"ok": True}


# ---------- Spelling-mistake friendly search ----------
# Fast typing swaps or misses letters ("rajineer" for "rajinder", "paracetmol"). When the
# normal search finds little, names spelt *nearly* like what was typed are suggested too,
# like a phone's contact search. Every typed word must be close to a word of the name.
# database file -> {"sig", "names": [(name key, company key, id, sort order, name, company)],
#                   "words": None or {"first": {letter: [word]}, "mid": {two letters: [word]}, "ids": {word: [medicine id]}}}
_FUZZY: OrderedDict = OrderedDict()
_index_guard = threading.Lock()  # for the dicts themselves; held only for a moment
_index_making = threading.Lock()  # one list is made at a time on the whole server: the others wait for it (less memory, same speed)
_index_maker: Optional[str] = None  # the database file whose list is being made now
_index_used: dict = {}  # database file -> when its list was last searched
_index_forgotten: dict = {}  # database file -> times its data was replaced or removed: a list begun before that is not kept
_index_wake = threading.Event()
_index_todo: set = set()  # shops where something was saved
# Search lists kept in memory for all shops together (the least used make room). Measured: about 1.3 KB for
# each medicine, so at most about 105 MB (the live server has 1 GB in all). A shop with more medicines than
# this, or for which there is no room, is searched straight from its database: slower, but with little memory.
INDEX_MAX_MEDICINES = int(os.environ.get("STOCKBOOK_INDEX_MAX_MEDICINES") or 50_000)
INDEX_IN_USE_SECONDS = 600  # a list searched this recently is not thrown away for another shop's
_SEARCH_MS: deque = deque(maxlen=500)  # how long the last searches took on this server, in milliseconds


def _osa(a: str, b: str) -> int:
    """Typing mistakes between a and b: a wrong, missing or extra letter, or two letters swapped, each count 1."""
    la, lb = len(a), len(b)
    prev2, prev = None, list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            v = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                v = min(v, prev2[j - 2] + 1)
            cur[j] = v
        prev2, prev = prev, cur
    return prev[lb]


def _typo_limit(word: str) -> int:
    return 0 if len(word) <= 3 else 1 if len(word) <= 5 else 2


def _close(typed: str, word: str, limit: int) -> Optional[int]:
    """How far `typed` is from the start of `word` (word may go on: "rajin" ~ "rajinder"), or None if too far."""
    n = len(typed)
    # Quick no: more different letters than mistakes allowed (each mistake fixes at most one)
    if len(set(typed).difference(word[:n + 1])) > limit:
        return None
    best = None
    for size in (n - 1, n, n + 1):
        if size < 1 or size > len(word):
            continue
        d = _osa(typed, word[:size])
        if best is None or d < best:
            best = d
    if len(word) < n - 1:
        best = _osa(typed, word)
    return best if best is not None and best <= limit else None


def _med_signature(conn: sqlite3.Connection) -> tuple:
    """Changes whenever any medicine is added, renamed or deleted (cheap to read)."""
    v = conn.execute("SELECT n FROM med_version WHERE k = 1").fetchone()
    return (v[0] if v else None,) + tuple(conn.execute("SELECT count(*), max(rowid) FROM medicines").fetchone())


_plain_key = search_key.__wrapped__  # for the lists: they keep the keys themselves, so not remembered a second time


def _all_medicines(conn: sqlite3.Connection, columns: str = "id, name, company") -> str:
    """These columns of every medicine, as one JSON text: [[id, name, company], ...]. Row by row, Python lets the
    other requests go first after each single row: with 8 at once that took 12 times longer."""
    return conn.execute(f"SELECT json_group_array(json_array({columns})) FROM medicines").fetchone()[0]


def _search_list(conn: sqlite3.Connection):
    """(id, name to search in, company) of every medicine."""
    split = ", title, form" if med_form.ready(conn) else ""
    return ((mid, _search_name(name, *more), company) for mid, name, company, *more in json.loads(_all_medicines(conn, "id, name, company" + split)))


def _search_name(name: str, title: Optional[str] = None, form: Optional[str] = None) -> str:
    """The full name, and what an admin put in the Name and Form boxes when that is not in it."""
    missing = [more for more in (title, form) if more and more not in name]
    if not missing:
        return name
    key, out = _plain_key(name), name
    for more in missing:
        if _plain_key(more) not in key:
            out += " " + more
    return out


def _index_build(conn: sqlite3.Connection, sig: tuple, old: Optional[dict]) -> dict:
    """The shop's names ready for searching. Medicines that didn't change since `old` are taken over as they are."""
    before = {e[2]: e for e in old["names"]} if old else {}
    rows_now = _search_list(conn)
    keys = {e[5]: (e[1], e[5]) for e in old["names"]} if old else {}  # company -> (key, company): one copy, shared by its medicines
    names, added, gone = [], [], []
    for mid, name, company in rows_now:
        company = company or ""
        e = before.pop(mid, None)
        if e is None or e[4] != name or e[5] != company:
            if e is not None:
                gone.append(e)
            ck = keys.get(company) or keys.setdefault(company, (_plain_key(company), company))
            e = (_plain_key(name), ck[0], mid, natural_key(name), name, ck[1])
            added.append(e)
        names.append(e)
    gone.extend(before.values())
    words = old.get("words") if old else None
    if words is not None:  # the spelling-mistake words are only made when first needed; then kept up to date
        words = _index_words(names) if len(added) + len(gone) > 500 else _index_words_changed(words, added, gone)
    return {"sig": sig, "names": names, "words": words}


def _words_of(e: tuple) -> set:
    words = {_plain_key(p) for p in re.split(r"[\W_]+", e[4] or "")}  # as search_words
    words.add(e[0])  # the whole name too: "dolo65o" ~ "DOLO 650"
    words.discard("")
    return words


def _index_words(names, wanted=None) -> dict:
    ids: dict = {}
    for e in names:
        for w in _words_of(e):
            if wanted is None or wanted(w):
                ids.setdefault(w, []).append(e[2])
    first: dict = {}
    mid: dict = {}
    for w in ids:
        first.setdefault(w[0], []).append(w)
        if len(w) >= 3:
            mid.setdefault(w[1:3], []).append(w)
    return {"first": first, "mid": mid, "ids": ids}


def _index_words_changed(words: dict, added: list, gone: list) -> dict:
    """The same words with a few medicines added / removed. Lists in use by a search going on are never changed."""
    ids, first, mid = dict(words["ids"]), dict(words["first"]), dict(words["mid"])
    for e in gone:
        for w in _words_of(e):
            left = [m for m in ids.get(w, ()) if m != e[2]]
            if left:
                ids[w] = left
            elif ids.pop(w, None) is not None:
                first[w[0]] = [x for x in first.get(w[0], ()) if x != w]
                if len(w) >= 3:
                    mid[w[1:3]] = [x for x in mid.get(w[1:3], ()) if x != w]
    for e in added:
        for w in _words_of(e):
            if w not in ids:
                first[w[0]] = first.get(w[0], []) + [w]
                if len(w) >= 3:
                    mid[w[1:3]] = mid.get(w[1:3], []) + [w]
            ids[w] = ids.get(w, []) + [e[2]]
    return {"first": first, "mid": mid, "ids": ids}


def _fuzzy_index(conn: sqlite3.Connection, words: bool = False) -> dict:
    """This shop's search list, always as fresh as its data. It is made by one request at a time: others
    asking meanwhile wait for that one instead of each making the same list (which made all of them slow)."""
    global _index_maker
    key = str(shop_db())
    if conn.in_transaction:  # changes not saved yet (and maybe never): nobody else may see them
        idx = _index_build(conn, _med_signature(conn), _FUZZY.get(key))
        if words and idx["words"] is None:
            idx["words"] = _index_words(idx["names"])
        return idx
    idx = _FUZZY.get(key)
    if idx is None or idx["sig"] != _med_signature(conn) or (words and idx["words"] is None):
        with _index_making:
            _index_maker = key
            try:
                with _index_guard:
                    forgotten = _index_forgotten.get(key, 0)
                    idx = _FUZZY.get(key)
                sig = _med_signature(conn)  # read before the names: a change in between is picked up by the next search
                if idx is None or idx["sig"] != sig:
                    _index_room(key, sig[1])  # before making it, so the old and the new lists never add up
                    idx = _index_build(conn, sig, idx)
                if words and idx["words"] is None:
                    idx = {**idx, "words": _index_words(idx["names"])}
                shop_db()  # the shop was removed meanwhile: stops here
                with _index_guard:
                    if _index_forgotten.get(key, 0) == forgotten:  # else: its data was replaced meanwhile
                        _FUZZY[key] = idx
            finally:
                _index_maker = None
    with _index_guard:  # most recently used last
        if key in _FUZZY:
            _FUZZY.move_to_end(key)
            _index_used[key] = time.monotonic()
    return idx


def _index_room(key: str, medicines: int):
    """The lists not used for longest make room for this shop's list."""
    removed = False
    with _index_guard:
        total = medicines + sum(len(i["names"]) for k, i in _FUZZY.items() if k != key)
        for k in list(_FUZZY):
            if total <= INDEX_MAX_MEDICINES:
                break
            if k != key:
                total -= len(_FUZZY.pop(k)["names"])
                _index_used.pop(k, None)
                removed = True
    if removed:
        _give_memory_back()


def _give_memory_back():
    """Linux keeps memory that Python has freed for later; on a small server the rest needs it now."""
    try:
        ctypes.CDLL(None).malloc_trim(0)
    except Exception:
        pass  # Windows and others do without it


def _index_too_big(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT count(*) FROM medicines").fetchone()[0] > INDEX_MAX_MEDICINES


def _search_directly(conn: sqlite3.Connection) -> bool:
    """Search this shop's database itself, without its list in memory? The answers are the same. Yes when the
    shop is too big to keep, when another shop's list is being made just now, or when the lists in use leave no
    room: with many shops at work, making and throwing away lists all the time made everybody wait."""
    if _index_too_big(conn):
        _forget_index(shop_dir())  # it may have been small enough before
        return True
    key, maker = str(shop_db()), _index_maker
    if key in _FUZZY or conn.in_transaction:
        return False
    if maker is not None and maker != key:
        return True
    lately = time.monotonic() - INDEX_IN_USE_SECONDS
    with _index_guard:
        in_use = sum(len(i["names"]) for k, i in _FUZZY.items() if _index_used.get(k, 0) > lately)
    return in_use + conn.execute("SELECT count(*) FROM medicines").fetchone()[0] > INDEX_MAX_MEDICINES


def _names_with(conn: sqlite3.Connection, part: str):
    """(name key, company key, id, sort order) of the medicines with `part` in their name or company."""
    if not _search_directly(conn):
        return (e[:4] for e in _fuzzy_index(conn)["names"] if part in e[0] or part in e[1])
    keys = ((_plain_key(name), _plain_key(company), mid, name) for mid, name, company in _search_list(conn))
    return ((nk, ck, mid, natural_key(name)) for nk, ck, mid, name in keys if part in nk or part in ck)


def _words_near(conn: sqlite3.Connection, typed: List[str]) -> dict:
    """The words for finding spelling mistakes. A shop too big to keep: only the ones that can be near what was typed."""
    if not _search_directly(conn):
        return _fuzzy_index(conn, words=True)["words"]
    first, mid = {c for t in typed for c in t[:2]}, {t[1:3] for t in typed if len(t) >= 3}
    return _index_words(((_plain_key(name), "", mid, None, name) for mid, name, _ in _search_list(conn)),
                        lambda w: w[0] in first or w[1:3] in mid)


def _forget_index(folder: Path):
    """The shop's data was replaced or removed: nothing of the old list may be found again, not even
    when a search that began before is still making it."""
    key = str(folder / "stockbook.db")
    with _index_guard:
        _index_forgotten[key] = _index_forgotten.get(key, 0) + 1
        _FUZZY.pop(key, None)
        _index_used.pop(key, None)
        med_form._READY.discard(key)
        for admin in (True, False):
            _names_sent.pop((key, admin), None)


def _warm_index(sid: int):
    try:
        with shops.use(sid), open_db() as conn:
            _fuzzy_index(conn, words=True)
    except HTTPException:
        pass  # a paused or removed shop
    except Exception:
        logger.exception("Couldn't get the search list of shop %s ready", sid)


def _index_loop(stop: threading.Event):
    """Search lists made ready in the background: at start for the shops used last, later soon after a change,
    so the first person searching doesn't wait for it."""
    left = INDEX_MAX_MEDICINES
    for sid in sorted(shops.all_ids(), key=lambda i: (shops.get(i) or {}).get("last_seen") or "", reverse=True)[:200]:
        if stop.is_set() or left <= 0:
            break
        try:
            with shops.use(sid), open_db() as conn:
                n = conn.execute("SELECT count(*) FROM medicines").fetchone()[0]
        except Exception:
            continue
        if n <= left:
            _warm_index(sid)
            left -= n
    while not stop.is_set():
        if not _index_wake.wait(5):
            continue
        _index_wake.clear()
        if stop.wait(0.5):  # a few changes one after another: once for all of them
            return
        while _index_todo:
            sid = _index_todo.pop()
            with shops.use(sid):
                try:
                    known = str(shop_db()) in _FUZZY
                except HTTPException:
                    known = False
            if known:  # shops nobody searches in are left alone
                _warm_index(sid)


def fuzzy_medicine_ids(conn: sqlite3.Connection, q: str, limit: int = 15) -> dict:
    """{medicine id: mistakes} for names spelt nearly like q (the closest ones)."""
    typed = [w for w in search_words(q) if w]
    if not typed or len(search_key(q)) < 4:
        return {}
    idx = _words_near(conn, typed + [search_key(q)])
    found = _fuzzy_words(idx, typed)
    if not found and len(typed) > 1:  # "dolo 65o": try it as one word ("dolo65o" ~ "DOLO 650")
        found = _fuzzy_words(idx, [search_key(q)])
    return dict(sorted(found.items(), key=lambda x: x[1])[: limit * 4])


def _fuzzy_words(idx: dict, typed: List[str]) -> dict:
    total: Optional[dict] = None
    for t in typed:
        allowed = _typo_limit(t)
        cands = set(idx["first"].get(t[0], ()))
        if len(t) >= 2:  # first two letters swapped, or the first letter wrong
            cands.update(w for w in idx["first"].get(t[1], ()) if len(w) > 1 and w[1] == t[0])
        if len(t) >= 3 and allowed:
            cands.update(idx["mid"].get(t[1:3], ()))
        best: dict = {}
        for w in cands:
            d = _close(t, w, allowed)
            if d is None:
                continue
            for mid in idx["ids"][w]:
                if mid not in best or d < best[mid]:
                    best[mid] = d
        if total is None:
            total = best
        else:
            total = {m: total[m] + d for m, d in best.items() if m in total}
        if not total:
            return {}
    return total or {}


SUGGEST_LIMIT = 150  # medicine names suggested at most (the list scrolls)


@api_router.get("/medicines/names")
def medicine_names(v: str = "", user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Every medicine name (and company), for searching on the phone itself while typing — instant,
    no waiting for the internet. v: the version the phone has; nothing is sent when it is still current."""
    admin = user.get("role") == "admin"
    ver = "-".join(str(x) for x in _med_signature(conn)) + f"-{BUILD_ID}-{shops.current()}{'a' if admin else 'e'}"
    if v == ver:
        return {"v": ver, "same": True}
    # Sent as it is: FastAPI would first look at every single word of it, far slower for a big shop
    return Response(f'{{"v":{json.dumps(ver)},"items":{_names_text(conn, ver, admin)}}}', media_type="application/json")


_names_sent: "OrderedDict" = OrderedDict()  # (shop file, admin) -> (version, list): the shop's other phones get the same one
NAMES_KEPT_CHARS = 12_000_000
_names_making = threading.Lock()


def _names_text(conn: sqlite3.Connection, ver: str, admin: bool) -> str:
    supplier = ", default_supplier_id" if admin else ""
    if not med_form.ready(conn) or not conn.execute("SELECT EXISTS (SELECT 1 FROM medicines WHERE title IS NOT NULL)").fetchone()[0]:
        return _all_medicines(conn, "id, name, company" + supplier)
    key = (str(shop_db()), admin)
    with _names_making:  # one at a time: the shop's other phones then get the same one, and searches are not crowded out
        with _index_guard:
            forgotten, kept = _index_forgotten.get(key[0], 0), _names_sent.get(key)
        if kept and kept[0] == ver:
            return kept[1]
        text = json.dumps([_name_sent(*m) for m in json.loads(_all_medicines(conn, "id, name, company, title, form, pack" + supplier))],
                          ensure_ascii=False, separators=(",", ":"))
        with _index_guard:
            if _index_forgotten.get(key[0], 0) == forgotten and not conn.in_transaction:
                _names_sent[key] = (ver, text)
                _names_sent.move_to_end(key)
                while sum(len(t) for _, t in _names_sent.values()) > NAMES_KEPT_CHARS:
                    _names_sent.popitem(last=False)
    return text


def _name_sent(mid, name, company, title, form, pack, *supplier) -> list:
    """How it is split, as short as it can be: nothing = not split, 1 = as the rules in the app say, else [name, form, packing]."""
    m = [mid, name, company, *supplier]
    if title is None:
        return m
    s = med_form.split(name)
    own = med_form.parts(name, title, form, pack)
    return m + ([] if supplier else [None]) + [1 if s.sure and own == s[:3] else list(own)]


@api_router.get("/medicines/suggest")
def suggest_medicines(q: str = "", returns: bool = False, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    t0 = time.perf_counter()
    try:
        return _suggest_medicines(q, returns, user, conn)
    finally:
        _SEARCH_MS.append((time.perf_counter() - t0) * 1000)


def _search_speed_line() -> dict:
    """Master checklist: how long medicine searches take on the server (not counting the internet)."""
    ms = sorted(list(_SEARCH_MS))
    if len(ms) < 20:
        return {"ok": None, "text": f"Search speed: not enough searches yet since the last restart ({len(ms)} of 20)"}
    mid, p95 = ms[len(ms) // 2], ms[max(0, math.ceil(len(ms) * 0.95) - 1)]
    return {"ok": True if p95 < 1000 else None, "text": f"Medicine search on the server: usually {mid:.0f} ms, 95 of 100 within {p95:.0f} ms, "
            f"slowest {ms[-1]:.0f} ms (last {len(ms)} searches)"}


def _suggest_medicines(q: str, returns: bool, user: dict, conn: sqlite3.Connection):
    if not q.strip():
        return []
    typed = med_form.split(q)
    if typed.form:  # "Tab Rosuvas 10": looked for by its name, the tablets first
        q = typed.title
    words = search_words(q)
    if not words:
        return []
    cols = "id, name, company, default_supplier_id, " + ("title, form" if med_form.ready(conn) else "NULL AS title, NULL AS form")
    whole = search_key(q)
    # Every typed word somewhere in the name (or in the company), searched in the list kept in memory.
    # Names starting with what was typed first, then names containing it; each group number-wise A to Z.
    longest = max(words, key=len)
    hits = ((not nk.startswith(whole), whole not in nk, order, mid)
            for nk, ck, mid, order in _names_with(conn, longest)
            if all(w in nk for w in words) or all(w in ck for w in words))
    best = [h[3] for h in heapq.nsmallest(SUGGEST_LIMIT, hits)]
    got = {r["id"]: r for r in _rows_in(conn, "SELECT " + cols + " FROM medicines WHERE id IN ({marks})", best)} if best else {}
    found = [got[m] for m in best if m in got]
    if len(found) < 8:  # few or none: add names spelt nearly the same (typing mistakes)
        have = {f["id"] for f in found}
        near = {m: d for m, d in fuzzy_medicine_ids(conn, q).items() if m not in have}
        if near:
            ranked = _rows_in(conn, "SELECT " + cols + " FROM medicines WHERE id IN ({marks})", list(near))
            ranked.sort(key=lambda r: (near[r["id"]], natural_key(r["name"])))  # fewest mistakes first, then A to Z
            found += ranked[: 15 - len(found)]
    if typed.form:
        found.sort(key=lambda f: (f["form"] if f["title"] is not None else med_form.split(f["name"]).form) != typed.form)
    # Employees never see supplier info
    if user.get("role") != "admin":
        for f in found:
            f.pop("default_supplier_id", None)
    if returns and found:  # Item Return List: the medicine's MRP and packing (else the ones used last time)
        details = _return_details(conn, [f["id"] for f in found])
        for f in found:
            f.update(details[f["id"]])
    return found


@api_router.get("/medicines/{medicine_id}/return-details")
def medicine_return_details(medicine_id: str, _: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Item Return List: the MRP and packing to fill in for the medicine just chosen."""
    return _return_details(conn, [medicine_id])[medicine_id]


_PACK_RE = re.compile(r"\d+(?:\.\d+)?(?:\s*[x×*]|\s*[a-z]+\s*×)\s*(\d+)", re.I)


def pack_of(quantity: str) -> str:
    """Packing typed in a quantity: "2×10" / "1*15" / "2x10" -> "10" / "15"; "2 strips×10" -> "10"; "2pc" -> ""."""
    m = _PACK_RE.search(quantity or "")
    return m.group(1) if m else ""


@api_router.get("/find")
def find_everything(q: str = "", user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """One search box for the whole app: medicines, items noted in the last 2 weeks, suppliers,
    credit-book customers, customer orders and return lists. Employees never see supplier info."""
    out = {"medicines": [], "items": [], "suppliers": [], "customers": [], "orders": [], "returns": []}
    if len(search_key(q)) < 2:
        return out
    admin = user.get("role") == "admin"
    meds = suggest_medicines(q=q, returns=False, user=user, conn=conn)[:6]
    if admin:
        names = {r["id"]: r["name"] for r in _rows_in(conn, "SELECT id, name FROM suppliers WHERE id IN ({marks})",
                                                       [m["default_supplier_id"] for m in meds if m.get("default_supplier_id")])} if meds else {}
        for m in meds:
            m["supplier"] = names.get(m.pop("default_supplier_id", None) or "", "")
    out["medicines"] = meds
    where, args = smart_match("medicine_name", q)
    since = (datetime.now(timezone.utc) - timedelta(days=14)).strftime("%Y-%m-%d")
    out["items"] = rows(conn.execute(
        f"SELECT id, medicine_name, quantity, date, status, added_by_name FROM logs WHERE date >= ? AND {where} "
        "ORDER BY date DESC, created_at DESC LIMIT 8", [since, *args]))
    if admin:
        w, a = smart_match("name", q)
        out["suppliers"] = rows(conn.execute(f"SELECT id, name, phone FROM suppliers WHERE {w} ORDER BY name LIMIT 5", a))
        w, a = smart_match("medicine_name || ' ' || supplier_name", q)
        out["returns"] = rows(conn.execute(
            f"SELECT id, medicine_name, quantity, supplier_name, status FROM returns WHERE status = 'pending' AND {w} "
            "ORDER BY created_at DESC LIMIT 6", a))
    else:
        out["returns"] = rows(conn.execute(
            f"SELECT id, medicine_name, quantity, status FROM returns WHERE status = 'pending' AND {where} "
            "ORDER BY created_at DESC LIMIT 6", args))
    if user.get("role") in ("admin", "employee"):
        digits = "".join(ch for ch in q if ch.isdigit())
        w, a = smart_match("name", q)
        if len(digits) >= 4:
            w, a = f"({w}) OR phone LIKE ?", [*a, f"%{digits}%"]
        out["customers"] = rows(conn.execute(f"SELECT id, name, phone FROM credit_customers WHERE {w} ORDER BY name LIMIT 5", a))
        w, a = smart_match("customer || ' ' || medicine_name", q)
        if len(digits) >= 4:
            w, a = f"({w}) OR phone LIKE ?", [*a, f"%{digits}%"]
        out["orders"] = rows(conn.execute(
            f"SELECT id, customer, medicine_name, status FROM customer_orders WHERE status IN ('waiting', 'arrived') AND ({w}) "
            "ORDER BY created_at DESC LIMIT 5", a))
    return out


def _return_memory(conn: sqlite3.Connection, ids: List[str]) -> dict:
    """{medicine id: {"last_mrp": .., "pack": ..}} from the newest return items
    of each medicine (return lists and unsorted items)."""
    out = {}
    marks = ",".join("?" * len(ids))
    for r in conn.execute(
        f"SELECT medicine_id, mrp, quantity, created_at FROM returns WHERE medicine_id IN ({marks}) AND status != 'deleted' "
        f"UNION ALL SELECT medicine_id, mrp, quantity, created_at FROM return_pool WHERE medicine_id IN ({marks}) "
        "ORDER BY created_at DESC", ids + ids):
        m = out.setdefault(r["medicine_id"], {})
        if r["mrp"] and "last_mrp" not in m:
            m["last_mrp"] = r["mrp"]
        pack = pack_of(r["quantity"])
        if pack and "pack" not in m:
            m["pack"] = pack
    return out


def _return_details(conn: sqlite3.Connection, ids: List[str]) -> dict:
    """{medicine id: {"last_mrp": .., "pack": ..}}: the Medicine Database's MRP and packing,
    else the ones on the newest return item. What isn't known is left out."""
    out = {i: {} for i in ids}
    out.update(_return_memory(conn, ids))
    for r in _rows_in(conn, "SELECT id, mrp, pack FROM medicines WHERE id IN ({marks})", ids):
        if r["mrp"]:
            out[r["id"]]["last_mrp"] = r["mrp"]
        if r["pack"]:
            out[r["id"]]["pack"] = r["pack"]
    return out


def _typed_form(title: str, form: str) -> tuple:
    """(name, form, packing) from the two boxes. A form still standing in the name box goes to its own."""
    title, form = clean_med_name(title), med_form.one_form(form)
    s = med_form.split(title)
    if s.sure and s.form and form in ("", s.form):
        return s.title, s.form, s.pack
    return title, form, ""


@api_router.post("/medicines", response_model=MedicineOut)
def create_medicine(payload: MedicineIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    name = clean_med_name(payload.name)
    if payload.form is not None:  # the form came in its own box: the full name has it at the end
        title, form, pack = _typed_form(payload.title or payload.name, payload.form)
        name = med_form.compose(title, form)
        payload.pack = payload.pack or pack
    if not name:
        raise HTTPException(status_code=400, detail="Name required")
    twin = same_key_medicine(conn, name)
    if twin and search_key(twin["name"]) != search_key(name):
        twin = _same_title(conn, name, _clean_pack(payload.pack))  # another packing is another medicine
    company = (payload.company or "").strip().lower()
    if twin and (not company or not twin["company"] or twin["company"].strip().lower() == company):
        raise HTTPException(status_code=409, detail=f"{twin['name']} is already in the medicine list")
    mid = new_id()
    conn.execute("DELETE FROM deleted_medicines WHERE name_key = ?", (_name_key(name),))  # wanted again
    conn.execute(
        "INSERT INTO medicines (id, name, company, default_supplier_id, default_manual) VALUES (?, ?, ?, ?, ?)",
        (mid, name, (payload.company or "").strip(), payload.default_supplier_id, 1 if payload.default_supplier_id else 0),
    )
    med_form.split_new(conn, mid)
    if payload.form is not None and med_form.ready(conn):
        conn.execute("UPDATE medicines SET title = ?, form = ? WHERE id = ?", (title, form, mid))
    _link_supplier(conn, mid, payload.default_supplier_id)
    if payload.other_supplier_ids is not None:
        _set_other_suppliers(conn, mid, payload.default_supplier_id, payload.other_supplier_ids)
    if payload.pack:
        conn.execute("UPDATE medicines SET pack = ? WHERE id = ?", (_clean_pack(payload.pack), mid))
    if payload.mrp:
        _remember_price(conn, mid, payload.mrp, "", admin, "Medicine Database")
    log_activity(conn, admin, "Added medicine", name)
    return _get_medicine(conn, mid)


def _clean_pack(v: Optional[str]) -> str:
    """Packing: "15", "1x15", "10 TAB" -> kept short; "x15" -> "15"."""
    v = " ".join((v or "").split())
    v = re.sub(r"^[x×*]\s*", "", v, flags=re.I)
    m = _PACK_RE.fullmatch(v)
    return (m.group(1) if m else v)[:20]


def _remember_price(conn: sqlite3.Connection, medicine_id: Optional[str], mrp: Optional[str], pack: Optional[str],
                    user: Optional[dict], source: str, clear: bool = False) -> bool:
    """Medicine memory: the new MRP becomes the current one and is added to its MRP history (old MRPs
    stay there); a packing is remembered too. clear=True: an empty MRP clears the current one."""
    if not medicine_id:
        return False
    m = conn.execute("SELECT mrp, pack FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
    if not m:
        return False
    changed = False
    new_mrp = _clean_mrp(mrp)
    if new_mrp and new_mrp != (m["mrp"] or ""):
        conn.execute("UPDATE medicines SET mrp = ? WHERE id = ?", (new_mrp, medicine_id))
        conn.execute("INSERT INTO medicine_mrps (medicine_id, mrp, set_at, by_name, source) VALUES (?, ?, ?, ?, ?)",
                     (medicine_id, new_mrp, datetime.now(timezone.utc).isoformat(), (user or {}).get("name", ""), source))
        changed = True
    elif clear and not new_mrp and m["mrp"]:
        conn.execute("UPDATE medicines SET mrp = '' WHERE id = ?", (medicine_id,))
        changed = True
    pack = _clean_pack(pack)
    if pack and pack != (m["pack"] or ""):
        conn.execute("UPDATE medicines SET pack = ? WHERE id = ?", (pack, medicine_id))
        changed = True
    return changed


@api_router.get("/medicines/{medicine_id}/mrps")
def medicine_mrps(medicine_id: str, _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Every MRP this medicine has had, newest first."""
    return rows(conn.execute("SELECT id, mrp, set_at, by_name, source FROM medicine_mrps WHERE medicine_id = ? "
                             "ORDER BY set_at DESC, id DESC", (medicine_id,)))


@api_router.delete("/medicines/{medicine_id}/mrps/{mrp_id}")
def delete_medicine_mrp(medicine_id: str, mrp_id: int, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Remove a wrong MRP from the history (if it was the current one, the one before becomes current)."""
    r = conn.execute("SELECT mrp FROM medicine_mrps WHERE id = ? AND medicine_id = ?", (mrp_id, medicine_id)).fetchone()
    if not r:
        raise HTTPException(status_code=404, detail="Not found")
    conn.execute("DELETE FROM medicine_mrps WHERE id = ?", (mrp_id,))
    latest = conn.execute("SELECT mrp FROM medicine_mrps WHERE medicine_id = ? ORDER BY set_at DESC, id DESC LIMIT 1",
                          (medicine_id,)).fetchone()
    conn.execute("UPDATE medicines SET mrp = ? WHERE id = ?", (latest["mrp"] if latest else "", medicine_id))
    name = (conn.execute("SELECT name FROM medicines WHERE id = ?", (medicine_id,)).fetchone() or {"name": ""})["name"]
    log_activity(conn, admin, "Removed an old MRP", f"{name} — ₹{r['mrp']}")
    return _get_medicine(conn, medicine_id)


MEDICINE_LABELS = {"name": "Name", "form": "Form", "company": "Company", "default_supplier_id": "Default supplier", "other_supplier_ids": "Also from",
                   "pack": "Packing", "mrp": "MRP"}


def _supplier_names(conn: sqlite3.Connection):
    """For showing both values of a conflict: supplier ids as names."""
    def show(field, value):
        if not field.startswith(("default_supplier", "other_supplier", "supplier_id", "ordered_supplier")):
            return value
        ids = value if isinstance(value, (list, tuple)) else [value]
        found = [conn.execute("SELECT name FROM suppliers WHERE id = ?", (str(i),)).fetchone() for i in ids if i]
        return ", ".join(f["name"] if f else "?" for f in found) or "None"
    return show


def _medicine_now(conn: sqlite3.Connection, medicine_id: str) -> dict:
    m = _get_medicine(conn, medicine_id)
    return {**{f: m.get(f) for f in MEDICINE_LABELS}, "other_supplier_ids": m.get("other_supplier_ids") or []}


def _combine_medicine(conn: sqlite3.Connection, admin: dict, saw: dict, medicine_id: str, payload: MedicineIn, name: str) -> MedicineIn:
    """The edit form sends every field: what this person didn't touch keeps the newer value of someone else."""
    now = _medicine_now(conn, medicine_id)
    new = {"name": name, "company": (payload.company or "").strip(), "default_supplier_id": payload.default_supplier_id}
    if payload.other_supplier_ids is not None:
        new["other_supplier_ids"] = payload.other_supplier_ids
    if payload.pack is not None:
        new["pack"] = _clean_pack(payload.pack)
    if payload.mrp is not None:
        new["mrp"] = _clean_mrp(payload.mrp)
    if payload.form is not None:
        new["form"], now["form"] = payload.form, now["form"] or ""
    ok = conflicts.combine(conn, log_activity, admin, saw, now["name"], now, new, MEDICINE_LABELS, show=_supplier_names(conn),
                           money=("mrp",), rec=f"medicine:{medicine_id}")
    left = {f: (None if f in ("other_supplier_ids", "pack", "mrp", "form") else now[f]) for f in new if f not in ok}
    return payload.model_copy(update={"name": name, **left})


@api_router.put("/medicines/{medicine_id}", response_model=MedicineOut)
def update_medicine(medicine_id: str, payload: MedicineIn, admin: dict = Depends(require_admin), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    name = clean_med_name(payload.name)
    if not name:
        raise HTTPException(status_code=400, detail="Name required")
    before = conn.execute("SELECT * FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
    if not before:
        raise HTTPException(status_code=404, detail="Not found")
    title = None
    if payload.form is not None and med_form.ready(conn):
        was = before["name"] if before["title"] is None else before["title"]
        title = clean_med_name(payload.title or payload.name)
        if before["title"] is None and not payload.form and title == was:
            title, payload.form, name = None, None, before["name"]  # not split yet, and nobody did it now
        else:
            title, payload.form, pack = _typed_form(title, payload.form)
            payload.pack = payload.pack or pack or payload.pack
            # Only a new name changes the full name; a corrected form leaves the one Tally knows
            same = search_key(title) in (search_key(was), search_key(med_form.split(before["name"]).title))
            name = before["name"] if same else med_form.compose(title, payload.form)
    else:
        payload.form = None
    if saw or payload.mrp is not None:
        payload = _combine_medicine(conn, admin, saw, medicine_id, payload, name)
        name = payload.name
    snap = _snapshot(conn, log_ids=_board_logs_of(conn, [medicine_id]), medicine_ids=[medicine_id])
    old_links = _medicine_links(conn, medicine_id)
    # Picking a (different) default by hand pins it, so Tally sync won't change it later
    manual = before["default_manual"] if payload.default_supplier_id == before["default_supplier_id"] else (1 if payload.default_supplier_id else 0)
    conn.execute(
        "UPDATE medicines SET name = ?, company = ?, default_supplier_id = ?, default_manual = ? WHERE id = ?",
        (name, (payload.company or "").strip(), payload.default_supplier_id, manual, medicine_id),
    )
    if title is not None and payload.form is not None:
        conn.execute("UPDATE medicines SET title = ?, form = ? WHERE id = ?", (title, payload.form, medicine_id))
    elif title is None and name != before["name"]:  # an older app gave it another name
        med_form.split_new(conn, medicine_id, again=True)
    _link_supplier(conn, medicine_id, payload.default_supplier_id)
    if payload.other_supplier_ids is not None:
        _set_other_suppliers(conn, medicine_id, payload.default_supplier_id, payload.other_supplier_ids)
    if payload.pack is not None:
        conn.execute("UPDATE medicines SET pack = ? WHERE id = ?", (_clean_pack(payload.pack), medicine_id))
    if payload.mrp is not None:
        _remember_price(conn, medicine_id, payload.mrp, "", admin, "Medicine Database", clear=True)
    moved = _board_follows_medicine(conn, medicine_id, before["default_supplier_id"], old_links)
    log_activity(conn, admin, "Changed medicine", name + (f" ({moved} item{'s' if moved != 1 else ''} moved on today's board)" if moved else ""))
    out = _get_medicine(conn, medicine_id)
    out["board_moved"] = moved
    out["undo"] = _save_undo(conn, snap, f"Changed medicine {name}")
    return out


@api_router.delete("/medicines/{medicine_id}")
def delete_medicine(medicine_id: str, admin: dict = Depends(require_admin), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    if saw and conn.execute("SELECT 1 FROM medicines WHERE id = ?", (medicine_id,)).fetchone():
        now = _medicine_now(conn, medicine_id)
        conflicts.still_same(conn, log_activity, admin, saw, now["name"], now, MEDICINE_LABELS, show=_supplier_names(conn))
    batch, names = _forget_medicines(conn, [medicine_id], admin)
    if not names:
        raise HTTPException(status_code=404, detail="Not found")
    log_activity(conn, admin, "Deleted medicine", names[0])
    return {"ok": True, "undo_token": batch}


def _cell(v) -> str:
    return "" if v is None else str(v).strip()


# Column titles we recognise (lower-case, spaces/underscores ignored).
_NAME_HEADERS = {"name", "medicinename", "medicine", "item", "itemname", "distinctitem", "uniqueitemname",
                 "stockitem", "stockitemname", "product", "productname", "particulars"}
_COMPANY_HEADERS = {"company", "companyname", "manufacturer", "mfg", "mfr", "brand"}
_SUPPLIER_HEADERS = {"supplier", "suppliername", "defaultsupplier", "party", "partyname", "partyledger",
                     "partyledgername", "vendor", "distributor"}
# Also the titles used by Marg / Busy reports
_NAME_HEADERS |= soft_import.NAME_HEADERS
_COMPANY_HEADERS |= soft_import.COMPANY_HEADERS
_SUPPLIER_HEADERS |= soft_import.SUPPLIER_HEADERS


def _norm_header(h) -> str:
    return "".join(ch for ch in _cell(h).lower() if ch.isalnum())


def _header_map(headers: list) -> dict:
    """Column index for name / company / supplier, or {} if there is no name column."""
    found = {}
    for i, h in enumerate(headers):
        n = _norm_header(h)
        for key, names in (("name", _NAME_HEADERS), ("company", _COMPANY_HEADERS), ("supplier", _SUPPLIER_HEADERS)):
            if n in names and key not in found:
                found[key] = i
    return found if "name" in found else {}


def _table_to_triples(headers: list, data_rows) -> list:
    """Rows -> [(name, company, supplier)]. A blank supplier cell repeats the one above
    (lists grouped by supplier often only write the supplier on its first row)."""
    cols = _header_map(headers)
    if not cols:
        return []
    out, last_supplier = [], ""

    def get(r, key):
        i = cols.get(key)
        return _cell(r[i]) if i is not None and i < len(r) else ""

    for r in data_rows:
        r = list(r or [])
        name = clean_med_name(get(r, "name"))
        supplier = get(r, "supplier") or (last_supplier if "supplier" in cols else "")
        if "supplier" in cols and get(r, "supplier"):
            last_supplier = supplier
        out.append((name, get(r, "company"), supplier))
    return out


def _find_medicine(conn: sqlite3.Connection, name: str, company: str):
    found = conn.execute(
        "SELECT id, company, default_supplier_id FROM medicines WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchall()
    if not found:
        return None
    if company:
        for m in found:
            if (m["company"] or "").lower() == company.lower():
                return m
        for m in found:
            if not m["company"]:
                return m
        return None  # same name, different company = a different product
    return found[0]


def _import_rows(conn: sqlite3.Connection, triples: list) -> dict:
    """Import (name, company, supplier) rows. One medicine may appear with several suppliers:
    all are remembered. Default supplier: the only supplier listed for it, or, when several are
    listed, the current default if it's among them, else the supplier with the most items in this file."""
    result = {"added": 0, "updated": 0, "skipped": 0, "suppliers_added": 0, "multi_supplier_items": 0}
    items = {}  # key -> {"name", "company", "suppliers": [..]}
    supplier_weight = {}
    for name, company, supplier in triples:
        if not name:
            result["skipped"] += 1
            continue
        key = (name.lower(), company.lower())
        it = items.setdefault(key, {"name": name, "company": company, "suppliers": []})
        if supplier and supplier.lower() not in [s.lower() for s in it["suppliers"]]:
            it["suppliers"].append(supplier)
            supplier_weight[supplier.lower()] = supplier_weight.get(supplier.lower(), 0) + 1

    before = conn.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0]
    sup_ids = {}
    for it in items.values():
        for s in it["suppliers"]:
            if s.lower() not in sup_ids:
                sup_ids[s.lower()] = _get_or_create_supplier(conn, s)
    result["suppliers_added"] = conn.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0] - before

    keys = MedicineKeys(conn)
    for it in items.values():
        ids = [sup_ids[s.lower()] for s in it["suppliers"]]
        if len(ids) > 1:
            result["multi_supplier_items"] += 1
        med = _find_medicine(conn, it["name"], it["company"])
        if not med:  # written another way ("ARIP MT 2" / "ARIP-MT 2"): the same medicine
            kid = keys.get(it["name"])
            twin = conn.execute("SELECT id, company, default_supplier_id FROM medicines WHERE id = ?", (kid,)).fetchone() if kid else None
            if twin and (not it["company"] or not twin["company"] or twin["company"].lower() == it["company"].lower()):
                med = twin
        if not med and _is_deleted_name(conn, it["name"]):
            result["skipped"] += 1  # deleted by the admin: not added again
            continue
        if med:
            mid, current = med["id"], med["default_supplier_id"]
            if it["company"] and not med["company"]:
                conn.execute("UPDATE medicines SET company = ? WHERE id = ?", (it["company"], mid))
            result["updated"] += 1
        else:
            mid, current = new_id(), None
            conn.execute("INSERT INTO medicines (id, name, company, default_supplier_id) VALUES (?, ?, ?, NULL)",
                         (mid, it["name"], it["company"]))
            med_form.split_new(conn, mid)
            keys.add(it["name"], mid)
            result["added"] += 1
        for sid in ids:
            _link_supplier(conn, mid, sid)
        if len(ids) == 1:
            new_default = ids[0]
        elif ids:
            heaviest = max(it["suppliers"], key=lambda s: supplier_weight[s.lower()])
            new_default = current if current in ids else sup_ids[heaviest.lower()]
        else:
            new_default = current
        if new_default != current:
            conn.execute("UPDATE medicines SET default_supplier_id = ? WHERE id = ?", (new_default, mid))
    return result


@api_router.post("/medicines/import/csv")
def import_csv(file: UploadFile = File(...), _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    text = file.file.read().decode("utf-8-sig", errors="ignore")
    all_rows = list(csv.reader(io.StringIO(text)))
    if not all_rows:
        return _import_rows(conn, [])
    if not _header_map(all_rows[0]):
        raise HTTPException(status_code=400, detail="Couldn't find a medicine name column. The first row should have titles like Name / Item, Company, Supplier.")
    return _import_rows(conn, _table_to_triples(all_rows[0], all_rows[1:]))


@api_router.post("/medicines/import/xlsx")
def import_xlsx(file: UploadFile = File(...), _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Looks through every sheet and uses the best one: a sheet with item + supplier
    columns if there is one (most rows wins), otherwise a sheet with just item names."""
    from openpyxl import load_workbook
    try:
        wb = load_workbook(filename=io.BytesIO(file.file.read()), data_only=True, read_only=True)
    except Exception:
        raise HTTPException(status_code=400, detail="Could not open this Excel file. Please save it as .xlsx and try again.")
    best, best_score = None, (-1, -1)
    for ws in wb.worksheets:
        rows_iter = ws.iter_rows(values_only=True)
        headers = next(rows_iter, None)
        if not headers:
            continue
        cols = _header_map(list(headers))
        if not cols:
            continue
        data = [r for r in rows_iter if r and any(c is not None and str(c).strip() for c in r)]
        score = (1 if "supplier" in cols else 0, len(data))
        if score > best_score:
            best, best_score = (list(headers), data), score
    if best is None:
        raise HTTPException(status_code=400, detail="Couldn't find a medicine name column in any sheet. The first row should have titles like Name / Item, Company, Supplier.")
    return _import_rows(conn, _table_to_triples(*best))


_TOTAL_ROW = re.compile(r"^\s*(grand\s*total|sub\s*total|total|totals|net\s*total)\b", re.I)
IMPORT_FILE_LIMIT = 50 * 1024 * 1024


def _save_file_rates(conn: sqlite3.Connection, admin: dict, rows: list) -> int:
    """Rates from a purchase register (Marg / Busy): the newest one per supplier and medicine is kept,
    like a rate typed by hand, unless a newer rate is already saved."""
    newest = {}
    for i, r in enumerate(rows):
        name = clean_med_name(r["name"])
        k = search_key(name)
        if not k or _TOTAL_ROW.match(name):
            continue
        day = r["date"] or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        cur = newest.get((k, r["supplier"].lower()))
        if cur is None or (day, i) >= (cur["date"], cur["i"]):
            newest[(k, r["supplier"].lower())] = {**r, "name": name, "date": day, "i": i, "key": k}
    keys, saved, now = MedicineKeys(conn), 0, datetime.now(timezone.utc).isoformat()
    for (k, _s), r in list(newest.items())[:20000]:
        sid = _get_or_create_supplier(conn, r["supplier"])
        if not sid:
            continue
        old = conn.execute("SELECT MAX(date) FROM supplier_rates WHERE item_key = ? AND supplier_id = ?", (k, sid)).fetchone()[0]
        if old and old > r["date"]:
            continue
        conn.execute("DELETE FROM supplier_rates WHERE item_key = ? AND supplier_id = ?", (k, sid))
        conn.execute("INSERT INTO supplier_rates (id, medicine_id, medicine_name, item_key, supplier_id, rate, scheme, note, date,"
                     " created_at, by_name) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (new_id(), keys.get(r["name"]), r["name"], k, sid, r["rate"], r["scheme"], "From imported file",
                      r["date"], now, admin.get("name") or ""))
        saved += 1
    return saved


@api_router.post("/medicines/import/file")
def import_file(file: UploadFile = File(...), admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Any item list: Excel (.xlsx / old .xls), CSV, or a Marg / Busy report (title rows on top are fine).
    A purchase register with rates also fills the supplier rates."""
    raw = file.file.read(IMPORT_FILE_LIMIT + 1)
    if len(raw) > IMPORT_FILE_LIMIT:
        raise HTTPException(status_code=400, detail="This file is too large (more than 50 MB).")
    if not raw.strip():
        raise HTTPException(status_code=400, detail="This file is empty.")
    try:
        sheets = soft_import.read_sheets(raw, file.filename or "")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    best, best_score = None, None
    for rows in sheets:
        found = soft_import.find_header(rows, _header_map)
        if not found:
            continue
        at, cols = found
        headers = list(rows[at])
        data = [r for r in rows[at + 1:] if r and any(c is not None and str(c).strip() for c in r)]
        data = [r for r in data if not (cols["name"] < len(r) and _TOTAL_ROW.match(_cell(r[cols["name"]])))]
        score = (1 if "supplier" in cols else 0, len(data))
        if best_score is None or score > best_score:
            best, best_score = (headers, data, cols), score
    if best is None:
        raise HTTPException(status_code=400, detail="Couldn't find a medicine name column. The file should have a row of titles like Item Name, Company, Supplier.")
    headers, data, cols = best
    result = _import_rows(conn, _table_to_triples(headers, data))
    result["rates_saved"] = _save_file_rates(conn, admin, soft_import.rate_rows(headers, data, cols))
    log_activity(conn, admin, "Imported a medicine file", f"{file.filename or 'file'}: {result['added']} new, {result['updated']} updated"
                 + (f", {result['rates_saved']} rates" if result["rates_saved"] else ""))
    return result


@api_router.post("/medicines/import/paste")
def import_paste(payload: PasteImport, _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    lines = [l for l in payload.text.splitlines() if l.strip()]
    if not lines:
        return _import_rows(conn, [])
    all_rows = list(csv.reader(lines, delimiter=payload.delimiter or ","))
    if _header_map(all_rows[0]):
        return _import_rows(conn, _table_to_triples(all_rows[0], all_rows[1:]))
    return _import_rows(conn, _table_to_triples(["name", "company", "supplier"], all_rows))


@api_router.post("/medicines/import/tally")
def import_tally(
    file: UploadFile = File(...),
    update_defaults: bool = Form(False),
    _: dict = Depends(require_admin),
    conn: sqlite3.Connection = Depends(get_db, scope="function"),
):
    """Learn which items come from which party, from Tally Prime purchase bills (XML export).

    Every party an item was bought from is remembered. The default supplier is
    only set for items that don't have one yet, unless update_defaults is on;
    then it becomes the party with the most bills.
    """
    if tally_choice.locked(conn):
        raise HTTPException(status_code=409, detail="Your Tally companies are chosen in Settings, and this file does not say which company it is from. "
                                                    "New bills come in by themselves through the Tally connection.")
    return _import_tally_bytes(conn, file.file.read(), update_defaults)


def _import_tally_bytes(conn: sqlite3.Connection, raw: bytes, update_defaults: bool = False, allow_empty: bool = False,
                        gentle: bool = False, company: str = "", count_only: bool = False) -> dict:
    """company: the Tally company these are from. count_only: save nothing of it, only count (see tally_choice.py)."""
    from tally_import import parse_tally_stream, TooLarge
    limit = 500 * 1024 * 1024
    # Read a piece at a time: one Tally answer can be ~200 MB and the server may have only 1 GB.
    zf = None
    if raw[:2] == b"\x1f\x8b":  # gzip-compressed upload from the Tally computer
        openers = [lambda: gzip.GzipFile(fileobj=io.BytesIO(raw))]
    elif raw[:4] == b"PK\x03\x04":  # a .zip from Export-From-Tally.bat (stock items + months)
        try:
            zf = zipfile.ZipFile(io.BytesIO(raw))
        except zipfile.BadZipFile:
            raise HTTPException(status_code=400, detail="This zip file is damaged. Please export again.")
        infos = [i for i in zf.infolist() if i.filename.lower().endswith(".xml") and not i.is_dir()]
        if len(infos) > 500 or sum(i.file_size for i in infos) > limit:
            raise HTTPException(status_code=400, detail="This zip file is too large.")
        openers = [lambda i=i: zf.open(i) for i in infos]
    else:
        openers = [lambda: io.BytesIO(raw)]

    bills, items, extra = [], [], {}
    try:
        for open_part in openers:
            with open_part() as stream:
                b, it = parse_tally_stream(stream, limit=limit, extra=extra)
            bills.extend(b)
            items.extend(it)
    except TooLarge:
        raise HTTPException(status_code=400, detail="Upload too large")
    except (OSError, EOFError, zipfile.BadZipFile) as e:
        logger.warning("Tally upload damaged: %s", e)
        raise HTTPException(status_code=400, detail="The compressed upload is damaged. It will be sent again.")
    except Exception as e:  # malformed / not a Tally XML file
        logger.warning("Tally import failed: %s", e)
        raise HTTPException(status_code=400, detail="Could not read this file. Please use the file from Export-From-Tally.bat, or export from Tally as XML (Data Interchange).")
    finally:
        if zf is not None:
            zf.close()
    if not bills and not items and not extra and not allow_empty:
        raise HTTPException(status_code=400, detail="No purchase bills or stock items were found in this file.")
    if count_only:
        return _count_tally(conn, bills, items, company)
    # Two-way Tally: closing stock, supplier balances, which items Tally has
    pharmacy.save_stock_levels(conn, extra.get("stock"), search_key, company)
    pharmacy.save_dues(conn, extra.get("dues"), search_key, company)

    new_items = _add_stock_items(conn, items, gentle)
    pharmacy.mark_in_tally(conn, items, search_key)
    result = _apply_tally_bills(conn, bills, update_defaults, gentle, company)
    result["new_medicines"] += new_items
    result["stock_items_found"] = len(items)
    dates = [b.date for b in bills if b.date]
    result["first_bill_date"] = min(dates) if dates else ""
    result["last_bill_date"] = max(dates) if dates else ""
    if dates:
        pharmacy.note_company(conn, company, result["last_bill_date"])
    result["stock_levels"] = len(extra.get("stock") or [])
    result["supplier_balances"] = len(extra.get("dues") or [])
    result["max_alter_id"] = max([b.alter_id for b in bills] or [0])
    return result


def _count_tally(conn: sqlite3.Connection, bills: list, items: list, company: str) -> dict:
    """The first look at a company: what would come in. No medicine, supplier, bill or stock is saved."""
    keys = MedicineKeys(conn)
    names = {clean_med_name(n) for n, _ in items} | {clean_med_name(n) for b in bills for n in b.items}
    tally_choice.add_count(conn, company, "item", [
        (search_key(n), "" if keys.get(n) else "deleted" if _is_deleted_name(conn, n) else "new") for n in sorted(names) if n])
    tally_choice.add_count(conn, company, "bill", [(b.key, b.date) for b in bills])
    tally_choice.count_mark(conn, company, max([b.alter_id for b in bills] or [0]))
    tally_choice.add_count(conn, company, "party", [
        (_alias_key(p), " ".join(p.split())) for p in sorted({b.party for b in bills}) if p])
    return {**_new_tally_result(), "bills_found": len(bills), "stock_items_found": len(items), "counted_only": True, "max_alter_id": 0}


def _new_tally_result() -> dict:
    return {"bills_found": 0, "bills_new": 0, "bills_already_imported": 0,
            "new_medicines": 0, "new_suppliers": 0, "links": 0, "defaults_set": 0}


def _record_tally_bills(conn: sqlite3.Connection, bills: list, result: dict, touched: set, company: str = ""):
    """Record which party each billed item came from. Bills seen before are skipped.
    company: only for companies chosen in Settings (tally_choice.py); otherwise bills are kept without one."""
    result["bills_found"] += len(bills)
    known_suppliers = {r["name"].lower() for r in conn.execute("SELECT name FROM suppliers")}
    now = datetime.now(timezone.utc).isoformat()
    keys = MedicineKeys(conn)
    skip = tally_choice.skipped(conn) if company else {}
    for bill in bills:
        if company and tally_choice.same_old_bill(conn, bill):
            conn.execute("UPDATE tally_bills SET company = ? WHERE key = ?", (company, bill.key))  # it was here already
        bill.key = tally_choice.bill_key(conn, bill.key, company)
        if company:
            if _alias_key(bill.party) in skip and not _known_supplier(conn, bill.party):  # deleted from the new suppliers
                conn.execute("INSERT INTO tally_bills (key, imported_at, company, gone_at) VALUES (?, ?, ?, 'skip')"
                             " ON CONFLICT(key) DO UPDATE SET gone_at = 'skip'", (bill.key, now, company))
                continue
            conn.execute("DELETE FROM tally_bills WHERE key = ? AND gone_at = 'skip'", (bill.key,))
        pharmacy.save_purchase_lines(conn, bill, search_key)  # batches, expiry, free qty (also for bills seen before)
        if conn.execute("SELECT 1 FROM tally_bills WHERE key = ?", (bill.key,)).fetchone():
            result["bills_already_imported"] += 1
            if company:
                conn.execute("UPDATE tally_bills SET gone_at = '' WHERE key = ? AND gone_at != ''", (bill.key,))
            continue
        conn.execute("INSERT INTO tally_bills (key, imported_at) VALUES (?, ?)", (bill.key, now))
        if company:
            conn.execute("UPDATE tally_bills SET company = ? WHERE key = ?", (company, bill.key))
        result["bills_new"] += 1
        if bill.party.lower() not in known_suppliers:
            known_suppliers.add(bill.party.lower())
            result["new_suppliers"] += 1
        before = _known_supplier(conn, bill.party)
        sid = before or _get_or_create_supplier(conn, bill.party)
        if company and sid and not before:  # shown in Settings until an admin has looked at it
            tally_choice.add_count(conn, company, "added", [(sid, " ".join(bill.party.split()))])
        for item in bill.items:
            item = clean_med_name(item)
            if not item:
                continue
            med = conn.execute("SELECT id FROM medicines WHERE name = ? COLLATE NOCASE LIMIT 1", (item,)).fetchone()
            # Written another way ("ARIP MT 2" / "ARIP-MT 2"), or a deleted duplicate: the bill counts
            # for the medicine with the same letters and digits
            mid = med["id"] if med else keys.get(item)
            if not mid and _is_deleted_name(conn, item):
                continue
            if not mid:
                mid = new_id()
                conn.execute("INSERT INTO medicines (id, name, company, default_supplier_id) VALUES (?, ?, '', NULL)", (mid, item))
                med_form.split_new(conn, mid)
                keys.add(item, mid)
                result["new_medicines"] += 1
            existed = conn.execute(
                "SELECT 1 FROM medicine_suppliers WHERE medicine_id = ? AND supplier_id = ?", (mid, sid)
            ).fetchone()
            if existed:
                conn.execute(
                    "UPDATE medicine_suppliers SET bills = bills + 1, last_date = MAX(last_date, ?) "
                    "WHERE medicine_id = ? AND supplier_id = ?", (bill.date, mid, sid))
            else:
                conn.execute(
                    "INSERT INTO medicine_suppliers (medicine_id, supplier_id, bills, last_date) VALUES (?, ?, 1, ?)",
                    (mid, sid, bill.date))
                result["links"] += 1
            touched.add(mid)


def _choose_defaults(conn: sqlite3.Connection, touched: set, update_defaults: bool, result: dict):
    """Default supplier = a party that supplied it in the last 12 months if any (years-old
    suppliers you no longer use don't win just because of old bill counts), most bills first.
    A default the admin picked by hand is kept unless update_defaults; automatic defaults
    follow the data (e.g. when you switch to a new supplier)."""
    recent = (entry_times.shop_now().date() - timedelta(days=365)).strftime("%Y-%m-%d")
    for mid in touched:
        current = conn.execute("SELECT default_supplier_id, default_manual FROM medicines WHERE id = ?", (mid,)).fetchone()
        if not current or (current["default_supplier_id"] and current["default_manual"] and not update_defaults):
            continue
        top = conn.execute(
            "SELECT supplier_id FROM medicine_suppliers WHERE medicine_id = ? "
            "ORDER BY CASE WHEN last_date >= ? THEN 1 ELSE 0 END DESC, bills DESC, last_date DESC LIMIT 1",
            (mid, recent),
        ).fetchone()
        if top and top["supplier_id"] != current["default_supplier_id"]:
            conn.execute("UPDATE medicines SET default_supplier_id = ?, default_manual = ? WHERE id = ?",
                         (top["supplier_id"], 1 if update_defaults and current["default_manual"] else 0, mid))
            result["defaults_set"] += 1


# Uploads from the Tally computer are saved a small batch at a time with a short rest in between,
# so people using Stockbook (adding items, opening pages) never wait behind a big sync.
GENTLE_BATCH_BILLS = 100
GENTLE_BATCH_ITEMS = 500
GENTLE_PAUSE_SECONDS = 0.15


def _rest(conn: sqlite3.Connection):
    conn.commit()  # let other people's saves through
    time.sleep(GENTLE_PAUSE_SECONDS)


def _apply_tally_bills(conn: sqlite3.Connection, bills: list, update_defaults: bool = False, gentle: bool = False,
                       company: str = "") -> dict:
    result = _new_tally_result()
    company = company if company in tally_choice.approved(conn) else ""
    step = GENTLE_BATCH_BILLS if gentle else max(len(bills), 1)
    for i in range(0, len(bills), step):
        touched = set()
        _record_tally_bills(conn, bills[i:i + step], result, touched, company)
        _choose_defaults(conn, touched, update_defaults, result)
        if gentle:
            _rest(conn)
    return result


def _add_stock_items(conn: sqlite3.Connection, items, gentle: bool = False) -> int:
    added = 0
    keys = MedicineKeys(conn)
    for n, (name, _group) in enumerate(items, 1):
        name = clean_med_name(name)
        if name and not keys.get(name) and not _is_deleted_name(conn, name):
            mid = new_id()
            conn.execute("INSERT INTO medicines (id, name, company, default_supplier_id) VALUES (?, ?, '', NULL)", (mid, name))
            med_form.split_new(conn, mid)
            keys.add(name, mid)
            added += 1
        if gentle and n % GENTLE_BATCH_ITEMS == 0:
            _rest(conn)
    return added


# ---------- Direct Tally Prime sync ----------
TALLY_DEFAULTS = {
    "tally_url": "http://localhost:9000",
    "tally_company": "",             # one name per line (or ; separated); empty = the open company
    "tally_auto_minutes": "0",       # 0 = off
    "tally_history_days": "365",     # how far back the first sync reads bills
    "tally_last_sync_date": "",      # YYYY-MM-DD of the last successful sync
    "tally_last_run": "",            # ISO time of the last attempt
    "tally_last_status": "",         # human readable result
    "tally_last_ok": "",             # "1" / "0"
    "tally_last_good": "",           # ISO time of the last sync that read everything (failed ones don't change it)
    "tally_resume": "",              # JSON {company: YYYY-MM-DD} where an interrupted first sync continues
}


def _get_settings(conn: sqlite3.Connection, keys) -> dict:
    found = {r["key"]: r["value"] for r in conn.execute(
        f"SELECT key, value FROM settings WHERE key IN ({','.join('?' * len(keys))})", list(keys))}
    out = {k: found.get(k, TALLY_DEFAULTS.get(k, "")) for k in keys}
    for k in secretbox.SECRET_SETTINGS:
        if k in out:
            out[k] = secretbox.plain_of(k, out[k])
    return out


def _tally_result(conn: sqlite3.Connection, ok: bool, status: str) -> dict:
    """The settings to save after a Tally sync. The time of the last good one stays when a later one fails."""
    st = _get_settings(conn, ["tally_last_run", "tally_last_ok", "tally_last_good"])
    now = datetime.now(timezone.utc).isoformat()
    good = now if ok else st["tally_last_good"] or (st["tally_last_run"] if st["tally_last_ok"] == "1" else "")
    return {"tally_last_run": now, "tally_last_status": status, "tally_last_ok": "1" if ok else "0", "tally_last_good": good}


TALLY_STALE_HOURS = 24


def _older_than(iso: str, hours: float) -> bool:
    try:
        return datetime.now(timezone.utc) - datetime.fromisoformat(iso) > timedelta(hours=hours)
    except (ValueError, TypeError):
        return True


def _tally_health(conn: sqlite3.Connection, agent: dict) -> Optional[dict]:
    """Is what came from Tally up to date? None = Tally was never connected, or it is syncing right now.
    {ok, code, text, last_good}: the screens show the text, so an old "OK" never looks like a fresh one."""
    st = _get_settings(conn, ["tally_last_run", "tally_last_ok", "tally_last_good", "tally_last_status", "tally_auto_minutes",
                              "tally_agent_running"])
    if not (st["tally_last_run"] or agent["tally_agent_seen"]) or agent["tally_agent_running"] or _tally_lock.locked():
        return None
    good = st["tally_last_good"] or (st["tally_last_run"] if st["tally_last_ok"] == "1" else "")
    by_agent = bool(agent["tally_agent_seen"])
    auto = agent["tally_agent_auto"] if by_agent else int(st["tally_auto_minutes"] or 0) > 0
    old = not good or _older_than(good, TALLY_STALE_HOURS)
    try:
        refused = json.loads(_get_settings(conn, ["tally_refused"])["tally_refused"] or "{}")
    except ValueError:
        refused = {}
    if refused.get("at", "") > good and tally_choice.locked(conn):
        code, text = "refused", refused.get("text", "")
    elif tally_choice.locked(conn) and _get_settings(conn, ["tally_list_warning"])["tally_list_warning"]:
        code, text = "bills", _get_settings(conn, ["tally_list_warning"])["tally_list_warning"]
    elif st["tally_agent_running"] == "1":  # began, then nothing more was heard
        code, text = "stopped", "The last sync stopped before it finished. New bills may be missing."
    elif st["tally_last_ok"] == "0":
        code, text = "failed", "The last sync did not finish: " + (st["tally_last_status"] or "no reason was given")
    elif old and not auto:
        code, text = "off", "Automatic sync is off, so newer bills from Tally are not in Stockbook."
    elif old and by_agent and _older_than(agent["tally_agent_seen"], TALLY_STALE_HOURS):
        code, text = "away", "The shop computer with Tally has not connected for more than a day, so newer bills are not in Stockbook."
    elif old:
        code, text = "old", "Nothing has come from Tally for more than a day. Is Tally open on the shop computer, with your company?"
    else:
        code, text = "ok", "Tally is up to date."
    return {"ok": code == "ok", "code": code, "text": text, "last_good": good or None}


def _put_settings(conn: sqlite3.Connection, values: dict):
    if values.get("shop_name") and str(values["shop_name"]).strip():
        try:
            shops.update(shops.current(), name=str(values["shop_name"]).strip()[:80])  # the owner's list of shops
        except Exception:
            logger.exception("Couldn't save the shop name in the list of shops")
    for k, v in values.items():
        if k in secretbox.SECRET_SETTINGS and v and not secretbox.is_sealed(str(v)):
            v = secretbox.seal(str(v))  # never kept as typed
        conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                     (k, "" if v is None else str(v)))


class TallySettingsIn(BaseModel):
    tally_url: str = "http://localhost:9000"
    tally_company: str = ""
    tally_auto_minutes: int = 0
    tally_history_days: int = 365


_tally_lock = threading.Lock()
_tally_progress = {"text": ""}


def _tally_companies(value: str) -> list:
    names = [c.strip() for c in re.split(r"[;\n]", value or "") if c.strip()]
    return names or [None]


def run_tally_sync() -> dict:
    """Pull new stock items and purchase bills from Tally, month by month, with progress.
    The first sync reads the chosen history (up to 10 years); if it's interrupted (Tally closed),
    the next sync continues from where it stopped. Later syncs re-read only the last 7 days."""
    import tally_sync
    with open_db() as conn:
        if tally_choice.locked(conn):  # this way of reading can't tell a company's Tally ID
            raise HTTPException(status_code=409, detail="Your Tally companies are chosen in Settings: they sync through the connector on the shop computer.")
    if not _tally_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="A Tally sync is already running")
    result, touched = _new_tally_result(), set()
    items_total = 0
    try:
        with open_db() as conn:
            s = _get_settings(conn, list(TALLY_DEFAULTS))
        url = (s["tally_url"] or TALLY_DEFAULTS["tally_url"]).strip()
        today = entry_times.shop_now().date()
        first_sync = not s["tally_last_sync_date"]
        if first_sync:
            base_start = today - timedelta(days=max(1, int(s["tally_history_days"] or 365)))
        else:
            # re-read a few days: bills are often entered late; duplicates are skipped
            base_start = datetime.strptime(s["tally_last_sync_date"], "%Y-%m-%d").date() - timedelta(days=7)
        try:
            resume = json.loads(s["tally_resume"] or "{}")
        except ValueError:
            resume = {}
        companies = _tally_companies(s["tally_company"])
        try:
            for company in companies:
                key = company or ""
                label = f" ({company})" if company else ""
                start = base_start
                if first_sync and resume.get(key):
                    start = max(start, datetime.strptime(resume[key], "%Y-%m-%d").date())
                _tally_progress["text"] = f"Reading stock items{label}…"
                items, stock = tally_sync.fetch_items_and_stock(url, company)
                items_total += len(items)
                try:
                    dues = tally_sync.fetch_creditors(url, company)
                except tally_sync.TallyError:
                    dues = []
                with open_db() as conn:
                    result["new_medicines"] += _add_stock_items(conn, items)
                    pharmacy.save_stock_levels(conn, stock, search_key, company or "")
                    pharmacy.save_dues(conn, dues, search_key, company or "")
                    pharmacy.mark_in_tally(conn, items, search_key)
                months = list(tally_sync.month_ranges(start, today))
                for i, (a, b) in enumerate(months, 1):
                    _tally_progress["text"] = f"Reading bills {a:%b %Y}{label} — {i} of {len(months)} months"
                    bills = tally_sync.fetch_purchase_bills(url, a, b, company)
                    with open_db() as conn:
                        _record_tally_bills(conn, bills, result, touched)
                        dates = [x.date for x in bills if x.date]
                        if dates:
                            pharmacy.note_company(conn, company or "", max(dates))
                        if first_sync:
                            resume[key] = f"{b + timedelta(days=1):%Y-%m-%d}"
                            _put_settings(conn, {"tally_resume": json.dumps(resume)})
        except tally_sync.TallyError as e:
            with open_db() as conn:
                _choose_defaults(conn, touched, False, result)
                done = f" (saved so far: {result['bills_new']} bills, {result['new_medicines']} items; " \
                       f"the next sync continues from here)" if result["bills_new"] or result["new_medicines"] else ""
                _put_settings(conn, _tally_result(conn, False, str(e) + done))
            raise HTTPException(status_code=502, detail=str(e))
        with open_db() as conn:
            _choose_defaults(conn, touched, False, result)
            result["stock_items_in_tally"] = items_total
            result["period"] = f"{base_start:%d %b %Y} – {today:%d %b %Y}"
            status = (f"OK: {result['new_medicines']} new items, {result['bills_new']} new bills, "
                      f"{result['new_suppliers']} new suppliers")
            _put_settings(conn, {"tally_last_sync_date": f"{today:%Y-%m-%d}", "tally_resume": "",
                                 **_tally_result(conn, True, status)})
        logger.info("Tally sync: %s", status)
        return result
    finally:
        _tally_progress["text"] = ""
        _tally_lock.release()


@api_router.get("/tally/settings")
def get_tally_settings(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    out = _get_settings(conn, list(TALLY_DEFAULTS))
    out["tally_running"] = _tally_lock.locked()
    out["tally_progress"] = _tally_progress["text"]
    out.update(_agent_state(conn))
    out["tally_health"] = _tally_health(conn, out)
    return out


@api_router.get("/tally/health")
def get_tally_health(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """For the home screen: is what came from Tally up to date, and was Tally ever connected (set_up)?"""
    agent = _agent_state(conn)
    return {"health": _tally_health(conn, agent),
            "set_up": bool(agent["tally_agent_seen"] or _get_settings(conn, ["tally_last_run"])["tally_last_run"])}


@api_router.put("/tally/settings")
def put_tally_settings(payload: TallySettingsIn, _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    url = payload.tally_url.strip() or TALLY_DEFAULTS["tally_url"]
    if not url.startswith(("http://", "https://")):
        url = "http://" + url
    before = _get_settings(conn, ["tally_url", "tally_company", "tally_history_days"])
    values = {
        "tally_url": url,
        "tally_company": "\n".join(c for c in _tally_companies(payload.tally_company) if c),
        "tally_auto_minutes": max(0, min(payload.tally_auto_minutes, 24 * 60)),
        "tally_history_days": max(1, min(payload.tally_history_days, 3660)),
    }
    # Pointing at a different Tally / company, or asking for more history: read the history again
    if (values["tally_url"] != before["tally_url"] or values["tally_company"] != before["tally_company"]
            or int(values["tally_history_days"]) > int(before["tally_history_days"] or 0)):
        values["tally_last_sync_date"] = ""
        values["tally_resume"] = ""
    _put_settings(conn, values)
    return get_tally_settings({}, conn)


@api_router.post("/tally/sync")
def tally_sync_now(wait: bool = False, _: dict = Depends(require_admin)):
    """Start a sync in the background (the Settings page shows progress). wait=true runs it here."""
    if wait:
        return run_tally_sync()
    if _tally_lock.locked():
        raise HTTPException(status_code=409, detail="A Tally sync is already running")

    def _bg():
        try:
            run_tally_sync()
        except HTTPException as e:
            logger.warning("Tally sync: %s", e.detail)
        except Exception:
            logger.exception("Tally sync failed")
            with open_db() as conn:
                _put_settings(conn, _tally_result(conn, False, "Sync failed unexpectedly — see the Stockbook window"))

    threading.Thread(target=contextvars.copy_context().run, args=(_bg,), daemon=True, name="tally-sync").start()
    return {"started": True}


def _tally_auto_loop(stop_event):
    """Background: sync with Tally every N minutes when auto sync is switched on."""
    while not stop_event.wait(60):
        _each_shop(_tally_auto_shop, remember_off=True)


def _tally_auto_shop():
    try:
        with open_db() as conn:
            s = _get_settings(conn, ["tally_auto_minutes", "tally_last_run"])
            if tally_choice.locked(conn):
                return
        minutes = int(s["tally_auto_minutes"] or 0)
        if minutes <= 0:
            return False
        if _tally_lock.locked():
            return
        last = s["tally_last_run"]
        if last and datetime.now(timezone.utc) - datetime.fromisoformat(last) < timedelta(minutes=minutes):
            return
        run_tally_sync()
    except HTTPException as e:
        logger.warning("Auto Tally sync: %s", e.detail)
    except Exception:
        logger.exception("Auto Tally sync failed")


# ---------- Logs (daily short-item notes) ----------
EMPLOYEE_HIDDEN_LOG_FIELDS = ("supplier_id", "status", "ordered_supplier_id", "ordered_at", "ordered_by_name")


def _log_supplier_ids(conn: sqlite3.Connection, log_id: str) -> List[str]:
    return [r["supplier_id"] for r in conn.execute(
        "SELECT supplier_id FROM log_suppliers WHERE log_id = ? ORDER BY position", (log_id,))]


def _fit_section(conn: sqlite3.Connection, log_id: str):
    """An item belongs in a section its supplier deals in: noted under Ethical but its supplier is
    Rama Ayurvedic (deals only in Ayurvedic) -> it moves to Ayurvedic. Decided by the item's first
    (default) supplier; suppliers with no sections set change nothing."""
    r = conn.execute("SELECT l.category, s.deals_in FROM logs l JOIN suppliers s ON s.id = l.supplier_id WHERE l.id = ?",
                     (log_id,)).fetchone()
    if not r or not r["deals_in"]:
        return
    deals = r["deals_in"].split(",")
    if r["category"] not in deals:
        conn.execute("UPDATE logs SET category = ? WHERE id = ?", (deals[0], log_id))


def _fit_supplier_items(conn: sqlite3.Connection, supplier_id: str):
    """After a supplier's sections change: move the items on today's board (and later) to match."""
    for r in conn.execute("SELECT id FROM logs WHERE supplier_id = ? AND date >= ?", (supplier_id, today_str())).fetchall():
        _fit_section(conn, r["id"])


def _set_log_suppliers(conn: sqlite3.Connection, log_id: str, supplier_ids: List[str]):
    """Replace the supplier lists an item appears in. Keeps logs.supplier_id (first list)
    and status in sync, and clears the 'ordered' tick if that supplier is no longer listed."""
    ids = []
    for s in supplier_ids:
        if s and s not in ids:
            ids.append(s)
    conn.execute("DELETE FROM log_suppliers WHERE log_id = ?", (log_id,))
    for pos, sid in enumerate(ids):
        conn.execute("INSERT INTO log_suppliers (log_id, supplier_id, position) VALUES (?, ?, ?)", (log_id, sid, pos))
    conn.execute(
        "UPDATE logs SET supplier_id = ?, status = ? WHERE id = ?",
        (ids[0] if ids else None, "assigned" if ids else "unassigned", log_id),
    )
    ordered = conn.execute("SELECT ordered_supplier_id FROM logs WHERE id = ?", (log_id,)).fetchone()
    if ordered and ordered["ordered_supplier_id"] and ordered["ordered_supplier_id"] not in ids:
        conn.execute("UPDATE logs SET ordered_supplier_id = NULL, ordered_at = NULL, ordered_by_name = NULL WHERE id = ?", (log_id,))
    _fit_section(conn, log_id)


def _decorate_logs(conn: sqlite3.Connection, logs: List[dict]) -> List[dict]:
    """Admin only. Adds to each log:
      suppliers        [{id, name}] lists the item appears in (first = default)
      ordered_supplier_name
      alt_suppliers    other suppliers this medicine is known to come from, not yet listed
      offers           visiting suppliers who ticked "I can bring this" on the Desk
    """
    names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM suppliers")}
    by_log = {}
    ids = [l["id"] for l in logs]
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        for r in conn.execute(
            f"SELECT log_id, supplier_id FROM log_suppliers WHERE log_id IN ({','.join('?' * len(chunk))}) "
            "ORDER BY position", chunk):
            if r["supplier_id"] in names:
                by_log.setdefault(r["log_id"], []).append({"id": r["supplier_id"], "name": names[r["supplier_id"]]})
    links = _supplier_links(conn, [l["medicine_id"] for l in logs])
    offers = desk.offers_for(conn, ids)
    for l in logs:
        l["offers"] = offers.get(l["id"], [])
        l["suppliers"] = by_log.get(l["id"], [])
        listed = {s["id"] for s in l["suppliers"]}
        l["alt_suppliers"] = [s for s in links.get(l["medicine_id"], []) if s["id"] not in listed]
        l["ordered_supplier_name"] = names.get(l.get("ordered_supplier_id"))
    rates.best_for_logs(conn, logs, search_key, _find_supplier)
    return logs


def _get_log(conn: sqlite3.Connection, log_id: str) -> Optional[dict]:
    return row(conn.execute("SELECT * FROM logs WHERE id = ?", (log_id,)).fetchone())


def _get_log_decorated(conn: sqlite3.Connection, log_id: str) -> dict:
    log = _get_log(conn, log_id)
    if not log:
        raise HTTPException(status_code=404, detail="Not found")
    return _decorate_logs(conn, [log])[0]


def _remove_photo_file(filename: Optional[str]):
    if filename:
        try:
            (shop_photos() / Path(filename).name).unlink()
        except OSError:
            pass


TRASH_DAYS = 30


def _purge_trash(conn: sqlite3.Connection):
    cutoff = (datetime.now(timezone.utc) - timedelta(days=TRASH_DAYS)).isoformat()
    for r in conn.execute("SELECT data FROM deleted_logs WHERE deleted_at < ?", (cutoff,)).fetchall():
        try:
            _remove_photo_file(json.loads(r["data"]).get("photo"))
        except (ValueError, AttributeError):
            pass
    conn.execute("DELETE FROM deleted_logs WHERE deleted_at < ?", (cutoff,))


def _delete_logs(conn: sqlite3.Connection, log_ids: List[str], by: Optional[dict] = None) -> int:
    """Delete noted items. They go to the trash for 30 days (photo kept) so an admin can bring them back."""
    now = datetime.now(timezone.utc).isoformat()
    for start in range(0, len(log_ids), 500):
        chunk = log_ids[start:start + 500]
        marks = ",".join("?" * len(chunk))
        sups = {}
        for r in conn.execute(f"SELECT log_id, supplier_id FROM log_suppliers WHERE log_id IN ({marks}) ORDER BY position", chunk):
            sups.setdefault(r["log_id"], []).append(r["supplier_id"])
        for l in rows(conn.execute(f"SELECT * FROM logs WHERE id IN ({marks})", chunk)):
            l["_suppliers"] = sups.get(l["id"], [])
            conn.execute("INSERT OR REPLACE INTO deleted_logs (id, deleted_at, deleted_by, data) VALUES (?, ?, ?, ?)",
                         (l["id"], now, (by or {}).get("name", ""), json.dumps(l)))
        conn.execute(f"DELETE FROM log_suppliers WHERE log_id IN ({marks})", chunk)
        conn.execute(f"DELETE FROM logs WHERE id IN ({marks})", chunk)
    _purge_trash(conn)
    return len(log_ids)


def _own_log_or_admin(conn: sqlite3.Connection, log_id: str, user: dict) -> dict:
    log = _get_log(conn, log_id)
    if not log or (user.get("role") != "admin" and log["added_by_id"] != user["id"]):
        raise HTTPException(status_code=404, detail="Not found")
    return log


@api_router.post("/logs/{log_id}/photo")
def upload_log_photo(log_id: str, file: UploadFile = File(...), user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Attach a photo of the medicine (employees: only to their own entries). Replaces any earlier photo."""
    log = _own_log_or_admin(conn, log_id, user)
    ext = PHOTO_TYPES.get((file.content_type or "").lower())
    if not ext:
        raise HTTPException(status_code=400, detail="Please attach a photo (JPG, PNG or WebP)")
    data = file.file.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=400, detail="Photo is too large (max 8 MB)")
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")
    filename = f"{log_id}-{secrets.token_hex(4)}{ext}"
    (shop_photos() / filename).write_bytes(data)
    conn.execute("UPDATE logs SET photo = ? WHERE id = ?", (filename, log_id))
    _remove_photo_file(log["photo"])
    return {"ok": True, "photo": filename}


@api_router.get("/logs/{log_id}/photo")
def get_log_photo(log_id: str, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    log = _own_log_or_admin(conn, log_id, user)
    path = shop_photos() / Path(log["photo"] or "").name if log["photo"] else None
    if not path or not path.is_file():
        raise HTTPException(status_code=404, detail="No photo")
    return FileResponse(str(path), headers={"Cache-Control": "private, max-age=3600"})


@api_router.delete("/logs/{log_id}/photo")
def delete_log_photo(log_id: str, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    log = _own_log_or_admin(conn, log_id, user)
    conn.execute("UPDATE logs SET photo = NULL WHERE id = ?", (log_id,))
    _remove_photo_file(log["photo"])
    return {"ok": True}


@api_router.post("/logs")
def create_log(payload: LogCreate, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    name = clean_med_name(payload.medicine_name)
    if not name:
        raise HTTPException(status_code=400, detail="Medicine name required")
    client_id = (payload.client_id or "").strip()[:80] or None
    if client_id:
        existing = conn.execute("SELECT id, added_by_id FROM logs WHERE client_id = ?", (client_id,)).fetchone()
        if existing and existing["added_by_id"] == user["id"]:
            # Sent again after a lost connection: it is already here
            found = _get_log(conn, existing["id"])
            if user.get("role") != "admin":
                return {k: v for k, v in found.items() if k not in EMPLOYEE_HIDDEN_LOG_FIELDS}
            return _get_log_decorated(conn, existing["id"])
        if existing:
            client_id = None
        else:
            # It arrived earlier (the phone never got the answer) and was deleted since: it must not come back
            gone = conn.execute("SELECT data FROM deleted_logs WHERE json_extract(data, '$.client_id') = ? "
                                "AND json_extract(data, '$.added_by_id') = ?", (client_id, user["id"])).fetchone()
            if gone:
                d = json.loads(gone["data"])
                hide = ("_suppliers",) + (() if user.get("role") == "admin" else tuple(EMPLOYEE_HIDDEN_LOG_FIELDS))
                return {**{k: v for k, v in d.items() if k not in hide}, "already_deleted": True}
    category = _category(payload.category)
    if category and category not in CATEGORIES:
        raise HTTPException(status_code=400, detail=f"Category must be {CATEGORY_HELP}")
    if not category and user.get("role") != "admin":
        raise HTTPException(status_code=400, detail=f"Please choose {CATEGORY_HELP}")
    med = None
    if payload.medicine_id:
        med = conn.execute("SELECT * FROM medicines WHERE id = ?", (payload.medicine_id,)).fetchone()
    if med is None:
        # Try an exact (case-insensitive) name match
        med = conn.execute("SELECT * FROM medicines WHERE name = ? COLLATE NOCASE LIMIT 1", (name,)).fetchone()
        if med is None:  # "Tab Rosuvas 10": the name and the form of one in the list
            med = _same_title(conn, name)
    medicine_id, company, supplier_id = None, "", None
    supplier_ids = []
    typed_company = " ".join((payload.company or "").split())[:80]
    if med is not None:
        medicine_id, name, company, supplier_id = med["id"], med["name"], med["company"] or "", med["default_supplier_id"]
        if typed_company and not company:  # remember it for next time
            conn.execute("UPDATE medicines SET company = ? WHERE id = ?", (typed_company, medicine_id))
        # The item goes only into its default supplier's list. The other suppliers it is known to
        # come from ("Also from") show on the card, to add it there with one tap if needed.
        if not supplier_id:
            known = _supplier_links(conn, [medicine_id]).get(medicine_id, [])
            supplier_id = known[0]["id"] if known else None
        supplier_ids = [supplier_id] if supplier_id else []
    chosen = payload.supplier_id if user.get("role") == "admin" else None  # employees never choose a supplier
    if chosen:
        if not conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (chosen,)).fetchone():
            raise HTTPException(status_code=400, detail="Supplier not found")
        supplier_id, supplier_ids = chosen, [chosen]

    now = datetime.now(timezone.utc)
    when = entry_times.work_out(now, payload.noted_at, payload.sent_at, payload.seen_server, payload.seen_phone)
    doc = {
        "id": new_id(),
        "medicine_id": medicine_id,
        "medicine_name": name,
        "company": typed_company or company,
        "quantity": payload.quantity.strip(),
        "supplier_id": supplier_id,
        # The board of the day it was written. Not ordered yet = it moves on to today's board like any other item
        "date": when.noted_day,
        "created_at": now.isoformat(),  # when the server got it
        **when._asdict(),
        "added_by_id": user["id"],
        "added_by_name": user["name"],
        "status": "assigned" if supplier_id else "unassigned",
        "category": category,
        "urgent": 1 if payload.urgent and _urgent_on(conn) else 0,
        "client_id": client_id,
        "order_qty": (payload.order_qty or "").strip()[:60],
    }
    there = migrations.columns(conn, "logs")  # a database that could not be updated doesn't have the newest ones
    new = {k: v for k, v in doc.items() if k in there}
    try:
        conn.execute(f"INSERT INTO logs ({', '.join(new)}) VALUES ({', '.join('?' * len(new))})", list(new.values()))
    except sqlite3.IntegrityError:
        # The same entry sent twice at the same moment: the other one was quicker, and it is asked for again
        raise HTTPException(status_code=503, detail="This entry is being saved already. Please try again.")
    doc["photo"] = None
    learned = False
    if chosen:
        medicine_id, learned = _make_default_supplier(conn, doc, chosen)
    _set_log_suppliers(conn, doc["id"], supplier_ids)
    doc["category"] = conn.execute("SELECT category FROM logs WHERE id = ?", (doc["id"],)).fetchone()["category"]
    code = barcode_key(payload.barcode or "")
    if code:
        conn.execute("INSERT OR REPLACE INTO barcodes (code, medicine_id, medicine_name, created_at) VALUES (?, ?, ?, ?)",
                     (code, medicine_id, name, doc["created_at"]))
    log_activity(conn, user, "Noted item" + (" (URGENT)" if payload.urgent else ""),
                 f"{name} — qty {doc['quantity']}" + (f", required {doc['order_qty']}" if doc["order_qty"] else "")
                 + (" (supplier saved as default)" if learned else ""))
    if user.get("role") != "admin":
        # Employees never see supplier info
        return {k: v for k, v in doc.items() if k not in EMPLOYEE_HIDDEN_LOG_FIELDS}
    out = _get_log_decorated(conn, doc["id"])
    if chosen:
        out["learned"] = learned
    return out


@api_router.get("/logs")
def list_logs(date: Optional[str] = None, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    if not date or date == today_str():
        _carry_forward(conn)
    sql, params = "SELECT * FROM logs WHERE date = ?", [date or today_str()]
    if user.get("role") != "admin":
        sql += " AND added_by_id = ?"
        params.append(user["id"])
    found = rows(conn.execute(sql + " ORDER BY created_at DESC", params))
    if user.get("role") == "admin":
        return _decorate_logs(conn, found)
    # Employees never see supplier info
    return [{k: v for k, v in f.items() if k not in EMPLOYEE_HIDDEN_LOG_FIELDS} for f in found]


@api_router.get("/logs/same")
def same_on_board(medicine_name: str = "", medicine_id: Optional[str] = None, user: dict = Depends(get_current_user),
                  conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Before noting an item: is the same medicine already on today's list and not ordered yet?
    (so it isn't noted twice). mine = the person asking noted it (they may change its quantity)."""
    key = search_key(medicine_name)
    if not key and not medicine_id:
        return []
    found = conn.execute(
        "SELECT id, medicine_name, quantity, added_by_id, added_by_name, category FROM logs "
        "WHERE date = ? AND ordered_supplier_id IS NULL AND (medicine_id = ? OR sbkey(medicine_name) = ?) "
        "ORDER BY created_at DESC LIMIT 5", (today_str(), medicine_id or "\x00", key or "\x00")).fetchall()
    return [{"id": r["id"], "medicine_name": r["medicine_name"], "quantity": r["quantity"], "added_by_name": r["added_by_name"],
             "category": r["category"], "mine": r["added_by_id"] == user.get("id")} for r in found]


def _carry_forward(conn: sqlite3.Connection) -> int:
    """Items still not ordered at the end of a day move to today's board, so nothing is forgotten.
    Ordered items stay on their own day (History)."""
    st = _get_settings(conn, ["carry_forward", "carry_forward_since"])
    if st.get("carry_forward") != "1":
        return 0
    today = today_str()
    since = st.get("carry_forward_since") or today
    return conn.execute(
        "UPDATE logs SET date = ? WHERE date < ? AND date >= ? AND ordered_supplier_id IS NULL",
        (today, today, since)).rowcount


class UrgentIn(BaseModel):
    urgent: bool


@api_router.put("/logs/{log_id}/urgent")
def set_log_urgent(log_id: str, payload: UrgentIn, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    log = _own_log_or_admin(conn, log_id, user)
    if payload.urgent and not _urgent_on(conn):
        raise HTTPException(status_code=400, detail="Urgent is turned off in Settings")
    conn.execute("UPDATE logs SET urgent = ? WHERE id = ?", (1 if payload.urgent else 0, log_id))
    log_activity(conn, user, "Marked urgent" if payload.urgent else "Not urgent any more", log["medicine_name"])
    found = _get_log(conn, log_id)
    if user.get("role") != "admin":
        return {k: v for k, v in found.items() if k not in EMPLOYEE_HIDDEN_LOG_FIELDS}
    return _get_log_decorated(conn, log_id)


@api_router.get("/logs/feed")
def logs_feed(since: Optional[str] = None, _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """New items since a time, for notifications on the admin's phone/computer."""
    now = datetime.now(timezone.utc).isoformat()
    if not since:
        return {"now": now, "items": []}
    found = rows(conn.execute(
        "SELECT id, medicine_name, quantity, urgent, added_by_id, added_by_name, created_at, category FROM logs "
        "WHERE created_at > ? ORDER BY created_at LIMIT 50", (since,)))
    if not _urgent_on(conn):  # urgent turned off: no urgent alerts (phone app included)
        for f in found:
            f["urgent"] = 0
    return {"now": now, "items": found}


def _learn_supplier(conn: sqlite3.Connection, log: dict, supplier_id: str) -> tuple:
    """Stockbook remembers: when the admin puts a noted item in a supplier's list, that medicine
    is linked to the supplier, and if it had no supplier yet, this one becomes its default, so next
    time it goes to that list by itself. Returns (medicine_id, became_default)."""
    medicine_id = log.get("medicine_id")
    med = conn.execute("SELECT id, default_supplier_id FROM medicines WHERE id = ?", (medicine_id,)).fetchone() if medicine_id else None
    if not med:
        name = clean_med_name(log.get("medicine_name"))
        med = conn.execute("SELECT id, default_supplier_id FROM medicines WHERE name = ? COLLATE NOCASE LIMIT 1", (name,)).fetchone() if name else None
        if not med and name:
            med = same_key_medicine(conn, name)
    became_default = False
    if med:
        medicine_id = med["id"]
        if not med["default_supplier_id"]:
            conn.execute("UPDATE medicines SET default_supplier_id = ?, default_manual = 1 WHERE id = ?", (supplier_id, medicine_id))
            became_default = True
    else:
        name = clean_med_name(log.get("medicine_name"))
        if not name:
            return None, False
        medicine_id = new_id()
        conn.execute("INSERT INTO medicines (id, name, company, default_supplier_id, default_manual) VALUES (?, ?, ?, ?, 1)",
                     (medicine_id, name, log.get("company") or "", supplier_id))
        med_form.split_new(conn, medicine_id)
        became_default = True
    _link_supplier(conn, medicine_id, supplier_id)
    conn.execute("UPDATE logs SET medicine_id = ? WHERE id = ?", (medicine_id, log["id"]))
    return medicine_id, became_default


def _make_default_supplier(conn: sqlite3.Connection, log: dict, supplier_id: str) -> tuple:
    """The admin chose this supplier for the medicine: it becomes the default, whatever the default was.
    The old default stays as "Also from". Returns (medicine_id, default_changed)."""
    medicine_id, changed = _learn_supplier(conn, log, supplier_id)
    if medicine_id and not changed:
        old = conn.execute("SELECT default_supplier_id FROM medicines WHERE id = ?", (medicine_id,)).fetchone()[0]
        _link_supplier(conn, medicine_id, old)
        conn.execute("UPDATE medicines SET default_supplier_id = ?, default_manual = 1 WHERE id = ?", (supplier_id, medicine_id))
        changed = old != supplier_id
    return medicine_id, changed


@api_router.put("/logs/{log_id}/assign")
def assign_log_supplier(log_id: str, payload: LogAssignSupplier, admin: dict = Depends(require_admin), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    log = _get_log(conn, log_id)
    if not log:
        raise HTTPException(status_code=404, detail="Not found")
    if payload.supplier_id and not conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (payload.supplier_id,)).fetchone():
        raise HTTPException(status_code=400, detail="Supplier not found")
    conflicts.still_same(conn, log_activity, admin, saw, log["medicine_name"], {"supplier_ids": _log_supplier_ids(conn, log_id)},
                         {"supplier_ids": "In the lists of"}, action="Move", show=_supplier_names(conn))
    snap = _snapshot(conn, log_ids=[log_id])
    medicine_id = log["medicine_id"]
    learned = False
    if payload.supplier_id and not payload.remember:
        medicine_id, learned = _learn_supplier(conn, log, payload.supplier_id)
    elif payload.remember and payload.supplier_id:
        medicine_id, _ = _make_default_supplier(conn, log, payload.supplier_id)
        if payload.forget_from and payload.from_supplier_id and payload.from_supplier_id != payload.supplier_id and medicine_id:
            conn.execute("DELETE FROM medicine_suppliers WHERE medicine_id = ? AND supplier_id = ?", (medicine_id, payload.from_supplier_id))
    conn.execute("UPDATE logs SET medicine_id = ? WHERE id = ?", (medicine_id, log_id))

    current = _log_supplier_ids(conn, log_id)
    dest = payload.supplier_id
    if dest and not conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (dest,)).fetchone():
        raise HTTPException(status_code=400, detail="Supplier not found")
    if dest is None:
        new = []  # dragged to Unassigned: take it out of every list
    elif payload.from_supplier_id and payload.from_supplier_id in current:
        # dragged from one supplier list to another: swap just that list
        new = [dest if s == payload.from_supplier_id else s for s in current]
    else:
        new = [dest]
    _set_log_suppliers(conn, log_id, new)
    dname = conn.execute("SELECT name FROM suppliers WHERE id = ?", (dest,)).fetchone() if dest else None
    log_activity(conn, admin, "Moved item", f"{log['medicine_name']} → {dname['name'] if dname else 'Unassigned'}"
                 + (" (saved as default)" if (payload.remember or learned) and dest else ""))
    out = _get_log_decorated(conn, log_id)
    out["learned"] = bool(learned or (payload.remember and dest))
    out["undo"] = _save_undo(conn, snap, f"Moved {log['medicine_name']}")
    return out


@api_router.post("/logs/{log_id}/suppliers")
def add_log_supplier(log_id: str, payload: LogSupplierAdd, _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Also show this item in another supplier's list. The medicine remembers this supplier too
    (and takes it as default only if it had none)."""
    log = _get_log(conn, log_id)
    if not log:
        raise HTTPException(status_code=404, detail="Not found")
    if not conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (payload.supplier_id,)).fetchone():
        raise HTTPException(status_code=400, detail="Supplier not found")
    snap = _snapshot(conn, log_ids=[log_id])
    _, learned = _learn_supplier(conn, log, payload.supplier_id)
    _set_log_suppliers(conn, log_id, _log_supplier_ids(conn, log_id) + [payload.supplier_id])
    out = _get_log_decorated(conn, log_id)
    out["learned"] = learned
    out["undo"] = _save_undo(conn, snap, f"Added {log['medicine_name']} to a supplier list")
    return out


@api_router.delete("/logs/{log_id}/suppliers/{supplier_id}")
def remove_log_supplier(log_id: str, supplier_id: str, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Take the item out of one supplier's list. If that was its last list, the item is deleted."""
    log = _get_log(conn, log_id)
    if not log:
        raise HTTPException(status_code=404, detail="Not found")
    snap = _snapshot(conn, log_ids=[log_id])
    remaining = [s for s in _log_supplier_ids(conn, log_id) if s != supplier_id]
    if not remaining:
        _delete_logs(conn, [log_id], admin)
        log_activity(conn, admin, "Deleted item", log["medicine_name"])
        return {"deleted": True, "undo": _save_undo(conn, snap, f"Deleted {log['medicine_name']}")}
    _set_log_suppliers(conn, log_id, remaining)
    out = _get_log_decorated(conn, log_id)
    out["undo"] = _save_undo(conn, snap, f"Removed {log['medicine_name']} from a list")
    return out


@api_router.put("/logs/{log_id}/order")
def set_log_ordered(log_id: str, payload: LogOrder, admin: dict = Depends(require_admin), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Tick (supplier_id) or untick (null) 'ordered'. In the other supplier lists the
    item then shows as crossed out with 'ordered to <supplier>'."""
    log = _get_log(conn, log_id)
    if not log:
        raise HTTPException(status_code=404, detail="Not found")
    ok = conflicts.combine(conn, log_activity, admin, saw, log["medicine_name"], log, {"ordered_supplier_id": payload.supplier_id},
                           {"ordered_supplier_id": "Ordered from"}, show=_supplier_names(conn))
    if not ok:  # this person changed nothing, someone else did meanwhile: theirs stays
        return _get_log_decorated(conn, log_id)
    sname = conn.execute("SELECT name FROM suppliers WHERE id = ?", (payload.supplier_id,)).fetchone() if payload.supplier_id else None
    log_activity(conn, admin, "Ordered" if payload.supplier_id else "Not ordered", log["medicine_name"] + (f" → {sname['name']}" if sname else ""))
    if payload.supplier_id is None:
        conn.execute("UPDATE logs SET ordered_supplier_id = NULL, ordered_at = NULL, ordered_by_name = NULL WHERE id = ?", (log_id,))
    else:
        if payload.supplier_id not in _log_supplier_ids(conn, log_id):
            raise HTTPException(status_code=400, detail="This item is not in that supplier's list")
        conn.execute(
            "UPDATE logs SET ordered_supplier_id = ?, ordered_at = ?, ordered_by_name = ? WHERE id = ?",
            (payload.supplier_id, datetime.now(timezone.utc).isoformat(), admin["name"], log_id),
        )
    return _get_log_decorated(conn, log_id)


class LogOrderBulk(BaseModel):
    supplier_id: str
    log_ids: List[str]
    ordered: bool = True


@api_router.post("/logs/order-bulk")
def set_logs_ordered_bulk(payload: LogOrderBulk, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Select all in a supplier's column: tick (or untick) every item there in one go.
    Items already ordered to another supplier are left as they are."""
    sup = conn.execute("SELECT name FROM suppliers WHERE id = ?", (payload.supplier_id,)).fetchone()
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier not found")
    now = datetime.now(timezone.utc).isoformat()
    changed = []
    for log_id in dict.fromkeys(payload.log_ids):
        log = _get_log(conn, log_id)
        if not log or payload.supplier_id not in _log_supplier_ids(conn, log_id):
            continue
        cur = log.get("ordered_supplier_id")
        if payload.ordered and not cur:
            conn.execute("UPDATE logs SET ordered_supplier_id = ?, ordered_at = ?, ordered_by_name = ? WHERE id = ?",
                         (payload.supplier_id, now, admin["name"], log_id))
        elif not payload.ordered and cur == payload.supplier_id:
            conn.execute("UPDATE logs SET ordered_supplier_id = NULL, ordered_at = NULL, ordered_by_name = NULL WHERE id = ?", (log_id,))
        else:
            continue
        changed.append(log_id)
    if changed:
        log_activity(conn, admin, "Ordered" if payload.ordered else "Not ordered", f"{len(changed)} item(s) → {sup['name']} (select all)")
    return {"changed": len(changed), "logs": [_get_log_decorated(conn, i) for i in changed]}


ENTRY_LABELS = {"medicine_name": "Medicine", "quantity": "Quantity left", "category": "Section", "order_qty": "Quantity required"}


@api_router.put("/logs/{log_id}")
def update_log(log_id: str, payload: LogUpdate, user: dict = Depends(get_current_user), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Change a noted item. Employees can change their own items (name, quantity left, section);
    the admin can change any item, and the quantity to order."""
    is_admin = user.get("role") == "admin"
    before = _own_log_or_admin(conn, log_id, user)
    upd = {}
    if payload.medicine_name is not None:
        name = payload.medicine_name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Medicine name required")
        upd["medicine_name"] = name
    if payload.quantity is not None:
        upd["quantity"] = payload.quantity.strip()
    if payload.category is not None:
        cat = _category(payload.category)
        if cat and cat not in CATEGORIES:
            raise HTTPException(status_code=400, detail=f"Category must be {CATEGORY_HELP}")
        if not cat and not is_admin:
            raise HTTPException(status_code=400, detail="Choose a section")
        upd["category"] = cat
    if payload.order_qty is not None:  # employees: on their own items (checked above)
        upd["order_qty"] = payload.order_qty.strip()[:60]
    if not upd:
        raise HTTPException(status_code=400, detail="Nothing to update")
    upd = conflicts.combine(conn, log_activity, user, saw, before["medicine_name"], before, upd, ENTRY_LABELS,
                            show=lambda f, v: section_label(v) if f == "category" else v,
                            money=("order_qty",), rec=f"entry:{log_id}", need_seen=())  # no amount of money: older copies go on
    if not upd:  # everything in it was changed by someone else, and nothing by this person
        now = _get_log_decorated(conn, log_id)
        return now if is_admin else {k: v for k, v in now.items() if k in before and k not in EMPLOYEE_HIDDEN_LOG_FIELDS}
    if upd.get("medicine_name") and upd["medicine_name"] != before["medicine_name"]:
        # A new name: it is now that medicine (or a medicine not in the database yet)
        med = conn.execute("SELECT id, company FROM medicines WHERE name = ? COLLATE NOCASE LIMIT 1",
                           (clean_med_name(upd["medicine_name"]),)).fetchone()
        upd["medicine_id"] = med["id"] if med else None
        upd["company"] = (med["company"] or "") if med else ""
    snap = _snapshot(conn, log_ids=[log_id])
    sets = ", ".join(f"{k} = ?" for k in upd)
    conn.execute(f"UPDATE logs SET {sets} WHERE id = ?", list(upd.values()) + [log_id])
    if upd.get("medicine_id") and not _log_supplier_ids(conn, log_id):
        # Was in no supplier list: goes to the medicine's supplier, as a new note would
        d = conn.execute("SELECT default_supplier_id FROM medicines WHERE id = ?", (upd["medicine_id"],)).fetchone()
        sid = d["default_supplier_id"] if d else None
        if not sid:
            known = _supplier_links(conn, [upd["medicine_id"]]).get(upd["medicine_id"], [])
            sid = known[0]["id"] if known else None
        if sid:
            _set_log_suppliers(conn, log_id, [sid])
    if "category" in upd:
        _fit_section(conn, log_id)  # stays in a section its supplier deals in
        upd["category"] = conn.execute("SELECT category FROM logs WHERE id = ?", (log_id,)).fetchone()["category"]
    changed = set(upd) - {"medicine_id", "company"}
    if changed == {"order_qty"}:
        log_activity(conn, user, "Order quantity", f"{before['medicine_name']}: {upd['order_qty'] or '—'}")
    elif changed == {"category"} and upd["category"] != before.get("category"):
        log_activity(conn, user, "Moved item to another section",
                     f"{before['medicine_name']}: {section_label(before.get('category'))} → {section_label(upd['category'])}")
    else:
        log_activity(conn, user, "Edited item", f"{before['medicine_name']} (qty {before['quantity']}) → "
                     f"{upd.get('medicine_name', before['medicine_name'])} (qty {upd.get('quantity', before['quantity'])})"
                     + (f", section {section_label(upd['category'])}" if "category" in upd and upd["category"] != before.get("category") else ""))
    if not is_admin:  # employees never see supplier info
        return {k: v for k, v in _get_log(conn, log_id).items() if k not in EMPLOYEE_HIDDEN_LOG_FIELDS}
    out = _get_log_decorated(conn, log_id)
    if is_admin:
        out["undo"] = _save_undo(conn, snap, f"Edited {before['medicine_name']}")
    return out


def _day_logs_with_suppliers(conn: sqlite3.Connection, date: Optional[str]) -> List[dict]:
    logs = rows(conn.execute("SELECT * FROM logs WHERE date = ? ORDER BY created_at", (date or today_str(),)))
    return _decorate_logs(conn, logs)


@api_router.delete("/logs")
def delete_logs_bulk(date: Optional[str] = None, supplier_id: Optional[str] = None, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Clear a day: everything, the Unassigned column (supplier_id='unassigned'), or one
    supplier's list. Clearing a supplier's list removes items from that list only; an item
    that was in no other list is deleted."""
    logs = _day_logs_with_suppliers(conn, date)
    day = date or today_str()
    snap = _snapshot(conn, log_ids=[l["id"] for l in logs], with_medicines=False)
    out = _bulk_clear(conn, logs, day, supplier_id, admin)
    out["undo"] = _save_undo(conn, snap, "Cleared items")
    return out


def _bulk_clear(conn: sqlite3.Connection, logs: List[dict], day: str, supplier_id: Optional[str], admin: dict) -> dict:
    if not supplier_id:
        log_activity(conn, admin, f"Cleared the whole day ({len(logs)} items)", day)
        return {"deleted": _delete_logs(conn, [l["id"] for l in logs], admin)}
    if supplier_id == UNASSIGNED:
        ids = [l["id"] for l in logs if not l["suppliers"]]
        log_activity(conn, admin, f"Cleared Unassigned ({len(ids)} items)", day)
        return {"deleted": _delete_logs(conn, ids, admin)}
    affected, to_delete = 0, []
    for l in logs:
        ids = [s["id"] for s in l["suppliers"]]
        if supplier_id in ids:
            affected += 1
            rest = [s for s in ids if s != supplier_id]
            if rest:
                _set_log_suppliers(conn, l["id"], rest)
            else:
                to_delete.append(l["id"])
    _delete_logs(conn, to_delete, admin)
    sname = conn.execute("SELECT name FROM suppliers WHERE id = ?", (supplier_id,)).fetchone()
    log_activity(conn, admin, f"Cleared a supplier list ({affected} items)", f"{sname['name'] if sname else ''} — {day}")
    return {"deleted": affected}


@api_router.delete("/logs/{log_id}")
def delete_log(log_id: str, user: dict = Depends(get_current_user), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    sql, params = "SELECT id FROM logs WHERE id = ?", [log_id]
    if user.get("role") != "admin":
        sql += " AND added_by_id = ?"
        params.append(user["id"])
    found = conn.execute(sql.replace("SELECT id", "SELECT *"), params).fetchone()
    if not found:
        raise HTTPException(status_code=404, detail="Not found")
    labels = {**ENTRY_LABELS, **({"ordered_supplier_id": "Ordered from"} if user.get("role") == "admin" else {})}
    show = _supplier_names(conn)
    conflicts.still_same(conn, log_activity, user, saw, found["medicine_name"], dict(found), labels,
                         show=lambda f, v: section_label(v) if f == "category" else show(f, v), money=("order_qty",), rec=f"entry:{log_id}")
    snap = _snapshot(conn, log_ids=[log_id], with_medicines=False)
    _delete_logs(conn, [log_id], user)
    aid = log_activity(conn, user, "Deleted item", found["medicine_name"])
    out = {"ok": True, "quick_undo": _quick_undo_token(aid, user)}
    if user.get("role") == "admin":
        out["undo"] = _save_undo(conn, snap, f"Deleted {found['medicine_name']}")
    return out


# ---------- Item Return List (employees and admin) ----------
class ReturnIn(BaseModel):
    supplier_name: Optional[str] = ""   # empty = the medicine's usual supplier
    medicine_id: Optional[str] = None
    medicine_name: str
    company: Optional[str] = ""
    quantity: Optional[str] = ""
    mrp: Optional[str] = ""
    list_id: Optional[str] = None   # that list's own name: its number can be another list's by the time a kept item arrives
    list_no: Optional[int] = None   # add to this list (List 1, List 2 …) — employees don't see supplier names
    new_list: bool = False          # start a new list (else an employee keeps adding to their open list)


class ReturnUpdate(BaseModel):
    supplier_name: Optional[str] = None
    medicine_name: Optional[str] = None
    company: Optional[str] = None
    quantity: Optional[str] = None
    mrp: Optional[str] = None


class ReturnStatusIn(BaseModel):
    ids: List[str]
    status: str  # pending | returned


def _clean_mrp(v: Optional[str]) -> str:
    v = (v or "").strip()
    price = money.typed_price(v)  # what can't be read stays as typed, and isn't counted in totals
    return f"{money.round_to(price):.2f}" if price is not None else v[:20]


def clean_company(v: Optional[str]) -> str:
    """A typed company name, tidied: "  sun   pharma " -> "Sun pharma" (first letter capital)."""
    v = " ".join((v or "").split())[:80]
    return v[:1].upper() + v[1:]


def _remember_company(conn: sqlite3.Connection, medicine_id: Optional[str], company: str):
    """A company typed with an item fills in the medicine's company when it has none yet."""
    if medicine_id and company:
        conn.execute("UPDATE medicines SET company = ? WHERE id = ? AND company = ''", (company, medicine_id))


def _return_supplier(conn: sqlite3.Connection, name: str, medicine_id: Optional[str]) -> tuple:
    """(supplier_id, supplier_name). A typed name that matches a supplier uses it; empty = the medicine's supplier."""
    name = " ".join((name or "").split())
    if name:
        sid = _party_supplier(conn, name)
        return sid, conn.execute("SELECT name FROM suppliers WHERE id = ?", (sid,)).fetchone()["name"]
    if medicine_id:
        d = conn.execute("SELECT s.id, s.name FROM medicines m JOIN suppliers s ON s.id = m.default_supplier_id WHERE m.id = ?",
                         (medicine_id,)).fetchone()
        if d:
            return d["id"], d["name"]
    return None, ""


def _own_return(conn: sqlite3.Connection, rid: str, user: dict) -> dict:
    """Return list items are shared by the whole team: anyone can edit or remove any item
    (removing has Undo, and every change is in Activity with the person's name)."""
    r = row(conn.execute("SELECT * FROM returns WHERE id = ?", (rid,)).fetchone())
    if not r:
        raise HTTPException(status_code=404, detail="Not found")
    return r


RETURN_SUPPLIER_FIELDS = ("supplier_id", "supplier_name")


def _supplier_key(sid: Optional[str], sname: Optional[str]) -> str:
    return sid or ("name:" + (sname or "").upper())


def _list_key(r: dict) -> str:
    return r.get("list_id") or _supplier_key(r["supplier_id"], r["supplier_name"])


def _pending_lists(conn: sqlite3.Connection) -> dict:
    """Pending items form lists (an item's list_id), numbered by which list was started first:
    {list key: (number, supplier_id, supplier_name)}."""
    out = {}
    for r in rows(conn.execute("SELECT list_id, supplier_id, supplier_name FROM returns WHERE status = 'pending' ORDER BY created_at, id")):
        k = _list_key(r)
        if k not in out:
            out[k] = (len(out) + 1, r["supplier_id"], r["supplier_name"])
    return out


def _list_no_key(conn: sqlite3.Connection, list_no: int) -> Optional[tuple]:
    """(list key, supplier_id, supplier_name) of "List n"."""
    for k, (no, sid, sname) in _pending_lists(conn).items():
        if no == list_no:
            return k, sid, sname
    return None


def _list_key_row(conn: sqlite3.Connection, list_id: str) -> Optional[tuple]:
    """The same for a list's own name."""
    for k, (_, sid, sname) in _pending_lists(conn).items():
        if k == list_id:
            return k, sid, sname
    return None


def _supplier_list_id(conn: sqlite3.Connection, sid: Optional[str], sname: str, exclude: Sequence[str] = ()) -> str:
    """The pending list of this supplier (its items stay together), or a new list. With several lists (an older
    one was put back), the one started last."""
    if not (sid or sname):
        return new_id()
    marks = ",".join("?" * len(exclude))
    r = conn.execute("SELECT list_id FROM returns WHERE status = 'pending' AND list_id IS NOT NULL AND "
                     + ("supplier_id = ?" if sid else "supplier_id IS NULL AND supplier_name = ? COLLATE NOCASE")
                     + (f" AND id NOT IN ({marks})" if exclude else "") + " GROUP BY list_id ORDER BY MIN(created_at) DESC LIMIT 1",
                     [sid or sname] + list(exclude)).fetchone()
    return r["list_id"] if r else new_id()


def _give_return_lists_ids(conn: sqlite3.Connection):
    """Items on the return list from before lists had ids: each supplier's items become one list."""
    ids = {}
    for r in rows(conn.execute("SELECT id, list_id, supplier_id, supplier_name FROM returns WHERE status = 'pending' ORDER BY created_at")):
        k = _supplier_key(r["supplier_id"], r["supplier_name"])
        if r["list_id"]:
            ids.setdefault(k, r["list_id"])
    for r in rows(conn.execute("SELECT id, supplier_id, supplier_name FROM returns WHERE list_id IS NULL")):
        k = _supplier_key(r["supplier_id"], r["supplier_name"])
        conn.execute("UPDATE returns SET list_id = ? WHERE id = ?", (ids.setdefault(k, new_id()), r["id"]))


def _with_list_no(conn: sqlite3.Connection, r: Optional[dict], lists: Optional[dict] = None) -> Optional[dict]:
    if r is not None:
        lists = lists if lists is not None else _pending_lists(conn)
        r["list_no"] = lists.get(_list_key(r), (None,))[0] if r["status"] == "pending" else None
    return r


def _party_supplier(conn: sqlite3.Connection, name: str) -> Optional[str]:
    """The supplier for a party name typed on the return list: the same name, else the one supplier
    whose name clearly matches ('Kesho Ram and Sons' = 'KESHO RAM & SONS'), else it is added as a supplier."""
    name = " ".join((name or "").split())
    if not name:
        return None
    return _find_supplier(conn, name) or _get_or_create_supplier(conn, name.upper())


def _find_supplier(conn: sqlite3.Connection, name: str) -> Optional[str]:
    """The supplier with this name, or the one supplier whose name clearly matches; None (nothing added) if none."""
    name = " ".join((name or "").split())
    if not name:
        return None
    known = _known_supplier(conn, name)
    if known:
        return known
    close = [x["id"] for x in conn.execute("SELECT id, name FROM suppliers")
             if _supplier_name_matches(x["name"], name) and _supplier_name_matches(name, x["name"])]
    return close[0] if len(close) == 1 else None


def _learn_return_item(conn: sqlite3.Connection, r: dict, user: Optional[dict]) -> Optional[dict]:
    """A return item under a supplier goes into the Medicine Database:
    - a new item is added, with that supplier as its default supplier;
    - an item that already has another default supplier gets this one under "Also available from"
      (one with no default supplier gets it as default);
    - its MRP (old MRPs kept) and packing are remembered.
    {"new": bool, "default": bool} when it was remembered under a supplier."""
    sid = r.get("supplier_id")
    if sid and not conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (sid,)).fetchone():
        sid = None
    if not sid and (r.get("supplier_name") or "").strip():
        sid = _party_supplier(conn, r["supplier_name"])
        real = conn.execute("SELECT name FROM suppliers WHERE id = ?", (sid,)).fetchone()["name"]
        conn.execute("UPDATE returns SET supplier_id = ?, supplier_name = ? WHERE supplier_id IS NULL AND supplier_name = ? COLLATE NOCASE",
                     (sid, real, r["supplier_name"]))
    name = clean_med_name(r["medicine_name"])
    med = conn.execute("SELECT id, default_supplier_id FROM medicines WHERE id = ?", (r["medicine_id"],)).fetchone() if r.get("medicine_id") else None
    if not med and name:
        med = (conn.execute("SELECT id, default_supplier_id FROM medicines WHERE name = ? COLLATE NOCASE LIMIT 1", (name,)).fetchone()
               or same_key_medicine(conn, name))
    pack, out = pack_of(r.get("quantity") or ""), None
    company = clean_company(r.get("company"))
    if not sid:  # no party yet: only the MRP, packing (and company) of a known medicine
        _remember_price(conn, med["id"] if med else None, r.get("mrp"), pack, user, "Return list")
        _remember_company(conn, med["id"] if med else None, company)
        if med and med["id"] != r.get("medicine_id"):
            conn.execute("UPDATE returns SET medicine_id = ? WHERE id = ?", (med["id"], r["id"]))
        return None
    if med:
        mid = med["id"]
        out = {"new": False, "default": not med["default_supplier_id"]}
        if not med["default_supplier_id"]:
            conn.execute("UPDATE medicines SET default_supplier_id = ?, default_manual = 1 WHERE id = ?", (sid, mid))
    elif name and not _is_deleted_name(conn, name):
        mid = new_id()
        conn.execute("INSERT INTO medicines (id, name, company, default_supplier_id, default_manual) VALUES (?, ?, ?, ?, 1)",
                     (mid, name, company, sid))
        med_form.split_new(conn, mid)
        out = {"new": True, "default": True}
    else:
        return None
    _link_supplier(conn, mid, sid)  # shows as "Also available from" when it isn't the default
    _remember_company(conn, mid, company)
    if mid != r.get("medicine_id"):
        conn.execute("UPDATE returns SET medicine_id = ? WHERE id = ?", (mid, r["id"]))
    _remember_price(conn, mid, r.get("mrp"), pack, user, "Return list")
    return out


def _learn_old_returns_once(conn: sqlite3.Connection):
    """Return lists made before this memory existed: their items go into the Medicine Database once."""
    if conn.execute("SELECT 1 FROM settings WHERE key = 'returns_learn_v2'").fetchone():
        return
    conn.execute("INSERT INTO settings (key, value) VALUES ('returns_learn_v2', ?)", (today_str(),))
    new = also = 0
    for r in rows(conn.execute("SELECT * FROM returns WHERE status != 'deleted' ORDER BY created_at")):
        got = _learn_return_item(conn, r, None)
        if got:
            new += got["new"]
            also += not got["new"]
    if new or also:
        log_activity(conn, None, "Saved return-list items in the Medicine Database",
                     f"{new} new medicines added, {also} medicines got the return supplier, MRP and packing")


def _return_for(user: dict, r: Optional[dict]) -> Optional[dict]:
    """Employees note return items but never see which supplier (party) an item goes to."""
    if r is None or user.get("role") == "admin":
        return r
    return {k: v for k, v in r.items() if k not in RETURN_SUPPLIER_FIELDS}


@api_router.get("/returns")
def list_returns(status: str = "pending", days: int = 60, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    lists = _pending_lists(conn)
    if user.get("role") != "admin":  # lists by number (List 1, List 2 …), no supplier names
        found = [_with_list_no(conn, r, lists) for r in rows(conn.execute(
            "SELECT * FROM returns WHERE status = 'pending' ORDER BY created_at, id"))]
        return [_return_for(user, r) for r in sorted(found, key=lambda r: r["list_no"] or 0)]
    if status == "returned":
        since = (datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 3650)))).isoformat()
        return rows(conn.execute("SELECT * FROM returns WHERE status = 'returned' AND returned_at >= ? "
                                 "ORDER BY returned_at DESC, supplier_name COLLATE NOCASE", (since,)))
    out = [_with_list_no(conn, r, lists) for r in rows(conn.execute(
        "SELECT * FROM returns WHERE status = 'pending' ORDER BY supplier_name COLLATE NOCASE, created_at"))]
    for r in out:
        r["list_key"] = _list_key(r)
    return out


@api_router.get("/returns/suppliers")
def return_suppliers(user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Supplier names to choose from (names only). Admin only: employees don't pick a supplier."""
    if user.get("role") != "admin":
        return []
    return rows(conn.execute("SELECT id, name FROM suppliers ORDER BY name COLLATE NOCASE"))


@api_router.post("/returns")
def add_return(payload: ReturnIn, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    name = clean_med_name(payload.medicine_name)
    if not name:
        raise HTTPException(status_code=400, detail="Type the item name")
    mid = payload.medicine_id
    if not (mid and conn.execute("SELECT 1 FROM medicines WHERE id = ?", (mid,)).fetchone()):
        m = conn.execute("SELECT id FROM medicines WHERE name = ? COLLATE NOCASE LIMIT 1", (name,)).fetchone() or same_key_medicine(conn, name)
        mid = m["id"] if m else None
    is_admin = user.get("role") == "admin"
    chosen = is_admin and bool((payload.supplier_name or "").strip())
    if payload.list_no:  # "Add items" on a list: same list, same party
        found = _list_key_row(conn, payload.list_id) if payload.list_id else _list_no_key(conn, payload.list_no)
        if not found:
            raise HTTPException(status_code=400, detail="That list is no longer there. Refresh the page.")
        list_id, sid, sname = found
        chosen = False
    elif is_admin:
        # The admin picks the party (empty = the medicine's usual supplier); items of one party stay together
        sid, sname = _return_supplier(conn, payload.supplier_name, mid)
        list_id = _supplier_list_id(conn, sid, sname)
    else:
        # Employees don't choose the party: their items go on their own list without a supplier, and the
        # admin picks the supplier for the whole list later (it is then remembered for these medicines)
        sid, sname = None, ""
        open_list = None if payload.new_list else conn.execute(
            "SELECT list_id FROM returns WHERE status = 'pending' AND added_by_id = ? AND supplier_id IS NULL "
            "AND supplier_name = '' AND list_id IS NOT NULL ORDER BY created_at DESC LIMIT 1", (user["id"],)).fetchone()
        list_id = open_list["list_id"] if open_list else new_id()
    rid = new_id()
    quantity, mrp = (payload.quantity or "").strip()[:40], _clean_mrp(payload.mrp)
    conn.execute("INSERT INTO returns (id, list_id, supplier_id, supplier_name, medicine_id, medicine_name, company, quantity, mrp, status, "
                 "created_at, added_by_id, added_by_name) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)",
                 (rid, list_id, sid, sname, mid, name, clean_company(payload.company), quantity, mrp,
                  datetime.now(timezone.utc).isoformat(), user["id"], user.get("name", "")))
    _learn_return_item(conn, row(conn.execute("SELECT * FROM returns WHERE id = ?", (rid,)).fetchone()), user)
    log_activity(conn, user, "Added to return list", f"{name} — {payload.quantity or ''} → {sname or 'no supplier'}")
    return _return_for(user, _with_list_no(conn, row(conn.execute("SELECT * FROM returns WHERE id = ?", (rid,)).fetchone())))


RETURN_LABELS = {"medicine_name": "Item", "company": "Company", "quantity": "Quantity", "mrp": "MRP"}
RETURN_MONEY = ("quantity", "mrp")  # together they are what the party owes the shop


def _combine_return(conn: sqlite3.Connection, user: dict, saw: dict, r: dict, payload: ReturnUpdate) -> ReturnUpdate:
    clean = {"medicine_name": clean_med_name, "company": clean_company, "quantity": lambda v: v.strip()[:40], "mrp": _clean_mrp}
    labels = dict(RETURN_LABELS)
    if user.get("role") == "admin":
        clean["supplier_name"], labels["supplier_name"] = (lambda v: " ".join(v.split())), "Supplier"
    new = {f: fix(getattr(payload, f)) for f, fix in clean.items() if getattr(payload, f) is not None}
    ok = conflicts.combine(conn, log_activity, user, saw, r["medicine_name"], r, new, labels, money=RETURN_MONEY, rec=f"return:{r['id']}")
    return payload.model_copy(update={f: None for f in new if f not in ok})


@api_router.put("/returns/{rid}")
def update_return(rid: str, payload: ReturnUpdate, user: dict = Depends(get_current_user), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    r = _own_return(conn, rid, user)
    upd = {}
    if saw or payload.quantity is not None or payload.mrp is not None:
        payload = _combine_return(conn, user, saw, r, payload)
    if payload.medicine_name is not None:
        name = clean_med_name(payload.medicine_name)
        if not name:
            raise HTTPException(status_code=400, detail="Type the item name")
        upd["medicine_name"] = name
        if name.lower() != r["medicine_name"].lower():
            m = conn.execute("SELECT id FROM medicines WHERE name = ? COLLATE NOCASE LIMIT 1", (name,)).fetchone()
            upd["medicine_id"] = m["id"] if m else None
    if payload.company is not None:
        upd["company"] = clean_company(payload.company)
    if payload.quantity is not None:
        upd["quantity"] = payload.quantity.strip()[:40]
    if payload.mrp is not None:
        upd["mrp"] = _clean_mrp(payload.mrp)
    if payload.supplier_name is not None and user.get("role") == "admin":
        sid, sname = _return_supplier(conn, payload.supplier_name, upd.get("medicine_id", r["medicine_id"]))
        if (sid, sname) != (r["supplier_id"], r["supplier_name"]):
            upd["supplier_id"], upd["supplier_name"] = sid, sname
            upd["list_id"] = _supplier_list_id(conn, sid, sname, exclude=[rid])  # joins that party's list
    if upd:
        conn.execute(f"UPDATE returns SET {', '.join(k + ' = ?' for k in upd)} WHERE id = ?", list(upd.values()) + [rid])
        now = row(conn.execute("SELECT * FROM returns WHERE id = ?", (rid,)).fetchone())
        if "mrp" not in upd:
            now["mrp"] = ""  # the MRP wasn't changed: don't count it as a new MRP again
        _learn_return_item(conn, now, user)
        log_activity(conn, user, "Changed return item", upd.get("medicine_name", r["medicine_name"]))
    return _return_for(user, _with_list_no(conn, row(conn.execute("SELECT * FROM returns WHERE id = ?", (rid,)).fetchone())))


@api_router.delete("/returns/{rid}")
def delete_return(rid: str, user: dict = Depends(get_current_user), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    r = _own_return(conn, rid, user)
    conflicts.still_same(conn, log_activity, user, saw, r["medicine_name"], r, {"status": "Status", **RETURN_LABELS}, action="Remove",
                         money=("status", *RETURN_MONEY), rec=f"return:{rid}", need_seen=RETURN_MONEY)
    conn.execute("UPDATE returns SET status = 'deleted' WHERE id = ?", (rid,))
    log_activity(conn, user, "Removed from return list", r["medicine_name"])
    return {"ok": True, "previous": r["status"]}


@api_router.post("/returns/status")
def set_return_status(payload: ReturnStatusIn, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Mark items as returned (given back to the party), or put them back on the list (also undoes a delete)."""
    if payload.status not in ("pending", "returned"):
        raise HTTPException(status_code=400, detail="Unknown status")
    ids = list(dict.fromkeys(i for i in payload.ids if i))
    if not ids:
        return {"updated": 0}
    marks = ",".join("?" * len(ids))
    params = [payload.status, datetime.now(timezone.utc).isoformat() if payload.status == "returned" else None] + ids
    sql = f"UPDATE returns SET status = ?, returned_at = ? WHERE id IN ({marks})"
    if user.get("role") != "admin":
        # Employees only undo a remove; marking a party's items as returned is the admin's job
        if payload.status != "pending":
            raise HTTPException(status_code=403, detail="Only the admin marks items as returned")
        sql += " AND status = 'deleted'"
    n = conn.execute(sql, params).rowcount
    if payload.status == "pending":  # items put back join their party's list again
        for r in rows(conn.execute(f"SELECT id, list_id, supplier_id, supplier_name FROM returns WHERE id IN ({marks}) AND list_id IS NULL", ids)):
            conn.execute("UPDATE returns SET list_id = ? WHERE id = ?", (_supplier_list_id(conn, r["supplier_id"], r["supplier_name"]), r["id"]))
    log_activity(conn, user, "Returned to party" if payload.status == "returned" else "Back on the return list", f"{n} items")
    return {"updated": n}


class ReturnIds(BaseModel):
    ids: List[str]


@api_router.post("/returns/bulk-delete")
def bulk_delete_returns(payload: ReturnIds, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Delete a whole list at once (kept, so Undo puts it back)."""
    ids = list(dict.fromkeys(i for i in payload.ids if i))
    if not ids:
        return {"deleted": 0}
    marks = ",".join("?" * len(ids))
    found = rows(conn.execute(f"SELECT id, status, supplier_name FROM returns WHERE id IN ({marks}) AND status != 'deleted'", ids))
    if found:
        conn.execute(f"UPDATE returns SET status = 'deleted' WHERE id IN ({','.join('?' * len(found))})", [r["id"] for r in found])
        log_activity(conn, admin, "Deleted a return list", f"{found[0]['supplier_name'] or 'No supplier'} — {len(found)} items")
    return {"deleted": len(found), "previous": found[0]["status"] if found else "pending"}


class ReturnMove(BaseModel):
    ids: List[str]
    supplier_name: str = ""  # "" = no supplier


@api_router.post("/returns/move")
def move_returns(payload: ReturnMove, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Change the supplier (party) of a whole list: any supplier, or a new name typed in."""
    ids = list(dict.fromkeys(i for i in payload.ids if i))
    if not ids:
        raise HTTPException(status_code=400, detail="Nothing to change")
    marks = ",".join("?" * len(ids))
    found = rows(conn.execute(f"SELECT * FROM returns WHERE id IN ({marks})", ids))
    if not found:
        raise HTTPException(status_code=404, detail="Not found")
    name = " ".join(payload.supplier_name.split())
    sid, sname = _return_supplier(conn, name, None) if name else (None, "")
    moved = [r["id"] for r in found]
    before = found[0]["supplier_name"] or ""
    # Joins that party's pending list (or becomes a list of its own)
    list_id = _supplier_list_id(conn, sid, sname, exclude=moved) if (sid or sname) else new_id()
    conn.execute(f"UPDATE returns SET supplier_id = ?, supplier_name = ?, list_id = ? WHERE id IN ({','.join('?' * len(moved))})",
                 [sid, sname, list_id] + moved)
    # Remembered in the Medicine Database (new items get this supplier as default, others "also from")
    learned = new = 0
    if sid:
        for r in found:
            r.update(supplier_id=sid, supplier_name=sname)
            got = _learn_return_item(conn, r, admin)
            if got:
                learned += 1
                new += got["new"]
    aid = log_activity(conn, admin, "Changed a return list's supplier",
                       f"{before or 'No supplier'} → {sname or 'No supplier'} ({len(found)} items"
                       + (f", {learned} remembered in the Medicine Database" if learned else "") + ")")
    return {"moved": len(found), "supplier_name": sname, "previous": before, "learned": learned, "new": new, "activity_id": aid}


@api_router.post("/returns/merge")
def merge_returns(payload: ReturnIds, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Make one list of one supplier's lists. Each item keeps the day it was noted; Undo separates them again."""
    ids = list(dict.fromkeys(i for i in payload.ids if i))
    found = rows(conn.execute(f"SELECT * FROM returns WHERE status = 'pending' AND id IN ({','.join('?' * len(ids))}) "
                              "ORDER BY created_at, id", ids)) if ids else []
    lists = {_list_key(r) for r in found}
    if len(lists) < 2:
        raise HTTPException(status_code=400, detail="There is only one list. Refresh the page.")
    if len({_supplier_key(r["supplier_id"], r["supplier_name"]) for r in found}) > 1 or not (found[0]["supplier_id"] or found[0]["supplier_name"]):
        raise HTTPException(status_code=400, detail="Only lists of the same supplier can be merged")
    list_id = found[0]["list_id"] or new_id()
    # The whole of each list, also items another phone added a moment ago
    marks = ",".join("?" * len(lists))
    n = conn.execute(f"UPDATE returns SET list_id = ? WHERE status = 'pending' AND (list_id IN ({marks}) OR id IN ({','.join('?' * len(found))}))",
                     [list_id] + list(lists) + [r["id"] for r in found]).rowcount
    aid = log_activity(conn, admin, "Merged return lists", f"{found[0]['supplier_name']}: {len(lists)} lists, {n} items")
    return {"merged": len(lists), "items": n, "list_id": list_id, "activity_id": aid}


# ---------- Item Return List → Unsorted items ----------
class PoolIn(BaseModel):
    medicine_id: Optional[str] = None
    medicine_name: str
    company: Optional[str] = ""
    quantity: Optional[str] = ""
    mrp: Optional[str] = ""


class PoolDelete(BaseModel):
    ids: List[str]
    seen: Optional[dict] = None  # {id: {"quantity": ..., "mrp": ...}}: what the person was looking at


class PoolUpdate(BaseModel):
    medicine_name: Optional[str] = None
    company: Optional[str] = None
    quantity: Optional[str] = None
    mrp: Optional[str] = None


class PoolPaste(BaseModel):
    text: str


class PoolAssign(BaseModel):
    ids: List[str]
    supplier_name: str = ""  # "" = back to unsorted


def _pool_medicine(conn: sqlite3.Connection, name: str, mid: Optional[str]) -> Optional[str]:
    """The Medicine Database item with this name (only looked up: nothing is added)."""
    if mid and conn.execute("SELECT 1 FROM medicines WHERE id = ?", (mid,)).fetchone():
        return mid
    m = conn.execute("SELECT id FROM medicines WHERE name = ? COLLATE NOCASE LIMIT 1", (name,)).fetchone() or same_key_medicine(conn, name)
    return m["id"] if m else None


def _pool_insert(conn: sqlite3.Connection, user: dict, name: str, mid: Optional[str], quantity: str, mrp: str, at: str,
                 company: str = "") -> str:
    pid = new_id()
    conn.execute("INSERT INTO return_pool (id, medicine_id, medicine_name, company, quantity, mrp, created_at, added_by_id, added_by_name) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (pid, _pool_medicine(conn, name, mid), name, clean_company(company), (quantity or "").strip()[:40], _clean_mrp(mrp),
                  at, user["id"], user.get("name", "")))
    return pid


def _pool_suggestions(conn: sqlite3.Connection, items: List[dict]) -> dict:
    """{medicine id: (supplier id, name)}: the medicine's usual supplier, else the party it was returned to last time."""
    ids = list({i["medicine_id"] for i in items if i.get("medicine_id")})
    if not ids:
        return {}
    out = {}
    for r in _rows_in(conn, "SELECT r.medicine_id, r.supplier_id, s.name FROM returns r JOIN suppliers s ON s.id = r.supplier_id "
                            "WHERE r.medicine_id IN ({marks}) AND r.status != 'deleted' ORDER BY r.created_at", ids):
        out[r["medicine_id"]] = (r["supplier_id"], r["name"])
    for r in _rows_in(conn, "SELECT m.id, s.id AS sid, s.name FROM medicines m JOIN suppliers s ON s.id = m.default_supplier_id "
                            "WHERE m.id IN ({marks})", ids):
        out[r["id"]] = (r["sid"], r["name"])
    return out


def _pool_out(conn: sqlite3.Connection, user: dict, items: List[dict]) -> List[dict]:
    if user.get("role") != "admin":  # employees never see suppliers
        return [{k: v for k, v in i.items() if k not in RETURN_SUPPLIER_FIELDS} for i in items]
    hints = _pool_suggestions(conn, items)
    for i in items:
        h = hints.get(i.get("medicine_id"))
        i["suggested_id"], i["suggested_name"] = (h if h else (None, ""))
    return items


def _pool_rows(conn: sqlite3.Connection, ids: Optional[List[str]] = None) -> List[dict]:
    if ids is None:
        return rows(conn.execute("SELECT * FROM return_pool ORDER BY created_at, rowid"))
    return _rows_in(conn, "SELECT * FROM return_pool WHERE id IN ({marks}) ORDER BY created_at, rowid", ids)


def _pool_delete(conn: sqlite3.Connection, ids: List[str]):
    for k in range(0, len(ids), 500):
        part = ids[k:k + 500]
        conn.execute(f"DELETE FROM return_pool WHERE id IN ({','.join('?' * len(part))})", part)


@api_router.get("/returns/pool")
def list_pool(user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    return _pool_out(conn, user, _pool_rows(conn))


@api_router.post("/returns/pool")
def add_pool(payload: PoolIn, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Anyone notes an item without a supplier. Nothing goes into the Medicine Database yet."""
    name = clean_med_name(payload.medicine_name)
    if not name:
        raise HTTPException(status_code=400, detail="Type the item name")
    pid = _pool_insert(conn, user, name, payload.medicine_id, payload.quantity, payload.mrp, datetime.now(timezone.utc).isoformat(),
                       payload.company or "")
    log_activity(conn, user, "Added to unsorted return items", f"{name} — {payload.quantity or ''}")
    return _pool_out(conn, user, _pool_rows(conn, [pid]))[0]


def _paste_lines(text: str) -> List[tuple]:
    """Pasted lines -> [(name, quantity, mrp)]. Each line: name, qty, packing, MRP (tabs from Excel,
    commas or "|" between them); only the name is needed. "2x10" in QTY also works."""
    out = []
    for line in (text or "").splitlines():
        line = line.strip().lstrip("•-*").strip()
        if not line:
            continue
        sep = "\t" if "\t" in line else ("|" if "|" in line else ",")
        parts = [p.strip() for p in line.split(sep)] + ["", "", ""]
        name, qty, pack, mrp = parts[0], parts[1], parts[2], parts[3]
        if name.lower() in ("name", "item", "item name", "medicine"):  # a heading row
            continue
        pack = re.sub(r"^[x×*]\s*", "", pack, flags=re.I)
        quantity = f"{qty or '1'}×{pack}" if pack else qty
        out.append((name, quantity, mrp))
    return out


@api_router.post("/returns/pool/paste")
def paste_pool(payload: PoolPaste, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Many items at once (no limit): one per line."""
    at, added = datetime.now(timezone.utc), 0
    for n, (name, quantity, mrp) in enumerate(_paste_lines(payload.text)):
        name = clean_med_name(name)
        if name:
            # created_at a little apart, so they stay in the order pasted
            _pool_insert(conn, user, name, None, quantity, mrp, (at + timedelta(microseconds=n)).isoformat())
            added += 1
    if not added:
        raise HTTPException(status_code=400, detail="No items found. Put one item per line.")
    log_activity(conn, user, "Pasted unsorted return items", f"{added} items")
    return {"added": added}


@api_router.put("/returns/pool/{pid}")
def update_pool(pid: str, payload: PoolUpdate, user: dict = Depends(get_current_user), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    r = row(conn.execute("SELECT * FROM return_pool WHERE id = ?", (pid,)).fetchone())
    if not r:
        raise HTTPException(status_code=404, detail="Not found")
    upd = {}
    if saw or payload.quantity is not None or payload.mrp is not None:
        clean = {"medicine_name": clean_med_name, "company": clean_company, "quantity": lambda v: v.strip()[:40], "mrp": _clean_mrp}
        new = {f: fix(getattr(payload, f)) for f, fix in clean.items() if getattr(payload, f) is not None}
        ok = conflicts.combine(conn, log_activity, user, saw, r["medicine_name"], r, new, RETURN_LABELS, money=RETURN_MONEY, rec=f"unsorted:{pid}")
        payload = payload.model_copy(update={f: None for f in new if f not in ok})
    if payload.medicine_name is not None:
        name = clean_med_name(payload.medicine_name)
        if not name:
            raise HTTPException(status_code=400, detail="Type the item name")
        if name != r["medicine_name"]:
            upd["medicine_name"], upd["medicine_id"] = name, _pool_medicine(conn, name, None)
    if payload.company is not None:
        upd["company"] = clean_company(payload.company)
    if payload.quantity is not None:
        upd["quantity"] = payload.quantity.strip()[:40]
    if payload.mrp is not None:
        upd["mrp"] = _clean_mrp(payload.mrp)
    if upd:
        conn.execute(f"UPDATE return_pool SET {', '.join(k + ' = ?' for k in upd)} WHERE id = ?", list(upd.values()) + [pid])
        log_activity(conn, user, "Changed an unsorted return item", upd.get("medicine_name", r["medicine_name"]))
    return _pool_out(conn, user, _pool_rows(conn, [pid]))[0]


@api_router.post("/returns/pool/delete")
def delete_pool(payload: PoolDelete, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    ids = list(dict.fromkeys(i for i in payload.ids if i))
    found = _pool_rows(conn, ids) if ids else []
    token = None
    for r in found:
        conflicts.still_same(conn, log_activity, user, (payload.seen or {}).get(r["id"]) or {}, r["medicine_name"], r, RETURN_LABELS,
                             action="Remove", money=RETURN_MONEY, rec=f"unsorted:{r['id']}", need_seen=RETURN_MONEY)
    if found:
        _pool_delete(conn, [r["id"] for r in found])
        aid = log_activity(conn, user, "Removed unsorted return items",
                           found[0]["medicine_name"] if len(found) == 1 else f"{len(found)} items")
        token = _quick_undo_token(aid, user)
    return {"deleted": len(found), "quick_undo": token}


@api_router.post("/returns/pool/assign")
def assign_pool(payload: PoolAssign, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Sorting: put items under a supplier ("" = back to unsorted). Only a plan: nothing is saved
    in the return lists or the Medicine Database until Save."""
    ids = list(dict.fromkeys(i for i in payload.ids if i))
    name = " ".join(payload.supplier_name.split())
    sid = _find_supplier(conn, name) if name else None
    sname = conn.execute("SELECT name FROM suppliers WHERE id = ?", (sid,)).fetchone()["name"] if sid else name.upper()
    n = 0
    for k in range(0, len(ids), 500):  # any number of items
        part = ids[k:k + 500]
        n += conn.execute(f"UPDATE return_pool SET supplier_id = ?, supplier_name = ? WHERE id IN ({','.join('?' * len(part))})",
                          [sid, sname] + part).rowcount
    return {"moved": n, "supplier_id": sid, "supplier_name": sname}


@api_router.post("/returns/pool/suggested")
def assign_pool_suggested(admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Every unsorted item whose supplier Stockbook knows goes under that supplier (still only a plan until Save)."""
    items = [i for i in _pool_rows(conn) if not (i["supplier_id"] or i["supplier_name"])]
    hints, n = _pool_suggestions(conn, items), 0
    for i in items:
        h = hints.get(i["medicine_id"])
        if h:
            conn.execute("UPDATE return_pool SET supplier_id = ?, supplier_name = ? WHERE id = ?", (h[0], h[1], i["id"]))
            n += 1
    return {"moved": n}


@api_router.post("/returns/pool/save")
def save_pool(admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Save: the sorted items go on their suppliers' return lists and into the Medicine Database
    (new items with that supplier as default, known ones "Also available from", MRP and packing).
    Items still unsorted stay."""
    done = [i for i in _pool_rows(conn) if i["supplier_id"] or i["supplier_name"]]
    if not done:
        raise HTTPException(status_code=400, detail="Nothing sorted yet. Put items under a supplier first.")
    new = also = 0
    lists = {}
    for i in done:
        sid = i["supplier_id"] if i["supplier_id"] and conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (i["supplier_id"],)).fetchone() \
            else _party_supplier(conn, i["supplier_name"])
        sname = conn.execute("SELECT name FROM suppliers WHERE id = ?", (sid,)).fetchone()["name"]
        if sid not in lists:
            lists[sid] = _supplier_list_id(conn, sid, sname)
        rid = new_id()
        conn.execute("INSERT INTO returns (id, list_id, supplier_id, supplier_name, medicine_id, medicine_name, company, quantity, mrp, status, "
                     "created_at, added_by_id, added_by_name) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)",
                     (rid, lists[sid], sid, sname, _pool_medicine(conn, i["medicine_name"], i["medicine_id"]), i["medicine_name"],
                      i.get("company") or "", i["quantity"], i["mrp"], i["created_at"], i["added_by_id"], i["added_by_name"]))
        got = _learn_return_item(conn, row(conn.execute("SELECT * FROM returns WHERE id = ?", (rid,)).fetchone()), admin)
        if got:
            new += got["new"]
            also += not got["new"]
    _pool_delete(conn, [i["id"] for i in done])
    left = conn.execute("SELECT COUNT(*) FROM return_pool").fetchone()[0]
    aid = log_activity(conn, admin, "Saved sorted return items",
                       f"{len(done)} items to {len(lists)} suppliers' return lists; Medicine Database: {new} new, {also} updated")
    return {"saved": len(done), "suppliers": len(lists), "new": new, "updated": also, "left": left, "activity_id": aid}


def _xml_text(t: str) -> str:
    return (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def returns_docx(title: str, subtitle: str, items: list, show_dates: bool = True, qr: str = "") -> bytes:
    """A small Word file: heading, then a table Quantity | Item Name | Form | MRP with bold headings (no total),
    the items under the day they were noted (show_dates=False: one plain list). qr: the web address in the QR code at the top left."""
    def run(text, bold=False, size=None):
        props = ("<w:b/>" if bold else "") + (f'<w:sz w:val="{size}"/>' if size else "")
        return f'<w:r>{"<w:rPr>" + props + "</w:rPr>" if props else ""}<w:t xml:space="preserve">{_xml_text(text)}</w:t></w:r>'

    def para(text, bold=False, size=None, align=None):
        ppr = f'<w:pPr><w:jc w:val="{align}"/></w:pPr>' if align else ""
        return f"<w:p>{ppr}{run(text, bold, size)}</w:p>"

    widths = (1700, 4300, 1400, 1600)

    def cell(text, width, bold=False, align=None, shade=False):
        tcpr = f'<w:tcW w:w="{width}" w:type="dxa"/>' + ('<w:shd w:val="clear" w:color="auto" w:fill="EEF1EE"/>' if shade else "")
        return f"<w:tc><w:tcPr>{tcpr}</w:tcPr>{para(text, bold, None, align)}</w:tc>"

    def table_row(values, bold=False, shade=False):
        aligns = (None, None, None, "right")
        return "<w:tr>" + "".join(cell(v, w, bold, a, shade) for v, w, a in zip(values, widths, aligns)) + "</w:tr>"

    def day_row(day):  # "4 December 2026" across the whole table, above that day's items
        return (f'<w:tr><w:tc><w:tcPr><w:tcW w:w="{sum(widths)}" w:type="dxa"/><w:gridSpan w:val="4"/>'
                f'<w:shd w:val="clear" w:color="auto" w:fill="F6F6F4"/></w:tcPr>{para(day, True)}</w:tc></w:tr>')

    border = '<w:{0} w:val="single" w:sz="6" w:space="0" w:color="999999"/>'
    borders = "".join(border.format(b) for b in ("top", "left", "bottom", "right", "insideH", "insideV"))
    table = ('<w:tbl><w:tblPr><w:tblW w:w="9000" w:type="dxa"/><w:tblBorders>' + borders + "</w:tblBorders>"
             '<w:tblCellMar><w:left w:w="100" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr>'
             "<w:tblGrid>" + "".join(f'<w:gridCol w:w="{w}"/>' for w in widths) + "</w:tblGrid>"
             + table_row(("Quantity", "Item Name", "Form", "MRP"), bold=True, shade=True)
             + "".join((day_row(day) if day else "") + "".join(table_row((r.get("quantity") or "-", *return_links.name_and_form(r), r.get("mrp") or "-"))
                                              for r in group)
                       for day, group in return_days(items, show_dates))
             + "</w:tbl>")
    head = para(title, bold=True, size=32) + (para(subtitle, size=22) if subtitle else "")
    if qr:  # QR code on the left, the heading beside it
        side = 900000  # 2.5 cm
        a, pic = "http://schemas.openxmlformats.org/drawingml/2006/main", "http://schemas.openxmlformats.org/drawingml/2006/picture"
        picture = (f'<w:p><w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{side}" cy="{side}"/>'
                   f'<wp:docPr id="1" name="QR code" descr="QR code: scan to save this list"/><a:graphic xmlns:a="{a}"><a:graphicData uri="{pic}">'
                   f'<pic:pic xmlns:pic="{pic}"><pic:nvPicPr><pic:cNvPr id="1" name="qr.png"/><pic:cNvPicPr/></pic:nvPicPr>'
                   '<pic:blipFill><a:blip r:embed="rId1"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                   f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{side}" cy="{side}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
                   '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')
        head = ('<w:tbl><w:tblPr><w:tblW w:w="9000" w:type="dxa"/><w:tblLayout w:type="fixed"/></w:tblPr>'
                '<w:tblGrid><w:gridCol w:w="2000"/><w:gridCol w:w="7000"/></w:tblGrid><w:tr>'
                f'<w:tc><w:tcPr><w:tcW w:w="2000" w:type="dxa"/></w:tcPr>{picture}{para("Scan to save this list", size=14)}</w:tc>'
                f'<w:tc><w:tcPr><w:tcW w:w="7000" w:type="dxa"/><w:vAlign w:val="center"/></w:tcPr>{head}</w:tc></w:tr></w:tbl>')
    body = head + para("") + table
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
                'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"><w:body>'
                + body + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" '
                'w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr></w:body></w:document>')
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
                     '<Override PartName="/word/document.xml" '
                     'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)
        if qr:
            z.writestr("word/_rels/document.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                       '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                       '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
                       'Target="media/qr.png"/></Relationships>')
            z.writestr("word/media/qr.png", return_links.qr_png(qr))
    return buf.getvalue()


def return_days(items: list, show_dates: bool = True) -> list:
    """Return items by the day they were noted (shop's local time): [("4 December 2026", [items]), …], oldest first.
    show_dates=False: all of them in one group without a day, in the same order."""
    if not show_dates:
        return [("", sorted(items, key=lambda r: r.get("created_at") or ""))]
    out = {}
    for r in sorted(items, key=lambda r: r.get("created_at") or ""):
        try:
            d = datetime.fromisoformat(r["created_at"]).astimezone(entry_times.SHOP_ZONE)
            key = (d.date().isoformat(), f"{d.day} {d.strftime('%B %Y')}")
        except (KeyError, TypeError, ValueError):
            key = ("", "Date not known")
        out.setdefault(key, []).append(r)
    return [(label, group) for (_, label), group in out.items()]


def returns_pdf(title: str, subtitle: str, items: list, show_dates: bool = True, qr: str = "") -> bytes:
    """A tiny PDF (a few KB): heading, then a table Quantity | Item Name | Form | MRP with bold headings, no total.
    show_dates=False leaves out the day headings. qr: the web address in the QR code at the top left.
    Uses the PDF's built-in Helvetica (nothing embedded) and compressed pages to keep the file small."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, pageCompression=1, title=title, author="",
                            topMargin=1.5 * cm, bottomMargin=1.5 * cm, leftMargin=1.5 * cm, rightMargin=1.5 * cm)
    cell = ParagraphStyle("cell", fontName="Helvetica", fontSize=10.5, leading=13)
    right = ParagraphStyle("right", parent=cell, alignment=2)
    esc = lambda t: (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    day_style = ParagraphStyle("day", fontName="Helvetica-Bold", fontSize=10.5, leading=13)
    data, day_rows = [["Quantity", "Item Name", "Form", "MRP"]], []
    for day, group in return_days(items, show_dates):  # a heading row for each day the items were noted
        if day:
            day_rows.append(len(data))
            data.append([Paragraph(esc(day), day_style), "", "", ""])
        data += [[Paragraph(esc(r.get("quantity") or "-"), cell), *(Paragraph(esc(x), cell) for x in return_links.name_and_form(r)),
                  Paragraph(esc(r.get("mrp") or "-"), right)] for r in group]
    width = A4[0] - 3 * cm
    table = Table(data, colWidths=[width * 0.18, width * 0.47, width * 0.18, width * 0.17], repeatRows=1)
    table.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 11),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 10.5),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF1EE")),
        ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#999999")),
        ("ALIGN", (3, 0), (3, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ] + [x for n in day_rows for x in (("SPAN", (0, n), (-1, n)), ("BACKGROUND", (0, n), (-1, n), colors.HexColor("#F6F6F4")))]))
    head = ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=16, leading=20)
    sub = ParagraphStyle("sub", fontName="Helvetica", fontSize=10.5, leading=14, textColor=colors.HexColor("#555555"))
    top = [Paragraph(esc(title), head), Paragraph(esc(subtitle), sub)]
    if qr:  # QR code on the left, the heading beside it
        code = QrCodeWidget(qr, barLevel="M", barWidth=2.5 * cm, barHeight=2.5 * cm, barBorder=0)
        picture = Drawing(2.5 * cm, 2.5 * cm)
        picture.add(code)
        note = ParagraphStyle("note", fontName="Helvetica", fontSize=7, leading=9, textColor=colors.HexColor("#555555"))
        top = [Table([[[picture, Spacer(1, 3), Paragraph("Scan to save this list", note)], top]], colWidths=[3.1 * cm, width - 3.1 * cm],
                     style=[("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (0, 0), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                            ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)])]
    doc.build([*top, Spacer(1, 10), table])
    return buf.getvalue()


class ReturnExport(ReturnIds):
    show_dates: bool = True  # False: only today's date at the top, no heading for each day the items were noted
    for_print: bool = False  # printed on paper: the QR code opens a page to choose PDF, Word or Excel


def _returns_for_export(conn: sqlite3.Connection, payload: ReturnExport):
    ids = list(dict.fromkeys(i for i in payload.ids if i))
    if not ids:
        raise HTTPException(status_code=400, detail="Nothing to export")
    marks = ",".join("?" * len(ids))
    items = rows(conn.execute(f"SELECT * FROM returns WHERE id IN ({marks}) ORDER BY created_at, id", ids))
    if not items:
        raise HTTPException(status_code=404, detail="Not found")
    items = med_form.show(conn, items)
    supplier = items[0]["supplier_name"] or "No supplier"
    safe = re.sub(r"[^A-Za-z0-9]+", "-", supplier).strip("-") or "list"
    return items, f"Return List — {supplier}", entry_times.shop_now().strftime("%d %b %Y"), f"return-list-{safe}"


def _return_list_file(kind: str, payload: ReturnExport, request: Request, admin: dict, conn: sqlite3.Connection) -> Response:
    """The list as a PDF / Word file. QR code switched on for this list: with the code that opens a copy of exactly it."""
    items, title, subtitle, name = _returns_for_export(conn, payload)
    url = _return_qr(kind, payload, request, admin, conn, items, title, subtitle, name) if return_links.is_on(conn, items[0]["list_id"]) else ""
    build, media = (returns_pdf, "application/pdf") if kind == "pdf" else (returns_docx, return_links.DOCX)
    return Response(content=build(title, subtitle, items, show_dates=payload.show_dates, qr=url), media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{name}.{kind}"'})


def _return_qr(kind, payload, request, admin, conn, items, title, subtitle, name) -> str:
    """Keeps a copy of the list as printed; returns the web address for its QR code."""
    copy = {"title": title, "subtitle": subtitle, "name": name, "show_dates": payload.show_dates,
            "items": [{k: r[k] or "" for k in ("quantity", "medicine_name", "med_title", "med_form", "mrp", "created_at")} for r in items]}
    token = return_links.make(conn, "print" if payload.for_print else kind, items[0]["supplier_name"] or "", copy,
                              [r["id"] for r in items], admin["name"])
    return f"{str(request.base_url).rstrip('/')}{return_links.PATH}{token}"


@api_router.post("/returns/export/docx")
def export_returns_docx(payload: ReturnExport, request: Request, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """One list (the items shown in a supplier's card) as a Word file."""
    return _return_list_file("docx", payload, request, admin, conn)


@api_router.post("/returns/export/pdf")
def export_returns_pdf(payload: ReturnExport, request: Request, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """One list as a small PDF."""
    return _return_list_file("pdf", payload, request, admin, conn)


# ---------- History & reports ----------
def _history_where(date_from: Optional[str], date_to: Optional[str], q: Optional[str], status: Optional[str], supplier_id: Optional[str]):
    parts, params = [], []
    if date_from:
        parts.append("l.date >= ?"); params.append(date_from)
    if date_to:
        parts.append("l.date <= ?"); params.append(date_to)
    if q and q.strip():
        by_name, p1 = smart_match("l.medicine_name", q)
        parts.append(f"(({by_name}) OR l.added_by_name LIKE ? ESCAPE '\\')")
        params += p1 + [like_pattern(q)]
    if status == "ordered":
        parts.append("l.ordered_supplier_id IS NOT NULL")
    elif status == "pending":
        parts.append("l.ordered_supplier_id IS NULL")
    elif status == "urgent":
        parts.append("l.urgent = 1")
    if supplier_id:
        parts.append("(l.ordered_supplier_id = ? OR l.id IN (SELECT log_id FROM log_suppliers WHERE supplier_id = ?))")
        params += [supplier_id, supplier_id]
    return (" WHERE " + " AND ".join(parts)) if parts else "", params


@api_router.get("/history")
def history(response: Response, date_from: Optional[str] = None, date_to: Optional[str] = None, q: Optional[str] = None,
            status: Optional[str] = None, supplier_id: Optional[str] = None, limit: int = 200, offset: int = 0,
            _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Every noted item across days: what, when, who noted it, ordered to whom."""
    where, params = _history_where(date_from, date_to, q, status, supplier_id)
    total = conn.execute("SELECT COUNT(*) FROM logs l" + where, params).fetchone()[0]
    response.headers["X-Total-Count"] = str(total)
    found = rows(conn.execute("SELECT l.* FROM logs l" + where + " ORDER BY l.date DESC, l.created_at DESC LIMIT ? OFFSET ?",
                              params + [max(1, min(limit, 1000)), max(0, offset)]))
    return _decorate_logs(conn, found)


@api_router.get("/reports")
def reports(date_from: Optional[str] = None, date_to: Optional[str] = None,
            _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Which items run short most often, what went to which supplier, busy days, who notes most."""
    where, params = _history_where(date_from, date_to, None, None, None)
    def q(sql, extra=()):
        return rows(conn.execute(sql, params + list(extra)))
    totals = conn.execute(
        "SELECT COUNT(*) AS items, SUM(l.ordered_supplier_id IS NOT NULL) AS ordered, SUM(l.urgent = 1) AS urgent, "
        "COUNT(DISTINCT l.date) AS days FROM logs l" + where, params).fetchone()
    top = q("SELECT l.medicine_name AS name, COUNT(*) AS times, MAX(l.date) AS last_date, "
            "SUM(l.ordered_supplier_id IS NOT NULL) AS ordered FROM logs l" + where +
            " GROUP BY l.medicine_name COLLATE NOCASE ORDER BY times DESC, last_date DESC LIMIT 50")
    by_supplier = q("SELECT s.name AS name, COUNT(*) AS ordered FROM logs l JOIN suppliers s ON s.id = l.ordered_supplier_id" +
                    (where + " AND" if where else " WHERE") + " l.ordered_supplier_id IS NOT NULL GROUP BY s.id ORDER BY ordered DESC")
    by_day = q("SELECT l.date AS date, COUNT(*) AS items, SUM(l.ordered_supplier_id IS NOT NULL) AS ordered FROM logs l" + where +
               " GROUP BY l.date ORDER BY l.date DESC LIMIT 62")
    by_month = q("SELECT substr(l.date, 1, 7) AS month, COUNT(*) AS items, SUM(l.ordered_supplier_id IS NOT NULL) AS ordered FROM logs l" + where +
                 " GROUP BY month ORDER BY month DESC LIMIT 36")
    by_person = q("SELECT l.added_by_name AS name, COUNT(*) AS items FROM logs l" + where + " GROUP BY l.added_by_name ORDER BY items DESC")
    by_category = q("SELECT COALESCE(l.category, '') AS category, COUNT(*) AS items FROM logs l" + where + " GROUP BY l.category ORDER BY items DESC")
    return {"totals": {k: (totals[k] or 0) for k in ("items", "ordered", "urgent", "days")},
            "top_items": top, "by_supplier": by_supplier, "by_day": by_day, "by_month": by_month,
            "by_person": by_person, "by_category": by_category}


# ---------- Barcodes ----------
def barcode_key(raw: str) -> str:
    """The part of a scanned code that names the product, so every batch of a medicine matches.
    New Indian packs carry a QR / DataMatrix code (GS1) with batch, expiry and sometimes a serial number in it;
    only the product number (GTIN) stays the same, so that is what is remembered. A plain box barcode
    (EAN-13) and the same product inside a QR code give the same key."""
    s = (raw or "").strip()
    s = re.sub(r"^\][A-Za-z][0-9A-Za-z]", "", s)  # scanner prefix like ]d2 / ]Q3 / ]C1
    gtin = None
    m = re.search(r"/01/(\d{14})(?=[/?#]|$)", s)  # GS1 web link: .../01/08901234567890/10/BATCH
    if m:
        gtin = m.group(1)
    else:
        m = re.match(r"\(01\)\s*(\d{14})", s)  # printed form: (01)08901234567890(17)270331(10)AB12
        if m:
            gtin = m.group(1)
        elif re.match(r"01\d{14}", s) and len(s) > 16:  # raw element string: 0108901234567890 17270331 10AB12
            gtin = s[2:16]
    if gtin:
        return gtin[1:] if gtin.startswith("0") else gtin  # GTIN-14 "089…" = the EAN-13 "89…" on the box
    if re.fullmatch(r"0\d{13}", s):
        return s[1:]
    return re.sub(r"\s", "", s)[:300]


@api_router.get("/barcodes/{code:path}")
def find_barcode(code: str, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """code:path - a QR code can be a web address with slashes in it."""
    key = barcode_key(code)
    found = conn.execute("SELECT code, medicine_id, medicine_name FROM barcodes WHERE code IN (?, ?, ?) ORDER BY code = ? DESC LIMIT 1",
                         (key, code.strip(), re.sub(r"\s", "", code)[:64], key)).fetchone()
    if not found:
        raise HTTPException(status_code=404, detail="New barcode: type the medicine name once and it will be remembered")
    return dict(found)


# ---------- Activity & trash ----------
@api_router.get("/activity")
def activity(response: Response, q: Optional[str] = None, limit: int = 100, offset: int = 0,
             _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    where, params = "", []
    if q and q.strip():
        pat = like_pattern(q)
        where, params = " WHERE " + " OR ".join(f"{_activity_col(c)} LIKE ? ESCAPE '\\'" for c in ("action", "details", "user_name")), [pat, pat, pat]
    response.headers["X-Total-Count"] = str(conn.execute("SELECT COUNT(*) FROM activity" + where, params).fetchone()[0])
    cutoff = (datetime.now(timezone.utc) - timedelta(days=UNDO_KEEP_DAYS)).isoformat()
    return rows(conn.execute(
        "SELECT a.id, a.at, a.undone_at, a.undo_of, " + ", ".join(f"{_activity_col(c, 'a.')} AS {c}" for c in _ACTIVITY_WORDS) +
        ", (a.undone_at IS NULL AND a.at >= ? AND EXISTS (SELECT 1 FROM undo_rows u WHERE u.activity_id = a.id)) AS can_undo "
        "FROM activity a" + where.replace(" WHERE ", " WHERE (", 1) + (")" if where else "") + " ORDER BY a.id DESC LIMIT ? OFFSET ?",
        [cutoff] + params + [max(1, min(limit, 500)), max(0, offset)]))


@api_router.post("/activity/{activity_id}/undo")
def undo_activity(activity_id: int, force: bool = False, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Undo one activity: every row it changed goes back to how it was. If later activities changed
    the same items, the admin is asked first (force=true), because those changes go back too."""
    return _undo_activity(conn, activity_id, force, admin)


# "Undo" in the message right after a delete, for whoever did it (employees too), for a few minutes
_QUICK_UNDO: dict = {}  # token -> (activity id, user id, time)
QUICK_UNDO_SECONDS = 10 * 60


def _quick_undo_token(activity_id: Optional[int], user: dict) -> Optional[str]:
    if not activity_id:
        return None
    now = time.time()
    for t in [t for t, v in _QUICK_UNDO.items() if now - v[2] > QUICK_UNDO_SECONDS]:
        _QUICK_UNDO.pop(t, None)
    token = secrets.token_urlsafe(12)
    _QUICK_UNDO[token] = (activity_id, user.get("id"), now, shops.current())
    return token


@api_router.post("/undo/quick/{token}")
def quick_undo(token: str, user: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    v = _QUICK_UNDO.get(token)
    if not v or v[1] != user.get("id") or v[3] != shops.current() or time.time() - v[2] > QUICK_UNDO_SECONDS:
        raise HTTPException(status_code=404, detail="Too late to undo this here — an admin can undo it from Activity")
    out = _undo_activity(conn, v[0], False, user)
    _QUICK_UNDO.pop(token, None)
    return out


def _undo_activity(conn: sqlite3.Connection, activity_id: int, force: bool, admin: dict) -> dict:
    a = row(conn.execute("SELECT * FROM activity WHERE id = ?", (activity_id,)).fetchone())
    if not a:
        raise HTTPException(status_code=404, detail="Not found")
    if a["undone_at"]:
        raise HTTPException(status_code=400, detail="This was already undone")
    if not conn.execute("SELECT 1 FROM undo_rows WHERE activity_id = ? LIMIT 1", (activity_id,)).fetchone():
        raise HTTPException(status_code=400, detail=f"This can't be undone (nothing was changed, or it is older than {UNDO_KEEP_DAYS} days)")
    later = _undo_conflicts(conn, activity_id)
    if a["action"] in SECURITY_ACTIONS or any(x["action"] in SECURITY_ACTIONS for x in later):
        raise HTTPException(status_code=400, detail="Login and security changes can't be undone. Make the change "
                            "again instead (for a deleted login: add it again with a new password).")
    if len(later) > 50:
        raise HTTPException(status_code=400, detail="Too many later changes to the same items to undo this one")
    if later and not force:
        names = "; ".join(f"{x['action']}" + (f" ({x['details'][:60]})" if x["details"] else "") for x in later[:5])
        raise HTTPException(status_code=409, detail=f"Later changes to the same items will also be undone: {names}"
                            + (f" and {len(later) - 5} more" if len(later) > 5 else ""))
    now = datetime.now(timezone.utc).isoformat()
    n = 0
    for x in sorted([r["id"] for r in later], reverse=True) + [activity_id]:  # newest first
        n += _apply_undo(conn, x)
        conn.execute("UPDATE activity SET undone_at = ? WHERE id = ?", (now, x))
    if a.get("undo_of"):  # undoing an Undo: the original change is back, so it can be undone again
        conn.execute("UPDATE activity SET undone_at = NULL WHERE id = ?", (a["undo_of"],))
    new_id_ = log_activity(conn, admin, "Undid", f"{a['action']}" + (f" — {a['details']}" if a["details"] else ""), undo_of=activity_id)
    return {"ok": True, "changed": n, "activity_id": new_id_}


class ActivityDeleteIn(BaseModel):
    ids: List[int]


@api_router.post("/activity/delete")
def delete_activity(payload: ActivityDeleteIn, _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Delete activity entries for good (frees space). What they could undo goes with them.
    Security records (SECURITY_ACTIONS) are kept: they can't be deleted from the app."""
    ids = list(dict.fromkeys(payload.ids))[:10000]
    n, kept = 0, []
    sec = ",".join("?" * len(SECURITY_ACTIONS))
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        marks = ",".join("?" * len(chunk))
        kept += [r[0] for r in conn.execute(f"SELECT id FROM activity WHERE id IN ({marks}) AND action IN ({sec})",
                                            (*chunk, *SECURITY_ACTIONS))]
        free = [i for i in chunk if i not in set(kept)]
        if not free:
            continue
        marks = ",".join("?" * len(free))
        conn.execute(f"DELETE FROM undo_rows WHERE activity_id IN ({marks})", free)
        n += conn.execute(f"DELETE FROM activity WHERE id IN ({marks})", free).rowcount
    return {"deleted": n, "kept": kept}


class TrashDeleteIn(BaseModel):
    ids: List[str]


@api_router.post("/trash/delete")
def delete_trash_forever(payload: TrashDeleteIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Delete items from the trash for good: their photo and the copies kept for Undo go too
    (so they can't come back and really free space)."""
    ids = list(dict.fromkeys(payload.ids))[:10000]
    n = 0
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        marks = ",".join("?" * len(chunk))
        found = conn.execute(f"SELECT rowid AS rid, id, data FROM deleted_logs WHERE id IN ({marks})", chunk).fetchall()
        if not found:
            continue
        for r in found:
            try:
                photo = json.loads(r["data"]).get("photo")
            except (ValueError, AttributeError):
                photo = None
            if photo and not conn.execute("SELECT 1 FROM logs WHERE photo = ?", (photo,)).fetchone():
                _remove_photo_file(photo)
        rids = [r["rid"] for r in found]
        conn.execute(f"DELETE FROM undo_rows WHERE tbl = 'deleted_logs' AND rid IN ({','.join('?' * len(rids))})", rids)
        conn.execute(f"DELETE FROM undo_rows WHERE tbl = 'logs' AND data IS NOT NULL AND json_extract(data, '$.id') IN ({marks})", chunk)
        conn.execute(f"DELETE FROM undo_rows WHERE tbl = 'log_suppliers' AND data IS NOT NULL AND json_extract(data, '$.log_id') IN ({marks})", chunk)
        n += conn.execute(f"DELETE FROM deleted_logs WHERE id IN ({marks})", chunk).rowcount
    conn.execute("DELETE FROM undo_rows WHERE activity_id IS NULL")  # deleting for good can't be undone
    if n:
        log_activity(conn, admin, "Deleted forever from trash", f"{n} item{'s' if n != 1 else ''}")
    return {"deleted": n}


@api_router.get("/trash")
def trash(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    _purge_trash(conn)
    out = []
    for r in conn.execute("SELECT * FROM deleted_logs ORDER BY deleted_at DESC LIMIT 500"):
        d = json.loads(r["data"])
        out.append({"id": r["id"], "deleted_at": r["deleted_at"], "deleted_by": r["deleted_by"],
                    "medicine_name": d.get("medicine_name"), "quantity": d.get("quantity"), "date": d.get("date"),
                    "added_by_name": d.get("added_by_name"), "urgent": d.get("urgent"), "category": d.get("category")})
    return out


@api_router.post("/trash/{log_id}/restore")
def restore_from_trash(log_id: str, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    r = conn.execute("SELECT data FROM deleted_logs WHERE id = ?", (log_id,)).fetchone()
    if not r:
        raise HTTPException(status_code=404, detail="Not in the trash any more")
    d = json.loads(r["data"])
    sups = [sid for sid in d.pop("_suppliers", []) if conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (sid,)).fetchone()]
    cols = [c["name"] for c in conn.execute("PRAGMA table_info(logs)")]
    d = {k: v for k, v in d.items() if k in cols}
    if d.get("client_id") and conn.execute("SELECT 1 FROM logs WHERE client_id = ?", (d["client_id"],)).fetchone():
        d["client_id"] = None
    if d.get("photo") and not (shop_photos() / Path(d["photo"]).name).is_file():
        d["photo"] = None
    conn.execute(f"INSERT OR REPLACE INTO logs ({','.join(d)}) VALUES ({','.join('?' * len(d))})", list(d.values()))
    _set_log_suppliers(conn, log_id, sups)
    conn.execute("DELETE FROM deleted_logs WHERE id = ?", (log_id,))
    log_activity(conn, admin, "Brought back deleted item", d.get("medicine_name", ""))
    return {"ok": True, "date": d.get("date")}


# ---------- Undo ----------
# Before a change on the board or in the medicine database, the rows it can touch are copied here.
# "Undo" puts them back exactly as they were. Kept in memory: the last few changes only.
_SNAPS: dict = {}
_SNAPS_KEEP = 40


def _rows_in(conn: sqlite3.Connection, sql: str, ids: List[str]) -> List[dict]:
    out = []
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        out += rows(conn.execute(sql.format(marks=",".join("?" * len(chunk))), chunk))
    return out


def _snapshot(conn: sqlite3.Connection, log_ids=(), medicine_ids=(), with_medicines: bool = True) -> dict:
    log_ids = list(dict.fromkeys(i for i in log_ids if i))
    logs = _rows_in(conn, "SELECT * FROM logs WHERE id IN ({marks})", log_ids)
    med_ids = list(medicine_ids)
    if with_medicines:
        # the medicine of each item (also found by name: that's how a new item gets learned)
        for l in logs:
            med_ids.append(l.get("medicine_id"))
            name = clean_med_name(l.get("medicine_name"))
            if name:
                med_ids += [r[0] for r in conn.execute("SELECT id FROM medicines WHERE name = ? COLLATE NOCASE", (name,))]
    med_ids = list(dict.fromkeys(i for i in med_ids if i))
    return {
        "log_ids": log_ids, "logs": logs,
        "log_links": _rows_in(conn, "SELECT * FROM log_suppliers WHERE log_id IN ({marks})", log_ids),
        "med_ids": med_ids,
        "meds": _rows_in(conn, "SELECT * FROM medicines WHERE id IN ({marks})", med_ids),
        "med_links": _rows_in(conn, "SELECT * FROM medicine_suppliers WHERE medicine_id IN ({marks})", med_ids),
        "max_rowid": conn.execute("SELECT COALESCE(MAX(rowid), 0) FROM medicines").fetchone()[0],
        "with_medicines": with_medicines,
    }


def _save_undo(conn: sqlite3.Connection, snap: dict, label: str) -> str:
    if snap["with_medicines"] and snap["log_ids"]:
        # medicines the change itself added (a new item learned into the database)
        snap["created_meds"] = [r[0] for r in conn.execute(
            f"SELECT id FROM medicines WHERE rowid > ? AND id IN (SELECT medicine_id FROM logs WHERE id IN ({','.join('?' * len(snap['log_ids']))}))",
            [snap["max_rowid"]] + snap["log_ids"])]
    snap["label"] = label
    token = secrets.token_urlsafe(12)
    snap["shop"] = shops.current()
    _SNAPS[token] = snap
    while len(_SNAPS) > _SNAPS_KEEP:
        _SNAPS.pop(next(iter(_SNAPS)))
    return token


def _insert_row(conn: sqlite3.Connection, table: str, r: dict):
    cols = list(r.keys())
    conn.execute(f"INSERT OR REPLACE INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [r[c] for c in cols])


def _restore(conn: sqlite3.Connection, snap: dict):
    for lid in snap["log_ids"]:
        conn.execute("DELETE FROM log_suppliers WHERE log_id = ?", (lid,))
        conn.execute("DELETE FROM logs WHERE id = ?", (lid,))
        conn.execute("DELETE FROM deleted_logs WHERE id = ?", (lid,))
    for r in snap["logs"]:
        _insert_row(conn, "logs", r)
    for r in snap["log_links"]:
        _insert_row(conn, "log_suppliers", r)
    for mid in snap["med_ids"] + snap.get("created_meds", []):
        conn.execute("DELETE FROM medicine_suppliers WHERE medicine_id = ?", (mid,))
    for mid in snap.get("created_meds", []):
        conn.execute("DELETE FROM medicines WHERE id = ?", (mid,))
    for r in snap["meds"]:
        _insert_row(conn, "medicines", r)
    for r in snap["med_links"]:
        _insert_row(conn, "medicine_suppliers", r)


@api_router.post("/undo/{token}")
def undo_change(token: str, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    snap = _SNAPS.get(token)
    if snap and snap.get("shop", shops.MAIN) != shops.current():
        snap = None
    else:
        _SNAPS.pop(token, None)
    if not snap:
        raise HTTPException(status_code=404, detail="Too late to undo this (the server was restarted or many newer changes happened)")
    _restore(conn, snap)
    log_activity(conn, admin, "Undo", snap.get("label", ""))
    return {"ok": True, "label": snap.get("label", "")}


# ---------- Pinned suppliers (shown first on the board, in the order pinned) ----------
class PinsIn(BaseModel):
    ids: List[str]


def _pins(conn: sqlite3.Connection) -> List[str]:
    try:
        ids = json.loads(_get_settings(conn, ["pinned_suppliers"]).get("pinned_suppliers") or "[]")
    except ValueError:
        ids = []
    known = {r[0] for r in conn.execute("SELECT id FROM suppliers")}
    return [i for i in ids if i in known]


@api_router.get("/board/pins")
def get_pins(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    return {"ids": _pins(conn)}


@api_router.put("/board/pins")
def put_pins(payload: PinsIn, _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    known = {r[0] for r in conn.execute("SELECT id FROM suppliers")}
    ids = list(dict.fromkeys(i for i in payload.ids if i in known))
    _put_settings(conn, {"pinned_suppliers": json.dumps(ids)})
    return {"ids": ids}


# ---------- Features that can be turned on / off (Settings) ----------
def _urgent_on(conn: sqlite3.Connection) -> bool:
    """"Mark as urgent" is on unless the admin turned it off in Settings."""
    r = conn.execute("SELECT value FROM settings WHERE key = 'urgent_enabled'").fetchone()
    return not r or r["value"] != "0"


class FeaturesIn(BaseModel):
    urgent: bool


@api_router.get("/features")
def get_features(_: dict = Depends(get_current_user), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    return {"urgent": _urgent_on(conn)}


@api_router.put("/features")
def put_features(payload: FeaturesIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    _put_settings(conn, {"urgent_enabled": "1" if payload.urgent else "0"})
    log_activity(conn, admin, "Mark as urgent: " + ("on" if payload.urgent else "off"))
    return {"urgent": payload.urgent}


# ---------- Board settings ----------
class BoardSettingsIn(BaseModel):
    carry_forward: Optional[bool] = None
    hide_ordered_items: Optional[bool] = None  # the board leaves out the "Items that are ordered" part


def _board_settings(conn: sqlite3.Connection) -> dict:
    st = _get_settings(conn, ["carry_forward", "hide_ordered_items"])
    return {"carry_forward": st.get("carry_forward") == "1", "hide_ordered_items": st.get("hide_ordered_items") == "1"}


@api_router.get("/board-settings")
def get_board_settings(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    return _board_settings(conn)


@api_router.put("/board-settings")
def put_board_settings(payload: BoardSettingsIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    if payload.carry_forward is not None:
        values = {"carry_forward": "1" if payload.carry_forward else "0"}
        if payload.carry_forward:
            values["carry_forward_since"] = today_str()  # only items from now on move forward
        _put_settings(conn, values)
        log_activity(conn, admin, "Carry unordered items to the next day: " + ("on" if payload.carry_forward else "off"))
    if payload.hide_ordered_items is not None:
        _put_settings(conn, {"hide_ordered_items": "1" if payload.hide_ordered_items else "0"})
        log_activity(conn, admin, "Hide ordered items on the board: " + ("on" if payload.hide_ordered_items else "off"))
    return _board_settings(conn)


# ---------- Message for a new employee (Settings → Android app) ----------
class InstallMessageIn(BaseModel):
    text: str = ""  # empty: back to the standard message


@api_router.get("/install-message")
def get_install_message(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    return {"text": _get_settings(conn, ["install_message"])["install_message"]}


@api_router.put("/install-message")
def put_install_message(payload: InstallMessageIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    text = (payload.text or "").replace("\r\n", "\n").strip()[:4000]
    _put_settings(conn, {"install_message": text})
    log_activity(conn, admin, "Edited the app install message" if text else "Install message reset to the standard one")
    return {"text": text}


# ---------- Export ----------
def _grouped_logs(conn: sqlite3.Connection, date: Optional[str], supplier_id: Optional[str]):
    """[(supplier name, [logs])] for the order lists. An item listed under several suppliers
    appears under each of them, except once it has been ticked as ordered to one supplier:
    then it only appears under that one."""
    logs = _day_logs_with_suppliers(conn, date)
    groups = {}
    for l in logs:
        if not l["suppliers"]:
            groups.setdefault((UNASSIGNED, "Unassigned"), []).append(l)
        for s in l["suppliers"]:
            if l.get("ordered_supplier_id") and l["ordered_supplier_id"] != s["id"]:
                continue
            groups.setdefault((s["id"], s["name"]), []).append(l)
    out = []
    for (sid, name), items in groups.items():
        if supplier_id and sid != supplier_id:
            continue
        out.append((name, items))
    out.sort(key=lambda g: (g[0] == "Unassigned", g[0].lower()))
    return out


@api_router.get("/logs/export/text")
def export_text(date: Optional[str] = None, supplier_id: Optional[str] = None, _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The list to send on WhatsApp: only items still to order. Items already ticked as ordered
    (and crossed out on the board) are left out, so a second list sent the same day has only the new ones."""
    d = date or today_str()
    lines = [f"Order List — {d}", ""]
    count = ordered = 0
    for sup_name, items in _grouped_logs(conn, d, supplier_id):
        todo = [it for it in items if not it.get("ordered_supplier_id")]
        ordered += len(items) - len(todo)
        if not todo:
            continue
        items = med_form.show(conn, todo)
        count += len(items)
        lines.append(f"*{sup_name}*")
        for i, it in enumerate(items, 1):
            comp = f" ({it['company']})" if it.get("company") else ""
            order = (it.get("order_qty") or "").strip()
            lines.append(f"{i}. {med_form.as_text(it)}{comp}" + (f" — {order}" if order else ""))
        lines.append("")
    return {"text": "\n".join(lines), "count": count, "ordered": ordered}


@api_router.get("/logs/export/pdf")
def export_pdf(date: Optional[str] = None, supplier_id: Optional[str] = None, _: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    d = date or today_str()
    grouped = [(sup, med_form.show(conn, items)) for sup, items in _grouped_logs(conn, d, supplier_id)]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=1.5 * cm, bottomMargin=1.5 * cm, leftMargin=1.5 * cm, rightMargin=1.5 * cm)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("Title", parent=styles["Title"], textColor=colors.HexColor("#0F766E"), fontSize=22, spaceAfter=12)
    section_style = ParagraphStyle("Section", parent=styles["Heading2"], textColor=colors.HexColor("#1A2E2C"), fontSize=14, spaceBefore=14, spaceAfter=6)
    story = [Paragraph("Daily Order List", title_style), Paragraph(f"Date: {d}", styles["Normal"]), Spacer(1, 0.4 * cm)]

    for sup_name, items in grouped:
        story.append(Paragraph(xml_escape(sup_name), section_style))
        # Still to order first; items already ordered after them, in grey
        todo = [it for it in items if not it.get("ordered_supplier_id")]
        done = [it for it in items if it.get("ordered_supplier_id")]
        data = [["#", "Medicine", "Form", "Company", "Qty left", "Required"]]
        for i, it in enumerate(todo + done, 1):
            req = it.get("order_qty") or ""
            if it.get("ordered_supplier_id"):
                req = (req + " — " if req else "") + "Ordered"
            data.append([str(i), it["med_title"], it["med_form"], it.get("company", ""), it.get("quantity", ""), req])
        t = Table(data, colWidths=[1 * cm, 6 * cm, 2.6 * cm, 3.4 * cm, 2.5 * cm, 2.5 * cm])
        grey = [("TEXTCOLOR", (0, len(todo) + 1), (-1, -1), colors.HexColor("#7E928E"))] if done else []
        t.setStyle(TableStyle(grey + [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F766E")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#F5FAF9"), colors.white]),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D9E6E3")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("FONTSIZE", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(t)

    if not grouped:
        story.append(Paragraph("No items noted on this date.", styles["Normal"]))

    doc.build(story)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename=order-list-{d}.pdf"})


# ---------- Shop name (on messages and at the top of the app) ----------
# The path is still /daily: apps already on phones ask for it. They also expect the daily quote and
# festival settings (feature removed), so these fixed answers keep it switched off there too.
DAILY_OFF = {"quote_style": "off", "shloka_in_messages": False, "festivals": []}


def _daily_settings(conn: sqlite3.Connection) -> dict:
    return {"shop_name": _get_settings(conn, ["shop_name"])["shop_name"], **DAILY_OFF}


class DailyIn(BaseModel):
    shop_name: Optional[str] = None


@api_router.get("/daily")
def get_daily(request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Open to all (also the login page).
    The shop's name only for someone logged in to that shop (so nobody can list shop names from outside)."""
    out = _daily_settings(conn)
    try:
        get_current_user(request, conn)
    except HTTPException:
        out["shop_name"] = ""
    return out


@api_router.put("/daily")
def put_daily(payload: DailyIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    if payload.shop_name is not None:
        name = payload.shop_name.strip()[:80]
        _put_settings(conn, {"shop_name": name})
        log_activity(conn, admin, "Changed shop name", name or "(none)")
    return _daily_settings(conn)


# ---------- Features list (Settings → Features, the public /features page, and the brochure PDF) ----------
def _features_site(request: Request) -> str:
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    return f"{host}/features" if host else ""


def _owner_brochure(key: str) -> str:
    """The server owner's name/phone and reviews: one for every shop, changed only in the owner's own app.
    Until they are saved there for the first time, what the owner's shop had is used."""
    value = shops.owner_setting(key)
    if value is None:
        with shops.use(shops.MAIN), open_db() as conn:
            value = _get_settings(conn, [key])[key]
    return value or ""


def _brochure_contact() -> str:
    return _owner_brochure("brochure_contact")


def _brochure_reviews() -> list:
    try:
        v = json.loads(_owner_brochure("brochure_reviews") or "[]")
        return v if isinstance(v, list) else []
    except ValueError:
        return []


@api_router.get("/app-features")
def get_app_features(request: Request):
    """Open to all: what Stockbook can do, to show other pharmacists. contact = the owner's name/phone for the brochure."""
    data = app_features.load()
    data["contact"] = _brochure_contact()
    data["site"] = _features_site(request)
    data["reviews"] = _brochure_reviews()
    return data


@api_router.get("/app-features/pdf", include_in_schema=False)
def app_features_pdf(request: Request):
    pdf = app_features.brochure_pdf(_brochure_contact(), _features_site(request), _brochure_reviews())
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": "attachment; filename=Stockbook-Features.pdf", "Cache-Control": "no-cache"})


class FeedbackIn(BaseModel):
    shop: str = ""
    phone: str = ""
    text: str = ""


@api_router.post("/app-features/feedback")
def send_feedback(p: FeedbackIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """A shop tells the server owner what it thinks. Only the owner can read it."""
    shop, phone, text = " ".join(p.shop.split())[:80], " ".join(p.phone.split())[:20], p.text.strip()[:1000]
    if not shop:
        raise HTTPException(status_code=400, detail="Type your shop's name")
    if not re.fullmatch(r"\+?[\d\s-]+", phone) or not 10 <= len(re.sub(r"\D", "", phone)) <= 13:
        raise HTTPException(status_code=400, detail="Type your phone number (10 digits)")
    if not text:
        raise HTTPException(status_code=400, detail="Type your feedback")
    if not shops.add_feedback(shops.current(), str(admin.get("name") or admin.get("username") or "")[:60], shop, phone, text):
        raise HTTPException(status_code=429, detail="You have sent a lot of feedback today. Please send more tomorrow.")
    log_activity(conn, admin, "Sent feedback about Stockbook")
    return {"ok": True}


class BrochureContactIn(BaseModel):
    contact: str = ""


class ReviewIn(BaseModel):
    name: str = ""
    shop: str = ""
    city: str = ""
    text: str = ""


class ReviewsIn(BaseModel):
    reviews: List[ReviewIn] = []


class FeedbackReadIn(BaseModel):
    up_to: int


@api_router.get("/master/feedback")
def master_feedback(_: dict = Depends(require_master)):
    return {"items": shops.feedback_list(), "contact": _brochure_contact(), "reviews": _brochure_reviews()}


@api_router.get("/master/feedback/unread")
def master_feedback_unread(_: dict = Depends(require_master)):
    return {"unread": shops.feedback_unread()}


@api_router.post("/master/feedback/read")
def master_feedback_read(p: FeedbackReadIn, _: dict = Depends(require_master)):
    shops.feedback_read(p.up_to)
    return {"unread": shops.feedback_unread()}


@api_router.delete("/master/feedback/{fid}")
def master_feedback_delete(fid: int, m: dict = Depends(require_master)):
    if not shops.delete_feedback(fid):
        raise HTTPException(status_code=404, detail="This feedback is already deleted")
    master_log(m, "Deleted a shop's feedback")
    return {"ok": True}


@api_router.put("/master/brochure/contact")
def master_brochure_contact(payload: BrochureContactIn, m: dict = Depends(require_master)):
    contact = " ".join(payload.contact.split())[:110]
    shops.set_owner_setting("brochure_contact", contact)
    master_log(m, "Changed the name and phone shown to shops", contact or "(none)")
    return {"contact": contact}


@api_router.put("/master/brochure/reviews")
def master_brochure_reviews(payload: ReviewsIn, m: dict = Depends(require_master)):
    """Real words from shops that use Stockbook, shown on the /features page and the brochure."""
    out = []
    for r in payload.reviews[:12]:
        text = " ".join(r.text.split())[:300]
        if not text:
            continue
        out.append({"name": " ".join(r.name.split())[:60], "shop": " ".join(r.shop.split())[:80],
                    "city": " ".join(r.city.split())[:40], "text": text})
    shops.set_owner_setting("brochure_reviews", json.dumps(out, ensure_ascii=False))
    master_log(m, "Changed shop reviews on the brochure", f"{len(out)} review(s)")
    return {"reviews": out}


# ---------- Keys for other computers (Tally upload, backup download) ----------
INTEGRATION_KEYS = {
    "tally_push_key": "Lets the Tally computer send items and purchase bills (Tally-Export/Setup-Auto-Upload.bat)",
    "backup_key": "Lets the shop laptop download a full backup every day (Server-Backup/Setup-Backup-Download.bat)",
}


def _integration_key(conn: sqlite3.Connection, name: str) -> str:
    found = _get_settings(conn, [name])[name]
    if found:
        return found
    value = shops.tag(secrets.token_urlsafe(24))
    _put_settings(conn, {name: value})
    return value


def _key_matches(conn: sqlite3.Connection, name: str, given: Optional[str]) -> bool:
    if not given:
        return False
    found = _get_settings(conn, [name])[name]
    return bool(found) and secrets.compare_digest(found.encode(), given.strip().encode())


def _tally_key(conn: sqlite3.Connection, given: Optional[str]) -> str:
    """Whose key is this? "connector" (made by Connect Tally), "old" (typed into the Tally-Export scripts) or ""."""
    if _key_matches(conn, "tally_connector_key", given):
        return "connector"
    return "old" if _key_matches(conn, "tally_push_key", given) else ""


@api_router.get("/keys")
def get_keys(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Only the end of each key; the whole key is shown after the owner types their password (POST .../show)."""
    st = _get_settings(conn, list(INTEGRATION_KEYS))
    return {name: {"set": bool(st[name]), "masked": secretbox.mask(st[name]), "about": about}
            for name, about in INTEGRATION_KEYS.items()}


@api_router.post("/keys/{name}/show")
def show_key(name: str, p: AdminRecheckIn, request: Request, admin: dict = Depends(require_admin),
             conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The whole key, to type into the helper script on that computer (made now if there is none)."""
    if name not in INTEGRATION_KEYS:
        raise HTTPException(status_code=404, detail="Unknown key")
    _check_admin_password(request, admin, p.admin_password, conn)
    key = _integration_key(conn, name)
    log_activity(conn, admin, "Looked at a computer key", "Tally upload key" if name == "tally_push_key" else "Backup download key")
    return {"key": key}


@api_router.post("/keys/{name}/new")
def new_key(name: str, p: AdminRecheckIn, request: Request, admin: dict = Depends(require_admin),
            conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Make a new key; the old one stops working (e.g. if it was shared by mistake). Shown once here."""
    if name not in INTEGRATION_KEYS:
        raise HTTPException(status_code=404, detail="Unknown key")
    _check_admin_password(request, admin, p.admin_password, conn)
    _put_settings(conn, {name: shops.tag(secrets.token_urlsafe(24))})
    log_activity(conn, admin, "Made a new computer key", "Tally upload key" if name == "tally_push_key" else "Backup download key")
    return {"key": _integration_key(conn, name)}


@api_router.delete("/keys/{name}")
def revoke_key(name: str, p: AdminRecheckIn, request: Request, admin: dict = Depends(require_admin),
               conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Stop the key working (the computer that uses it can't send / download until a new key is made)."""
    if name not in INTEGRATION_KEYS:
        raise HTTPException(status_code=404, detail="Unknown key")
    _check_admin_password(request, admin, p.admin_password, conn)
    _put_settings(conn, {name: ""})
    log_activity(conn, admin, "Removed a computer key", "Tally upload key" if name == "tally_push_key" else "Backup download key")
    return {"ok": True}


def _alter_key(company: str) -> str:
    """Each Tally company has its own change numbers (AlterID), so each is remembered separately.
    "" = the old single value (uploads from scripts that don't name the company)."""
    return "tally_push_alter_id" + (":" + company if company else "")


def _save_alter(conn: sqlite3.Connection, company: str, value: int):
    key = _alter_key(company)
    row_ = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    known = int(row_["value"]) if row_ and str(row_["value"]).isdigit() else 0
    if value > known:
        _put_settings(conn, {key: str(value)})


def _refuse_tally(conn: sqlite3.Connection, company: str, guid: str) -> str:
    """"" / "count" / "on" (tally_choice.state_for); a refusal is remembered, so the app can tell the owner."""
    try:
        return tally_choice.state_for(conn, company, guid)
    except HTTPException as e:
        tally_choice.note_refused(conn, _put_settings, e.detail)
        conn.commit()
        raise


def _tally_push_sync(raw: bytes, key: Optional[str], company: str = "", no_alter: bool = False, guid: str = "") -> dict:
    with open_db() as conn:
        if not _tally_key(conn, key):
            raise HTTPException(status_code=401, detail="Wrong or missing Tally upload key")
        if not raw:
            raise HTTPException(status_code=400, detail="Empty upload")
        if len(raw) > 200 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Upload too large")
        state = _refuse_tally(conn, company, guid)
        if state:
            company = " ".join(company.split())
        result = _import_tally_bytes(conn, raw, allow_empty=True, gentle=True, company=company, count_only=state == "count")
        if state == "count":
            return result
        # During a full read (month by month) the change number is saved only at the end,
        # otherwise an interrupted read would skip the months it hadn't reached.
        if not no_alter:
            _save_alter(conn, company, result["max_alter_id"])
        # One part of a longer sync is not a finished sync: the Tally computer says "done" at the end
        st = _get_settings(conn, ["tally_agent_running", "tally_agent_skip"])
        if "1" not in (st["tally_agent_running"], st["tally_agent_skip"]):
            _put_settings(conn, _tally_result(conn, True, f"Upload from Tally computer: {result['new_medicines']} new items, "
                                                          f"{result['bills_new']} new bills"))
    if any(result.get(k) for k in ("bills_new", "new_medicines", "new_suppliers", "defaults_set")):
        _changed()  # new medicines / suppliers: open screens (Medicine Database, board) show them
    return result


# ---------- Update Stockbook from Settings ----------
@api_router.get("/system/version")
def system_version(request: Request, check: bool = False, conn: sqlite3.Connection = Depends(get_db, scope="function")):
    user = _master_of(request) or get_current_user(request, conn)
    owner = is_owner(request, user)
    info = updater.current_version()
    if check and info["commit"]:
        latest = updater.latest_commit()
        info["latest"] = latest
        newer = bool(latest) and latest != info["commit"]
        waits = newer and _waits_for_approval(latest)
        info["update_available"] = newer and not waits
        if owner:
            info["waits_for_approval"] = waits
            info["newest"] = updater.newest_details(latest)
    info["update"] = dict(updater.status)
    if owner:
        info["access"] = updater.access_info()
        with shops.use(shops.MAIN), open_db() as c:
            info["auto_update"] = _auto_update_on(c)
        info["release_pin"] = _release_pin()
    else:  # shops (employees, other shops' admins): only what the "Update app" button needs
        info = {k: info[k] for k in ("commit", "can_update", "latest", "update_available", "update") if k in info}
    return info


@api_router.post("/system/access-key")
def system_access_key(admin: dict = Depends(require_owner)):
    """Admin: make the server's GitHub access key (only the public half is shown)."""
    try:
        updater.make_access_key()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    with open_db() as conn:
        log_activity(conn, admin, "Made the GitHub access key", "")
    return updater.access_info()


# ---------- Phone app download (public: phones and the install link need it before logging in) ----------
@api_router.get("/app/version.json", include_in_schema=False)
def phone_app_version(request: Request):
    info = upkeep.apk_info(APK_DIR)
    if not info:
        raise HTTPException(status_code=404, detail="The phone app isn't on this server yet")
    base = str(request.base_url).rstrip("/")
    return Response(json.dumps({"versionCode": info["versionCode"], "versionName": info["versionName"],
                                "apk": f"{base}/api/app/Stockbook.apk"}),
                    media_type="application/json", headers={"Cache-Control": "no-cache"})


@api_router.get("/app/Stockbook.apk", include_in_schema=False)
def phone_app_file():
    apk = APK_DIR / "Stockbook.apk"
    if not upkeep.apk_info(APK_DIR):
        raise HTTPException(status_code=404, detail="The phone app isn't on this server yet")
    return FileResponse(str(apk), media_type="application/vnd.android.package-archive", filename="Stockbook.apk",
                        headers={"Cache-Control": "no-cache"})


@api_router.get("/app/master-version.json", include_in_schema=False)
def master_app_version(request: Request):
    """Stockbook Master's phone app (the server owner's app): updates itself from here like Stockbook."""
    info = upkeep.apk_info(APK_DIR, "master")
    if not info:
        raise HTTPException(status_code=404, detail="The Master phone app isn't on this server yet")
    base = str(request.base_url).rstrip("/")
    return Response(json.dumps({"versionCode": info["versionCode"], "versionName": info["versionName"],
                                "apk": f"{base}/api/app/StockbookMaster.apk"}),
                    media_type="application/json", headers={"Cache-Control": "no-cache"})


@api_router.get("/app/StockbookMaster.apk", include_in_schema=False)
def master_app_file():
    if not upkeep.apk_info(APK_DIR, "master"):
        raise HTTPException(status_code=404, detail="The Master phone app isn't on this server yet")
    return FileResponse(str(APK_DIR / "StockbookMaster.apk"), media_type="application/vnd.android.package-archive",
                        filename="StockbookMaster.apk", headers={"Cache-Control": "no-cache"})


# ---------- Disk: what uses it, and the clean-up ----------
def _storage() -> dict:
    out = upkeep.storage(DATA_DIR, DB_PATH, shop_photos(), backup.local_dir(), APK_DIR)
    out["phone_app"] = {**upkeep.apk_info(APK_DIR), "problem": upkeep.last_apk_problem() or ""}
    out["master_app"] = upkeep.apk_info(APK_DIR, "master")
    return out


@api_router.get("/system/storage")
def system_storage(_: dict = Depends(require_owner)):
    return _storage()


# ---------- Photos: see them all and delete the ones not needed (Settings > Storage) ----------
def _photo_owners(conn: sqlite3.Connection) -> dict:
    """photo file name -> what it belongs to: an item on the lists, or one in the trash."""
    out = {}
    for r in conn.execute("SELECT id, photo, medicine_name, added_by_name, created_at FROM logs WHERE photo IS NOT NULL AND photo != ''"):
        out[Path(r["photo"]).name] = {"log_id": r["id"], "medicine_name": r["medicine_name"], "added_by_name": r["added_by_name"] or "",
                                     "noted_at": r["created_at"] or "", "where": "list"}
    for r in conn.execute("SELECT id, data FROM deleted_logs"):
        try:
            d = json.loads(r["data"])
        except ValueError:
            continue
        if d.get("photo"):
            out.setdefault(Path(d["photo"]).name, {"log_id": r["id"], "medicine_name": d.get("medicine_name", ""),
                                                   "added_by_name": d.get("added_by_name") or "", "noted_at": d.get("created_at") or "",
                                                   "where": "trash"})
    return out


@api_router.get("/system/photos")
def list_photos(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    owners = _photo_owners(conn)
    out = []
    for f in shop_photos().iterdir() if shop_photos().is_dir() else []:
        if not f.is_file():
            continue
        st = f.stat()
        o = owners.get(f.name, {"log_id": None, "medicine_name": "", "added_by_name": "", "noted_at": "", "where": "none"})
        out.append({"file": f.name, "size": st.st_size, "at": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(), **o})
    out.sort(key=lambda x: x["at"], reverse=True)
    return out


@api_router.get("/system/photos/{name}")
def get_photo_file(name: str, _: dict = Depends(require_admin)):
    path = shop_photos() / Path(name).name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No photo")
    return FileResponse(str(path), headers={"Cache-Control": "private, max-age=3600"})


class PhotosDeleteIn(BaseModel):
    files: List[str]


@api_router.post("/system/photos/delete")
def delete_photos(payload: PhotosDeleteIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Delete photos. The items they were attached to stay (only the photo goes)."""
    names = {Path(n).name for n in payload.files if n and Path(n).name not in ("", ".", "..")}
    if not names:
        raise HTTPException(status_code=400, detail="Choose a photo")
    owners = _photo_owners(conn)
    seq0 = conn.execute("SELECT COALESCE(MAX(seq), 0) FROM undo_rows").fetchone()[0]
    freed, done, items = 0, 0, []
    for name in names:
        o = owners.get(name)
        if o and o["where"] == "list":
            conn.execute("UPDATE logs SET photo = NULL WHERE id = ?", (o["log_id"],))
        elif o and o["where"] == "trash":
            r = conn.execute("SELECT data FROM deleted_logs WHERE id = ?", (o["log_id"],)).fetchone()
            if r:
                d = json.loads(r["data"])
                d["photo"] = None
                conn.execute("UPDATE deleted_logs SET data = ? WHERE id = ?", (json.dumps(d), o["log_id"]))
        path = shop_photos() / name
        if path.is_file():
            freed += path.stat().st_size
            _remove_photo_file(name)
            done += 1
            if o and o.get("medicine_name"):
                items.append(o["medicine_name"])
    # a deleted photo file can't come back, so this change has no Undo
    conn.execute("DELETE FROM undo_rows WHERE seq > ? AND activity_id IS NULL", (seq0,))
    if done:
        log_activity(conn, admin, "Deleted photos", f"{done} photo{'s' if done != 1 else ''}" + (f": {', '.join(items[:20])}" if items else ""))
    return {"deleted": done, "freed": freed}


@api_router.post("/system/cleanup")
def system_cleanup(admin: dict = Depends(require_owner)):
    before = shutil.disk_usage(str(DATA_DIR)).free
    res = upkeep.clean(DATA_DIR, DB_PATH, server_only=updater.can_update()[0])
    _vacuum_other_shops()
    freed = max(0, shutil.disk_usage(str(DATA_DIR)).free - before)
    with open_db() as conn:
        log_activity(conn, admin, "Cleaned up the disk", f"{freed // 2**20} MB freed")
    return {**res, "freed": freed, **_storage()}


@api_router.post("/system/phone-app/refresh")
def system_phone_app_refresh(_: dict = Depends(require_owner)):
    try:
        res = upkeep.refresh_apk(APK_DIR)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Couldn't get the phone app from GitHub: {e}")
    return {**res, **_storage()}


def _vacuum_other_shops():
    for sid in shops.all_ids():
        if sid != shops.MAIN:
            try:
                upkeep._vacuum(shops.db_path(sid))
            except Exception:
                logger.exception("Clean-up of shop %s failed", sid)


def _upkeep_loop(stop: threading.Event):
    """Every hour: copy a new phone app if there is one; once a week: the disk clean-up."""
    if stop.wait(120):
        return
    while not stop.is_set():
        try:
            upkeep.refresh_apk(APK_DIR)
        except Exception as e:
            logger.info("Phone app copy: %s", e)
        try:
            gone = shops.purge_old_deleted()
            for g in gone:
                devices.forget_shop(g)
                _forget_index(shops.BASE / "shops" / str(g))
            devices.cleanup()
            if gone:
                logger.info("Removed shops deleted over %s days ago: %s", shops.KEEP_DELETED_DAYS, gone)
        except Exception:
            logger.exception("Removing old deleted shops failed")
        try:
            if upkeep.clean_due(DATA_DIR):
                upkeep.clean(DATA_DIR, DB_PATH, server_only=updater.can_update()[0])
                _vacuum_other_shops()
        except Exception:
            logger.exception("Clean-up failed")
        if stop.wait(3600):
            return


# ---------- Stockbook updates itself (Settings → "Update by itself", on unless turned off) ----------
# Right away: GitHub tells the server the moment a new version is on main (POST /system/new-version,
# sent by .github/workflows/tell-server.yml). Every few minutes the server also looks by itself,
# in case that message was missed.
AUTO_UPDATE_EVERY = 5 * 60  # seconds between looks at GitHub when nobody tells us
_update_wake = threading.Event()
_new_version_told_at = [0.0]


def _release_pin() -> str:
    """Controlled release: the full commit id the owner approved ('' = off: the newest on main is used)."""
    with shops.use(shops.MAIN), open_db() as c:
        return _get_settings(c, ["release_pin"])["release_pin"] or ""


def _waits_for_approval(latest: str) -> bool:
    """With a controlled release on, a newer version on GitHub that isn't the approved one is not put in."""
    pin = _release_pin()
    return bool(pin) and bool(latest) and not pin.lower().startswith(latest.lower())


class ReleasePinIn(BaseModel):
    commit: str = ""  # full 40-letter commit id; empty = turn controlled release off
    password: str = ""
    code: str = ""
    phone: Optional[PhoneProofIn] = None  # the phone app's fingerprint instead of the password (only to approve)
    update: bool = False  # "Approve and update": put it in right away


@api_router.put("/master/release-pin")
def master_release_pin(p: ReleasePinIn, request: Request, m: dict = Depends(require_master)):
    """Stockbook Master approves the exact version the server may update to: the Master password is enough
    (owner's choice, 31 Dec 2026), or the fingerprint in the phone app (1 Jan 2027). Turning controlled release off also needs a 2-step code."""
    sha = p.commit.strip().lower()
    if sha and not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise HTTPException(status_code=400, detail="Give the full 40-letter commit id of the approved version")
    update = bool(sha) and p.update
    if update:
        ok, reason = updater.can_update()
        if not ok:
            raise HTTPException(status_code=400, detail=reason)
        if updater.status.get("running"):
            raise HTTPException(status_code=400, detail="An update is already running.")
        latest = updater.latest_commit()
        if not latest:
            raise HTTPException(status_code=400, detail="Couldn't reach GitHub right now. Nothing was approved. Try again in a minute.")
        if not sha.startswith(latest.lower()):
            raise HTTPException(status_code=409, detail="A newer version has come out meanwhile. Nothing was approved. Look at the new one and approve again.")
    if sha and p.phone:
        t, _ = _phone_proof(request, p.phone, "approve")
        if t.get("commit") != sha or t.get("sid") != m["sid"]:
            raise HTTPException(status_code=400, detail="The fingerprint was for something else. Nothing was approved. Please try again.")
    elif sha:
        _master_check_password(request, m, p.password)
    else:
        _master_big_step(request, m, p.password, p.code)
    with shops.use(shops.MAIN), open_db() as c:
        _put_settings(c, {"release_pin": sha})
    master_log(m, "Approved a release" if sha else "Turned off controlled release", sha[:12])
    if update:
        err = updater.start(_backup_all, approved=sha)
        if err and not updater.status.get("running"):  # running: the automatic look was a moment faster
            raise HTTPException(status_code=400, detail=f"Approved, but the update didn't start: {err}")
    return {"release_pin": sha, "started": update}


def _auto_update_on(conn: sqlite3.Connection) -> bool:
    return _get_settings(conn, ["auto_update"])["auto_update"] != "0"


class AutoUpdateIn(BaseModel):
    on: bool


@api_router.put("/system/auto-update")
def system_auto_update(payload: AutoUpdateIn, admin: dict = Depends(require_owner), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    _put_settings(conn, {"auto_update": "1" if payload.on else "0"})
    log_activity(conn, admin, "Update by itself: " + ("on" if payload.on else "off"))
    return {"auto_update": payload.on}


def auto_update_once(failed: dict) -> str:
    """One look: when GitHub has a newer version, update (safety backup first) and restart.
    failed: remembers a version whose update failed, so it isn't tried again every 10 minutes.
    Returns what happened (for the log and tests)."""
    with open_db() as conn:
        if not _auto_update_on(conn):
            return "off"
    if not updater.can_update()[0] or updater.status.get("running"):
        return "can't"
    commit = updater.current_version().get("commit", "")
    latest = updater.latest_commit()
    if not latest or not commit or latest == commit:
        return "newest"
    if _waits_for_approval(latest):
        return "waiting for approval"
    if failed.get("version") == latest and time.time() - failed.get("at", 0) < 6 * 3600:
        return "failed before"
    err = updater.start(_backup_all, approved=_release_pin())
    if err:
        return err
    with open_db() as conn:
        log_activity(conn, {"name": "Stockbook"}, "Started updating itself", f"{commit} → {latest}")
    failed.update(version=latest, at=time.time())  # cleared by the restart when it works
    return "started"


@api_router.post("/system/new-version", include_in_schema=False)
def system_new_version():
    """GitHub: "a new version (or phone app) is ready". Needs no login: it only makes the server look
    at GitHub now (at most every 20 seconds); the server still checks for itself what is there."""
    now = time.time()
    if now - _new_version_told_at[0] >= 20:
        _new_version_told_at[0] = now
        _update_wake.set()
    return {"ok": True}


def _auto_update_loop(stop: threading.Event):
    failed: dict = {}
    if stop.wait(60):  # let the server settle after a start (or the restart of an update)
        return
    while not stop.is_set():
        _update_wake.clear()
        try:
            upkeep.refresh_apk(APK_DIR)  # a new phone app: phones see it at once
        except Exception as e:
            logger.info("Phone app copy: %s", e)
        try:
            what = auto_update_once(failed)
            if what not in ("off", "can't", "newest", "failed before", "started", "waiting for approval"):
                logger.info("Update by itself: %s", what)
        except Exception:
            logger.exception("Update by itself failed")
        for _ in range(AUTO_UPDATE_EVERY):  # wake early when GitHub tells us
            if stop.is_set():
                return
            if _update_wake.wait(1):
                time.sleep(5)  # GitHub may still be finishing the push
                break


@api_router.post("/system/update")
def system_update(request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The server owner (Master): any time. Everyone else: only when GitHub has a newer version, so
    the app can't be restarted for nothing in the middle of work."""
    user = _master_of(request) or get_current_user(request, conn)
    if not is_owner(request, user):
        ok, reason = updater.can_update()
        if not ok:
            raise HTTPException(status_code=400, detail=reason)
        commit = updater.current_version().get("commit", "")
        latest = updater.latest_commit()
        if not latest or latest == commit:
            raise HTTPException(status_code=400, detail="Stockbook is already the newest version.")
        if _waits_for_approval(latest):
            raise HTTPException(status_code=400, detail="The new version is waiting for the owner's approval.")
    err = updater.start(_backup_all, approved=_release_pin())
    if err:
        raise HTTPException(status_code=400, detail=err)
    log_activity(conn, user, "Started a Stockbook update", updater.current_version().get("commit", ""))
    return {"started": True}


@api_router.get("/tally/push-state")
def tally_push_state(request: Request, company: str = "", single: bool = False, guid: str = "", conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """For the Tally computer: the highest Tally AlterID of purchase bills received so far (for this
    company), so the next upload only asks Tally for bills made or changed after that.
    0 = read this company's bills in full. single=true: it is the only company open in Tally, so the
    value saved before companies were told apart belongs to it."""
    if not _tally_key(conn, request.headers.get("X-Stockbook-Key")):
        raise HTTPException(status_code=401, detail="Wrong or missing Tally upload key")
    company = company.strip()
    state = _refuse_tally(conn, company, guid)
    if state:  # no value from before companies were chosen is used here
        company = " ".join(company.split())
        single = False
    if state == "count":
        return {"max_alter_id": tally_choice.count_mark(conn, company)}
    value = _get_settings(conn, [_alter_key(company)]).get(_alter_key(company)) or ""
    if company and not value and single:
        value = _get_settings(conn, [_alter_key("")]).get(_alter_key("")) or ""
    return {"max_alter_id": int(value) if value.isdigit() else 0}


# ---------- "Sync now" from anywhere: the Tally computer checks in every 2 minutes ----------
AGENT_KEYS = ["tally_agent_seen", "tally_agent_request", "tally_agent_requested_at", "tally_agent_running",
              "tally_agent_progress", "tally_agent_started", "tally_agent_tally", "tally_agent_auto", "tally_agent_step",
              "tally_connector_key", "tally_connector_seen"]


# "... no purchase bills came from Tally - <company> - is the right company open?" /
# "... waiting to read all bills - <company> (tried in the last 12 hours)"
_EMPTY_COMPANY = re.compile(r"(?:no purchase bills came from Tally - ([^;]+?) - is the right company open\?"
                            r"|waiting to read all bills - ([^;]+?) \(tried in the last 12 hours\))")


def _sync_gap(conn: sqlite3.Connection, text: str) -> str:
    """The upload script ends with "OK" also when it skipped a company. What was not read, in words ("" = nothing)."""
    m = re.match(r"\s*OK: \d+ new items,(.*)", text or "", re.S)
    if not m:
        return ""
    if not m.group(1).strip():
        return "No company was read from Tally. Open your company in Tally on the shop computer."
    company = pharmacy.current_company(conn)
    if company and "new bills - " in text and f"new bills - {company}" not in text:
        return f"{company} was not read. Open it in Tally on the shop computer."
    return ""


class TallyAgentEvent(BaseModel):
    event: str                      # check | start | progress | done | error | tally
    text: str = ""
    tally_open: bool = False        # tally: is Tally open on that computer
    companies: list = []            # tally: companies open in Tally
    alters: dict = {}               # done: {company: highest AlterID read in full}
    version: str = ""
    protocol: int = 0               # 6 and newer: also says each company's Tally ID (tally_choice.py)
    open: list = []                 # check | tally: [{name, guid}] of the companies open in Tally
    counted: list = []              # done: companies that were read in full, only to be counted
    read: list = []                 # done: companies whose new bills were read
    count_only: bool = False        # done: nobody asked for a sync, a chosen company was only counted


class TallySyncRequest(BaseModel):
    mode: str = "new"               # new = new bills only; all = every bill of every company open in Tally


def _agent_state(conn: sqlite3.Connection) -> dict:
    st = _get_settings(conn, AGENT_KEYS)
    running = st["tally_agent_running"] == "1"
    # The Tally computer went off in the middle: don't show "running" for ever. Its later check-ins
    # (every 2 minutes) don't count, only a step of the sync itself.
    step = st["tally_agent_step"] or st["tally_agent_seen"]
    if running and step and _older_than(step, 0.75):
        running = False
    try:
        tally = json.loads(st["tally_agent_tally"]) if st["tally_agent_tally"] else None
    except ValueError:
        tally = None
    return {"tally_agent_seen": st["tally_agent_seen"], "tally_agent_request": st["tally_agent_request"],
            "tally_agent_auto": st["tally_agent_auto"] != "0",  # sync by itself every 30 minutes
            "tally_agent_tally": tally,
            "tally_connector": bool(st["tally_connector_key"] and st["tally_connector_seen"]),  # set up by Connect Tally
            "tally_agent_requested_at": st["tally_agent_requested_at"], "tally_agent_running": running,
            "tally_agent_progress": st["tally_agent_progress"] if running else ""}


@api_router.post("/tally/agent")
def tally_agent(payload: TallyAgentEvent, request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
    who = _tally_key(conn, request.headers.get("X-Stockbook-Key"))
    if not who:
        raise HTTPException(status_code=401, detail="Wrong or missing Tally upload key")
    _quiet_request()  # check-ins and progress (every 2 minutes, or seconds while reading): Settings asks for these itself
    now = datetime.now(timezone.utc).isoformat()
    values = {"tally_agent_seen": now}
    out = {"ok": True}
    chosen = tally_choice.jobs_for(conn)
    # The first connector only got the bills of the year open in Tally: it updates itself before it gets work
    old = who == "connector" and payload.event == "check" and bool(chosen) and payload.version == "1"
    if old:
        chosen = []
    if who == "connector":
        values["tally_connector_seen"] = now
        values["tally_pair"] = ""  # the setup file did its work
    if payload.protocol >= tally_choice.PROTOCOL:
        tally_choice.seen(conn, payload.open)
        if chosen is not None:
            out["companies"] = chosen
    elif chosen is not None or _get_settings(conn, ["tally_connector_seen"])["tally_connector_seen"]:
        # An older connector (maybe on another computer) can't say which company it reads: it gets no work,
        # and can't take over or change what the new one is doing.
        return {"ok": True, "request": None, "auto": False, "jobs": 0, "script_version": "", "stop": True}
    st = _get_settings(conn, ["tally_agent_request", "tally_agent_auto", "tally_agent_asked", "tally_agent_skip"])
    auto = st["tally_agent_auto"] != "0"
    if payload.event == "check":
        req = "" if old else st["tally_agent_request"]
        if not req and any(c["mode"] == "on" for c in chosen or []) and _get_settings(conn, ["tally_first_sync"])["tally_first_sync"]:
            req = "new"  # the first sync of a company broke off (computer or Tally closed): it goes on by itself
        out["request"] = req or None
        out["auto"] = auto
        out["jobs"] = conn.execute("SELECT COUNT(*) FROM tally_jobs WHERE status = 'waiting'").fetchone()[0]
        data, out["script_version"] = _agent_script(CONNECTOR_FILE if who == "connector" else AGENT_FILE)
        if who == "connector":
            out["script_sha"] = hashlib.sha256(data).hexdigest()
        values["tally_agent_version"] = (payload.version or "")[:10]
        values["tally_agent_stop"] = ""  # a new run: an old "stop" no longer applies
        # Was this run asked for (Sync now / Read all old bills)? Needed when automatic sync is off.
        # A chosen company waits for its count: that was asked for too.
        counting = any(c["mode"] == "count" for c in chosen or [])
        values["tally_agent_asked"] = "1" if req in ("new", "all") or counting else ""
        if req:
            values["tally_agent_request"] = ""
    elif payload.event == "start" and not auto and st["tally_agent_asked"] != "1":
        # Automatic sync is off and nobody pressed Sync: the shop computer is told to stop at once
        # (older upload scripts don't know the switch). Nothing is shown or saved for this run.
        values["tally_agent_skip"] = "1"
    elif payload.event in ("progress", "done", "error") and st["tally_agent_skip"] == "1":
        if payload.event == "progress":
            out["stop"] = True
        else:
            values["tally_agent_skip"] = ""
    elif payload.event == "start":
        values.update({"tally_agent_running": "1", "tally_agent_started": now, "tally_agent_step": now, "tally_agent_progress": payload.text[:300],
                       "tally_agent_stop": "", "tally_agent_skip": ""})
    elif payload.event == "progress":
        if _get_settings(conn, ["tally_agent_stop"])["tally_agent_stop"] == "1":
            out["stop"] = True  # someone pressed "Stop" in Stockbook
        else:
            values["tally_agent_progress"] = payload.text[:300]
            values["tally_agent_step"] = now
    elif payload.event == "tally":  # answer to "Connect to Tally": nothing is synced
        values["tally_agent_tally"] = json.dumps({
            "open": bool(payload.tally_open), "at": now, "text": payload.text[:300],
            "companies": [str(c)[:200] for c in (payload.companies or [o.get("name", "") for o in payload.open if isinstance(o, dict)])[:20]]})
    elif payload.event in ("done", "error"):
        ok = payload.event == "done"
        status = payload.text[:500] or ("Done" if ok else "Failed")
        gap = _sync_gap(conn, payload.text) if ok and chosen is None else ""
        on = [c["name"] for c in chosen or [] if c["mode"] == "on"]
        if ok and chosen is not None:
            tally_choice.count_done(conn, payload.counted)
            missed = [n for n in on if n not in payload.read]
            gap = "" if payload.count_only else f"{', '.join(missed)} was not read. Open it in Tally on the shop computer." if missed else ""
        values.update({"tally_agent_running": "", "tally_agent_progress": ""})
        if ok and on and not payload.count_only:
            values["tally_first_sync"] = ""
        if (on and not payload.count_only) or chosen is None or not ok:  # a count alone is not a sync
            values.update(_tally_result(conn, ok and not gap, gap or status))
    else:
        raise HTTPException(status_code=400, detail="Unknown event")
    # A company read in full: from now on only its new bills are asked for
    alters = dict(payload.alters or {})
    if payload.event == "done":
        # A company that was read in full but has no purchase bills at all (e.g. an old year's
        # company): don't read all its years again every 12 hours, only look for new bills.
        for groups in _EMPTY_COMPANY.findall(payload.text or ""):
            co = "".join(groups).strip()
            if co and not (_get_settings(conn, [_alter_key(co)]).get(_alter_key(co)) or "").isdigit():
                alters.setdefault(co, 1)
    if chosen is not None:
        alters = {c: v for c, v in alters.items() if c in on} if payload.event == "done" else {}
    for company, value in alters.items():
        try:
            _save_alter(conn, str(company).strip(), int(value))
        except (TypeError, ValueError):
            pass
    _put_settings(conn, values)
    return out


class TallyCompanyIn(BaseModel):
    name: str
    action: str                     # choose | approve | off


def _companies_listing(conn: sqlite3.Connection) -> dict:
    skip = tally_choice.skipped(conn)
    return tally_choice.listing(conn, lambda conn, name: _alias_key(name) in skip or _known_supplier(conn, name))


@api_router.get("/tally/companies")
def get_tally_companies(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The companies seen in Tally, which ones are chosen, and what was counted in them."""
    return _companies_listing(conn)


@api_router.put("/tally/companies")
def put_tally_company(p: TallyCompanyIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Choose a company (it is only counted at first), say yes to its count, or switch it off (its bills stay)."""
    if p.action == "choose":
        state = tally_choice.choose(conn, p.name)
        text = "Chose a Tally company" + (" (only counted so far)" if state == "count" else "")
    elif p.action == "approve":
        try:
            _backup_shop()  # the way back: a backup from right before the first bill of this company
        except Exception:
            logger.exception("Backup before the first Tally sync failed")
            raise HTTPException(status_code=503, detail="The safety backup could not be made, so nothing was switched on. Please try again.")
        tally_choice.approve(conn, p.name, admin["name"])
        _put_settings(conn, {_alter_key(p.name): "", "tally_first_sync": "1"})  # read from its first bill
        text = "Switched on sync for a Tally company"
    elif p.action == "off":
        tally_choice.switch_off(conn, p.name)
        text = "Switched off a Tally company"
    else:
        raise HTTPException(status_code=400, detail="Unknown action")
    if p.action != "off":
        _put_settings(conn, {"tally_agent_request": "new", "tally_agent_requested_at": datetime.now(timezone.utc).isoformat()})
    _put_settings(conn, {"tally_refused": ""})
    log_activity(conn, admin, text, p.name)
    return _companies_listing(conn)


def _like_supplier(name: str, suppliers: list) -> Optional[str]:
    """The supplier that is probably the same as this name from Tally. Only ever a suggestion."""
    close = [s for s in suppliers if _supplier_name_matches(s["name"], name) or _supplier_name_matches(name, s["name"])]
    if len(close) == 1:
        return close[0]["id"]
    want, best = "".join(_name_words(name)), (0.8, None)
    for s in close or suppliers:
        m = difflib.SequenceMatcher(None, want, "".join(_name_words(s["name"])))
        if m.real_quick_ratio() > best[0] and m.quick_ratio() > best[0] and m.ratio() > best[0]:
            best = (m.ratio(), s["id"])
    return best[1]


def _new_tally_suppliers(conn: sqlite3.Connection) -> list:
    """Suppliers from Tally an admin should look at: names a count found that Stockbook doesn't know (id ''), and
    suppliers a sync added. like: the supplier here that it probably is. deleted: an admin doesn't want it."""
    skip = {k: p for k, p in tally_choice.skipped(conn).items() if not _known_supplier(conn, p)}
    found = {_alias_key(p): {"id": "", "party": p, "name": p} for _, p in tally_choice.parties(conn)
             if _alias_key(p) not in skip and not _known_supplier(conn, p)}
    out = list(found.values()) + [{k: r[k] for k in ("id", "party", "name")} for r in tally_choice.added(conn)]
    if out:
        new = {x["id"] for x in out}
        old = [s for s in rows(conn.execute("SELECT id, name FROM suppliers")) if s["id"] not in new]
        for x in out:
            x["like"] = _like_supplier(x["name"], old) or ""
    out += [{"id": "", "party": p, "name": p, "like": "", "deleted": True} for p in skip.values()]
    return sorted(out, key=lambda x: natural_key(x["name"]))


class TallySupplierIn(BaseModel):
    action: str                     # save | merge | delete | undo
    party: str = ""                 # the name in Tally, for one that is not in Stockbook yet
    id: str = ""                    # the supplier a sync added
    name: str = ""                  # save: the name to keep it under
    into_id: str = ""               # merge: the supplier it really is


@api_router.get("/tally/new-suppliers")
def get_tally_new_suppliers(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    return _new_tally_suppliers(conn)


@api_router.post("/tally/new-suppliers")
def decide_tally_supplier(p: TallySupplierIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Save a new supplier from Tally (under another name if wanted), or say which supplier it really is. Tally's own
    name is remembered, so its bills go there. delete: it is not wanted here, and neither are its bills.
    undo: takes back a delete, or a merge made before the sync."""
    party, name = " ".join(p.party.split()), " ".join(p.name.split())
    if p.action == "undo" and _alias_key(party) in tally_choice.skipped(conn):
        tally_choice.unskip_party(conn, _alias_key(party))
        log_activity(conn, admin, "Brought back a supplier from Tally", party)
        return _new_tally_suppliers(conn)
    if p.id:
        if p.id not in {r["id"] for r in tally_choice.added(conn)}:
            raise HTTPException(status_code=404, detail="This supplier is not on the list any more")
    elif _alias_key(party) not in {_alias_key(x) for _, x in tally_choice.parties(conn)}:
        raise HTTPException(status_code=404, detail="This supplier is not on the list any more")
    elif p.action != "undo" and _known_supplier(conn, party):
        raise HTTPException(status_code=409, detail="This supplier was already saved")
    if p.action == "save":
        if not name:
            raise HTTPException(status_code=400, detail="Name required")
        if p.id:
            update_supplier(p.id, SupplierUpdate(name=name), admin, {}, conn)
            tally_choice.looked_at(conn, p.id)
        else:
            if _known_supplier(conn, name):
                raise HTTPException(status_code=400, detail="Another supplier already has this name. Choose it under Same as instead.")
            sid = _get_or_create_supplier(conn, name)
            if _alias_key(name) != _alias_key(party):
                _remember_old_name(conn, party, sid)
            log_activity(conn, admin, "Added supplier", name)
    elif p.action == "merge":
        kept = conn.execute("SELECT name FROM suppliers WHERE id = ?", (p.into_id,)).fetchone()
        if not kept:
            raise HTTPException(status_code=404, detail="Supplier not found")
        if p.id:
            merge_supplier(p.id, SupplierMerge(into_id=p.into_id), admin, conn)
            tally_choice.looked_at(conn, p.id)
        else:
            _remember_old_name(conn, party, p.into_id)
            log_activity(conn, admin, "Merged suppliers", f"{party} → {kept['name']}")
    elif p.action == "delete":
        if p.id:
            party = next(r["party"] for r in tally_choice.added(conn) if r["id"] == p.id)
            delete_supplier(p.id, admin, {}, conn)
            tally_choice.looked_at(conn, p.id)
        else:
            log_activity(conn, admin, "Deleted supplier", party)
        tally_choice.skip_party(conn, _alias_key(party), party, _alias_key)
    elif p.action == "undo" and not p.id:
        conn.execute("DELETE FROM supplier_aliases WHERE name_key = ?", (_alias_key(party),))
        log_activity(conn, admin, "Took back a supplier merge", party)
    else:
        raise HTTPException(status_code=400, detail="Unknown action")
    return _new_tally_suppliers(conn)


class TallyAutoIn(BaseModel):
    auto: bool


@api_router.put("/tally/auto")
def set_tally_auto(payload: TallyAutoIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Automatic sync every 30 minutes on/off. Off = Tally is read only when Sync now / Read all old bills is pressed."""
    _put_settings(conn, {"tally_agent_auto": "1" if payload.auto else "0"})
    log_activity(conn, admin, "Automatic Tally sync: " + ("on" if payload.auto else "off"))
    return _agent_state(conn)


@api_router.post("/tally/stop-sync")
def tally_stop_sync(admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Stop the sync on the Tally computer. It stops after the step it is on (a month of bills);
    what was already sent is kept. Stockbook shows it as stopped at once."""
    _put_settings(conn, {"tally_agent_stop": "1", "tally_agent_request": "", "tally_agent_running": "",
                         "tally_agent_progress": "", "tally_first_sync": "",
                         **_tally_result(conn, False, f"Stopped by {admin.get('name') or 'admin'}")})
    log_activity(conn, admin, "Stopped the Tally sync")
    return {"stopped": True, **_agent_state(conn)}


@api_router.post("/tally/connect")
def tally_connect(admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Ask the shop computer to check that Tally is open (and which companies) without syncing."""
    state = _agent_state(conn)
    if state["tally_agent_running"] or state["tally_agent_request"] in ("new", "all"):
        raise HTTPException(status_code=409, detail="The shop computer is already syncing with Tally")
    _put_settings(conn, {"tally_agent_request": "connect", "tally_agent_requested_at": datetime.now(timezone.utc).isoformat()})
    return {"queued": True, **_agent_state(conn)}


@api_router.post("/tally/cancel-connect")
def tally_cancel_connect(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Stop waiting for the shop computer's answer to "Connect to Tally"."""
    if _get_settings(conn, ["tally_agent_request"])["tally_agent_request"] == "connect":
        _put_settings(conn, {"tally_agent_request": ""})
    return {"cancelled": True, **_agent_state(conn)}


@api_router.post("/tally/request-sync")
def tally_request_sync(payload: TallySyncRequest, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    mode = "all" if payload.mode == "all" else "new"
    state = _agent_state(conn)
    if state["tally_agent_running"]:
        raise HTTPException(status_code=409, detail="The shop computer is already syncing with Tally")
    _put_settings(conn, {"tally_agent_request": mode, "tally_agent_requested_at": datetime.now(timezone.utc).isoformat()})
    log_activity(conn, admin, "Asked the Tally computer to sync", "all old bills" if mode == "all" else "new bills")
    return {"queued": True, "mode": mode, **_agent_state(conn)}


def _low_priority_thread():
    """Uploads from Tally are worked on at low priority: the website always comes first."""
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 15)
    except (AttributeError, OSError):
        pass


# One upload at a time, in its own low-priority worker
_tally_push_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tally-push", initializer=_low_priority_thread)


@api_router.post("/tally/push")
async def tally_push(request: Request):
    """The Tally computer sends a Tally XML export (or a zip of them) here, using the Tally upload key.
    Works when Stockbook runs on an internet server that can't reach Tally itself."""
    raw = await request.body()
    from urllib.parse import unquote
    company = unquote(request.headers.get("X-Stockbook-Company", "")).strip()
    no_alter = request.headers.get("X-Stockbook-No-Alter") == "1"
    guid = request.headers.get("X-Stockbook-Company-Id", "").strip()
    return await asyncio.get_running_loop().run_in_executor(
        _tally_push_pool, _tally_push_sync, raw, request.headers.get("X-Stockbook-Key"), company, no_alter, guid)


def _full_backup_zip(photos: bool = True, shop_id: Optional[int] = None) -> bytes:
    """A zip with the whole database (consistent copy) and all medicine photos.
    shop_id: that shop's files, even when it is paused (Stockbook Master)."""
    db_file = shops.db_path(shop_id) if shop_id else shop_db()
    photo_dir = shops.photos_dir(shop_id) if shop_id else shop_photos()
    with tempfile.TemporaryDirectory() as tmp:
        db_copy = Path(tmp) / "stockbook.db"
        src = sqlite3.connect(str(db_file))
        dst = sqlite3.connect(str(db_copy))
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(db_copy, "stockbook.db")
            if photos and photo_dir.is_dir():
                for f in photo_dir.iterdir():
                    if f.is_file():
                        z.write(f, f"photos/{f.name}")
        return buf.getvalue()


# ---------- Backup password: the Gmail backup and the downloaded backup are locked with it (backup_lock.py) ----------
class BackupLockIn(BaseModel):
    admin_password: str
    password: str = ""


def _backup_lock(conn: sqlite3.Connection) -> Optional[tuple]:
    """(key, salt) if this shop has a backup password, else None."""
    st = _get_settings(conn, ["backup_lock_key", "backup_lock_salt"])
    try:
        key, salt = base64.b64decode(st["backup_lock_key"] or ""), base64.b64decode(st["backup_lock_salt"] or "")
    except ValueError:
        return None
    return (key, salt) if len(key) == 32 and len(salt) == backup_lock.SALT_LEN else None


def _backup_lock_broken(conn: sqlite3.Connection) -> bool:
    """A backup password was set, but its key can't be opened here any more (e.g. the shop moved to a new server
    with another secret file). No backup leaves the server unlocked then: the Gmail backup and the download
    stop with a clear message (and the failed-backup email) until the owner sets the backup password again.
    Settings and Master's checklist show it too."""
    raw = conn.execute("SELECT value FROM settings WHERE key = 'backup_lock_key'").fetchone()
    return bool(raw and raw[0]) and _backup_lock(conn) is None


LOCK_BROKEN_MSG = ("The backup password must be set again (Settings > Backup password) before backups can go "
                   "out: they are never sent unlocked once a password was set.")


class BackupLockBroken(RuntimeError):
    pass


def _lock_if_set(conn: sqlite3.Connection, data: bytes) -> tuple:
    """The backup, locked with the shop's backup password if it has one. Returns (bytes, locked).
    Never falls back to an unlocked file when a password was set but can't be used here."""
    if _backup_lock_broken(conn):
        raise BackupLockBroken(LOCK_BROKEN_MSG)
    lk = _backup_lock(conn)
    return (backup_lock.lock(data, lk[0], lk[1]), True) if lk else (data, False)


@api_router.get("/backup/lock")
def backup_lock_status(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    st = _get_settings(conn, ["backup_lock_set_at"])
    return {"set": _backup_lock(conn) is not None, "set_at": st["backup_lock_set_at"] or None,
            "broken": _backup_lock_broken(conn), "min_length": backup_lock.MIN_PASSWORD}


@api_router.put("/backup/lock")
def backup_lock_set(p: BackupLockIn, request: Request, admin: dict = Depends(require_admin),
                    conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Set or change the backup password (the owner's own login password typed again first)."""
    _check_admin_password(request, admin, p.admin_password, conn)
    if len(p.password) < backup_lock.MIN_PASSWORD:
        raise HTTPException(status_code=400, detail=f"The backup password needs at least {backup_lock.MIN_PASSWORD} letters or numbers")
    if verify_password(p.password, conn.execute("SELECT password_hash FROM users WHERE id = ?",
                                                (admin["id"],)).fetchone()["password_hash"]):
        raise HTTPException(status_code=400, detail="Please use a different password from your login password")
    salt = backup_lock.new_salt()
    had = _backup_lock(conn) is not None
    _put_settings(conn, {"backup_lock_key": base64.b64encode(backup_lock.key_of(p.password, salt)).decode(),
                         "backup_lock_salt": base64.b64encode(salt).decode(),
                         "backup_lock_set_at": datetime.now(timezone.utc).isoformat()})
    log_activity(conn, admin, "Set the backup password", "changed" if had else "new")
    return {"set": True}


@api_router.post("/backup/lock/remove")
def backup_lock_remove(p: BackupLockIn, request: Request, admin: dict = Depends(require_admin),
                       conn: sqlite3.Connection = Depends(get_db, scope="function")):
    _check_admin_password(request, admin, p.admin_password, conn)
    _put_settings(conn, {"backup_lock_key": "", "backup_lock_salt": "", "backup_lock_set_at": ""})
    log_activity(conn, admin, "Removed the backup password", "backups are not locked any more")
    return {"set": False}


@api_router.get("/backup/download")
def backup_download(request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Full backup (.zip). Allowed for an admin, or with the backup key (for the daily download script)."""
    key = request.headers.get("X-Stockbook-Key")
    if key:
        if not _key_matches(conn, "backup_key", key):
            raise HTTPException(status_code=401, detail="Wrong backup key")
    else:
        user = get_current_user(request, conn)
        if user.get("role") != "admin":
            raise HTTPException(status_code=403, detail="Admin only")
    try:
        data, locked = _lock_if_set(conn, _full_backup_zip())
    except BackupLockBroken as e:
        raise HTTPException(status_code=409, detail=str(e))
    _put_settings(conn, {"backup_last_download": datetime.now(timezone.utc).isoformat()})
    name = f"stockbook-full-backup-{entry_times.shop_now():%Y-%m-%d_%H%M}.zip" + (backup_lock.SUFFIX if locked else "")
    return Response(content=data, media_type="application/octet-stream" if locked else "application/zip",
                    headers={"Content-Disposition": f"attachment; filename={name}", "Cache-Control": "no-store",
                             "X-Stockbook-Locked": "1" if locked else "0"})


class DataExportIn(BaseModel):
    customer_phones: bool = False
    admin_password: str = ""


_data_export_making = threading.Lock()  # one at a time on the whole server: it reads a shop's whole database


@api_router.post("/export/data")
def export_shop_data(p: DataExportIn, request: Request, admin: dict = Depends(require_admin),
                     conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The shop's records as open .csv files in a .zip (export_data.py). Customers' phone numbers and addresses
    only when the owner asks for them and types their own password; each export is noted in Activity."""
    if p.customer_phones:
        _check_admin_password(request, admin, p.admin_password, conn)
    if not _data_export_making.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Another export is being made just now. Please try again in a minute.")
    try:
        now = datetime.now(timezone.utc).replace(microsecond=0)
        shop = {"id": shops.current(), "name": _get_settings(conn, ["shop_name"])["shop_name"] or (shops.get(shops.current()) or {}).get("name") or ""}
        reader = connect()  # its own: all files show the same moment
        try:
            out, manifest = export_data.make(reader, shop, now.isoformat(), BUILD_ID, p.customer_phones)
        finally:
            reader.close()
    finally:
        _data_export_making.release()
    log_activity(conn, admin, "Exported the shop's data with customers' phone numbers" if p.customer_phones else "Exported the shop's data",
                 f"{manifest['records']} records in {len(manifest['files'])} files")
    size = out.seek(0, 2)
    out.seek(0)

    def parts():
        with out:
            while chunk := out.read(1 << 18):
                yield chunk
    return StreamingResponse(parts(), media_type="application/zip", headers={
        "Content-Disposition": f"attachment; filename=stockbook-data-{entry_times.shop_now():%Y-%m-%d_%H%M}.zip",
        "Content-Length": str(size), "Cache-Control": "no-store"})


BACKUP_LOCK_KEYS = ("backup_lock_key", "backup_lock_salt", "backup_lock_set_at")


def _put_photos_back(photos: dict, added: list):
    shop_photos().mkdir(parents=True, exist_ok=True)
    for name, data in photos.items():
        target = shop_photos() / Path(name).name
        if not target.exists():
            part = target.with_name(target.name + ".part")
            part.write_bytes(data)
            os.replace(part, target)  # never half a photo under its real name
            added.append(target)


@api_router.post("/backup/restore")
def backup_restore(file: UploadFile = File(...), password: str = Form(""), admin: dict = Depends(require_admin)):
    """Replace ALL data with a backup (.zip from 'Download full backup', or a .db backup file; a locked
    .sblock file opens with its backup password). A safety backup of the current data is made first.
    Everyone has to log in again afterwards."""
    raw = file.file.read()
    if backup_lock.is_locked(raw):
        if not password:
            raise HTTPException(status_code=400, detail="This backup is locked. Type its backup password.")
        raw = backup_lock.unlock(raw, password)
        if raw is None:
            raise HTTPException(status_code=400, detail="Wrong backup password, or the file is damaged.")
    with tempfile.TemporaryDirectory() as tmp:
        db_file = Path(tmp) / "restore.db"
        photos = {}
        if raw[:4] == b"PK\x03\x04":
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    if "stockbook.db" not in z.namelist():
                        raise HTTPException(status_code=400, detail="This zip is not a Stockbook backup.")
                    db_file.write_bytes(z.read("stockbook.db"))
                    for n in z.namelist():
                        if n.startswith("photos/") and not n.endswith("/"):
                            photos[Path(n).name] = z.read(n)
            except zipfile.BadZipFile:
                raise HTTPException(status_code=400, detail="This zip file is damaged.")
        else:
            db_file.write_bytes(raw)
        try:
            c = sqlite3.connect(str(db_file))
            c.execute("SELECT count(*) FROM users").fetchone()
            c.execute("SELECT count(*) FROM logs").fetchone()
            problem = migrations.damage(c)
            c.close()
        except sqlite3.Error:
            raise HTTPException(status_code=400, detail="This file is not a Stockbook backup.")
        if problem:
            raise HTTPException(status_code=400, detail="This backup is damaged, so nothing was changed. Please choose an older backup.")
        def to_carry_over():
            with open_db() as c0:  # the person restoring keeps their login (another shop's backup has other people)
                me = c0.execute("SELECT * FROM users WHERE id = ?", (admin["id"],)).fetchone()
                # The backup password set now stays set: an older backup (made before it, or with another one)
                # must not quietly switch the next backups back to unlocked or to an old password.
                return me, _get_settings(c0, list(BACKUP_LOCK_KEYS)) if _backup_lock(c0) is not None else None
        me_before, lock_before = to_carry_over()
        src = sqlite3.connect(str(db_file))
        dst = connect()
        med_n = dst.execute("SELECT n FROM med_version WHERE k = 1").fetchone()[0]
        # Never a number used before: phones and the search must not take the old medicine list for this one.
        # Set in the copy already, so it holds from the first moment (+1000: also past a medicine saved just now).
        with src:
            if src.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'med_version'").fetchone():
                src.execute("UPDATE med_version SET n = max(n, ?) + 1000", (med_n,))
            if lock_before is not None and migrations.columns(src, "settings"):
                _put_settings(src, lock_before)
        src.close()
        dst.close()
        own = None if shops.current() == shops.MAIN else shop_dir() / "backups"

        def keep():  # nobody can save from here until the backup is in place
            nonlocal me_before, lock_before
            me_before, lock_before = to_carry_over()
            return backup.keep_current(shop_db(), shop_photos(), DATA_DIR if own is None else shop_dir(), own)
        # Photos first: a restore stopped on the way never leaves entries without their photo. Until the database
        # follows they are only files nobody looks at; the photos that are here are never touched.
        added = []
        try:
            try:
                _put_photos_back(photos, added)
            except OSError as e:
                raise backup.NotKept(str(e))
            backup.replace_data(shop_db(), db_file, keep)
        except backup.NotKept as e:  # the database is as it was: take the added photos away again
            for f in added:
                f.unlink(missing_ok=True)
            logger.error("Restore stopped: %s", e)
            raise HTTPException(status_code=500, detail="Today's data could not be saved safely first, so nothing was changed. "
                                                        "The server's disk may be full. Please ask for help.")
        _something_saved()
    init_db()  # bring an older backup up to date
    _forget_index(shop_dir())
    with open_db() as conn:
        conn.execute("UPDATE med_version SET n = max(n, ?) + 1 WHERE k = 1", (med_n + 1000,))  # a very old backup had no number
        if shops.current() != shops.MAIN and me_before is not None \
                and not conn.execute("SELECT 1 FROM users WHERE id = ?", (admin["id"],)).fetchone():
            r = dict(me_before)
            conn.execute(f"INSERT OR REPLACE INTO users ({','.join(r)}) VALUES ({','.join('?' * len(r))})", list(r.values()))
        for u in conn.execute("SELECT id, username FROM users").fetchall():
            shops.add_login(u["username"], shops.current(), u["id"])
        if lock_before is not None:
            _put_settings(conn, lock_before)
        log_activity(conn, admin, "Restored a backup", (file.filename or "")[:80])
    monitor_poke()
    return {"ok": True, "photos": len(photos)}


# ---------- Daily backup into Gmail ----------
GBACKUP_KEYS = ("gbackup_on", "gbackup_user", "gbackup_password", "gbackup_last_ok", "gbackup_last_try",
                "gbackup_error", "gbackup_size", "gbackup_photos", "smtp_host", "smtp_user", "smtp_password")
_gbackup_lock = threading.Lock()


GMAIL_SMTP_HOST = "smtp.gmail.com"
GMAIL_SMTP_PORTS = (587, 465)


def _is_gmail_smtp(host: Optional[str]) -> bool:
    """Only Google's own mail server counts as "Gmail": the shop's Gmail login is never sent to any other server
    (a name that merely contains "gmail" is not trusted)."""
    return (host or "").strip().lower().rstrip(".") == GMAIL_SMTP_HOST


def _gmail_port_ok(port) -> bool:
    """Google's mail server takes the Gmail login only on 587 (STARTTLS) or 465 (SSL); empty = the default 587."""
    if port in (None, ""):
        return True
    try:
        return int(port) in GMAIL_SMTP_PORTS
    except (TypeError, ValueError):
        return False


def _gbackup_creds(st: dict) -> tuple:
    """Gmail address + app password: the backup card's own, or the alert email's Gmail account."""
    user = (st["gbackup_user"] or "").strip()
    pw = st["gbackup_password"] or ""
    alert_user = (st["smtp_user"] or "").strip()
    if _is_gmail_smtp(st["smtp_host"]) and alert_user:
        if not user:
            user = alert_user
        if not pw and user.lower() == alert_user.lower():
            pw = st["smtp_password"] or ""
    return user, pw


ALERT_LOGIN_KEYS = ("smtp_host", "smtp_port", "smtp_user", "smtp_password", "gbackup_user", "gbackup_password", "alert_login")


def _alert_shares_gmail(st: dict) -> bool:
    """Do the alert emails use the shop's Gmail account (the same login as the Gmail backup)?
    `alert_login` says it explicitly ("gmail" = shared, "own" = its own login); older saves are worked out:
    a Gmail server and the same (or no) address as the backup card."""
    if not _is_gmail_smtp(st.get("smtp_host")) or not _gmail_port_ok(st.get("smtp_port")):
        return False  # never share the Gmail login with another server or port, whatever was saved
    if st.get("alert_login") in ("gmail", "own"):
        return st["alert_login"] == "gmail"
    au, gu = (st.get("smtp_user") or "").strip().lower(), (st.get("gbackup_user") or "").strip().lower()
    return not au or not gu or au == gu


def _alert_login(st: dict) -> tuple:
    """(address, password) the alert emails sign in with: the shared Gmail login, or the alert's own."""
    if _alert_shares_gmail(st):
        return _gbackup_creds(st)
    return (st.get("smtp_user") or "").strip(), st.get("smtp_password") or ""


def _share_gmail_login(conn: sqlite3.Connection):
    """Keep ONE saved copy of the shop's Gmail app password. Before, the alert emails kept their own copy, which
    was not changed when the Gmail backup password was changed, so alerts silently stopped. Runs at start-up and is
    safe to run again: when both use the same Gmail address, the alert's copy is moved into the shared login."""
    st = _get_settings(conn, ALERT_LOGIN_KEYS)
    if st["alert_login"] == "own" or (st["alert_login"] == "gmail" and not st["smtp_password"]):
        return  # already done
    if not _alert_shares_gmail(st):
        _put_settings(conn, {"alert_login": "own"})
        return
    # (alert_login "gmail" with a copy again = back from an older version: the copy is removed again)
    values = {"alert_login": "gmail", "smtp_password": "", "email_cfg_v": _email_cfg_v(conn) + 1}
    if not st["gbackup_password"] and st["smtp_password"]:
        values["gbackup_password"] = st["smtp_password"]
    if not (st["gbackup_user"] or "").strip() and (st["smtp_user"] or "").strip():
        values["gbackup_user"] = st["smtp_user"].strip()
    _put_settings(conn, values)


def _unshare_alert_login(conn: sqlite3.Connection, new_backup_user: str):
    """The Gmail backup moves to another address: the alert emails keep the login they had (their own now)."""
    st = _get_settings(conn, ALERT_LOGIN_KEYS)
    if not _alert_shares_gmail(st):
        return
    user, pw = _alert_login(st)
    if user and new_backup_user and user.lower() != new_backup_user.lower():
        _put_settings(conn, {"alert_login": "own", "smtp_user": user, "smtp_password": pw})


def _email_cfg_v(conn: sqlite3.Connection) -> int:
    r = conn.execute("SELECT value FROM settings WHERE key = 'email_cfg_v'").fetchone()
    try:
        return int(r[0]) if r else 0
    except (TypeError, ValueError):
        return 0


def _email_changed(conn: sqlite3.Connection):
    """Any change of an email login: results of checks that started before it are not kept."""
    _put_settings(conn, {"email_cfg_v": _email_cfg_v(conn) + 1})


_email_verify_lock = threading.Lock()


def _verify_email_logins(conn: sqlite3.Connection, which=("backup", "alerts")) -> list:
    """Sign in (send nothing) with every service that uses a saved email login, and keep each result:
    run after a password change so a stale copy can never go unnoticed. Never shows a password.
    A result is only kept if the settings were not changed while it was checked (else it is marked stale)."""
    with _email_verify_lock:
        v0 = _email_cfg_v(conn)
        out, values = _check_email_logins(conn, which)
        if _email_cfg_v(conn) != v0:
            return [{**x, "stale": True} for x in out]
        if values:
            _put_settings(conn, values)
        return out


def _check_email_logins(conn: sqlite3.Connection, which) -> tuple:
    st = _get_settings(conn, MONITOR_KEYS + ("gbackup_on",))
    now = datetime.now(timezone.utc).isoformat()
    out, values = [], {}

    def clean(e, pw):
        msg = str(e) if isinstance(e, RuntimeError) else f"Could not reach the mail server: {e}"
        return (msg.replace(pw, "•" * 8) if pw else msg)[:300]

    if "backup" in which:
        user, pw = _gbackup_creds(st)
        if user and pw:
            try:
                gmail_backup.check_login(user, pw)
                values.update({"gmail_test_ok": "1", "gmail_test_at": now, "gmail_test_error": ""})
                out.append({"service": "Gmail backup", "ok": True, "error": ""})
            except Exception as e:
                values.update({"gmail_test_ok": "0", "gmail_test_at": now, "gmail_test_error": clean(e, pw)})
                out.append({"service": "Gmail backup", "ok": False, "error": clean(e, pw)})
    if "alerts" in which and st["alert_email"] and st["smtp_host"]:
        cfg = _email_cfg(st)
        try:
            monitor.check_login(cfg)
            values.update({"alert_check_ok": "1", "alert_check_at": now, "alert_check_error": ""})
            out.append({"service": "Alert emails", "ok": True, "error": ""})
        except Exception as e:
            values.update({"alert_check_ok": "0", "alert_check_at": now, "alert_check_error": clean(e, cfg["password"])})
            out.append({"service": "Alert emails", "ok": False, "error": clean(e, cfg["password"])})
    return out, values


def _verify_email_logins_soon(conn: sqlite3.Connection):
    """After a login change: save it first (committed), then check every dependent service in the background
    (the save stays quick); a check that overlaps a newer change is not kept."""
    _email_changed(conn)
    conn.commit()
    if os.environ.get("STOCKBOOK_NO_BACKGROUND") == "1":
        return
    sid = shops.current()

    def run():
        try:
            with shops.use(sid), open_db() as c:
                _verify_email_logins(c)
        except Exception:
            logger.exception("Checking the email logins failed")
    threading.Thread(target=run, daemon=True).start()


def run_gmail_backup(actor: Optional[dict] = None) -> dict:
    """Whole Stockbook (database + photos) as one .zip into Gmail > Stockbook Backup; older one to Trash.
    Runs every 12 hours (12:00 AM and 12:00 PM)."""
    with _gbackup_lock:
        with open_db() as conn:
            st = _get_settings(conn, GBACKUP_KEYS)
            _put_settings(conn, {"gbackup_last_try": datetime.now(timezone.utc).isoformat()})
        user, pw = _gbackup_creds(st)
        if not user or not pw:
            raise RuntimeError("Add the Gmail address and its app password first")
        data, with_photos = _full_backup_zip(), True
        if len(data) > gmail_backup.MAX_ATTACHMENT:
            data, with_photos = _full_backup_zip(photos=False), False  # too big for Gmail: data only
        if len(data) > gmail_backup.MAX_ATTACHMENT:
            raise RuntimeError(f"The backup is {len(data) // 2**20} MB — too big for Gmail. Use Download full backup.")
        try:
            with open_db() as conn:
                data, locked = _lock_if_set(conn, data)
        except BackupLockBroken as e:
            with open_db() as conn:
                _put_settings(conn, {"gbackup_error": f"{entry_times.shop_now():%d %b %H:%M}: {e}"[:400]})
            raise
        name = f"stockbook-backup-{entry_times.shop_now():%Y-%m-%d}.zip" + (backup_lock.SUFFIX if locked else "")
        body = ("Stockbook backup — all data" + (" and medicine photos" if with_photos else " (photos left out: too big for Gmail)")
                + f", made {entry_times.shop_now():%d %b %Y %H:%M}."
                + (" It is locked with your shop's backup password." if locked else "") + "\n\n"
                "To put it back: download the attached file, then in Stockbook open Settings > Backups > "
                "Restore from a backup file and choose it" + (" (it asks for the backup password)" if locked else "")
                + ".\n\n"
                "Only the newest backup is kept here; the one before goes to Gmail's Trash (kept 30 days).\n")
        try:
            res = gmail_backup.upload(user, pw, data, name, body)
        except Exception as e:
            msg = str(e) or e.__class__.__name__
            with open_db() as conn:
                _put_settings(conn, {"gbackup_error": f"{entry_times.shop_now():%d %b %H:%M}: {msg}"[:400]})
            raise RuntimeError(msg)
        with open_db() as conn:
            _put_settings(conn, {"gbackup_last_ok": datetime.now(timezone.utc).isoformat(), "gbackup_error": "",
                                 "gbackup_locked": "1" if locked else "0",
                                 "gbackup_size": str(len(data)), "gbackup_photos": "1" if with_photos else "0"})
            log_activity(conn, actor, "Backup saved to Gmail", f"{name}, {len(data) / 2**20:.1f} MB"
                         + ("" if with_photos else " (without photos)"))
        return {**res, "size": len(data), "photos": with_photos, "file": name}


def _gbackup_due(st: dict, now: datetime) -> bool:
    """Every 12 hours, at 12:00 AM and 12:00 PM (shop time): due when there is no good backup since the
    last of those times (a missed one is made as soon as the server is back)."""
    if st["gbackup_on"] != "1":
        return False
    slot = now.replace(hour=0 if now.hour < 12 else 12, minute=0, second=0, microsecond=0).timestamp()
    last_ok = monitor._parse_time(st["gbackup_last_ok"]) or 0
    last_try = monitor._parse_time(st["gbackup_last_try"]) or 0
    return last_ok < slot and now.timestamp() - last_try > 30 * 60  # after a failure: try again in 30 min


def _gbackup_loop(stop: threading.Event):
    if stop.wait(60):
        return
    while not stop.is_set():
        _each_shop(_gbackup_shop, remember_off=True)
        if stop.wait(60):
            return


def _gbackup_shop():
    try:
        with open_db() as conn:
            st = _get_settings(conn, GBACKUP_KEYS)
        if st["gbackup_on"] != "1":
            return False
        if _gbackup_due(st, entry_times.utc_now().astimezone(entry_times.SHOP_ZONE)) and all(_gbackup_creds(st)):
            run_gmail_backup()
    except Exception as e:
        logger.warning("Gmail backup failed (shop %s): %s", shops.current(), e)


def _gbackup_status(conn: sqlite3.Connection) -> dict:
    st = _get_settings(conn, GBACKUP_KEYS)
    user, pw = _gbackup_creds(st)
    return {"on": st["gbackup_on"] == "1", "user": user, "password_saved": bool(pw),
            "own_account": bool(st["gbackup_user"]), "last_ok": st["gbackup_last_ok"], "error": st["gbackup_error"],
            "size": int(st["gbackup_size"] or 0), "photos": st["gbackup_photos"] != "0", "label": gmail_backup.LABEL,
            "locked": _backup_lock(conn) is not None,
            "last_locked": _get_settings(conn, ["gbackup_locked"])["gbackup_locked"] == "1"}


class GmailBackupIn(BaseModel):
    on: bool = True
    user: str = ""
    password: Optional[str] = None  # None = keep the saved one


@api_router.get("/gbackup")
def gbackup_status(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    return _gbackup_status(conn)


@api_router.put("/gbackup/settings")
def gbackup_settings(payload: GmailBackupIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    user = payload.user.strip()
    if user and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", user):
        raise HTTPException(status_code=400, detail="Check the Gmail address")
    values = {"gbackup_on": "1" if payload.on else "0", "gbackup_user": user}
    if payload.password is not None:
        pw = payload.password.replace(" ", "")
        values["gbackup_password"] = pw or ""
    st = _get_settings(conn, GBACKUP_KEYS)
    old_user = _gbackup_creds(st)[0]
    if payload.password is None and user and old_user and user.lower() != old_user.lower():
        values["gbackup_password"] = ""  # another account: the old account's password is not used for it
    _unshare_alert_login(conn, user)
    _put_settings(conn, values)
    log_activity(conn, admin, "Changed Gmail backup", ("on" if payload.on else "off") + (f", {user}" if user else ""))
    if payload.password is not None or user.lower() != (old_user or "").lower():
        _verify_email_logins_soon(conn)
    return _gbackup_status(conn)


# ---------- The shop's Gmail account (app password) — used by the Gmail backup and the alert emails ----------
class GmailAccountIn(BaseModel):
    user: str
    password: Optional[str] = None  # None = keep the saved one
    keep_password: bool = False  # the owner confirmed: use the saved app password for a changed address


def _gmail_account(conn: sqlite3.Connection) -> dict:
    """Never the password itself: whether one is saved, and the last connection test."""
    st = _get_settings(conn, GBACKUP_KEYS)
    user, pw = _gbackup_creds(st)
    t = _get_settings(conn, ["gmail_test_ok", "gmail_test_at", "gmail_test_error", "alert_login"])
    return {"user": user, "password_saved": bool(pw), "last_test_at": t["gmail_test_at"] or None,
            "last_test_ok": t["gmail_test_ok"] == "1", "last_test_error": t["gmail_test_error"] or "",
            "last_backup_ok": st["gbackup_last_ok"] or None,
            "used_by_alerts": _alert_shares_gmail({**st, "alert_login": t["alert_login"]})}


@api_router.get("/gmail-account")
def gmail_account(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    return _gmail_account(conn)


@api_router.delete("/gmail-account/password")
def remove_gmail_password(admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Forget the saved Gmail app password (Gmail backup and alert emails stop until a new one is saved).
    Also remove it in the Google account (Manage your Google Account → Security → App passwords)."""
    st = _get_settings(conn, GBACKUP_KEYS)
    values = {"gbackup_password": "", "gmail_test_ok": "", "gmail_test_at": ""}
    if _alert_shares_gmail({**st, **_get_settings(conn, ["alert_login"])}):
        values["smtp_password"] = ""  # the shared login is gone; alerts with their own login keep it
    _put_settings(conn, values)
    _email_changed(conn)
    log_activity(conn, admin, "Removed the Gmail app password")
    return _gmail_account(conn)


@api_router.put("/gmail-account")
def set_gmail_account(payload: GmailAccountIn, admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    user = payload.user.strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", user):
        raise HTTPException(status_code=400, detail="Type the full Gmail address, e.g. shop@gmail.com")
    st = _get_settings(conn, GBACKUP_KEYS + ("alert_login",))
    old_user, old = _gbackup_creds(st)
    if payload.password is not None:
        pw = payload.password.replace(" ", "")
        if pw and len(pw) != 16:
            raise HTTPException(status_code=400, detail=f"A Gmail app password has 16 letters — this one has {len(pw)}")
        sealed = pw or ""
    else:
        if old and old_user and user.lower() != old_user.lower() and not payload.keep_password:
            raise HTTPException(status_code=400, detail="This is another Gmail address: type its app password "
                                "(an app password belongs to one Gmail account).")
        sealed = old or ""
    values = {"gbackup_user": user, "gbackup_password": sealed}
    alerts_set = bool((st["smtp_host"] or "").strip())
    if not alerts_set or _alert_shares_gmail(st):
        # the alert emails use the same Gmail account: a reference to this one login, not a second copy.
        # Alerts set up with their own login (another account or server) are left as they are.
        values.update({"smtp_host": GMAIL_SMTP_HOST, "smtp_port": "587", "smtp_user": user, "smtp_password": "",
                       "alert_login": "gmail"})
    _put_settings(conn, values)
    log_activity(conn, admin, "Set the Gmail app password" if payload.password else "Changed the Gmail account", user)
    _verify_email_logins_soon(conn)
    return _gmail_account(conn)


@api_router.post("/gmail-account/test")
def test_gmail_account(_: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    user, pw = _gbackup_creds(_get_settings(conn, GBACKUP_KEYS))
    if not user or not pw:
        raise HTTPException(status_code=400, detail="Save the Gmail address and app password first")
    now = datetime.now(timezone.utc).isoformat()
    try:
        gmail_backup.check_login(user, pw)
    except Exception as e:
        msg = str(e) if isinstance(e, RuntimeError) else f"Could not reach Gmail: {e}"
        msg = msg.replace(pw, "•" * 8)  # never echo the password back
        _put_settings(conn, {"gmail_test_ok": "0", "gmail_test_at": now, "gmail_test_error": msg[:300]})
        conn.commit()
        raise HTTPException(status_code=400, detail=msg)
    _put_settings(conn, {"gmail_test_ok": "1", "gmail_test_at": now, "gmail_test_error": ""})
    return {"ok": True, "user": user, "checks": [{"service": "Gmail backup", "ok": True, "error": ""}]
            + _verify_email_logins(conn, which=("alerts",))}


@api_router.post("/gbackup/now")
def gbackup_now(admin: dict = Depends(require_admin)):
    try:
        res = run_gmail_backup(admin)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    with open_db() as conn:
        return {**_gbackup_status(conn), "result": res}


# ---------- Backups ----------
@api_router.get("/backup/status")
def backup_status(_: dict = Depends(require_admin)):
    st = backup.read_status(shop_dir())
    extra = backup.extra_dir()
    st["extra_dir_setting"] = str(extra) if extra else ""
    return st


@api_router.post("/backup/now")
def backup_now(_: dict = Depends(require_admin)):
    return _backup_shop()


def _backup_shop() -> dict:
    """A backup of the current shop (the owner's shop in backend/backups, others in their own folder)."""
    if shops.current() == shops.MAIN:
        return backup.run_backup(DB_PATH, PHOTOS_DIR, DATA_DIR)
    return backup.run_backup(shop_db(), shop_photos(), shop_dir(), local=shop_dir() / "backups")


def _backup_all() -> dict:
    """Before an update: a backup of every shop. Returns the owner's shop's result."""
    out = {}
    for sid in shops.all_ids():
        if (shops.get(sid) or {}).get("deleted_at"):
            continue
        with shops.care_for(sid):  # a paused shop is backed up too
            try:
                res = _backup_shop()
                if sid == shops.MAIN:
                    out = res
            except Exception:
                if sid == shops.MAIN:
                    raise
                logger.exception("Backup of shop %s failed", sid)
    try:
        _backup_accounts()
    except Exception:
        logger.exception("Backup of the shop list (accounts.db) failed")
    return out


ACCOUNTS_BACKUP_DIR = "backups-accounts"


def _backup_accounts() -> Path:
    """A checked local copy of accounts.db (shop list, plans, login index, Master login), kept on the
    server only (never sent to any shop's Gmail or download), same keep plan as the daily backups."""
    folder = DATA_DIR / ACCOUNTS_BACKUP_DIR
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(folder, 0o700)
    except OSError:
        pass
    out = folder / f"stockbook-{datetime.now():%Y-%m-%d_%H%M%S}.db"
    src = sqlite3.connect(f"file:{shops.BASE / 'accounts.db'}?mode=ro", uri=True)
    dst = sqlite3.connect(str(out))
    try:
        with dst:
            src.backup(dst)
        ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
        n = dst.execute("SELECT count(*) FROM shops").fetchone()[0]
    finally:
        src.close()
        dst.close()
    if ok != "ok" or n < 1:
        out.unlink(missing_ok=True)
        raise RuntimeError(f"the copy of accounts.db did not check out ({ok}, {n} shops)")
    try:
        os.chmod(out, 0o600)
    except OSError:
        pass
    backup._prune(folder, 0)
    return out


# ---------- Startup ----------
def seed_admin():
    """Create the first admin account if there are no users yet."""
    with open_db() as conn:
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return
        username = (os.environ.get("ADMIN_USERNAME") or "admin").strip()
        password = os.environ.get("ADMIN_PASSWORD")
        note = ""
        if not password:
            password = secrets.token_urlsafe(8)
            note = f"Username: {username}\nPassword: {password}\n"
            (DATA_DIR / "FIRST_LOGIN.txt").write_text(
                "Stockbook first admin login (delete this file after you change the password)\n" + note
            )
        conn.execute(
            "INSERT INTO users (id, username, name, role, password_hash, created_at) VALUES (?, ?, ?, 'admin', ?, ?)",
            (new_id(), username, "Admin", hash_password(password), datetime.now(timezone.utc).isoformat()),
        )
        logger.info("Created first admin user '%s'%s", username, " — see data/FIRST_LOGIN.txt" if note else "")


# ---------- Health & threat monitor (email alerts) ----------
MONITOR_KEYS = ("gbackup_on", "gbackup_last_ok", "gbackup_error", "alert_email", "smtp_host", "smtp_port", "smtp_user", "smtp_password", "site_host",
                "monitor_last", "monitor_sent", "monitor_admins", "monitor_counts", "monitor_heavy_at",
                "monitor_email_error", "monitor_email_at", "backup_last_download", "monitor_auto", "monitor_slot",
                "gbackup_user", "gbackup_password", "alert_login", "alert_check_ok", "alert_check_at", "alert_check_error",
                "monitor_email_log", "monitor_email_held")
ALERT_EMAILS_PER_DAY = 6  # at most this many alert emails in 24 hours; more problems wait (they stay on screen)
ALERT_EMAILS_PER_DAY_URGENT = 12  # a NEW urgent problem may still be emailed past the normal limit, up to this
ALERT_LOGIN_STALE_HOURS = 48  # no alert login check for this long = the health check may not be running
MONITOR_STALE_HOURS = 2  # the quick check runs every 15 minutes: none for 2 hours = it is not running
ALERT_LOGIN_CHECK_HOURS = 24
MONITOR_EVERY_HOURS = 6  # full health check at 12 AM, 6 AM, 12 PM and 6 PM


def _monitor_slot(t: Optional[float] = None) -> str:
    """The 6-hour block (local time) a moment falls in, e.g. "2026-12-05 06"."""
    lt = time.localtime(t if t is not None else time.time())
    return time.strftime("%Y-%m-%d ", lt) + f"{lt.tm_hour // MONITOR_EVERY_HOURS * MONITOR_EVERY_HOURS:02d}"


def _monitor_next(t: Optional[float] = None) -> str:
    """When the next full check runs (local time, ISO)."""
    t = t if t is not None else time.time()
    lt = time.localtime(t)
    start = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, lt.tm_hour // MONITOR_EVERY_HOURS * MONITOR_EVERY_HOURS, 0, 0, 0, 0, -1))
    return datetime.fromtimestamp(start + MONITOR_EVERY_HOURS * 3600, timezone.utc).isoformat()
_monitor_wake = threading.Event()
_monitor_lock = threading.Lock()


def monitor_poke():
    """Something security-related happened (new admin, password change, restore): check soon."""
    _monitor_wake.set()


def _email_cfg(st: dict) -> dict:
    user, pw = _alert_login(st)
    if _alert_shares_gmail(st):  # the shared Gmail login only ever goes to Google's own server and ports
        port = int(st["smtp_port"] or 587)
        if port not in GMAIL_SMTP_PORTS:  # (cannot happen: _alert_shares_gmail checked it) never send it elsewhere
            return {"host": st["smtp_host"], "port": port, "user": user, "password": "", "to": st["alert_email"]}
        return {"host": GMAIL_SMTP_HOST, "port": port, "user": user, "password": pw, "to": st["alert_email"]}
    return {"host": st["smtp_host"], "port": st["smtp_port"] or 587, "user": user, "password": pw, "to": st["alert_email"]}


OFFSITE_STATUS_FILE = Path(os.environ.get("STOCKBOOK_OFFSITE_STATUS") or "/var/lib/stockbook-offsite/offsite_status.json")


def _offsite_status() -> dict:
    """The last result of the nightly off-site backup (server-setup/offsite-backup.sh).
    {} = never set up here. A status that can't be used comes back as {"_state": "unreadable" | "damaged" |
    "missing"}, so it is warned about instead of looking like "not set up". Read from the script's root-owned folder
    (the app may read, not change it); versions before PR #148 wrote it in the data folder, still read as a fallback."""
    seen = DATA_DIR / ".offsite_seen"  # it worked here once: from then on a missing status is a problem
    new_seen = DATA_DIR / ".offsite_seen_protected"  # the protected place was in use: the old file is ignored
    try:
        protected = new_seen.exists() or OFFSITE_STATUS_FILE.parent.exists()
    except OSError:
        return {"_state": "unreadable"}
    places = (OFFSITE_STATUS_FILE,) if protected else (OFFSITE_STATUS_FILE, DATA_DIR / "offsite_status.json")
    for f in places:
        try:
            raw = f.read_text()
        except FileNotFoundError:
            continue
        except OSError:
            return {"_state": "unreadable"}
        try:
            st = json.loads(raw)
        except ValueError:
            return {"_state": "damaged"}
        if not isinstance(st, dict) or "ok" not in st:
            return {"_state": "damaged"}
        try:
            seen.touch()
            if f == OFFSITE_STATUS_FILE:
                new_seen.touch()
        except OSError:
            pass
        return st
    try:
        known = protected or seen.exists()
    except OSError:
        return {"_state": "unreadable"}
    return {"_state": "missing"} if known else {}


def _every_shop_backup() -> tuple:
    """(name, backup state) of every shop that is not deleted, and the shops whose backup password key can't
    be opened here. Paused shops are included (their data is still kept)."""
    states, broken = [], []
    for sid in shops.all_ids():
        s = shops.get(sid) or {}
        if s.get("deleted_at"):
            continue
        name = s.get("name") or f"shop {sid}"
        try:
            with shops.care_for(sid):
                states.append((name, backup.state(DATA_DIR if sid == shops.MAIN else shops.folder(sid))))
                with open_db() as c2:
                    if _backup_lock_broken(c2):
                        broken.append(name)
        except Exception:
            states.append((name, "unverifiable"))
    return states, broken


def run_monitor(heavy: Optional[bool] = None, send: bool = True) -> dict:
    """Run every check, email new problems, and remember the result for the Settings card."""
    with _monitor_lock, open_db() as conn:
        st = _get_settings(conn, MONITOR_KEYS)
        now = time.time()
        # Once a day: sign in to the alert mail server (sends nothing), so a refused login is seen on screen
        if send and st["alert_email"] and st["smtp_host"] and \
                now - (monitor._parse_time(st["alert_check_at"]) or 0) > ALERT_LOGIN_CHECK_HOURS * 3600:
            _verify_email_logins(conn, which=("alerts",))
            st = _get_settings(conn, MONITOR_KEYS)
        if heavy is None:
            heavy = now - float(st["monitor_heavy_at"] or 0) > 6 * 3600
        first = conn.execute("SELECT MIN(created_at) FROM users").fetchone()[0]
        first_t = monitor._parse_time(first)
        db_age_days = (now - first_t) / 86400 if first_t else 0
        checks = [
            monitor.check_disk(DATA_DIR),
            monitor.check_memory(),
            monitor.check_backups(backup.read_status(DATA_DIR), max(st["backup_last_download"], st["gbackup_last_ok"]), db_age_days, now),
            monitor.check_gmail_backup(st["gbackup_on"] == "1", st["gbackup_last_ok"], st["gbackup_error"], now),
            monitor.check_every_shop_backup(*_every_shop_backup()),
            monitor.check_offsite(_offsite_status(), now),
            monitor.check_alert_email(st, now),
            monitor.check_logins(list(_failed_logins), now),
            monitor.check_errors(list(_server_errors), now),
        ]
        last = json.loads(st["monitor_last"] or "{}")
        slow = ("Database health", "Database update", "HTTPS certificate", "Website", "Phone app updates")
        if heavy:
            checks.append(monitor.check_database(conn))
            checks.append(monitor.check_database_updates(
                [("Shops and logins" if sid == ACCOUNTS else (shops.get(sid) or {}).get("name") or f"shop {sid}", why) for sid, why in sorted(NOT_UPDATED.items())]))
            checks.append(monitor.check_certificate(st["site_host"], now))
            checks.append(monitor.check_website(st["site_host"]))
            checks.append(monitor.check_android_app(local=upkeep.apk_info(APK_DIR), problem=upkeep.last_apk_problem()))
            _put_settings(conn, {"monitor_heavy_at": str(now)})
        else:  # keep showing the last result of the slow checks
            for c in last.get("checks", []):
                if c["name"] in slow:
                    checks.append((c["name"], [i for i in last.get("issues", []) if i.get("check") == c["name"]]))
        # Admin logins and big data losses since the last check
        admins = {r["id"]: {"name": r["name"], "username": r["username"], "v": r["token_version"]}
                  for r in conn.execute("SELECT id, name, username, token_version FROM users WHERE role = 'admin'")}
        counts = {k: conn.execute(f"SELECT COUNT(*) FROM {k}").fetchone()[0] for k in ("medicines", "suppliers", "users")}
        security = monitor.compare_admins(json.loads(st["monitor_admins"] or "{}"), admins)
        security += monitor.compare_counts(json.loads(st["monitor_counts"] or "{}"), counts)
        checks.append(("Admin logins & data", security))
        _put_settings(conn, {"monitor_admins": json.dumps(admins), "monitor_counts": json.dumps(counts)})

        issues = []
        for name, found in checks:
            for i in found:
                issues.append({**i, "check": name})
        # Email each problem once, then again after its repeat time if it is still there
        sent = {k: v for k, v in json.loads(st["monitor_sent"] or "{}").items() if now - v < 400 * 86400}
        due = [i for i in issues if now - sent.get(i["key"], 0) > i["repeat_hours"] * 3600]
        email_error = st["monitor_email_error"]
        # No alert email about the alert email itself: that problem is shown on screen (Settings and Master)
        due = [i for i in due if not i["key"].startswith("alert-email")]
        log = [t for t in json.loads(st["monitor_email_log"] or "[]") if now - t < 86400]
        held = st["monitor_email_held"]
        if due and send and st["alert_email"] and st["smtp_host"] and len(log) >= ALERT_EMAILS_PER_DAY:
            # Over the daily limit: ordinary alerts wait (they stay on screen); a NEW urgent problem still goes
            urgent = [i for i in due if i["level"] == "critical" and i["key"] not in sent]
            waiting = len(due) - (len(urgent) if len(log) < ALERT_EMAILS_PER_DAY_URGENT else 0)
            due = urgent if len(log) < ALERT_EMAILS_PER_DAY_URGENT else []
            if waiting:
                held = (f"{waiting} alert(s) not emailed at {time.strftime('%d %b %H:%M')}: {len(log)} were already "
                        "sent in 24 hours (shown here instead)")
        if due and send and st["alert_email"] and st["smtp_host"]:
            subject, body = monitor.alert_email(due, st["site_host"])
            cfg = _email_cfg(st)
            try:
                monitor.send_email(cfg, subject, body)
                for i in due:
                    sent[i["key"]] = now
                email_error = ""
                held = held if len(log) >= ALERT_EMAILS_PER_DAY else ""
                log.append(now)
                _put_settings(conn, {"monitor_email_at": datetime.now(timezone.utc).isoformat()})
                log_activity(conn, None, "Sent alert email", subject[:200])
            except Exception as e:
                msg = str(e).replace(cfg["password"], "•" * 8) if cfg["password"] else str(e)
                email_error = f"{time.strftime('%d %b %H:%M')}: {msg}"[:300]
                logger.warning("Alert email failed: %s", msg)
        result = {"checked_at": datetime.now(timezone.utc).isoformat(), "full": bool(heavy),
                  "full_at": datetime.now(timezone.utc).isoformat() if heavy else last.get("full_at", last.get("checked_at")),
                  "checks": [{"name": n, "ok": not f} for n, f in checks], "issues": issues}
        _put_settings(conn, {"monitor_last": json.dumps(result), "monitor_sent": json.dumps(sent),
                             "monitor_email_error": email_error, "monitor_email_log": json.dumps(log),
                             "monitor_email_held": held})
        return result


def _monitor_loop(stop: threading.Event):
    """Automatic health check (can be turned off in Settings): everything at 12 AM, 6 AM, 12 PM and 6 PM;
    in between a quick look every 15 minutes (and straight away after a security event), so threats
    such as password guessing, a new admin login or lost data are emailed right away."""
    if stop.wait(90):  # let the app start first
        return
    while not stop.is_set():
        try:
            with open_db() as conn:
                st = _get_settings(conn, ("monitor_auto", "monitor_slot"))
            if st["monitor_auto"] != "0":
                slot = _monitor_slot()
                full = st["monitor_slot"] != slot  # this 6-hour check not done yet (also after a restart)
                run_monitor(heavy=full)
                if full:
                    with open_db() as conn:
                        _put_settings(conn, {"monitor_slot": slot})
        except Exception:
            logger.exception("Health check failed")
        _monitor_wake.wait(15 * 60)
        _monitor_wake.clear()
        if stop.wait(5):
            return


@app.exception_handler(Exception)
async def _unexpected_error(request: Request, exc: Exception):
    _server_errors.append(time.time())
    logger.exception("Unexpected error on %s", request.url.path, exc_info=exc)
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=500, content={"detail": "Something went wrong on the server. Please try again."})


@app.exception_handler(AlreadyDone)
async def _already_done(request: Request, exc: AlreadyDone):
    from fastapi.responses import JSONResponse
    return JSONResponse(content={"ok": True, "already_done": True})


@app.exception_handler(sqlite3.OperationalError)
async def _database_busy(request: Request, exc: sqlite3.OperationalError):
    """Something long was being saved and this request waited its full 15 seconds. If it saved nothing yet, "busy" (503)
    is the true answer: the app waits and sends the same thing again. If a part is saved, it must not be sent twice by itself."""
    req = _SAVING_REQUEST.get()
    busy = "database is locked" in str(exc)  # the error's number needs Python 3.11
    if not busy or (request.method != "GET" and (req is None or req.get("saved"))):
        return await _unexpected_error(request, exc)
    _server_errors.append(time.time())
    logger.warning("The database was busy too long on %s", request.url.path)
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=503, headers={"Retry-After": "2", "X-Stockbook-Not-Saved": "1"},
                        content={"detail": "Stockbook is busy saving something big. Please try again in a moment."})


class MonitorSettingsIn(BaseModel):
    alert_email: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: Optional[str] = None  # None = keep the saved one
    site_host: str = ""


def _monitor_status(conn: sqlite3.Connection) -> dict:
    st = _get_settings(conn, MONITOR_KEYS)
    return {
        "alert_email": st["alert_email"], "smtp_host": st["smtp_host"], "smtp_port": int(st["smtp_port"] or 587),
        "smtp_user": _alert_login(st)[0], "password_saved": bool(_alert_login(st)[1]), "site_host": st["site_host"],
        "email_ready": bool(st["alert_email"] and st["smtp_host"]),
        "email_error": st["monitor_email_error"], "email_at": st["monitor_email_at"],
        "shared_gmail_login": _alert_shares_gmail(st), "login_checked_at": st["alert_check_at"] or None,
        "login_ok": None if st["alert_check_ok"] == "" else st["alert_check_ok"] == "1",
        "login_error": st["alert_check_error"], "email_held": st["monitor_email_held"],
        "login_stale_hours": ALERT_LOGIN_STALE_HOURS, "check_stale_hours": MONITOR_STALE_HOURS,
        "last": json.loads(st["monitor_last"] or "{}"), "backup_last_download": st["backup_last_download"],
        "auto": st["monitor_auto"] != "0", "every_hours": MONITOR_EVERY_HOURS,
        "next_full": _monitor_next() if st["monitor_auto"] != "0" else None,
    }


class MonitorAutoIn(BaseModel):
    on: bool


@api_router.put("/monitor/auto")
def monitor_auto(payload: MonitorAutoIn, admin: dict = Depends(require_owner), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Turn the automatic health check (every 6 hours + instant threat alerts) on or off."""
    _put_settings(conn, {"monitor_auto": "1" if payload.on else "0"})
    log_activity(conn, admin, "Turned automatic health check " + ("on" if payload.on else "off"))
    if payload.on:
        monitor_poke()
    return _monitor_status(conn)


@api_router.get("/monitor")
def monitor_status(_: dict = Depends(require_owner), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    return _monitor_status(conn)


@api_router.put("/monitor/settings")
def monitor_settings(payload: MonitorSettingsIn, admin: dict = Depends(require_owner), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    emails = [a.strip() for a in payload.alert_email.replace(";", ",").split(",") if a.strip()]
    if any(not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", a) for a in emails):
        raise HTTPException(status_code=400, detail="Check the email address")
    if _is_gmail_smtp(payload.smtp_host) and payload.smtp_port not in GMAIL_SMTP_PORTS:
        raise HTTPException(status_code=400, detail="Gmail sends only on port 587 (or 465). Change the port to 587.")
    if not 1 <= payload.smtp_port <= 65535:
        raise HTTPException(status_code=400, detail="Port must be a number like 587 or 465")
    values = {"alert_email": ", ".join(emails), "smtp_host": payload.smtp_host.strip().lower(),
              "smtp_port": str(payload.smtp_port), "smtp_user": payload.smtp_user.strip(),
              "site_host": payload.site_host.strip().lower()}
    st = _get_settings(conn, ALERT_LOGIN_KEYS)
    gmail_user = (st["gbackup_user"] or "").strip().lower()
    # Same Gmail account as the Gmail backup (or the backup has none of its own) = one shared login.
    # Another address = its own login: a password of one account is never copied to another.
    shared = _is_gmail_smtp(values["smtp_host"]) and (not values["smtp_user"] or not gmail_user
                                                       or values["smtp_user"].lower() == gmail_user)
    values["alert_login"] = "gmail" if shared else "own"
    if payload.smtp_password is not None:
        pw = payload.smtp_password.replace(" ", "") if _is_gmail_smtp(values["smtp_host"]) else payload.smtp_password
        if shared:  # the one shared Gmail login: the Gmail backup gets the new password too
            values["gbackup_password"] = pw or ""
            if not gmail_user and values["smtp_user"]:
                values["gbackup_user"] = values["smtp_user"]
        else:
            values["smtp_password"] = pw or ""
    elif not shared and (_alert_shares_gmail(st) or values["smtp_user"].lower() != (st["smtp_user"] or "").strip().lower()
                         or values["smtp_host"] != (st["smtp_host"] or "").strip().lower()):
        values["smtp_password"] = ""  # another account or server than before: its password is needed, never another's
    if shared:
        values["smtp_password"] = ""
    _put_settings(conn, values)
    log_activity(conn, admin, "Changed alert email settings", values["alert_email"] or "no email")
    _verify_email_logins_soon(conn)
    return _monitor_status(conn)


@api_router.post("/monitor/check-logins")
def monitor_check_logins(_: dict = Depends(require_owner), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Check now that the Gmail backup and the alert emails can still sign in (sends nothing)."""
    return {"checks": _verify_email_logins(conn), **_monitor_status(conn)}


@api_router.post("/monitor/test-email")
def monitor_test_email(admin: dict = Depends(require_owner), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    st = _get_settings(conn, MONITOR_KEYS)
    if not (st["alert_email"] and st["smtp_host"]):
        raise HTTPException(status_code=400, detail="Fill in and save the email settings first")
    try:
        monitor.send_email(_email_cfg(st), "Stockbook: test alert email",
                           "This is a test. Stockbook alerts will arrive at this address, for example when the disk is "
                           "almost full, a backup did not run, someone keeps trying wrong passwords, a new admin login is "
                           "added, the database is damaged or the https certificate is about to run out.\n\n"
                           + (f"Open Stockbook: https://{st['site_host']}/settings\n" if st["site_host"] else ""))
    except Exception as e:
        _put_settings(conn, {"monitor_email_error": f"{time.strftime('%d %b %H:%M')}: {e}"[:300]})
        raise HTTPException(status_code=400, detail=f"Could not send: {e}")
    _put_settings(conn, {"monitor_email_error": "", "monitor_email_at": datetime.now(timezone.utc).isoformat()})
    log_activity(conn, admin, "Sent a test alert email", st["alert_email"])
    return {"ok": True}


@api_router.post("/monitor/check")
def monitor_check_now(_: dict = Depends(require_owner)):
    run_monitor(heavy=True)
    with open_db() as conn:
        return _monitor_status(conn)


_stop_background = threading.Event()


MAX_OPEN_FILES = 65_536


def _allow_many_files():
    """Linux lets a program have 1,024 files open unless it asks for more. Each phone at work needs a few
    (its connection and its shop's database), so a few hundred phones at once got errors."""
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        want = MAX_OPEN_FILES if hard == resource.RLIM_INFINITY else min(hard, MAX_OPEN_FILES)
        if soft != resource.RLIM_INFINITY and soft < want:
            resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
    except Exception:
        pass  # Windows has no such limit


def _start_shops():
    """Every shop's data brought up to date (new tables etc.), and every login name in the shared list,
    so people log in with just their mobile number / email."""
    with open_db() as conn:
        name = _get_settings(conn, ["shop_name"])["shop_name"]
    main = shops.get(shops.MAIN, fresh=True)
    if name and main and main["name"] != name:
        shops.update(shops.MAIN, name=name)
    _SHOPS_WAITING.clear()
    with shops.accounts() as conn:  # the shops used last first
        ids = [r["id"] for r in conn.execute("SELECT id FROM shops WHERE deleted_at IS NULL ORDER BY coalesce(last_seen, '') DESC, id")]
    _prepare_shop(shops.MAIN)
    _SHOPS_WAITING.update(i for i in ids if i != shops.MAIN and shops.folder(i).is_dir())
    until = time.monotonic() + START_SECONDS
    for sid in ids:
        if time.monotonic() >= until:
            break
        if sid in _SHOPS_WAITING:
            _prepare_shop(sid)
    if _SHOPS_WAITING:
        logger.info("%s shops are brought up to date while the server works", len(_SHOPS_WAITING))
        threading.Thread(target=_prepare_rest, daemon=True, name="prepare-shops").start()


START_SECONDS = 20  # so long the server prepares shops before it answers; the others follow (1,000 shops took 30 seconds)


def _prepare_shop(sid: int):
    """One shop brought up to date. Nobody works in it before that: connect() comes here first and waits."""
    with _prepare_lock:
        if sid != shops.MAIN and sid not in _SHOPS_WAITING:
            return  # somebody else did it meanwhile
        token = _SAVING_REQUEST.set(None)  # not a change made by the person who happens to come first
        _preparing.sid = sid
        try:
            with shops.care_for(sid):  # a paused shop is brought up to date too, ready for when it starts again
                if sid != shops.MAIN:
                    init_db()
                with open_db() as conn:
                    users = {u["username"]: u["id"] for u in conn.execute("SELECT id, username FROM users")}
                for name in shops.logins_missing(users):
                    shops.add_login(name, sid, users[name])
        except Exception:
            logger.exception("Couldn't open shop %s", sid)
        finally:
            _preparing.sid = None
            _SAVING_REQUEST.reset(token)
            _SHOPS_WAITING.discard(sid)


def _prepare_rest():
    for sid in sorted(_SHOPS_WAITING):
        _prepare_shop(sid)
        time.sleep(0.02)  # people at work go first


@app.on_event("startup")
def on_startup():
    _allow_many_files()
    _update_accounts()
    init_db()
    seed_admin()
    _start_shops()
    logger.info("Data file: %s", DB_PATH)
    if os.environ.get("STOCKBOOK_NO_BACKGROUND") != "1":
        _stop_background.clear()
        threading.Thread(target=_tally_auto_loop, args=(_stop_background,), daemon=True, name="tally-auto-sync").start()
        threading.Thread(target=_index_loop, args=(_stop_background,), daemon=True, name="search-index").start()
        threading.Thread(target=_auto_dedupe_once, daemon=True, name="auto-dedupe").start()
        threading.Thread(target=_monitor_loop, args=(_stop_background,), daemon=True, name="health-monitor").start()
        threading.Thread(target=_gbackup_loop, args=(_stop_background,), daemon=True, name="gmail-backup").start()
        threading.Thread(target=_upkeep_loop, args=(_stop_background,), daemon=True, name="upkeep").start()
        threading.Thread(target=_auto_update_loop, args=(_stop_background,), daemon=True, name="auto-update").start()


@app.on_event("shutdown")
def on_shutdown():
    _stop_background.set()
    _monitor_wake.set()
    _index_wake.set()


# ---------- Live updates ----------
# Every saved change (any POST / PUT / DELETE that worked) gets a new number. Open screens ask for it
# every few seconds (a tiny request) and fetch their lists again only when it changed, so a change made
# on one phone or page shows everywhere within seconds, without reloading.
_CHANGE = {"boot": secrets.token_hex(4), "n": {}}  # n: shop -> changes so far (each shop has its own)


_CHANGE_WAITERS: dict = {}  # shop -> futures of screens waiting for that shop's next change (/changes/wait)
_CHANGE_LOOP: dict = {}  # the server's event loop


def _changed():
    sid = shops.current()
    _CHANGE["n"][sid] = _CHANGE["n"].get(sid, 0) + 1
    _index_todo.add(sid)
    _index_wake.set()
    loop = _CHANGE_LOOP.get("loop")
    if loop is not None:
        try:
            loop.call_soon_threadsafe(_wake_change_waiters, sid)
        except RuntimeError:  # the server is stopping
            pass


def _wake_change_waiters(sid: int):
    waiting = list(_CHANGE_WAITERS.pop(sid, ()))
    for f in waiting:
        if not f.done():
            f.set_result(True)


def _stamp() -> str:
    return f"{_CHANGE['boot']}-{_CHANGE['n'].get(shops.current(), 0)}"


def _shop_of_request(request: Request) -> int:
    """Which shop a request is for: a Tally / backup key or a supplier link names its shop ("5.xxxx"),
    otherwise the login does (the shop number is inside it). Nothing = the owner's shop."""
    if request.headers.get("X-Master-Token"):
        return shops.MAIN  # Stockbook Master works on the server and on shop 1's settings
    sid = shops.shop_of_tag(request.headers.get("X-Stockbook-Key"))
    if sid is None and request.url.path.startswith("/api/link/"):
        sid = shops.shop_of_tag(request.url.path[len("/api/link/"):])
    if sid is None:
        sid = return_links.shop_of_path(request.url.path)
    if sid is None:
        auth = request.headers.get("Authorization", "")
        token = auth[7:] if auth.startswith("Bearer ") else request.cookies.get("access_token")
        if token:
            try:
                payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM], options={"verify_exp": False})
                sid = int(payload.get("shop") or shops.MAIN)
            except (jwt.InvalidTokenError, TypeError, ValueError):
                sid = None
    return sid or shops.MAIN


# Shortage-list changes from an older copy of the app (cached on a phone before the offline fix) are refused
# until that phone has loaded the new app, which then keeps its unsent entries aside for the owner instead of
# sending them under whoever is logged in. 401 is the one answer every older app version keeps an entry for
# (it drops entries on any other refusal), so nothing waiting on such a phone is lost. The app is recognised by
# X-Device-Id (app copies from 10 Dec 2026 on) or by being a browser / the phone app's web view (a "Mozilla/"
# User-Agent, for older copies). Integrations (Tally, backup, supplier links) and other screens are not affected.
SYNC_PROTOCOL = 2
OLD_APP_MESSAGE = ("Stockbook has been updated. Please refresh the app (close it and open it again), then save again. "
                   "Nothing saved on this phone is lost.")


def _old_app_shortage_change(request: Request) -> bool:
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return False
    path = request.url.path
    if path != "/api/logs" and not path.startswith("/api/logs/"):
        return False
    if not request.headers.get("X-Device-Id") and "Mozilla/" not in (request.headers.get("User-Agent") or ""):
        return False
    try:
        return int(request.headers.get("X-Stockbook-Sync") or 0) < SYNC_PROTOCOL
    except ValueError:
        return True


@app.middleware("http")
async def _count_changes(request: Request, call_next):
    if _old_app_shortage_change(request):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=401, content={"detail": OLD_APP_MESSAGE, "old_app": True})
    if request.url.path.startswith("/api/"):
        shops.CURRENT.set(_shop_of_request(request))
    # The change is counted when it is written to disk (open_db), so a screen that updates at once
    # never reads the old data.
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/") \
            and not request.url.path.startswith("/api/auth/"):
        _SAVING_REQUEST.set({"told": False})
    response = await call_next(request)
    if _NO_STORE.match(request.url.path):
        response.headers["Cache-Control"] = "no-store"  # logins, keys and passwords are never kept by a browser
    return response


_NO_STORE = re.compile(r"^/api/(auth/|keys|users|gmail-account|master/(login|2step|phone|security|activity|setup|forgot|me|password|shops/[^/]+/users))")


@api_router.get("/changes")
def changes(_: dict = Depends(get_current_user)):
    return {"stamp": _stamp()}


def _check_login(request: Request):
    with open_db() as conn:
        get_current_user(request, conn)


@api_router.get("/changes/wait")
async def wait_for_change(request: Request, since: str = ""):
    """Answers as soon as anything is saved on any phone or computer (or after 25 seconds with no change),
    so open screens update within a moment of a change, without asking again and again.
    The login is checked first and the database closed again before the waiting: one kept open for every waiting
    screen used up the server's open files with about 200 phones."""
    await run_in_threadpool(_check_login, request)
    if since and since == _stamp():
        loop = asyncio.get_running_loop()
        _CHANGE_LOOP["loop"] = loop
        f = loop.create_future()
        sid = shops.current()
        _CHANGE_WAITERS.setdefault(sid, set()).add(f)
        try:
            await asyncio.wait_for(asyncio.shield(f), timeout=25)
        except asyncio.TimeoutError:
            pass
        finally:
            _CHANGE_WAITERS.get(sid, set()).discard(f)
    return {"stamp": _stamp()}


def _note_on_board(conn, user, medicine_id, name, quantity, category):
    """A customer order also goes on today's board, so it gets ordered."""
    log = create_log(LogCreate(medicine_id=medicine_id, medicine_name=name, quantity="Nil",
                               order_qty=quantity or "", category=category or None), user, conn)
    return log["id"]


def _check_agent_key(conn, request: Request):
    if not _tally_key(conn, request.headers.get("X-Stockbook-Key")):
        raise HTTPException(status_code=401, detail="Wrong or missing Tally upload key")


AGENT_FILE = ("Tally-Export", "upload-to-stockbook.ps1")           # the older scripts, copied by hand
CONNECTOR_FILE = ("Tally-Connector", "stockbook-connector.ps1")    # set up by Connect Tally


def _agent_script(which: tuple = AGENT_FILE) -> tuple:
    """(bytes, version) of the Tally computer's script in this copy of Stockbook."""
    path = updater.APP_DIR.joinpath(*which)
    try:
        data = path.read_bytes()
    except OSError:
        return b"", ""
    m = re.search(rb'\$(?:Agent|Connector)Version = "([^"]+)"', data)
    return data, (m.group(1).decode() if m else "")


# ---------- Connect Tally: one downloaded file, run once on the Tally computer ----------
PAIR_MINUTES = 30


@api_router.post("/tally/setup-file")
def tally_setup_file(p: AdminRecheckIn, request: Request, admin: dict = Depends(require_admin),
                     conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The file to run on the Tally computer. It holds no key, only a code that works for half an hour and until the
    connector has checked in once. The computer connected before keeps working until then."""
    _check_admin_password(request, admin, p.admin_password, conn)
    server = str(request.base_url).rstrip("/")
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?|http://(127\.0\.0\.1|localhost)(:\d+)?", server):
        raise HTTPException(status_code=400, detail="Open Stockbook with its https address and try again.")
    try:
        text = updater.APP_DIR.joinpath("Tally-Connector", "Connect-Tally.bat").read_text(encoding="ascii")
    except OSError:
        raise HTTPException(status_code=404, detail="Not found")
    code = shops.tag(secrets.token_urlsafe(24))
    _put_settings(conn, {"tally_pair": json.dumps({
        "hash": hashlib.sha256(code.encode()).hexdigest(),
        "until": (datetime.now(timezone.utc) + timedelta(minutes=PAIR_MINUTES)).isoformat()})})
    log_activity(conn, admin, "Made a Connect Tally file")
    text = text.replace("@@SERVER@@", server).replace("@@CODE@@", code)
    return Response(content="\r\n".join(text.splitlines()).encode("ascii") + b"\r\n", media_type="application/octet-stream",
                    headers={"Content-Disposition": 'attachment; filename="Connect-Tally.bat"', "Cache-Control": "no-store"})


@api_router.post("/tally/pair", include_in_schema=False)
def tally_pair(request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The setup file changes its code into the connector's own key. A computer connected before stops working."""
    try:
        pair = json.loads(_get_settings(conn, ["tally_pair"])["tally_pair"] or "{}")
    except ValueError:
        pair = {}
    given = hashlib.sha256((request.headers.get("X-Stockbook-Key") or "").strip().encode()).hexdigest()
    if not pair.get("hash") or not secrets.compare_digest(pair["hash"], given) or pair["until"] < datetime.now(timezone.utc).isoformat():
        raise HTTPException(status_code=403, detail="This file is too old or was used before. Download a new one.")
    data, version = _agent_script(CONNECTOR_FILE)
    key = shops.tag(secrets.token_urlsafe(32))
    _put_settings(conn, {"tally_connector_key": key, "tally_connector_seen": ""})
    return Response(content=f"key={key}\nversion={version}\nsha256={hashlib.sha256(data).hexdigest()}\n",
                    media_type="text/plain; charset=utf-8", headers={"Cache-Control": "no-store"})


@api_router.delete("/tally/connector")
def tally_disconnect(admin: dict = Depends(require_admin), conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The connected computer may no longer send anything (sold, lost). Everything saved stays."""
    _put_settings(conn, {"tally_connector_key": "", "tally_connector_seen": "", "tally_pair": ""})
    log_activity(conn, admin, "Disconnected the Tally computer")
    return _agent_state(conn)


@api_router.get("/tally/connector-script", include_in_schema=False)
def tally_connector_script(request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
    _check_agent_key(conn, request)
    data, version = _agent_script(CONNECTOR_FILE)
    if not data:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(content=data, media_type="text/plain; charset=utf-8", headers={"X-Script-Version": version})


class TallyBillList(BaseModel):
    company: str
    guid: str
    bills: list = []                # [[Tally ID, 1 if cancelled]]


@api_router.post("/tally/bill-list")
def tally_bill_list(p: TallyBillList, request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """Once a day: every purchase bill Tally has now. Says which ones never arrived here."""
    _check_agent_key(conn, request)
    _quiet_request()
    if len(p.bills) > 200000:
        raise HTTPException(status_code=400, detail="Upload too large")
    if _refuse_tally(conn, p.company, p.guid) != "on":
        raise HTTPException(status_code=409, detail="This company is not switched on in Stockbook")
    out = tally_choice.check_list(conn, " ".join(p.company.split()), p.bills)
    _put_settings(conn, {"tally_list_warning": f"{out['held']} saved bills of {p.company} are no longer in Tally. "
                         "Nothing was changed here. Is the right company open in Tally?" if out["held"] else ""})
    return out


@api_router.get("/tally/agent-script", include_in_schema=False)
def tally_agent_script(request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
    """The newest upload script, for the Tally computer to update itself (Tally upload key needed)."""
    _check_agent_key(conn, request)
    data, version = _agent_script()
    if not data:
        raise HTTPException(status_code=404, detail="Not found")
    return Response(content=data, media_type="text/plain; charset=utf-8", headers={"X-Script-Version": version})


api_router.include_router(pharmacy.make_router({
    "get_db": get_db, "get_current_user": get_current_user, "require_admin": require_admin,
    "log_activity": log_activity, "new_id": new_id, "search_key": search_key, "natural_key": natural_key,
    "find_supplier": _find_supplier, "note_on_board": _note_on_board,
    "check_agent_key": _check_agent_key, "wake_agent": lambda conn: None, "script_version": lambda: _agent_script()[1],
    "quick_undo": lambda aid, user: _quick_undo_token(aid, user),
}))
api_router.include_router(desk.make_router({
    "get_db": get_db, "get_current_user": get_current_user, "require_admin": require_admin, "log_activity": log_activity,
    "carry_forward": _carry_forward, "today": today_str, "natural_key": natural_key,
    "client_address": _client_address, "login_check": _login_check, "login_failed": _login_failed, "login_ok": _login_ok,
    "verify_password": verify_password, "shop_name": lambda conn: _get_settings(conn, ["shop_name"])["shop_name"],
}))
api_router.include_router(return_links.make_router({
    "get_db": get_db, "require_admin": require_admin, "log_activity": log_activity,
    "client_address": _client_address, "login_check": _login_check, "login_failed": _login_failed,
    "pdf": returns_pdf, "docx": returns_docx, "days": return_days,
}))
api_router.include_router(rates.make_router({
    "get_db": get_db, "require_admin": require_admin, "log_activity": log_activity, "new_id": new_id,
    "search_key": search_key, "find_supplier": _find_supplier,
}))
api_router.include_router(credit.make_router({
    "get_db": get_db, "get_current_user": get_current_user, "log_activity": log_activity, "new_id": new_id,
    "quick_undo": lambda aid, user: _quick_undo_token(aid, user),
}))
api_router.include_router(challan.make_router({
    "get_db": get_db, "require_admin": require_admin, "log_activity": log_activity, "new_id": new_id,
    "find_supplier": _find_supplier, "make_supplier": _get_or_create_supplier, "link_supplier": _link_supplier,
    "remember_name": _remember_old_name, "medicine_links": _medicine_links, "board_follows": _board_follows_medicine,
    "search_key": search_key, "clean_name": clean_med_name, "clean_company": clean_company, "name_key": _name_key, "loose_key": loose_key,
    "same_medicine": same_key_medicine, "fuzzy": fuzzy_medicine_ids, "remember_price": _remember_price, "put_settings": _put_settings,
    "quick_undo": lambda aid, user: _quick_undo_token(aid, user),
}))
api_router.include_router(med_forms.make_router({
    "get_db": get_db, "require_admin": require_admin, "get_current_user": get_current_user, "log_activity": log_activity,
    "search_key": search_key, "clean_name": clean_med_name, "backup": lambda: _backup_shop(),
}))
api_router.include_router(notebook.make_router({
    "get_db": get_db, "get_current_user": get_current_user, "require_admin": _admin_or_master, "log_activity": log_activity,
    "get_settings": _get_settings, "put_settings": _put_settings,
    "client_address": _client_address, "login_check": _login_check, "login_failed": _login_failed,
}))
app.include_router(api_router)

# Only needed when running the React dev server separately (npm start).
_cors = os.environ.get("CORS_ORIGINS")
if _cors:
    from starlette.middleware.cors import CORSMiddleware
    app.add_middleware(CORSMiddleware, allow_origins=_cors.split(","), allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

# ---------- Serve the built web app ----------
if (FRONTEND_DIR / "index.html").exists():
    if (FRONTEND_DIR / "static").is_dir():
        class _LongCacheStatic(StaticFiles):
            """Built files have the version in their name (main.1a2b3c.js): phones and browsers may keep
            them for a year instead of asking the server again on every visit."""
            async def get_response(self, path, scope):
                resp = await super().get_response(path, scope)
                if resp.status_code == 200:
                    resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                return resp

        app.mount("/static", _LongCacheStatic(directory=str(FRONTEND_DIR / "static")), name="static")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        if full_path == "master" or full_path.startswith("master/"):  # Stockbook Master: its own page, not in the shop app
            master_page = FRONTEND_DIR / "master" / "index.html"
            wanted = (FRONTEND_DIR / full_path).resolve()
            if not wanted.is_file() and master_page.is_file():
                return FileResponse(str(master_page), headers={"Cache-Control": "no-cache"})
        candidate = (FRONTEND_DIR / full_path).resolve()
        if full_path and candidate.is_file() and FRONTEND_DIR.resolve() in candidate.parents:
            return FileResponse(str(candidate), headers={"Cache-Control": "no-cache"})
        # Always check for a new version of the page itself (it is tiny); the big files above are kept
        return FileResponse(str(FRONTEND_DIR / "index.html"), headers={"Cache-Control": "no-cache"})
else:
    logger.warning("No built web app found in %s — only the API is available.", FRONTEND_DIR)
