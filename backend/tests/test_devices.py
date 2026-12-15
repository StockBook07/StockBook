"""Logged-in devices: each login is listed with its phone / computer; the shop admin or Stockbook Master
can log one out, log a person out everywhere, give a new password, and block a device."""
import sys
from pathlib import Path

import jwt
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_multishop import H, new_shop, setup  # noqa: E402

PHONE = {"User-Agent": "Mozilla/5.0 (Linux; Android 13; K) AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/120.0 Mobile Safari/537.36 StockbookApp/1.4", "X-Device-Id": "phone-111",
         "X-Device-Model": "SM-A515F"}
LAPTOP = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0 Safari/537.36", "X-Device-Id": "laptop-222"}


def login(c, username, password, device):
    r = c.post("/api/auth/login", json={"username": username, "password": password}, headers=device)
    return r


def A(token, device):
    return {**H(token), **device}


def test_devices(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        own = login(c, "papa", "pw1234", LAPTOP).json()
        a = A(own["token"], LAPTOP)
        assert jwt.decode(own["token"], options={"verify_signature": False})["sid"]
        c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "p12345"}, headers=a)
        ravi = login(c, "ravi", "p12345", PHONE).json()
        r1 = A(ravi["token"], PHONE)
        assert c.get("/api/logs", headers=r1).status_code == 200

        # The admin sees who is logged in where
        view = c.get("/api/devices", headers=a).json()
        users = {u["username"]: u for u in view["users"]}
        assert [d["label"] for d in users["ravi"]["devices"]] == ["Android phone (SM-A515F) · Stockbook app"]
        assert users["papa"]["devices"][0]["label"] == "Windows computer · Chrome"
        assert users["papa"]["devices"][0]["this"] is True
        assert view["blocked"] == []
        assert c.get("/api/devices", headers=r1).status_code == 403  # staff can't

        # Log Ravi's phone out: that key stops working; he can log in again
        sid = users["ravi"]["devices"][0]["id"]
        assert c.post(f"/api/devices/{users['papa']['devices'][0]['id']}/logout", headers=a).status_code == 400
        assert c.post(f"/api/devices/{sid}/logout", headers=a).status_code == 200
        assert c.get("/api/logs", headers=r1).status_code == 401
        ravi = login(c, "ravi", "p12345", PHONE).json()
        r1 = A(ravi["token"], PHONE)
        assert c.get("/api/logs", headers=r1).status_code == 200
        # A second login on the same phone replaces the first (one row per device)
        again = login(c, "ravi", "p12345", PHONE).json()
        assert c.get("/api/logs", headers=r1).status_code == 401
        r1 = A(again["token"], PHONE)
        view = c.get("/api/devices", headers=a).json()
        assert len({u["username"]: u for u in view["users"]}["ravi"]["devices"]) == 1

        # Block the phone: logged out, and it can't log in again (another device can)
        sid = {u["username"]: u for u in view["users"]}["ravi"]["devices"][0]["id"]
        assert c.post(f"/api/devices/{sid}/block", headers=a).json() == {"ok": True, "blocked": True}
        assert c.get("/api/logs", headers=r1).status_code == 401
        r = login(c, "ravi", "p12345", PHONE)
        assert r.status_code == 403 and "blocked" in r.json()["detail"]
        assert login(c, "ravi", "p12345", LAPTOP).status_code == 200
        view = c.get("/api/devices", headers=a).json()
        assert [b["device_id"] for b in view["blocked"]] == ["phone-111"]
        assert view["blocked"][0]["user_name"] == "Ravi"
        assert c.post("/api/devices/unblock", json={"device_id": "phone-111"}, headers=a).status_code == 200
        ravi = login(c, "ravi", "p12345", PHONE).json()
        r1 = A(ravi["token"], PHONE)

        # Log Ravi out everywhere
        assert c.post(f"/api/users/{ravi['id']}/logout-all", headers=a).status_code == 200
        assert c.get("/api/logs", headers=r1).status_code == 401
        assert {u["username"]: u for u in c.get("/api/devices", headers=a).json()["users"]}["ravi"]["devices"] == []
        # Yourself everywhere: this device stays logged in (with a new key)
        me = c.post(f"/api/users/{own['id']}/logout-all", headers=a).json()
        assert c.get("/api/logs", headers=a).status_code == 401
        a = A(me["token"], LAPTOP)
        assert c.get("/api/logs", headers=a).status_code == 200

        # A login from before this version (no device in its key) gets its own login on /auth/me
        old = server.create_access_token(own["id"], "admin", 1)
        r = c.get("/api/auth/me", headers=A(old, PHONE)).json()
        assert r["token"] and jwt.decode(r["token"], options={"verify_signature": False})["sid"]
        assert c.get("/api/auth/me", headers=A(r["token"], PHONE)).json().get("token") is None
        # Log out ends this device's login
        assert c.post("/api/auth/logout", headers=A(r["token"], PHONE)).status_code == 200
        assert c.get("/api/logs", headers=A(r["token"], PHONE)).status_code == 401

        # Stockbook Master: every shop's devices, log out, new password, block
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        new_shop(c, sent)  # made on a device that sent no details: "Device · Browser"
        shop = login(c, "9876543210", "secret1", PHONE).json()
        s = A(shop["token"], PHONE)
        assert c.post("/api/master/setup", json={"username": "boss", "password": "pw1234xx"}, headers=a).status_code == 200
        M = {"X-Master-Token": c.post("/api/master/login", json={"username": "boss", "password": "pw1234xx"}).json()["token"]}
        sid2 = shop["shop"]["id"]
        assert c.get(f"/api/master/shops/{sid2}/devices", headers=a).status_code == 401
        view = c.get(f"/api/master/shops/{sid2}/devices", headers=M).json()
        dev = view["users"][0]["devices"]
        assert sorted(d["label"] for d in dev) == ["Android phone (SM-A515F) · Stockbook app", "Device · Browser"]
        # Another shop's login id can't be touched from this shop
        main_view = c.get("/api/master/shops/1/devices", headers=M).json()
        papa_dev = {u["username"]: u for u in main_view["users"]}["papa"]["devices"][0]["id"]
        assert c.post(f"/api/master/shops/{sid2}/devices/{papa_dev}/logout", headers=M).status_code == 404
        assert c.post(f"/api/devices/{dev[0]['id']}/logout", headers=a).status_code == 404

        # New password: logged out everywhere; the new password works
        uid = view["users"][0]["id"]
        assert c.post(f"/api/master/shops/{sid2}/users/{uid}/password", json={"password": "ab"}, headers=M).status_code == 400
        assert c.post(f"/api/master/shops/{sid2}/users/{uid}/password", json={"password": "newpass9"}, headers=M).status_code == 200
        assert c.get("/api/logs", headers=s).status_code == 401
        assert login(c, "9876543210", "secret1", PHONE).status_code == 401
        shop = login(c, "9876543210", "newpass9", PHONE).json()
        s = A(shop["token"], PHONE)
        # Master blocks that phone for this shop only
        dev = c.get(f"/api/master/shops/{sid2}/devices", headers=M).json()["users"][0]["devices"]
        assert len(dev) == 1
        assert c.post(f"/api/master/shops/{sid2}/devices/{dev[0]['id']}/block", headers=M).status_code == 200
        assert c.get("/api/logs", headers=s).status_code == 401
        assert login(c, "9876543210", "newpass9", PHONE).status_code == 403
        assert login(c, "ravi", "p12345", PHONE).status_code == 200  # the phone still works for shop 1
        assert c.post(f"/api/master/shops/{sid2}/devices/unblock", json={"device_id": "phone-111"}, headers=M).status_code == 200
        shop = login(c, "9876543210", "newpass9", PHONE).json()
        # Log out everywhere from Master
        assert c.post(f"/api/master/shops/{sid2}/users/{uid}/logout-all", headers=M).status_code == 200
        assert c.get("/api/logs", headers=A(shop["token"], PHONE)).status_code == 401
        # Removing the shop for good forgets its devices
        c.post(f"/api/master/shops/{sid2}/delete", json={"password": "pw1234xx", "name": "Sharma Medical"}, headers=M)
        assert c.post(f"/api/master/shops/{sid2}/delete-forever", json={"password": "pw1234xx"}, headers=M).status_code == 200
        with server.shops.accounts() as conn:
            assert conn.execute("SELECT COUNT(*) FROM sessions WHERE shop_id = ?", (sid2,)).fetchone()[0] == 0


def test_device_labels():
    import devices
    assert devices.label_of("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
                            "Version/17.0 Mobile/15E148 Safari/604.1") == "iPhone · Safari"
    assert devices.label_of("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Firefox/120.0") == "Mac · Firefox"
    assert devices.label_of("Mozilla/5.0 (Windows NT 10.0) Chrome/120.0 Safari/537.36 Edg/120.0") == "Windows computer · Edge"
    assert devices.label_of("") == "Device · Browser"
    assert devices.label_of("Mozilla/5.0 (Linux; Android 10; K) Chrome/120.0 Mobile Safari/537.36", "K") == "Android phone · Chrome"
