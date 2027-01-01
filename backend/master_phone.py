"""Stockbook Master's phone app opened with the phone's own fingerprint or face, after one full login.

- The phone makes a key pair in its secure hardware (Android Keystore). Only the public half comes here; the
  private half never leaves the phone and signs only right after a strong fingerprint / face check.
- No password or code is kept on the phone. What it signs is a short-lived, one-purpose, one-use question from here.
- A phone stops working when it is removed in Master, logged out, or when the Master password changes
  (token_version). Android itself drops the key when a new fingerprint or face is added to the phone.
"""
import base64
import binascii
import secrets
import time
from datetime import datetime, timezone
from typing import Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

import shops

SECONDS = 120  # time to touch the sensor

SCHEMA = """
CREATE TABLE IF NOT EXISTS master_phones (
    id TEXT PRIMARY KEY,
    master_id INTEGER NOT NULL,
    tv INTEGER NOT NULL DEFAULT 0,        -- the master's token_version: a new password ends it
    sid TEXT NOT NULL DEFAULT '',         -- its latest login
    device_id TEXT NOT NULL DEFAULT '',
    label TEXT NOT NULL DEFAULT '',
    public_key TEXT NOT NULL,             -- base64 DER (P-256); not a secret
    created_at TEXT NOT NULL,
    last_used TEXT NOT NULL,
    ended_at TEXT
);
CREATE TABLE IF NOT EXISTS master_phone_used (  -- questions already answered (each works once)
    jti TEXT PRIMARY KEY,
    exp INTEGER NOT NULL
);
"""


def configure():
    with shops.accounts() as conn:
        conn.executescript(SCHEMA)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_key(public_key: str):
    try:
        key = serialization.load_der_public_key(base64.b64decode(public_key or "", validate=True))
    except (ValueError, binascii.Error, TypeError):
        return None
    return key if isinstance(key, ec.EllipticCurvePublicKey) and isinstance(key.curve, ec.SECP256R1) else None


def signed(public_key: str, text: str, signature: str) -> bool:
    key = _load_key(public_key)
    if key is None:
        return False
    try:
        key.verify(base64.b64decode(signature or "", validate=True), text.encode(), ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError, binascii.Error, TypeError):
        return False


def use_once(jti: str, exp: int) -> bool:
    """True the first time only: an answer that was seen can't be sent again."""
    with shops.accounts() as conn:
        conn.execute("DELETE FROM master_phone_used WHERE exp < ?", (int(time.time()) - 60,))
        return conn.execute("INSERT OR IGNORE INTO master_phone_used (jti, exp) VALUES (?, ?)", (jti, int(exp))).rowcount == 1


def add(master: dict, session: dict, label: str, public_key: str) -> str:
    """This phone may open Master from now on (an older key of the same phone ends)."""
    pid, now = secrets.token_urlsafe(16), _now()
    end_session(master["id"], session)
    with shops.accounts() as conn:
        conn.execute("INSERT INTO master_phones (id, master_id, tv, sid, device_id, label, public_key, created_at, last_used) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (pid, int(master["id"]), int(master.get("token_version") or 0), session["id"], session["device_id"] or "",
                      label[:80], public_key, now, now))
    return pid


def get(pid: str) -> Optional[dict]:
    """A phone that still works, or None."""
    with shops.accounts() as conn:
        r = conn.execute("SELECT * FROM master_phones WHERE id = ? AND ended_at IS NULL", (str(pid or ""),)).fetchone()
    m = shops.get_master(r["master_id"]) if r else None
    return dict(r) if m and (m.get("token_version") or 0) == r["tv"] else None


def used(pid: str, sid: str):
    with shops.accounts() as conn:
        conn.execute("UPDATE master_phones SET last_used = ?, sid = ? WHERE id = ?", (_now(), sid, pid))


def of_master(master_id: int) -> list:
    with shops.accounts() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM master_phones WHERE master_id = ? AND ended_at IS NULL "
                                             "ORDER BY last_used DESC", (int(master_id),))]
    return [p for p in map(get, ids) if p]


def belongs(phone: dict, session: Optional[dict]) -> bool:
    """Is this login on this phone?"""
    return bool(session) and (phone["sid"] == session["id"] or bool(phone["device_id"] and phone["device_id"] == session["device_id"]))


def end(pid: str, master_id: int) -> bool:
    with shops.accounts() as conn:
        return conn.execute("UPDATE master_phones SET ended_at = ? WHERE id = ? AND master_id = ? AND ended_at IS NULL",
                            (_now(), pid, int(master_id))).rowcount > 0


def end_session(master_id: int, session: Optional[dict]):
    """Logged out on this phone: its fingerprint stops opening Master too."""
    for p in of_master(master_id):
        if belongs(p, session):
            end(p["id"], master_id)


def end_all(master_id: int, keep: Optional[dict] = None):
    """Every phone (but keep: the phone of this login)."""
    for p in of_master(master_id):
        if not belongs(p, keep):
            end(p["id"], master_id)


def keep_after_password(master_id: int, old_tv: int, new_tv: int, session: Optional[dict]):
    """The phone on which the password was changed goes on working; all others end."""
    with shops.accounts() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM master_phones WHERE master_id = ? AND tv = ? AND ended_at IS NULL",
                                              (int(master_id), int(old_tv)))]
        for r in rows:
            if belongs(r, session):
                conn.execute("UPDATE master_phones SET tv = ? WHERE id = ?", (int(new_tv), r["id"]))
            else:
                conn.execute("UPDATE master_phones SET ended_at = ? WHERE id = ?", (_now(), r["id"]))
