"""Staff passwords: nobody can read them (only a hash is kept), and the owner can still help someone who
forgot theirs: a temporary password (shown once), a new password, must-change at next login, log out
everywhere, block / unblock, and a login + password history."""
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
                      json={"admin_password": "p12345", "mode": "temporary"}).status_code == 403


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


def test_temporary_password_flow(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        ravi = users_by_name(c, a)["ravi"]
        # The owner's own password is asked again
        r = c.post(f"/api/users/{ravi['id']}/reset-password", headers=a,
                   json={"admin_password": "wrong", "mode": "temporary"})
        assert r.status_code == 403
        assert c.get("/api/auth/me", headers=e).status_code == 200  # nothing changed
        r = c.post(f"/api/users/{ravi['id']}/reset-password", headers=a,
                   json={"admin_password": ADMIN_PW, "mode": "temporary"}).json()
        temp = r["temporary_password"]
        assert len(temp) == 10 and r["must_change"] and r["valid_hours"] == 48
        # Ravi is logged out everywhere; Mohan is not
        assert c.get("/api/auth/me", headers=e).status_code == 401
        assert c.get("/api/auth/me", headers=m).status_code == 200
        assert login(c, "ravi", "p12345").status_code == 401  # old password stops working
        # The temporary password is never stored readable, and never shown again
        with server.open_db() as conn:
            row = dict(conn.execute("SELECT * FROM users WHERE id = ?", (ravi["id"],)).fetchone())
        assert temp not in json.dumps(row) and row["must_change"] == 1 and row["temp_until"]
        listed = users_by_name(c, a)["ravi"]
        assert listed["must_change"] and listed["temp_until"] and temp not in json.dumps(listed)
        acts = c.get("/api/activity", headers=a).text
        assert "Reset password" in acts and temp not in acts

        # Log in with it: only "set your own password" is open until they do
        r = login(c, "ravi", temp).json()
        assert r["must_change"] is True
        t = H(r["token"])
        assert c.get("/api/auth/me", headers=t).json()["must_change"] is True
        blocked = c.get("/api/logs", headers=t)
        assert blocked.status_code == 401 and "new password" in blocked.json()["detail"]
        assert c.post("/api/auth/password", headers=t,
                      json={"current_password": temp, "new_password": "abc"}).status_code == 400  # too short
        assert c.post("/api/auth/password", headers=t,
                      json={"current_password": "nope", "new_password": "ravi-own-1"}).status_code == 403
        r = c.post("/api/auth/password", headers=t, json={"current_password": temp, "new_password": "ravi-own-1"}).json()
        t2 = H(r["token"])  # this phone stays logged in
        me = c.get("/api/auth/me", headers=t2).json()
        assert me["must_change"] is False
        assert c.get("/api/logs", headers=t2).status_code == 200
        assert login(c, "ravi", temp).status_code == 401  # the temporary one is used up
        assert login(c, "ravi", "ravi-own-1").json()["must_change"] is False
        # Entries Ravi makes after logging in again are his (never someone else's)
        log = c.post("/api/logs", headers=t2, json={"medicine_name": "Dolo", "quantity": "1", "category": "allopathy"}).json()
        assert log.get("user_name", "Ravi") == "Ravi"


def test_temporary_password_expires(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        ravi = users_by_name(c, a)["ravi"]
        temp = c.post(f"/api/users/{ravi['id']}/reset-password", headers=a,
                      json={"admin_password": ADMIN_PW, "mode": "temporary"}).json()["temporary_password"]
        with server.open_db() as conn:
            conn.execute("UPDATE users SET temp_until = ? WHERE id = ?",
                         ((datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(), ravi["id"]))
        r = login(c, "ravi", temp)
        assert r.status_code == 401 and "expired" in r.json()["detail"]
        assert users_by_name(c, a)["ravi"]["temp_expired"] is True
        hist = c.get(f"/api/users/{ravi['id']}/history", headers=a).json()
        assert hist["logins"][0]["ok"] == 0 and "expired" in hist["logins"][0]["note"]


def test_set_new_password_and_history(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        ravi = users_by_name(c, a)["ravi"]
        assert c.post(f"/api/users/{ravi['id']}/reset-password", headers=a, json={
            "admin_password": ADMIN_PW, "mode": "set", "new_password": "abc", "must_change": False}).status_code == 400
        r = c.post(f"/api/users/{ravi['id']}/reset-password", headers=a, json={
            "admin_password": ADMIN_PW, "mode": "set", "new_password": "chosen-by-owner", "must_change": False}).json()
        assert "temporary_password" not in r and r["must_change"] is False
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
                      json={"admin_password": ADMIN_PW, "mode": "temporary"}).status_code == 400


def test_undo_never_brings_back_an_old_password(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        ravi = users_by_name(c, a)["ravi"]
        c.post(f"/api/users/{ravi['id']}/reset-password", headers=a, json={
            "admin_password": ADMIN_PW, "mode": "set", "new_password": "after-reset", "must_change": False})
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


def test_employee_changes_own_password(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        e2 = H(login(c, "ravi", "p12345").json()["token"])  # Ravi on a second phone
        r = c.post("/api/auth/password", headers=e, json={"current_password": "p12345", "new_password": "ravi-new-9"})
        assert r.status_code == 200
        assert c.get("/api/auth/me", headers=H(r.json()["token"])).status_code == 200  # this phone stays in
        assert c.get("/api/auth/me", headers=e2).status_code == 401                    # the other is logged out
        # A new login can be made with "must change" too
        r = c.post("/api/users", headers=a, json={"username": "neha", "name": "Neha", "password": "first-pass",
                                                  "must_change": True})
        assert r.status_code == 200 and r.json()["must_change"] is True
        assert login(c, "neha", "first-pass").json()["must_change"] is True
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
        assert login(c, "ravi", "newpass1").json()["must_change"] is True
