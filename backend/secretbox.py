"""Secrets Stockbook itself has to use later, kept locked in the shop's settings:
the Gmail app password (Gmail backup, alert emails), the Gemini key, and the keys of the Tally and
backup computers.

- Locked with AES-256-GCM. The key is made (HKDF-SHA256) from this server's own secret (jwt_secret.txt or
  JWT_SECRET), so a copy of a shop database alone (e.g. the Gmail backup) does not open them.
- Login passwords are never kept like this: only their bcrypt hash is kept (server.hash_password).
- Values locked by earlier versions (a home-made HMAC stream, or kept as typed) still open, and are locked
  again in this format at start (server.init_db).
- If the server's secret is lost or changed, these secrets can't be opened: type them again (Gmail app
  password, Gemini key) or make new keys for the Tally / backup computers. Business data is not affected.
"""
import base64
import hashlib
import hmac
import os
from typing import Optional

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

PREFIX = "sb2:"
# Settings that hold such a secret (see server._get_settings / _put_settings)
SECRET_SETTINGS = ("gbackup_password", "smtp_password", "gemini_key", "tally_push_key", "backup_key", "tally_connector_key",
                   "backup_lock_key")
# Of those, the ones earlier versions kept sealed in the old format (the others were kept as typed)
OLD_SEALED = ("gbackup_password", "smtp_password")

_master = ""


def configure(master_secret: str):
    global _master
    _master = master_secret or ""


def _key() -> bytes:
    if not _master:
        raise RuntimeError("secretbox is not configured")
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=b"stockbook-secrets-v2").derive(_master.encode("utf-8"))


def seal(plain: str) -> str:
    nonce = os.urandom(12)
    ct = AESGCM(_key()).encrypt(nonce, plain.encode("utf-8"), b"stockbook")
    return PREFIX + base64.urlsafe_b64encode(nonce + ct).decode()


def is_sealed(value: Optional[str]) -> bool:
    return bool(value) and value.startswith(PREFIX)


def unseal(value: Optional[str]) -> Optional[str]:
    """Opens a value locked by seal() (or the older format). None if it can't be opened."""
    if not value:
        return None
    if value.startswith(PREFIX):
        try:
            raw = base64.urlsafe_b64decode(value[len(PREFIX):].encode())
            return AESGCM(_key()).decrypt(raw[:12], raw[12:], b"stockbook").decode("utf-8")
        except Exception:
            return None
    return _old_unseal(value)


# ---------- The format of earlier versions (opened only, never written) ----------
def _old_key() -> bytes:
    return hashlib.sha256(b"stockbook-password-view:" + _master.encode()).digest()


def _old_stream(key: bytes, nonce: bytes, n: int) -> bytes:
    out, i = b"", 0
    while len(out) < n:
        out += hmac.new(key, nonce + i.to_bytes(4, "big"), hashlib.sha256).digest()
        i += 1
    return out[:n]


def _old_unseal(sealed: str) -> Optional[str]:
    try:
        raw = base64.urlsafe_b64decode(sealed.encode())
        nonce, tag, ct = raw[:16], raw[16:32], raw[32:]
        key = _old_key()
        if len(raw) < 32 or not hmac.compare_digest(tag, hmac.new(key, nonce + ct, hashlib.sha256).digest()[:16]):
            return None
        return bytes(a ^ b for a, b in zip(ct, _old_stream(key, nonce, len(ct)))).decode("utf-8")
    except Exception:
        return None


def plain_of(name: str, stored: Optional[str]) -> str:
    """The usable value of a secret setting as stored (any format). "" if empty or it can't be opened."""
    if not stored:
        return ""
    if stored.startswith(PREFIX) or name in OLD_SEALED:
        return unseal(stored) or ""
    return stored  # kept as typed by an earlier version


def mask(value: str, show: int = 4) -> str:
    """For screens: only the last few letters (never the whole secret)."""
    if not value:
        return ""
    return "•" * 8 + (value[-show:] if len(value) >= 12 else "")
