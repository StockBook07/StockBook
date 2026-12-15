"""Many shops on one server: sign-up with an email code, login by mobile / email, each shop sees only
its own data, the owner's list of shops (pause, trial), forgotten password."""
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app  # noqa: E402


def setup(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    sent = []
    monkeypatch.setattr(server.monitor, "send_email", lambda cfg, subject, body: sent.append((cfg["to"], subject, body)))
    return server, sent


def code_of(sent):
    return re.search(r"(\d{6})", sent[-1][1]).group(1)


def H(token):
    return {"Authorization": "Bearer " + token}


def new_shop(c, sent, name="Sharma Medical", mobile="98765 43210", email="Sharma@Example.com", password="secret1"):
    r = c.post("/api/auth/signup/start", json={"shop_name": name, "owner_name": "Raj Sharma", "mobile": mobile,
                                                "email": email, "password": password})
    assert r.status_code == 200, r.text
    r = c.post("/api/auth/signup/verify", json={"email": email, "code": code_of(sent)})
    assert r.status_code == 200, r.text
    return r.json()


def test_shops_are_kept_apart(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        own = c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()
        a = H(own["token"])
        assert own["shop"] == {"id": 1, "name": "My shop", "owner": True, "master": False}
        # No email set up yet: sign-up says so
        r = c.post("/api/auth/signup/start", json={"shop_name": "X Med", "owner_name": "X Y", "mobile": "9000000001",
                                                    "email": "x@example.com", "password": "secret1"})
        assert r.status_code == 503
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com", "shop_name": "Garg Medicos"})
        c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "p12345"}, headers=a)
        c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "Nil", "category": "ethical"}, headers=a)
        stamp1 = c.get("/api/changes", headers=a).json()["stamp"]

        # Bad details are refused; a wrong code is refused
        assert c.post("/api/auth/signup/start", json={"shop_name": "S", "owner_name": "Raj", "mobile": "12345",
                                                       "email": "a@b.com", "password": "secret1"}).status_code == 400
        shop = new_shop(c, sent)
        assert sent[-1][0] == "sharma@example.com"
        s = H(shop["token"])
        assert shop["shop"]["id"] == 2 and shop["shop"]["name"] == "Sharma Medical" and shop["shop"]["owner"] is False
        assert shop["shop"]["days_left"] == 30 and shop["role"] == "admin" and shop["username"] == "9876543210"
        assert (tmp_path / "shops" / "2" / "stockbook.db").is_file()
        # The same mobile / email can't sign up twice
        r = c.post("/api/auth/signup/start", json={"shop_name": "Again", "owner_name": "Raj", "mobile": "+919876543210",
                                                    "email": "other@example.com", "password": "secret1"})
        assert r.status_code == 400 and "already" in r.json()["detail"]

        # The new shop is empty: nothing of shop 1
        assert c.get("/api/logs", headers=s).json() == [] or not any(
            x.get("medicine_name") == "Dolo 650" for x in c.get("/api/logs", headers=s).json())
        assert [u["username"] for u in c.get("/api/users", headers=s).json()] == ["9876543210"]
        assert c.get("/api/auth/me", headers=s).json()["shop"]["id"] == 2

        # Log in with the mobile number (any way of writing it) or the email
        for login in ("9876543210", "+91 98765 43210", "SHARMA@example.com"):
            r = c.post("/api/auth/login", json={"username": login, "password": "secret1"})
            assert r.status_code == 200 and r.json()["shop"]["id"] == 2, login
        assert c.post("/api/auth/login", json={"username": "9876543210", "password": "wrong"}).status_code == 401
        # Shop 1 still logs in with its usernames
        assert c.post("/api/auth/login", json={"username": "ravi", "password": "p12345"}).json()["shop"]["id"] == 1

        # Staff of the new shop: a name someone else uses is refused; their mobile number works
        r = c.post("/api/users", json={"username": "ravi", "name": "Ravi 2", "password": "p12345"}, headers=s)
        assert r.status_code == 400
        assert c.post("/api/users", json={"username": "91234 56780", "name": "Amit", "password": "p12345"}, headers=s).status_code == 200
        st = c.post("/api/auth/login", json={"username": "9123456780", "password": "p12345"}).json()
        assert st["shop"]["id"] == 2 and st["role"] == "employee"
        r = c.post("/api/logs", json={"medicine_name": "Sharma Only Syrup", "quantity": "Nil", "category": "ethical"}, headers=H(st["token"]))
        assert r.status_code == 200, r.text
        names2 = [x["medicine_name"] for x in c.get("/api/logs", headers=s).json()]
        names1 = [x["medicine_name"] for x in c.get("/api/logs", headers=a).json()]
        assert "Sharma Only Syrup" in names2 and "Dolo 650" not in names2
        assert "Dolo 650" in names1 and "Sharma Only Syrup" not in names1
        # A change in one shop doesn't wake the other shop's screens
        assert c.get("/api/changes", headers=a).json()["stamp"] == stamp1
        # Search in one shop finds nothing of the other
        found = c.get("/api/find", params={"q": "Dolo"}, headers=s).json()
        assert not any("Dolo" in str(v) for v in found.values())

        # A shop-2 login can't be used as shop 1 (e.g. with a shop-1 key header)
        assert c.get("/api/logs", headers={**s, "X-Stockbook-Key": "1.x"}).status_code == 401
        # Server settings are only for the server owner
        assert c.get("/api/owner/shops", headers=s).status_code == 403
        assert c.get("/api/system/storage", headers=s).status_code == 403
        assert c.get("/api/monitor", headers=s).status_code == 403

        # Keys and supplier links carry the shop
        assert c.post("/api/keys/tally_push_key/show", headers=s, json={"admin_password": "secret1"}).json()["key"].startswith("2.")
        assert not c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"].startswith("1.")
        sup = c.post("/api/suppliers", json={"name": "Sharma Agency"}, headers=s).json()
        link = c.post(f"/api/supplier-links/{sup['id']}", json={}, headers=s).json()["token"]
        assert link.startswith("2.")
        r = c.get(f"/api/link/{link}")
        assert r.status_code == 200 and r.json()["shop"] == "Sharma Medical"
        assert any(i["name"] == "Sharma Only Syrup" for i in r.json()["items"])
        r = c.get(f"/api/link/{link}", headers=a)  # opened on the owner's own browser: still the right shop
        assert r.status_code == 200 and r.json()["shop"] == "Sharma Medical"

        # Owner's list of shops
        got = c.get("/api/owner/shops", headers=a).json()
        assert [x["name"] for x in got["shops"]] == ["Garg Medicos", "Sharma Medical"]
        two = got["shops"][1]
        assert two["status"] == "trial" and two["days_left"] == 30 and two["users"] == 2 and two["items_7d"] == 1
        # Pause: the shop's logins stop working, with a clear message
        assert c.put("/api/owner/shops/2", json={"action": "pause"}, headers=a).json()["status"] == "paused"
        r = c.get("/api/logs", headers=s)
        assert r.status_code == 401 and "paused" in r.json()["detail"]
        r = c.post("/api/auth/login", json={"username": "9876543210", "password": "secret1"})
        assert r.status_code == 403 and "paused" in r.json()["detail"]
        assert c.post("/api/auth/login", json={"username": "9876543210", "password": "bad"}).status_code == 401
        assert c.put("/api/owner/shops/2", json={"action": "resume"}, headers=a).json()["status"] == "trial"
        assert c.get("/api/logs", headers=s).status_code == 200
        # Trial over -> stops; more days -> works again; a plan
        server.shops.update(2, trial_ends=(date.today() - timedelta(days=1)).isoformat())
        r = c.get("/api/logs", headers=s)
        assert r.status_code == 401 and "trial" in r.json()["detail"]
        assert c.put("/api/owner/shops/2", json={"action": "extend", "days": 15}, headers=a).json()["days_left"] == 15
        assert c.get("/api/logs", headers=s).status_code == 200
        out = c.put("/api/owner/shops/2", json={"action": "plan", "plan": "Basic", "days": 365}, headers=a).json()
        assert out["status"] == "active" and out["plan"] == "Basic" and out["days_left"] == 365
        assert c.put("/api/owner/shops/1", json={"action": "pause"}, headers=a).status_code == 400

        # Sign-up can be closed
        c.put("/api/owner/signup", json={"open": False}, headers=a)
        assert c.get("/api/auth/signup").json()["open"] is False
        r = c.post("/api/auth/signup/start", json={"shop_name": "New", "owner_name": "A B", "mobile": "9000000002",
                                                    "email": "n@example.com", "password": "secret1"})
        assert r.status_code == 403


def test_forgot_password(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        shop = new_shop(c, sent)
        # Unknown login
        assert c.post("/api/auth/forgot/start", json={"login": "9999999999"}).status_code == 404
        r = c.post("/api/auth/forgot/start", json={"login": "98765 43210"})
        assert r.status_code == 200 and r.json()["to"].endswith("@example.com")
        code = code_of(sent)
        bad = "000000" if code != "000000" else "111111"
        assert c.post("/api/auth/forgot/verify", json={"login": "9876543210", "code": bad, "password": "newpass1"}).status_code == 400
        r = c.post("/api/auth/forgot/verify", json={"login": "9876543210", "code": code, "password": "newpass1"})
        assert r.status_code == 200 and r.json()["shop"]["id"] == 2
        # The old login is signed out; the new password works; the code can't be used again
        assert c.get("/api/auth/me", headers=H(shop["token"])).status_code == 401
        assert c.post("/api/auth/login", json={"username": "9876543210", "password": "newpass1"}).status_code == 200
        assert c.post("/api/auth/forgot/verify", json={"login": "9876543210", "code": code, "password": "x234567"}).status_code == 400
        # Shop 1 admin: the code goes to the alert email
        r = c.post("/api/auth/forgot/start", json={"login": "papa"})
        assert r.status_code == 200 and sent[-1][0] == "owner@example.com"
        # Staff without an email: ask the owner
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "p12345"}, headers=a)
        r = c.post("/api/auth/forgot/start", json={"login": "ravi"})
        assert r.status_code == 400 and "shop owner" in r.json()["detail"]


def test_restore_keeps_shops_apart(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "Nil", "category": "ethical"}, headers=a)
        zip1 = c.get("/api/backup/download", headers=a).content
        shop = new_shop(c, sent)
        s = H(shop["token"])
        # Shop 2 puts in another shop's backup: its owner can still log in, shop 1 is untouched
        r = c.post("/api/backup/restore", files={"file": ("b.zip", zip1, "application/zip")}, headers=s)
        assert r.status_code == 200, r.text
        r = c.post("/api/auth/login", json={"username": "9876543210", "password": "secret1"})
        assert r.status_code == 200 and r.json()["shop"]["id"] == 2
        assert [x["medicine_name"] for x in c.get("/api/logs", headers=a).json()] == ["Dolo 650"]
        assert (tmp_path / "shops" / "2" / "backups").is_dir()  # its safety copy went into its own folder
        assert c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["shop"]["id"] == 1


def test_stockbook_master(tmp_path, monkeypatch):
    """Stockbook Master: set up once by the owner's shop admin; from then on server settings and all shops
    are only in Master, and the owner's own shop is a normal shop."""
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        own = c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()
        a = H(own["token"])
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        shop = new_shop(c, sent)
        s = H(shop["token"])
        assert c.get("/api/master/setup").json() == {"exists": False}
        # Before Master: the owner's shop admin manages the server; other shops never
        assert c.get("/api/owner/shops", headers=a).status_code == 200
        assert c.get("/api/owner/shops", headers=s).status_code == 403
        assert "access" in c.get("/api/system/version", headers=a).json()
        assert "access" not in c.get("/api/system/version", headers=s).json()
        # Only the owner's shop admin can set it up, with a good password unlike the shop password
        r = c.post("/api/master/setup", json={"username": "boss", "password": "longpass1"}, headers=s)
        assert r.status_code == 403
        assert c.post("/api/master/setup", json={"username": "boss", "password": "short"}, headers=a).status_code == 400
        assert c.post("/api/master/setup", json={"username": "boss", "password": "pw1234xx"}, headers=a).status_code == 200
        assert c.get("/api/master/setup").json() == {"exists": True}
        assert c.post("/api/master/setup", json={"username": "boss2", "password": "longpass1"}, headers=a).status_code == 400

        # Master login
        assert c.post("/api/master/login", json={"username": "boss", "password": "wrong"}).status_code == 401
        m = c.post("/api/master/login", json={"username": "BOSS", "password": "pw1234xx"}).json()
        M = {"X-Master-Token": m["token"]}
        assert c.get("/api/master/me", headers=M).json()["role"] == "master"
        # A shop login is not a Master login, and a Master token is not a shop login
        assert c.get("/api/master/me", headers=a).status_code == 401
        assert c.get("/api/logs", headers={"Authorization": "Bearer " + m["token"]}).status_code == 401

        # The owner's shop is now a normal shop: no server settings, no other shops
        assert c.get("/api/auth/me", headers=a).json()["shop"]["owner"] is False
        assert c.get("/api/auth/me", headers=a).json()["shop"]["master"] is True
        for path in ("/api/owner/shops", "/api/system/storage", "/api/monitor"):
            assert c.get(path, headers=a).status_code == 403, path
            assert c.get(path, headers=s).status_code == 403, path
            assert c.get(path, headers=M).status_code == 200, path
        assert "access" not in c.get("/api/system/version", headers=a).json()
        v = c.get("/api/system/version", headers=M).json()
        assert "access" in v and "auto_update" in v
        assert c.put("/api/monitor/settings", json={"alert_email": "owner@example.com"}, headers=a).status_code == 403

        # Master sees and runs every shop
        listed = c.get("/api/owner/shops", headers=M).json()
        assert {x["id"] for x in listed["shops"]} == {1, 2}
        assert c.put("/api/owner/shops/2", json={"action": "pause"}, headers=M).status_code == 200
        assert c.get("/api/logs", headers=s).status_code == 401  # paused
        r = c.get("/api/master/shops/2/backup", headers=M)  # still backed up while paused
        assert r.status_code == 200 and r.content[:2] == b"PK"
        assert c.get("/api/master/shops/2/backup", headers=a).status_code == 401
        assert c.put("/api/owner/shops/2", json={"action": "resume"}, headers=M).status_code == 200
        # The photo-reading key is managed from Master (shop 1's settings)
        assert c.get("/api/notebook/settings", headers=M).status_code == 200

        # New Master password signs out the old Master token
        assert c.put("/api/master/password", json={"old_password": "nope", "new_password": "newlong12"}, headers=M).status_code == 400
        r = c.put("/api/master/password", json={"old_password": "pw1234xx", "new_password": "newlong12"}, headers=M)
        assert r.status_code == 200
        assert c.get("/api/master/me", headers=M).status_code == 401
        M = {"X-Master-Token": r.json()["token"]}
        assert c.get("/api/master/me", headers=M).status_code == 200
        # Forgotten Master password: a code to the health-alert email
        r = c.post("/api/master/forgot/start")
        assert r.status_code == 200 and sent[-1][0] == "owner@example.com" and "Master" in sent[-1][1]
        assert c.post("/api/master/forgot/verify", json={"code": "000000", "password": "another12"}).status_code == 400
        r = c.post("/api/master/forgot/verify", json={"code": code_of(sent), "password": "another12"})
        assert r.status_code == 200
        assert c.post("/api/master/login", json={"username": "boss", "password": "another12"}).status_code == 200


def test_master_delete_shop(tmp_path, monkeypatch):
    """Master deletes a shop: logins stop, data kept 30 days (restore), then removed for good."""
    server, sent = setup(tmp_path, monkeypatch)
    shops = server.shops
    with TestClient(server.app) as c:
        own = c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()
        a = H(own["token"])
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        shop = new_shop(c, sent)
        s = H(shop["token"])
        sid = shop["user"]["shop"]["id"] if "user" in shop else c.get("/api/auth/me", headers=s).json()["shop"]["id"]
        assert c.post("/api/master/setup", json={"username": "boss", "password": "pw1234xx"}, headers=a).status_code == 200
        M = {"X-Master-Token": c.post("/api/master/login", json={"username": "boss", "password": "pw1234xx"}).json()["token"]}
        body = {"name": "Sharma Medical", "password": "pw1234xx"}
        # Only Master, never the owner's own shop, the right name and the right password
        assert c.post(f"/api/master/shops/{sid}/delete", json=body, headers=a).status_code == 401
        assert c.post(f"/api/master/shops/{shops.MAIN}/delete", json=body, headers=M).status_code == 400
        assert c.post(f"/api/master/shops/{sid}/delete", json={**body, "name": "Sharma"}, headers=M).status_code == 400
        assert c.post(f"/api/master/shops/{sid}/delete", json={**body, "password": "nope"}, headers=M).status_code == 400
        assert c.get("/api/logs", headers=s).status_code == 200
        r = c.post(f"/api/master/shops/{sid}/delete", json={**body, "name": " sharma  medical "}, headers=M)
        assert r.status_code == 200, r.text
        # Logins stop at once; the shop shows as deleted; its data is still there
        assert c.get("/api/logs", headers=s).status_code in (401, 403)
        login = c.post("/api/auth/login", json={"username": "9876543210", "password": "secret1"})
        assert login.status_code in (401, 403)
        row = next(x for x in c.get("/api/owner/shops", headers=M).json()["shops"] if x["id"] == sid)
        assert row["deleted_at"] and row["delete_days_left"] == 30
        assert sid not in shops.all_ids() and shops.folder(sid).is_dir()
        assert c.put(f"/api/owner/shops/{sid}", json={"action": "pause"}, headers=M).status_code == 400
        assert c.get(f"/api/master/shops/{sid}/backup", headers=M).status_code == 200
        # Restore brings it back
        assert c.post(f"/api/master/shops/{sid}/restore", headers=M).status_code == 200
        assert c.post("/api/auth/login", json={"username": "9876543210", "password": "secret1"}).status_code == 200
        # Remove for good: only once deleted, with the password
        assert c.post(f"/api/master/shops/{sid}/delete-forever", json=body, headers=M).status_code == 400
        assert c.post(f"/api/master/shops/{sid}/delete", json=body, headers=M).status_code == 200
        assert c.post(f"/api/master/shops/{sid}/delete-forever", json={"password": "nope"}, headers=M).status_code == 400
        assert c.post(f"/api/master/shops/{sid}/delete-forever", json={"password": "pw1234xx"}, headers=M).status_code == 200
        assert shops.get(sid, fresh=True) is None and not shops.folder(sid).is_dir()
        assert shops.find_login("9876543210") is None
        # Old deleted shops are removed by themselves after 30 days
        other = new_shop(c, sent, name="Old Shop", mobile="91111 22222", email="old@example.com")
        oid = c.get("/api/auth/me", headers=H(other["token"])).json()["shop"]["id"]
        shops.delete(oid)
        assert shops.purge_old_deleted() == []
        with shops.accounts() as conn:
            conn.execute("UPDATE shops SET deleted_at = '2020-01-01T00:00:00+00:00' WHERE id = ?", (oid,))
        assert shops.purge_old_deleted() == [oid]
        assert shops.get(oid, fresh=True) is None
