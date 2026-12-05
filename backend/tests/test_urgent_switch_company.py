from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


def test_urgent_can_be_turned_off(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        assert c.get("/api/features", headers=e).json() == {"urgent": True}
        assert c.put("/api/features", json={"urgent": False}, headers=e).status_code == 403
        assert c.put("/api/features", json={"urgent": False}, headers=a).json() == {"urgent": False}
        assert c.get("/api/features", headers=e).json() == {"urgent": False}
        log = c.post("/api/logs", json={"medicine_name": "X", "quantity": "1", "category": "ethical", "urgent": True}, headers=e).json()
        assert not log["urgent"]
        assert c.put(f"/api/logs/{log['id']}/urgent", json={"urgent": True}, headers=e).status_code == 400
        c.put("/api/features", json={"urgent": True}, headers=a)
        assert c.put(f"/api/logs/{log['id']}/urgent", json={"urgent": True}, headers=e).status_code == 200


def test_company_typed_with_item(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        med = c.post("/api/medicines", json={"name": "HERPERAX OINT 10 GM"}, headers=a).json()
        log = c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": med["name"], "quantity": "1",
                                       "company": " Micro  Labs ", "category": "ethical"}, headers=e).json()
        assert log["company"] == "Micro Labs"
        assert next(l for l in c.get("/api/logs", headers=a).json() if l["id"] == log["id"])["company"] == "Micro Labs"
        # remembered for the medicine (it had none), so it's filled in next time
        found = c.get("/api/medicines/suggest", params={"q": "herperax"}, headers=e).json()
        assert found[0]["company"] == "Micro Labs"
        # a new item keeps the typed company too
        new = c.post("/api/logs", json={"medicine_name": "NEW ITEM", "quantity": "2", "company": "Cipla", "category": "ethical"}, headers=e).json()
        assert new["company"] == "Cipla"
