"""Stockbook Master's 2-step login (authenticator app codes) and recovery codes.

- The 6-digit codes are standard TOTP (RFC 6238: SHA-1, 30 seconds, 6 digits), the kind every free
  authenticator app makes (Google Authenticator, Microsoft Authenticator, Authy, 2FAS, ...). No SMS, no cost.
- The app's secret is kept locked (secretbox, AES-256-GCM), never in plain text, never sent again after set-up.
- A code is accepted once: the last accepted 30-second step is remembered, so a seen code can't be replayed.
- Recovery codes (for a lost phone) are shown once and kept only as one-way hashes; each works once.
- If the phone and the recovery codes are both lost, the server owner turns 2-step off from the server itself
  (manage.py master-2step-off), which needs the server's SSH key.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from datetime import datetime, timezone
from typing import Callable, List, Optional
from urllib.parse import quote

import secretbox
import shops

STEP = 30
DIGITS = 6
WINDOW = 1          # one step before / after, for a phone clock a little off
RECOVERY_CODES = 10
_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i

SCHEMA = """
CREATE TABLE IF NOT EXISTS master_2step (
    master_id INTEGER PRIMARY KEY,
    secret TEXT NOT NULL DEFAULT '',      -- locked (sb2:); empty = off
    pending TEXT NOT NULL DEFAULT '',     -- locked; a set-up started but not yet confirmed with a code
    enabled_at TEXT,
    last_step INTEGER NOT NULL DEFAULT 0  -- the last accepted 30-second step (a code works once)
);
CREATE TABLE IF NOT EXISTS master_recovery_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    master_id INTEGER NOT NULL,
    code_hash TEXT NOT NULL,
    made_at TEXT NOT NULL,
    used_at TEXT
);
"""


def configure():
    with shops.accounts() as conn:
        conn.executescript(SCHEMA)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------- TOTP ----------
def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    s = secret.strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def code_at(secret: str, step: int) -> str:
    mac = hmac.new(_key(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    o = mac[-1] & 0x0F
    n = (struct.unpack(">I", mac[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)
    return str(n).zfill(DIGITS)


def _step_of(secret: str, code: str, now: Optional[float] = None) -> Optional[int]:
    """The 30-second step this code belongs to (within the window), or None."""
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return None
    t = int((time.time() if now is None else now) // STEP)
    for s in range(t - WINDOW, t + WINDOW + 1):
        if hmac.compare_digest(code_at(secret, s), code):
            return s
    return None


def uri(secret: str, account: str, issuer: str = "Stockbook Master") -> str:
    return (f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits={DIGITS}&period={STEP}")


# ---------- State ----------
def _row(conn, master_id: int):
    return conn.execute("SELECT * FROM master_2step WHERE master_id = ?", (int(master_id),)).fetchone()


def is_on(master_id: int) -> bool:
    with shops.accounts() as conn:
        r = _row(conn, master_id)
    return bool(r and r["secret"])


def status(master_id: int) -> dict:
    with shops.accounts() as conn:
        r = _row(conn, master_id)
        left = conn.execute("SELECT count(*) FROM master_recovery_codes WHERE master_id = ? AND used_at IS NULL",
                            (int(master_id),)).fetchone()[0]
    return {"on": bool(r and r["secret"]), "since": r["enabled_at"] if r and r["secret"] else None,
            "recovery_codes_left": left if r and r["secret"] else 0}


def start_setup(master_id: int) -> str:
    """A new secret for the phone (shown once, as a QR code); takes effect only after confirm()."""
    secret = new_secret()
    with shops.accounts() as conn:
        conn.execute("INSERT INTO master_2step (master_id, pending) VALUES (?, ?) "
                     "ON CONFLICT(master_id) DO UPDATE SET pending = excluded.pending",
                     (int(master_id), secretbox.seal(secret)))
    return secret


def confirm_setup(master_id: int, code: str, hash_fn: Callable[[str], str]) -> Optional[List[str]]:
    """The phone shows the right code: 2-step is on. Returns the new recovery codes (shown once), or None."""
    with shops.accounts() as conn:
        r = _row(conn, master_id)
        pending = secretbox.unseal(r["pending"]) if r and r["pending"] else None
        if not pending:
            return None
        step = _step_of(pending, code)
        if step is None:
            return None
        conn.execute("UPDATE master_2step SET secret = pending, pending = '', enabled_at = ?, last_step = ? "
                     "WHERE master_id = ?", (_now(), step, int(master_id)))
        return _new_codes(conn, master_id, hash_fn)


def turn_off(master_id: int):
    with shops.accounts() as conn:
        conn.execute("DELETE FROM master_2step WHERE master_id = ?", (int(master_id),))
        conn.execute("DELETE FROM master_recovery_codes WHERE master_id = ?", (int(master_id),))


def _new_codes(conn, master_id: int, hash_fn) -> List[str]:
    codes = ["".join(secrets.choice(_LETTERS) for _ in range(5)) + "-" + "".join(secrets.choice(_LETTERS) for _ in range(5))
             for _ in range(RECOVERY_CODES)]
    conn.execute("DELETE FROM master_recovery_codes WHERE master_id = ?", (int(master_id),))
    now = _now()
    conn.executemany("INSERT INTO master_recovery_codes (master_id, code_hash, made_at) VALUES (?, ?, ?)",
                     [(int(master_id), hash_fn(c), now) for c in codes])
    return codes


def new_recovery_codes(master_id: int, hash_fn) -> List[str]:
    with shops.accounts() as conn:
        return _new_codes(conn, master_id, hash_fn)


def check(master_id: int, code: str, verify_fn: Callable[[str, str], bool]) -> Optional[str]:
    """A code from the phone, or a recovery code. Returns "app" / "recovery" when accepted (and used up),
    else None. Each phone code works once; each recovery code works once."""
    code = (code or "").strip()
    with shops.accounts() as conn:
        r = _row(conn, master_id)
        if not r or not r["secret"]:
            return None
        if any(ch.isalpha() for ch in code):  # a recovery code (letters and a dash)
            want = code.lower().replace(" ", "")
            if len(want) == 10 and "-" not in want:
                want = want[:5] + "-" + want[5:]
            for row in conn.execute("SELECT id, code_hash FROM master_recovery_codes WHERE master_id = ? AND used_at IS NULL",
                                    (int(master_id),)).fetchall():
                if verify_fn(want, row["code_hash"]):
                    n = conn.execute("UPDATE master_recovery_codes SET used_at = ? WHERE id = ? AND used_at IS NULL",
                                     (_now(), row["id"])).rowcount
                    return "recovery" if n else None
            return None
        secret = secretbox.unseal(r["secret"])
        if not secret:
            return None
        step = _step_of(secret, code)
        if step is None or step <= r["last_step"]:
            return None
        n = conn.execute("UPDATE master_2step SET last_step = ? WHERE master_id = ? AND last_step < ?",
                         (step, int(master_id), step)).rowcount
        return "app" if n else None
