"""Which phones and computers each person is logged in on, and blocked devices.

Every login makes a session (in accounts.db, shared by all shops). The login's key carries the
session id ("sid"), so the shop owner or Stockbook Master can:
  - see each person's devices (phone / computer, browser or Stockbook app, last used, address),
  - log one device out (its session ends; that device must log in again),
  - block a device: it is logged out and can't log in to that shop again until unblocked.

A device is known by a random id the app keeps on it (X-Device-Id header). Clearing the browser's
data, or reinstalling the app, gives it a new id.
"""
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import shops

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    shop_id INTEGER NOT NULL,
    user_id TEXT NOT NULL,
    tv INTEGER NOT NULL DEFAULT 0,          -- the person's token_version when it was made
    device_id TEXT NOT NULL DEFAULT '',
    label TEXT NOT NULL DEFAULT '',
    ip TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    ended_at TEXT                            -- logged out (by the person, the owner or Master)
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(shop_id, user_id);
-- Each try to log in to a shop login (right or wrong password), for the owner's login history.
-- Never holds a password; only which login, when, where from and the result.
CREATE TABLE IF NOT EXISTS login_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL,
    user_id TEXT NOT NULL,
    at TEXT NOT NULL,
    ok INTEGER NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    label TEXT NOT NULL DEFAULT '',
    ip TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_login_events_user ON login_events(shop_id, user_id, at);
CREATE TABLE IF NOT EXISTS blocked_devices (
    shop_id INTEGER NOT NULL,
    device_id TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    user_name TEXT NOT NULL DEFAULT '',
    blocked_at TEXT NOT NULL,
    PRIMARY KEY (shop_id, device_id)
);
"""

SEEN_EVERY = 5 * 60       # last used is written at most this often per device
CHECK_SECONDS = 60        # a session's state is read again after this long (ending one clears it at once)
KEEP_ENDED_DAYS = 60      # ended sessions are kept this long (then forgotten)
KEEP_LOGIN_EVENTS_DAYS = 180  # login history is kept this long
_cache: dict = {}         # sid -> (time read, row or None)
_lock = threading.Lock()


def configure():
    with shops.accounts() as conn:
        conn.executescript(SCHEMA)
    _cache.clear()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clean_id(value: Optional[str]) -> str:
    """The device id the app sent: letters, digits and dashes only."""
    return re.sub(r"[^A-Za-z0-9-]", "", value or "")[:64]


def label_of(user_agent: str, model: str = "") -> str:
    """A short name for a phone or computer, e.g. "Android phone (SM-A515F) · Stockbook app"."""
    ua = user_agent or ""
    model = re.sub(r"[^\w .()+-]", "", model or "").strip()[:30]
    if "StockbookApp" in ua:
        app = "Stockbook app"
    elif "Edg/" in ua:
        app = "Edge"
    elif "OPR/" in ua or "Opera" in ua:
        app = "Opera"
    elif "SamsungBrowser" in ua:
        app = "Samsung Internet"
    elif "Firefox/" in ua or "FxiOS" in ua:
        app = "Firefox"
    elif "CriOS" in ua or "Chrome/" in ua:
        app = "Chrome"
    elif "Safari/" in ua:
        app = "Safari"
    else:
        app = "Browser"
    if "iPhone" in ua:
        kind = "iPhone"
    elif "iPad" in ua:
        kind = "iPad"
    elif "Android" in ua:
        kind = "Android tablet" if "Mobile" not in ua and "StockbookApp" not in ua else "Android phone"
    elif "Windows" in ua:
        kind = "Windows computer"
    elif "Macintosh" in ua or "Mac OS" in ua:
        kind = "Mac"
    elif "CrOS" in ua:
        kind = "Chromebook"
    elif "Linux" in ua:
        kind = "Linux computer"
    else:
        kind = "Device"
    if model and model.lower() not in ("k", "android"):
        kind = f"{kind} ({model})"
    return f"{kind} · {app}"


# ---------- Sessions ----------
def start(shop_id: int, user_id: str, tv: int, device_id: str, label: str, ip: str) -> str:
    sid = secrets.token_urlsafe(12)
    now = _now()
    with shops.accounts() as conn:
        if device_id:  # a new login on the same device replaces the old one
            old = [r["id"] for r in conn.execute(
                "SELECT id FROM sessions WHERE shop_id = ? AND user_id = ? AND device_id = ? AND ended_at IS NULL",
                (int(shop_id), user_id, device_id))]
            conn.executemany("UPDATE sessions SET ended_at = ? WHERE id = ?", [(now, i) for i in old])
            for i in old:
                _cache.pop(i, None)
        conn.execute("INSERT INTO sessions (id, shop_id, user_id, tv, device_id, label, ip, created_at, last_seen) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (sid, int(shop_id), user_id, int(tv or 0), device_id, label[:80], ip[:64], now, now))
    return sid


def get(sid: str) -> Optional[dict]:
    """The session (cached for a short while), or None."""
    hit = _cache.get(sid)
    if hit and time.time() - hit[0] < CHECK_SECONDS:
        return hit[1]
    with shops.accounts() as conn:
        r = conn.execute("SELECT * FROM sessions WHERE id = ?", (sid,)).fetchone()
    s = dict(r) if r else None
    if s:
        s["_seen"] = _ts(s["last_seen"])
    _cache[sid] = (time.time(), s)
    return s


def _ts(iso: str) -> float:
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return 0.0


def valid(sid: str, shop_id: int, user_id: str) -> bool:
    s = get(sid)
    return bool(s and not s["ended_at"] and s["shop_id"] == int(shop_id) and s["user_id"] == user_id)


def idle_days(sid: str) -> float:
    """Days since this session was last used (0 if unknown)."""
    s = get(sid)
    if not s:
        return 0.0
    last = max(_ts(s["last_seen"]), s.get("_seen") or 0)
    return max(0.0, (time.time() - last) / 86400) if last else 0.0


def seen(sid: str, ip: str = "", device_id: str = "", label: str = ""):
    """This device was used just now (written at most every few minutes)."""
    s = get(sid)
    if not s or time.time() - s.get("_seen", 0) < SEEN_EVERY:
        return
    s["_seen"] = time.time()
    sets, args = ["last_seen = ?"], [_now()]
    if ip:
        sets.append("ip = ?"); args.append(ip[:64])
    if device_id and not s["device_id"]:
        sets.append("device_id = ?"); args.append(device_id)
    if label:
        sets.append("label = ?"); args.append(label[:80])
    with shops.accounts() as conn:
        conn.execute(f"UPDATE sessions SET {', '.join(sets)} WHERE id = ?", (*args, sid))


def set_tv(sid: str, tv: int):
    """This device stays logged in after its own password change."""
    with shops.accounts() as conn:
        conn.execute("UPDATE sessions SET tv = ? WHERE id = ?", (int(tv or 0), sid))
    _cache.pop(sid, None)


def end(sid: str, shop_id: Optional[int] = None) -> bool:
    """Log this device out. Returns False if there is no such session (in this shop)."""
    with shops.accounts() as conn:
        q, args = "UPDATE sessions SET ended_at = ? WHERE id = ? AND ended_at IS NULL", [_now(), sid]
        if shop_id is not None:
            q += " AND shop_id = ?"
            args.append(int(shop_id))
        n = conn.execute(q, args).rowcount
    _cache.pop(sid, None)
    return n > 0


def end_user(shop_id: int, user_id: str, keep: str = ""):
    """Log this person out on every device (but keep: this one)."""
    with shops.accounts() as conn:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM sessions WHERE shop_id = ? AND user_id = ? AND ended_at IS NULL AND id != ?",
            (int(shop_id), user_id, keep or ""))]
        conn.executemany("UPDATE sessions SET ended_at = ? WHERE id = ?", [(_now(), i) for i in ids])
    for i in ids:
        _cache.pop(i, None)


def of_shop(shop_id: int, users: dict) -> list:
    """Logged-in devices of a shop, newest use first. users: id -> token_version now
    (a session made before the person's last password change is over)."""
    with shops.accounts() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT id, user_id, tv, device_id, label, ip, created_at, last_seen FROM sessions "
            "WHERE shop_id = ? AND ended_at IS NULL ORDER BY last_seen DESC", (int(shop_id),))]
        blocked = {r["device_id"] for r in conn.execute(
            "SELECT device_id FROM blocked_devices WHERE shop_id = ?", (int(shop_id),))}
    out = []
    for r in rows:
        if r["user_id"] in users and (r["tv"] or 0) == (users[r["user_id"]] or 0) and r["device_id"] not in blocked:
            r.pop("tv")
            out.append(r)
    return out


# ---------- Blocked devices ----------
def is_blocked(shop_id: int, device_id: str) -> bool:
    if not device_id:
        return False
    with shops.accounts() as conn:
        return conn.execute("SELECT 1 FROM blocked_devices WHERE shop_id = ? AND device_id = ?",
                            (int(shop_id), device_id)).fetchone() is not None


def block(shop_id: int, sid: str, user_name: str = "") -> Optional[dict]:
    """Block the device of this session in this shop (and log it out). None if not found;
    {"device_id": ""} if the device is too old to be told apart (logged in before this version)."""
    with shops.accounts() as conn:
        r = conn.execute("SELECT * FROM sessions WHERE id = ? AND shop_id = ?", (sid, int(shop_id))).fetchone()
        if not r:
            return None
        if r["device_id"]:
            conn.execute("INSERT OR REPLACE INTO blocked_devices (shop_id, device_id, label, user_name, blocked_at) "
                         "VALUES (?, ?, ?, ?, ?)", (int(shop_id), r["device_id"], r["label"], user_name[:60], _now()))
            ids = [x["id"] for x in conn.execute(
                "SELECT id FROM sessions WHERE shop_id = ? AND device_id = ? AND ended_at IS NULL",
                (int(shop_id), r["device_id"]))]
        else:
            ids = [sid]
        conn.executemany("UPDATE sessions SET ended_at = ? WHERE id = ?", [(_now(), i) for i in ids])
    for i in ids:
        _cache.pop(i, None)
    return {"device_id": r["device_id"], "label": r["label"]}


def unblock(shop_id: int, device_id: str) -> bool:
    with shops.accounts() as conn:
        return conn.execute("DELETE FROM blocked_devices WHERE shop_id = ? AND device_id = ?",
                            (int(shop_id), device_id)).rowcount > 0


def blocked_of(shop_id: int) -> list:
    with shops.accounts() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT device_id, label, user_name, blocked_at FROM blocked_devices WHERE shop_id = ? "
            "ORDER BY blocked_at DESC", (int(shop_id),))]


# ---------- Upkeep ----------
# ---------- Login history ----------
def login_event(shop_id: int, user_id: str, ok: bool, note: str = "", label: str = "", ip: str = ""):
    """One try to log in to this login (ok = right password and allowed in)."""
    with shops.accounts() as conn:
        conn.execute("INSERT INTO login_events (shop_id, user_id, at, ok, note, label, ip) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (int(shop_id), user_id, _now(), 1 if ok else 0, note[:80], label[:80], ip[:64]))


def login_history(shop_id: int, user_id: str, limit: int = 50) -> list:
    with shops.accounts() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT at, ok, note, label, ip FROM login_events WHERE shop_id = ? AND user_id = ? ORDER BY id DESC LIMIT ?",
            (int(shop_id), user_id, int(limit)))]


def last_logins(shop_id: int) -> dict:
    """user_id -> time of the last good login."""
    with shops.accounts() as conn:
        return {r["user_id"]: r["at"] for r in conn.execute(
            "SELECT user_id, MAX(at) AS at FROM login_events WHERE shop_id = ? AND ok = 1 GROUP BY user_id", (int(shop_id),))}


def forget_shop(shop_id: int):
    """A shop removed for good: forget its devices."""
    with shops.accounts() as conn:
        conn.execute("DELETE FROM login_events WHERE shop_id = ?", (int(shop_id),))
        conn.execute("DELETE FROM sessions WHERE shop_id = ?", (int(shop_id),))
        conn.execute("DELETE FROM blocked_devices WHERE shop_id = ?", (int(shop_id),))
    _cache.clear()


def cleanup():
    """Forget sessions that ended long ago."""
    cut = (datetime.now(timezone.utc) - timedelta(days=KEEP_ENDED_DAYS)).isoformat()
    with shops.accounts() as conn:
        conn.execute("DELETE FROM sessions WHERE ended_at IS NOT NULL AND ended_at < ?", (cut,))
        conn.execute("DELETE FROM login_events WHERE at < ?",
                     ((datetime.now(timezone.utc) - timedelta(days=KEEP_LOGIN_EVENTS_DAYS)).isoformat(),))
    with _lock:
        if len(_cache) > 5000:
            _cache.clear()
