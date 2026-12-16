"""Security records: the shop's Activity keeps logins / passwords / keys (they can't be deleted from the app),
Stockbook Master records its own big steps, and Master's security checklist is there. No secrets in any of it."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_multishop import H, new_shop, setup  # noqa: E402


def test_security_records_cant_be_deleted_from_activity(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "ravi-pass-1"}, headers=a)
        c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical"}, headers=a)
        items = c.get("/api/activity", headers=a).json()
        items = items.get("items", items) if isinstance(items, dict) else items
        sec = [x["id"] for x in items if x["action"] == "Added user"]
        plain = [x["id"] for x in items if x["action"] == "Noted item"]
        assert sec and plain
        r = c.post("/api/activity/delete", json={"ids": sec + plain}, headers=a).json()
        assert r["deleted"] == len(plain) and r["kept"] == sec
        left = c.get("/api/activity", headers=a).json()
        left = left.get("items", left) if isinstance(left, dict) else left
        assert {x["id"] for x in left} >= set(sec)
        # No password ever in Activity
        assert "ravi-pass-1" not in c.get("/api/activity", headers=a).text


def test_master_records_its_steps_and_shows_a_checklist(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        sid2 = new_shop(c, sent)["shop"]["id"]
        c.cookies.clear()
        mt = {"X-Master-Token": c.post("/api/master/setup", json={"username": "boss", "password": "boss-pass-1"},
                                       headers=a).json()["token"]}
        assert c.get(f"/api/master/shops/{sid2}/backup", headers=mt).status_code == 200
        r = c.get(f"/api/master/shops/{sid2}/devices", headers=mt)
        assert r.status_code == 200, r.text
        users = r.json()["users"]
        uid = users[0]["id"]
        assert c.post(f"/api/master/shops/{sid2}/users/{uid}/password", json={"password": "newpass9"},
                      headers=mt).status_code == 200
        assert c.post(f"/api/master/shops/{sid2}/users/{uid}/logout-all", headers=mt).status_code == 200
        assert c.put(f"/api/owner/shops/{sid2}", json={"action": "pause"}, headers=mt).status_code == 200
        st = c.get("/api/master/security", headers=mt).json()
        actions = [x["action"] for x in c.get("/api/master/activity", headers=mt).json()["items"]]
        for want in ("Changed a shop", "Downloaded a shop's backup", "Set a shop login's password",
                     "Logged a shop login out everywhere"):
            assert want in actions, (want, actions)
        assert "newpass9" not in c.get("/api/master/activity", headers=mt).text
        texts = [x["text"] for x in st["checks"]]
        assert any("2-step" in t for t in texts) and any("backup" in t for t in texts)
        assert st["checks"][0]["ok"] is False  # 2-step not on yet: shown as a to-do


def test_daily_shows_the_shop_name_only_to_its_own_logins(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        c.put("/api/daily", json={"shop_name": "Shree Medical"}, headers=a)
        assert c.get("/api/daily", headers=a).json()["shop_name"] == "Shree Medical"
        c.cookies.clear()
        assert c.get("/api/daily").json()["shop_name"] == ""
        assert c.get("/api/daily", headers={"X-Stockbook-Key": "1.x"}).json()["shop_name"] == ""
