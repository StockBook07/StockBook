"""Secrets Stockbook has to use later (Gmail app password, Gemini key, keys of the Tally / backup computers):
kept locked in the database, never sent whole to a browser except a computer key after the owner types their
password, and older saved values keep working."""
import sqlite3
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402

ADMIN_PW = "pw1234"
APP_PW = "abcdefghijklmnop"


def raw_settings(tmp_path):
    conn = sqlite3.connect(tmp_path / "stockbook.db")
    try:
        return dict(conn.execute("SELECT key, value FROM settings").fetchall())
    finally:
        conn.close()


def test_gmail_password_is_locked_and_never_shown(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        r = c.put("/api/gmail-account", headers=a, json={"user": "shop@gmail.com", "password": "abcd efgh ijkl mnop"})
        assert r.status_code == 200 and APP_PW not in r.text and r.json()["password_saved"]
        # The old "eye" endpoint is gone
        assert c.get("/api/gmail-account/password", headers=a).status_code in (404, 405)
        # Locked in the database, never as typed; the alert emails use the same login by reference: no second
        # copy that a later password change could leave behind
        st = raw_settings(tmp_path)
        assert st["gbackup_password"].startswith("sb2:") and st["smtp_password"] == "" and st["alert_login"] == "gmail"
        with server.open_db() as conn:
            assert server._email_cfg(server._get_settings(conn, server.MONITOR_KEYS))["password"] == APP_PW
        assert APP_PW not in (tmp_path / "stockbook.db").read_bytes().decode("latin-1")
        # Stockbook itself can still use it
        with server.open_db() as conn:
            assert server._gbackup_creds(server._get_settings(conn, server.GBACKUP_KEYS)) == ("shop@gmail.com", APP_PW)
        # No settings screen returns it
        for path in ("/api/gmail-account", "/api/monitor/settings", "/api/gbackup/status"):
            rr = c.get(path, headers=a)
            assert APP_PW not in rr.text
        # A failed test never echoes it back, and the result is kept
        def bad_login(user, pw):
            raise RuntimeError(f"Gmail said no for {pw}")
        monkeypatch.setattr(server.gmail_backup, "check_login", bad_login)
        r = c.post("/api/gmail-account/test", headers=a)
        assert r.status_code == 400 and APP_PW not in r.text
        st = c.get("/api/gmail-account", headers=a).json()
        assert st["last_test_ok"] is False and st["last_test_at"] and APP_PW not in st["last_test_error"]
        monkeypatch.setattr(server.gmail_backup, "check_login", lambda user, pw: None)
        assert c.post("/api/gmail-account/test", headers=a).status_code == 200
        assert c.get("/api/gmail-account", headers=a).json()["last_test_ok"] is True
        # Employees can't touch it; the owner can remove it
        assert c.delete("/api/gmail-account/password", headers=e).status_code == 403
        r = c.delete("/api/gmail-account/password", headers=a).json()
        assert r["password_saved"] is False
        assert raw_settings(tmp_path)["gbackup_password"] == ""


def test_computer_keys_masked_show_new_remove(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        assert c.get("/api/keys", headers=e).status_code == 403
        r = c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "wrong"})
        assert r.status_code == 403
        key = c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": ADMIN_PW}).json()["key"]
        listed = c.get("/api/keys", headers=a).json()
        assert listed["tally_push_key"]["set"] and key not in str(listed) and listed["tally_push_key"]["masked"].endswith(key[-4:])
        assert raw_settings(tmp_path)["tally_push_key"].startswith("sb2:")
        # The Tally computer connects with it
        hdr = {"X-Stockbook-Key": key}
        assert c.get("/api/tally/agent-script", headers=hdr).status_code != 401
        assert c.get("/api/tally/agent-script", headers={"X-Stockbook-Key": key + "x"}).status_code == 401
        # A new key: the old one stops working
        new = c.post("/api/keys/tally_push_key/new", headers=a, json={"admin_password": ADMIN_PW}).json()["key"]
        assert new != key
        assert c.get("/api/tally/agent-script", headers=hdr).status_code == 401
        assert c.get("/api/tally/agent-script", headers={"X-Stockbook-Key": new}).status_code != 401
        # Removed: nothing connects
        assert c.request("DELETE", "/api/keys/tally_push_key", headers=a, json={"admin_password": ADMIN_PW}).status_code == 200
        assert c.get("/api/tally/agent-script", headers={"X-Stockbook-Key": new}).status_code == 401
        assert c.get("/api/keys", headers=a).json()["tally_push_key"]["set"] is False
        acts = c.get("/api/activity", headers=a).text
        assert "Looked at a computer key" in acts and key not in acts and new not in acts


def test_older_saved_secrets_keep_working(tmp_path, monkeypatch):
    """Values saved by earlier versions (Gmail password in the old seal, Tally key and Gemini key as typed)
    are locked at start and keep working."""
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        logins(c)
        old_sealed = server.secretbox._old_unseal  # the old format is still readable
    import base64, hashlib, hmac, os
    key = hashlib.sha256(b"stockbook-password-view:" + server.JWT_SECRET.encode()).digest()
    nonce, data = os.urandom(16), APP_PW.encode()
    stream = server.secretbox._old_stream(key, nonce, len(data))
    ct = bytes(x ^ y for x, y in zip(data, stream))
    tag = hmac.new(key, nonce + ct, hashlib.sha256).digest()[:16]
    legacy = base64.urlsafe_b64encode(nonce + tag + ct).decode()
    assert old_sealed(legacy) == APP_PW
    conn = sqlite3.connect(tmp_path / "stockbook.db")
    for k, v in (("gbackup_user", "shop@gmail.com"), ("gbackup_password", legacy),
                 ("tally_push_key", "plain-old-tally-key-123"), ("gemini_key", "AIzaPlainOldGeminiKey1234567890")):
        conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (k, v))
    conn.commit()
    conn.close()
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        st = raw_settings(tmp_path)
        for k in ("gbackup_password", "tally_push_key", "gemini_key"):
            assert st[k].startswith("sb2:"), k
        with server.open_db() as conn:
            assert server._gbackup_creds(server._get_settings(conn, server.GBACKUP_KEYS))[1] == APP_PW
            assert server._get_settings(conn, ["gemini_key"])["gemini_key"] == "AIzaPlainOldGeminiKey1234567890"
        assert c.get("/api/tally/agent-script", headers={"X-Stockbook-Key": "plain-old-tally-key-123"}).status_code != 401
        nb = c.get("/api/notebook/settings", headers=a)
        assert "AIzaPlainOldGeminiKey1234567890" not in nb.text
