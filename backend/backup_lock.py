"""A shop's backup password: the Gmail backup and the downloaded full backup are locked with it.

- The lock key is made from the password with scrypt (and a random salt kept in the shop's settings),
  then AES-256-GCM locks the whole backup file. A changed or damaged file does not open.
- The server keeps the lock key itself (sealed with secretbox, like the Gmail app password) so the
  automatic backups can be locked at night. It never keeps the password, and never sends either to a browser.
- To open a locked backup only the password is needed: the salt is written at the start of every file.
  So a backup still opens on a new computer or server if this server is lost, as long as the owner
  remembers the password. If the password is forgotten, locked backups can't be opened by anyone.
- File: b"SBLOCK1\\n" + salt (16) + nonce (12) + AES-GCM(data), the header is checked too.
"""
import getpass
import os
import sys
from pathlib import Path
from typing import Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"SBLOCK1\n"
SALT_LEN, NONCE_LEN = 16, 12
MIN_PASSWORD = 8
SUFFIX = ".sblock"


def new_salt() -> bytes:
    return os.urandom(SALT_LEN)


def key_of(password: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode("utf-8"))


def is_locked(blob: bytes) -> bool:
    return blob[:len(MAGIC)] == MAGIC


def lock(data: bytes, key: bytes, salt: bytes) -> bytes:
    nonce = os.urandom(NONCE_LEN)
    head = MAGIC + salt + nonce
    return head + AESGCM(key).encrypt(nonce, data, head)


def unlock(blob: bytes, password: str) -> Optional[bytes]:
    """The backup inside, or None if the password is wrong or the file was changed / damaged."""
    if not is_locked(blob) or len(blob) < len(MAGIC) + SALT_LEN + NONCE_LEN + 16:
        return None
    i = len(MAGIC)
    salt, nonce = blob[i:i + SALT_LEN], blob[i + SALT_LEN:i + SALT_LEN + NONCE_LEN]
    head = blob[:i + SALT_LEN + NONCE_LEN]
    try:
        return AESGCM(key_of(password, salt)).decrypt(nonce, blob[len(head):], head)
    except (InvalidTag, ValueError):
        return None


if __name__ == "__main__":  # on any computer with Python + cryptography: python backup_lock.py FILE.sblock
    if len(sys.argv) != 2:
        print("Use: python backup_lock.py FILE.sblock   (writes the opened .zip next to it)")
        sys.exit(1)
    src = Path(sys.argv[1])
    opened = unlock(src.read_bytes(), getpass.getpass("Backup password: "))
    if opened is None:
        print("Wrong backup password, or the file is damaged.")
        sys.exit(2)
    out = src.with_name(src.name[:-len(SUFFIX)] if src.name.endswith(SUFFIX) else src.name + ".zip")
    out.write_bytes(opened)
    print(f"Opened: {out}")
