"""Staff passwords: nobody can read them (only a hash is kept). Staff log in with the password the owner gives
them and can't change it; the owner sets a new one, logs them out everywhere, blocks / unblocks, and sees a
login + password history."""
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402

ADMIN_PW = "pw1234"


def H(token):
    return {"Authorization": "Bearer " + token}


def login(c, username, password):
    return c.post("/api/auth/login", json={"username": username, "password": password})


def users_by_name(c, a):
    return {u["username"]: u for u in c.get("/api/users", headers=a).json()}


def test_no_password_can_be_read(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        ravi = users_by_name(c, a)["ravi"]
        # The old "eye" endpoint is gone, for everyone
        assert c.get(f"/api/users/{ravi['id']}/password", headers=a).status_code in (404, 405)
        # Nothing in the user list or the database can be turned back into a password
        listed = c.get("/api/users", headers=a).text
        assert "p12345" not in listed and "password_saved" not in listed and "hash" not in listed
        with server.open_db() as conn:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
            assert "password_view" not in cols
            assert all("p12345" not in (r[0] or "") for r in conn.execute("SELECT data FROM undo_rows"))
        assert not hasattr(server, "seal_password") and not hasattr(server, "unseal_password")
        # Employees can't reset anyone
        assert c.post(f"/api/users/{ravi['id']}/reset-password", headers=e,
                      json={"admin_password": "p12345", "new_password": "ravi-new-9"}).status_code == 403


def test_old_readable_copies_are_wiped_at_start(tmp_path, monkeypatch):
    """A database from an earlier version (sealed passwords in users and in undo records) is cleaned at start;
    everyone can still log in with their password."""
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
    db = tmp_path / "stockbook.db"
    conn = sqlite3.connect(db)
    conn.execute("ALTER TABLE users ADD COLUMN password_view TEXT")
    conn.execute("UPDATE users SET password_view = 'SEALED-SECRET'")
    rid = conn.execute("SELECT rowid FROM users WHERE username = 'ravi'").fetchone()[0]
    conn.execute("INSERT INTO undo_rows (tbl, op, rid, data, activity_id) VALUES ('users', 'U', ?, ?, 1)",
                 (rid, json.dumps({"name": "Ravi", "password_view": "SEALED-SECRET"})))
    conn.commit()
    conn.close()
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        with server.open_db() as conn:
            assert "password_view" not in {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
            assert all("SEALED-SECRET" not in (r[0] or "") for r in conn.execute("SELECT data FROM undo_rows"))
        assert login(c, "ravi", "p12345").status_code == 200
        assert login(c, "papa", ADMIN_PW).status_code == 200
    assert b"SEALED-SECRET" not in db.read_bytes()


def test_staff_only_ever_use_the_password_the_owner_gives(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        ravi = users_by_name(c, a)["ravi"]
        # An older app screen may still ask for "choose their own": it is not followed
        r = c.post("/api/users", headers=a, json={"username": "neha", "name": "Neha", "password": "first-pass",
                                                  "must_change": True})
        assert r.status_code == 200 and r.json()["must_change"] is False
        r = login(c, "neha", "first-pass").json()
        assert r["must_change"] is False and c.get("/api/logs", headers=H(r["token"])).status_code == 200
        c.cookies.clear()
        # Ravi can't change his own, not even with the right password
        r = c.post("/api/auth/password", headers=e, json={"current_password": "p12345", "new_password": "ravi-new-9"})
        assert r.status_code == 403 and "shop owner" in r.json()["detail"]
        assert login(c, "ravi", "p12345").status_code == 200
        # The owner's own password is asked before a reset; a password must be typed (no temporary ones)
        url = f"/api/users/{ravi['id']}/reset-password"
        assert c.post(url, headers=a, json={"admin_password": "wrong", "new_password": "ravi-new-9"}).status_code == 403
        assert c.post(url, headers=a, json={"admin_password": ADMIN_PW, "mode": "temporary"}).status_code == 400
        assert c.get("/api/auth/me", headers=e).status_code == 200  # nothing changed
        assert c.post(url, headers=a, json={"admin_password": ADMIN_PW, "new_password": "ravi-new-9"}).status_code == 200
        assert c.get("/api/auth/me", headers=e).status_code == 401
        assert c.get("/api/auth/me", headers=m).status_code == 200
        assert login(c, "ravi", "p12345").status_code == 401
        assert login(c, "ravi", "ravi-new-9").json()["must_change"] is False


def test_staff_waiting_to_choose_their_own_just_log_in(tmp_path, monkeypatch):
    """Logins made before this rule: the "choose your own" step is gone; an old temporary password still ends."""
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        ravi = users_by_name(c, a)["ravi"]
        with server.open_db() as conn:
            conn.execute("UPDATE users SET must_change = 1 WHERE id = ?", (ravi["id"],))
        assert c.get("/api/logs", headers=e).status_code == 200
        assert login(c, "ravi", "p12345").json()["must_change"] is False
        assert users_by_name(c, a)["ravi"]["must_change"] is False
        with server.open_db() as conn:
            conn.execute("UPDATE users SET temp_until = ? WHERE id = ?",
                         ((datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(), ravi["id"]))
        r = login(c, "ravi", "p12345")
        assert r.status_code == 401 and "expired" in r.json()["detail"]
        assert users_by_name(c, a)["ravi"]["temp_expired"] is True
        c.post(f"/api/users/{ravi['id']}/reset-password", headers=a,
               json={"admin_password": ADMIN_PW, "new_password": "ravi-new-9"})
        assert login(c, "ravi", "ravi-new-9").status_code == 200


def test_staff_cannot_reset_by_email(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.post("/api/users", headers=a, json={"username": "neha@example.com", "name": "Neha", "password": "first-pass"})
        for path, more in (("start", {}), ("verify", {"code": "123456", "password": "neha-own-1"})):
            r = c.post(f"/api/auth/forgot/{path}", json={"login": "neha@example.com", **more})
            assert r.status_code == 400 and "shop owner" in r.json()["detail"]


def test_set_new_password_and_history(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        ravi = users_by_name(c, a)["ravi"]
        assert c.post(f"/api/users/{ravi['id']}/reset-password", headers=a, json={
            "admin_password": ADMIN_PW, "new_password": "abc"}).status_code == 400
        r = c.post(f"/api/users/{ravi['id']}/reset-password", headers=a, json={
            "admin_password": ADMIN_PW, "new_password": "chosen-by-owner"})
        assert r.status_code == 200
        assert c.get("/api/auth/me", headers=e).status_code == 401
        login(c, "ravi", "wrong-one")
        assert login(c, "ravi", "chosen-by-owner").json()["must_change"] is False
        hist = c.get(f"/api/users/{ravi['id']}/history", headers=a).json()
        oks = [x["ok"] for x in hist["logins"]]
        assert 1 in oks and 0 in oks
        assert any(x["action"] == "Reset password" for x in hist["password_changes"])
        assert "chosen-by-owner" not in json.dumps(hist)
        assert c.get(f"/api/users/{ravi['id']}/history", headers=e).status_code == 401  # ravi is logged out
        # The owner can't use this for their own login
        papa = users_by_name(c, a)["papa"]
        assert c.post(f"/api/users/{papa['id']}/reset-password", headers=a,
                      json={"admin_password": ADMIN_PW, "new_password": "papa-new-9"}).status_code == 400


def test_undo_never_brings_back_an_old_password(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        ravi = users_by_name(c, a)["ravi"]
        c.post(f"/api/users/{ravi['id']}/reset-password", headers=a, json={
            "admin_password": ADMIN_PW, "new_password": "after-reset"})
        act = [x for x in c.get("/api/activity", headers=a).json() if x["action"] == "Reset password"][0]
        c.post(f"/api/activity/{act['id']}/undo", headers=a)
        assert login(c, "ravi", "p12345").status_code == 401   # the old password stays gone
        assert c.get("/api/auth/me", headers=e).status_code == 401  # and so does the old login
        assert login(c, "ravi", "after-reset").status_code == 200


def test_block_unblock_and_logout_everywhere(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        ravi = users_by_name(c, a)["ravi"]
        assert c.post(f"/api/users/{ravi['id']}/block", headers=a, json={"admin_password": "x"}).status_code == 403
        assert c.post(f"/api/users/{ravi['id']}/block", headers=a, json={"admin_password": ADMIN_PW}).status_code == 200
        assert c.get("/api/auth/me", headers=e).status_code == 401
        r = login(c, "ravi", "p12345")
        assert r.status_code == 403 and "blocked" in r.json()["detail"]
        assert users_by_name(c, a)["ravi"]["blocked"] is True
        assert c.post(f"/api/users/{ravi['id']}/block", headers=e, json={"admin_password": "p12345"}).status_code == 401
        assert c.post(f"/api/users/{ravi['id']}/unblock", headers=a).status_code == 200
        assert login(c, "ravi", "p12345").status_code == 200
        # Log out everywhere (owner) works for staff
        mohan = users_by_name(c, a)["mohan"]
        assert c.post(f"/api/users/{mohan['id']}/logout-all", headers=a).status_code == 200
        assert c.get("/api/auth/me", headers=m).status_code == 401
        # The owner can't block themselves
        papa = users_by_name(c, a)["papa"]
        assert c.post(f"/api/users/{papa['id']}/block", headers=a, json={"admin_password": ADMIN_PW}).status_code == 400


def test_owner_changes_own_password(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        a2 = H(login(c, "papa", ADMIN_PW).json()["token"])  # the owner on a second phone
        url = "/api/auth/password"
        assert c.post(url, headers=a, json={"current_password": "nope", "new_password": "papa-new-9"}).status_code == 403
        assert c.post(url, headers=a, json={"current_password": ADMIN_PW, "new_password": "abc"}).status_code == 400
        r = c.post(url, headers=a, json={"current_password": ADMIN_PW, "new_password": "papa-new-9"})
        assert r.status_code == 200
        a = H(r.json()["token"])
        assert c.get("/api/auth/me", headers=a).status_code == 200   # this phone stays in
        assert c.get("/api/auth/me", headers=a2).status_code == 401  # the other is logged out
        # Too short passwords are refused for new logins
        assert c.post("/api/users", headers=a, json={"username": "x1", "name": "X", "password": "abc"}).status_code == 400


def test_older_screens_reset_needs_owner_password(tmp_path, monkeypatch):
    """The old PUT endpoint (older app screens) no longer works without the owner's password."""
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        ravi = users_by_name(c, a)["ravi"]
        assert c.put(f"/api/users/{ravi['id']}/password", headers=a, json={"password": "newpass1"}).status_code == 403
        assert c.get("/api/auth/me", headers=e).status_code == 200
        assert c.put(f"/api/users/{ravi['id']}/password", headers=a,
                     json={"password": "newpass1", "admin_password": ADMIN_PW}).status_code == 200
        assert login(c, "ravi", "newpass1").json()["must_change"] is False
