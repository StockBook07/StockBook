"""Batch 3, second part: a paused shop is stopped for its own logins but Stockbook Master can still look after
it; no write from one shop (any method) changes another shop; blocked / deleted logins and their old tokens
are refused; security records can't be undone, changed or deleted early; open routes show nothing private;
Master's checklist says what was really measured; the emergency logout ends every Master login."""
import os
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_access_control import KEYED, OPEN, deps, fill, routes  # noqa: E402
from test_multishop import H, new_shop, setup  # noqa: E402

SECRET = "ZQXPRIVATEMARK"


def _master(c, server, a):
    with server.open_db() as conn:
        server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
    r = c.post("/api/master/setup", json={"username": "boss", "password": "boss-pass-1"}, headers=a)
    assert r.status_code == 200, r.text
    return {"X-Master-Token": r.json()["token"]}


def _items(res):
    j = res.json()
    return j.get("items", j) if isinstance(j, dict) else j


def test_paused_shop_is_stopped_but_master_can_look_after_it(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        M = _master(c, server, a)
        shop = new_shop(c, sent)
        sid, s = shop["shop"]["id"], H(shop["token"])
        c.cookies.clear()
        sync = {**s, "X-Stockbook-Sync": "2", "X-Device-Id": "phone-1"}
        assert c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical"},
                      headers=sync).status_code == 200
        c.cookies.clear()
        assert c.put(f"/api/owner/shops/{sid}", json={"action": "pause"}, headers=M).status_code == 200

        # The shop's own login, an offline entry sent later, and a made-up key for it: all stopped
        assert c.get("/api/logs", headers=s).status_code == 401
        assert c.post("/api/logs", json={"medicine_name": "Late entry", "quantity": "1", "category": "ethical"},
                      headers=sync).status_code == 401
        assert c.put("/api/logs/1", json={"quantity": "9"}, headers=sync).status_code == 401
        assert c.delete("/api/logs/1", headers=sync).status_code == 401
        assert c.get("/api/backup/download", headers={"X-Stockbook-Key": f"{sid}.made-up"}).status_code == 401
        c.cookies.clear()

        # Master still sees its logins and devices, and can log them out
        r = c.get(f"/api/master/shops/{sid}/devices", headers=M)
        assert r.status_code == 200, r.text
        users = r.json()["users"]
        owner = users[0]
        assert owner["devices"], users
        dev = owner["devices"][0]["id"]
        assert c.post(f"/api/master/shops/{sid}/devices/{dev}/logout", headers=M).status_code == 200
        assert c.post(f"/api/master/shops/{sid}/users/{owner['id']}/logout-all", headers=M).status_code == 200
        r = c.post(f"/api/master/shops/{sid}/users/{owner['id']}/password",
                   json={"password": "fresh-pass-7", "must_change": True}, headers=M)
        assert r.status_code == 200, r.text

        # Started again: the old login stays ended, the records are all there
        assert c.put(f"/api/owner/shops/{sid}", json={"action": "resume"}, headers=M).status_code == 200
        assert c.get("/api/logs", headers=s).status_code == 401
        acts = [(x["action"], x["detail"]) for x in _items(c.get("/api/master/activity", headers=M))]
        assert ("Changed a shop", "Sharma Medical: paused") in acts
        assert ("Changed a shop", "Sharma Medical: started again") in acts
        assert ("Logged out a shop's device", f"Sharma Medical: {owner['name']}") in acts
        with server.shops.use(sid), server.open_db() as conn:
            assert [r[0] for r in conn.execute("SELECT medicine_name FROM logs")] == ["Dolo 650"]


def _snapshot(server, sid):
    out = {}
    with server.shops.use(sid), server.open_db() as conn:
        for t in ("logs", "suppliers", "medicines", "medicine_suppliers", "returns", "settings", "tally_bills"):
            out[t] = sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {t}"))
        out["users"] = sorted(tuple(r) for r in conn.execute(
            "SELECT id, name, username, role, password_hash, token_version, blocked_at FROM users"))
    return out


def test_no_write_from_another_shop_changes_this_shop(tmp_path, monkeypatch):
    """Every POST / PUT / PATCH / DELETE a shop login can reach, sent by shop 2 at shop 1's record numbers,
    also with shop 1's number forged in: shop 1's data stays exactly as it was."""
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        one = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        c.post("/api/logs", json={"medicine_name": SECRET + " TAB", "quantity": "3", "category": "ethical"}, headers=one)
        c.post("/api/suppliers", json={"name": SECRET + " AGENCIES", "phone": "9000000077"}, headers=one)
        c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "ravi-pass-1", "must_change": False},
               headers=one)
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        two = H(new_shop(c, sent)["token"])
        c.cookies.clear()
        before = _snapshot(server, 1)
        tried = 0
        for path, m, r in routes(server):
            if m == "GET" or path in OPEN or path in KEYED or "require_master" in deps(r):
                continue
            if path in ("/api/auth/logout", "/api/users/{user_id}/logout-all", "/api/auth/password"):
                continue  # ends shop 2's own login, so later calls would not be from shop 2
            for h in (two, {**two, "X-Stockbook-Key": "1.forged"}):
                c.request(m, fill(path), headers=h, json={})
                c.cookies.clear()
                tried += 1
        assert tried > 150
        assert _snapshot(server, 1) == before


def test_blocked_and_deleted_logins_and_old_tokens_are_refused(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        for u in ("ravi", "mohan"):
            assert c.post("/api/users", json={"username": u, "name": u.title(), "password": u + "-pass-1",
                                              "must_change": False}, headers=a).status_code == 200
        ids = {x["username"]: x["id"] for x in _items(c.get("/api/users", headers=a))}
        ravi = H(c.post("/api/auth/login", json={"username": "ravi", "password": "ravi-pass-1"}).json()["token"])
        mohan = H(c.post("/api/auth/login", json={"username": "mohan", "password": "mohan-pass-1"}).json()["token"])
        c.cookies.clear()
        assert c.get("/api/logs", headers=ravi).status_code == 200
        r = c.post(f"/api/users/{ids['ravi']}/block", json={"admin_password": "pw1234"}, headers=a)
        assert r.status_code == 200, r.text
        assert c.delete(f"/api/users/{ids['mohan']}", headers=a).status_code == 200
        c.cookies.clear()
        for tok in (ravi, mohan):
            assert c.get("/api/logs", headers=tok).status_code == 401
            assert c.post("/api/logs", json={"medicine_name": "X", "quantity": "1", "category": "ethical"},
                          headers=tok).status_code == 401
            c.cookies.clear()
        assert c.post("/api/auth/login", json={"username": "ravi", "password": "ravi-pass-1"}).status_code in (401, 403)
        assert c.post("/api/auth/login", json={"username": "mohan", "password": "mohan-pass-1"}).status_code == 401


def test_security_records_cant_be_undone_changed_or_deleted_early(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "ravi-pass-1"}, headers=a)
        uid = {x["username"]: x["id"] for x in _items(c.get("/api/users", headers=a))}["ravi"]
        assert c.delete(f"/api/users/{uid}", headers=a).status_code == 200
        act = {x["action"]: x["id"] for x in _items(c.get("/api/activity", headers=a))}
        # A deleted login is not brought back by Undo (it would come back with its old password)
        r = c.post(f"/api/activity/{act['Deleted user']}/undo?force=true", headers=a)
        assert r.status_code == 400 and "can't be undone" in r.json()["detail"]
        assert c.post(f"/api/activity/{act['Added user']}/undo?force=true", headers=a).status_code == 400
        assert c.post("/api/auth/login", json={"username": "ravi", "password": "ravi-pass-1"}).status_code == 401
        # In the database itself
        with server.open_db() as conn:
            with pytest.raises(sqlite3.DatabaseError):
                conn.execute("UPDATE activity SET details = 'x' WHERE action = 'Added user'")
            conn.execute("DELETE FROM activity WHERE action = 'Deleted user'")  # skipped, not deleted
            assert conn.execute("SELECT 1 FROM activity WHERE action = 'Deleted user'").fetchone()
            # A year later it may go
            conn.execute("UPDATE activity SET undone_at = 'x' WHERE action = 'Added user'")  # marking is allowed
        with server.open_db() as conn:
            conn.execute("DROP TRIGGER keep_security_update")
            conn.execute("UPDATE activity SET at = '2020-01-01T00:00:00+00:00' WHERE action = 'Added user'")
            server._protect_security_records(conn)
            conn.execute("DELETE FROM activity WHERE action = 'Added user'")
            assert not conn.execute("SELECT 1 FROM activity WHERE action = 'Added user'").fetchone()


def test_open_routes_show_nothing_private(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        with server.open_db() as conn:
            server._put_settings(conn, {"shop_name": SECRET + " SHOP", "alert_email": "zqxowner@example.com",
                                        "smtp_user": "zqxmail@example.com", "smtp_host": "smtp.example.com"})
        c.post("/api/suppliers", json={"name": SECRET + " AGENCIES", "phone": "9000000066"}, headers=a)
        c.cookies.clear()
        for path, m, r in routes(server):
            if path not in OPEN or m != "GET" or path.endswith(".apk") or path.endswith("/pdf"):
                continue
            body = c.get(fill(path)).text
            for bad in (SECRET, "zqxowner", "zqxmail", "9000000066", "pw1234", "smtp.example.com"):
                assert bad not in body, (path, bad)


def test_checklist_says_what_was_measured(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        M = _master(c, server, a)
        sid = new_shop(c, sent)["shop"]["id"]
        c.cookies.clear()

        def checks():
            return {x["text"]: x["ok"] for x in c.get("/api/master/security", headers=M).json()["checks"]}
        got = checks()
        assert any(t.startswith("No nightly backup yet") and ok is False for t, ok in got.items()), got
        assert got.get("Gmail backup of your shop is not set up") is None
        assert not any("Every shop" in t for t in got)
        # Backups really made (the paused shop too, as Master looks after it)
        c.put(f"/api/owner/shops/{sid}", json={"action": "pause"}, headers=M)
        server._backup_all()
        got = checks()
        assert got.get("Every shop has a nightly backup from the last 36 hours (the file was found)") is True, got
        # The shop's last try failed: shown as failed, never green
        server.backup.record_failure(server.shops.folder(sid), "disk full")
        got = checks()
        assert any(t.startswith("Nightly backup failed") and ok is False for t, ok in got.items()), got
        assert not any("Every shop" in t for t in got)
        # The owner's copy is gone from disk: can't be checked, so not green
        st = server.backup.read_status(server.DATA_DIR)
        os.remove(Path(st["local_dir"]) / st["file"])
        got = checks()
        assert any(t.startswith("Backup said done, but the file can't be checked") and ok is None
                   for t, ok in got.items()), got


def test_emergency_logout_ends_every_master_login_this_one_too(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        M1 = _master(c, server, a)
        c.cookies.clear()
        M2 = {"X-Master-Token": c.post("/api/master/login", json={"username": "boss", "password": "boss-pass-1"}).json()["token"]}
        assert c.get("/api/master/me", headers=M1).status_code == 200
        assert c.get("/api/master/me", headers=M2).status_code == 200
        assert c.post("/api/master/logout-everywhere", headers=M1).status_code == 200
        server.devices._CACHE.clear() if hasattr(server.devices, "_CACHE") else None
        assert c.get("/api/master/me", headers=M1).status_code == 401
        assert c.get("/api/master/me", headers=M2).status_code == 401
        M3 = {"X-Master-Token": c.post("/api/master/login", json={"username": "boss", "password": "boss-pass-1"}).json()["token"]}
        acts = [x["action"] for x in _items(c.get("/api/master/activity", headers=M3))]
        assert "Emergency: logged Master out everywhere" in acts
