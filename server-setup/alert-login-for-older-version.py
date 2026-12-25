#!/usr/bin/env python3
"""Only when going BACK to a version older than PR #149 (rollback).

From PR #149 the alert emails use the shop's one saved Gmail login by reference (alert_login = gmail) and keep no
second copy. Older versions read only their own copy (smtp_password), so after a rollback their alert emails
would have no password. This puts the locked (encrypted) Gmail login back as that copy, for each shop database,
WITHOUT unlocking it: the locked text is copied as it is (same server key), nothing is printed.
Going forward again, the newer version removes the copy by itself at start-up.

    sudo -u stockbook python3 alert-login-for-older-version.py /var/lib/stockbook          # what it would do
    sudo -u stockbook python3 alert-login-for-older-version.py /var/lib/stockbook --apply  # do it
"""
import sqlite3
import sys
from pathlib import Path


def databases(data: Path):
    yield data / "stockbook.db"
    yield from sorted((data / "shops").glob("*/stockbook.db"))


def fix(db: Path, apply: bool) -> str:
    c = sqlite3.connect(db, timeout=30)
    try:
        st = dict(c.execute("SELECT key, value FROM settings WHERE key IN "
                            "('alert_login','smtp_host','smtp_password','gbackup_password')").fetchall())
        if st.get("alert_login") != "gmail" or (st.get("smtp_host") or "").strip().lower() != "smtp.gmail.com":
            return "nothing to do (alerts not on the shared Gmail login)"
        if st.get("smtp_password"):
            return "nothing to do (copy already there)"
        if not st.get("gbackup_password"):
            return "no Gmail login saved: alerts need the app password saved again"
        if apply:
            with c:
                c.execute("INSERT INTO settings (key, value) VALUES ('smtp_password', ?) "
                          "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (st["gbackup_password"],))
            return "copy put back (locked)"
        return "would put the locked copy back"
    finally:
        c.close()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    data, apply = Path(sys.argv[1]), "--apply" in sys.argv
    for db in databases(data):
        if db.exists():
            print(f"{db}: {fix(db, apply)}")
