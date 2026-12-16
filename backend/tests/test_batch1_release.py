"""Release checks for the staff-password / saved-secrets change: shops are kept apart, browsers don't keep
secret answers, the start-up clean-up is all-or-nothing and can run again, and nothing else changes."""
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def H(token):
    return {"Authorization": "Bearer " + token}


def test_other_shop_cannot_touch_logins_or_keys(tmp_path, monkeypatch):
    from test_multishop import setup as ms_setup, new_shop
    server, sent = ms_setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        c.post("/api/users", headers=a, json={"username": "ravi", "name": "Ravi", "password": "p12345"})
        ravi = [u for u in c.get("/api/users", headers=a).json() if u["username"] == "ravi"][0]
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        key1 = c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]
        s = H(new_shop(c, sent)["token"])  # shop 2's owner (password "secret1")
        S = {"admin_password": "secret1"}
        # Shop 2 can't reset, block, unblock, see history of, or log out a shop-1 login
        assert c.post(f"/api/users/{ravi['id']}/reset-password", headers=s, json={**S, "mode": "temporary"}).status_code == 404
        assert c.post(f"/api/users/{ravi['id']}/block", headers=s, json=S).status_code == 404
        assert c.post(f"/api/users/{ravi['id']}/unblock", headers=s).status_code == 404
        assert c.get(f"/api/users/{ravi['id']}/history", headers=s).status_code == 404
        assert ravi["id"] not in c.get("/api/users", headers=s).text
        # Shop 2's keys are its own: showing, renewing or removing them never touches shop 1's key
        key2 = c.post("/api/keys/tally_push_key/show", headers=s, json=S).json()["key"]
        assert key2 != key1 and key2.startswith("2.")
        c.post("/api/keys/tally_push_key/new", headers=s, json=S)
        c.request("DELETE", "/api/keys/tally_push_key", headers=s, json=S)
        assert c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"] == key1
        # Shop 1's owner password doesn't work for shop 2's checks, and the other way round
        assert c.post("/api/keys/tally_push_key/show", headers=s, json={"admin_password": "pw1234"}).status_code == 403
        assert c.post("/api/keys/tally_push_key/show", headers=a, json=S).status_code == 403
        # Shop 1's key still uploads to shop 1 only
        c.cookies.clear()
        assert c.get("/api/tally/agent-script", headers={"X-Stockbook-Key": key1}).status_code != 401


def test_secret_answers_are_not_kept_by_browsers(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        ravi = [u for u in c.get("/api/users", headers=a).json() if u["username"] == "ravi"][0]
        for r in (c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}),
                  c.post(f"/api/users/{ravi['id']}/reset-password", headers=a, json={"admin_password": "pw1234", "mode": "temporary"}),
                  c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}),
                  c.get("/api/users", headers=a), c.get("/api/gmail-account", headers=a)):
            assert r.status_code == 200 and r.headers.get("cache-control") == "no-store", r.request.url


def test_temporary_passwords_are_random_and_replaced(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    made = {server.make_temp_password() for _ in range(500)}
    assert len(made) == 500 and all(len(p) == 10 and set(p) <= set(server._TEMP_LETTERS) for p in made)
    import inspect
    assert "secrets.choice" in inspect.getsource(server.make_temp_password)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        ravi = [u for u in c.get("/api/users", headers=a).json() if u["username"] == "ravi"][0]
        body = {"admin_password": "pw1234", "mode": "temporary"}
        t1 = c.post(f"/api/users/{ravi['id']}/reset-password", headers=a, json=body).json()["temporary_password"]
        t2 = c.post(f"/api/users/{ravi['id']}/reset-password", headers=a, json=body).json()["temporary_password"]
        assert c.post("/api/auth/login", json={"username": "ravi", "password": t1}).status_code == 401  # replaced
        assert c.post("/api/auth/login", json={"username": "ravi", "password": t2}).status_code == 200


OLD_KEY = "-".join(["made", "up", "test", "value"])  # a pretend key saved in plain text by the old version


def _old_style_db(tmp_path, server):
    """Make the database look like one written by the live version before this change."""
    conn = sqlite3.connect(tmp_path / "stockbook.db")
    conn.execute("ALTER TABLE users ADD COLUMN password_view TEXT")
    conn.execute("UPDATE users SET password_view = 'OLD-SEALED-COPY'")
    # as in the live version: the undo trigger on users names every column, the readable copy too
    conn.execute("DROP TRIGGER IF EXISTS undo_users_delete")
    conn.execute("CREATE TRIGGER undo_users_delete AFTER DELETE ON users BEGIN INSERT INTO undo_rows (tbl, op, rid, data) "
                 "VALUES ('users', 'D', OLD.rowid, json_object('id', OLD.id, 'password_view', OLD.password_view)); END")
    conn.execute("INSERT INTO settings (key, value) VALUES ('tally_push_key', ?) "
                 "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (OLD_KEY,))
    conn.commit()
    conn.close()


def _business_counts(path):
    conn = sqlite3.connect(path)
    try:
        return {t: conn.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
                for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
                if t not in ("undo_rows", "activity", "settings")}
    finally:
        conn.close()


def test_start_up_cleanup_is_all_or_nothing_and_repeatable(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        for i in range(5):
            c.post("/api/logs", headers=e, json={"medicine_name": f"Med {i}", "quantity": "2", "category": "ethical"})
    _old_style_db(tmp_path, server)
    before = _business_counts(tmp_path / "stockbook.db")

    # 1. The clean-up fails half way: nothing of it is kept (one transaction), the old app data is untouched
    server = make_app(tmp_path, monkeypatch)

    def boom(conn):
        raise RuntimeError("power cut")
    monkeypatch.setattr(server, "_lock_saved_secrets", boom)
    with pytest.raises(RuntimeError):
        server.init_db()
    conn = sqlite3.connect(tmp_path / "stockbook.db")
    assert "password_view" in {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    conn.close()

    # 2. Next start: done at once (column gone after ONE start); 3. and again: nothing more changes
    for _ in range(2):
        server = make_app(tmp_path, monkeypatch)
        with TestClient(server.app) as c:
            assert c.post("/api/auth/login", json={"username": "ravi", "password": "p12345"}).status_code == 200
            assert c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).status_code == 200
            assert c.get("/api/tally/agent-script", headers={"X-Stockbook-Key": OLD_KEY}).status_code != 401
        conn = sqlite3.connect(tmp_path / "stockbook.db")
        assert "password_view" not in {r[1] for r in conn.execute("PRAGMA table_info(users)")}
        assert conn.execute("SELECT value FROM settings WHERE key = 'tally_push_key'").fetchone()[0].startswith("sb2:")
        conn.close()
    after = _business_counts(tmp_path / "stockbook.db")
    assert {k: v for k, v in after.items() if k in before} == before  # no business record changed in number
    # The old copies are not left in the database file or its log
    blob = (tmp_path / "stockbook.db").read_bytes()
    wal = tmp_path / "stockbook.db-wal"
    if wal.exists():
        blob += wal.read_bytes()
    assert b"OLD-SEALED-COPY" not in blob and OLD_KEY.encode() not in blob
