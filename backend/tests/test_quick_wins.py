from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


def test_already_on_todays_list_is_found(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        assert c.get("/api/logs/same", params={"medicine_name": "DOLO 650"}, headers=e).json() == []
        c.post("/api/logs", json={"medicine_name": "DOLO 650", "quantity": "2", "category": "ethical"}, headers=e)
        same = c.get("/api/logs/same", params={"medicine_name": "dolo  650"}, headers=m).json()  # capitals / spaces don't matter
        assert len(same) == 1 and same[0]["quantity"] == "2" and same[0]["added_by_name"] == "Ravi" and same[0]["mine"] is False
        assert c.get("/api/logs/same", params={"medicine_name": "DOLO 650"}, headers=e).json()[0]["mine"] is True
        assert c.get("/api/logs/same", params={"medicine_name": "DOLO 500"}, headers=e).json() == []


def test_undo_right_after_a_delete(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        lid = c.post("/api/logs", json={"medicine_name": "PAN 40", "quantity": "1", "category": "ethical"}, headers=e).json()["id"]
        token = c.delete(f"/api/logs/{lid}", headers=e).json()["quick_undo"]
        assert token
        assert c.post(f"/api/undo/quick/{token}", headers=m).status_code == 404  # only whoever deleted it
        assert c.post(f"/api/undo/quick/{token}", headers=e).status_code == 200
        assert any(x["id"] == lid for x in c.get("/api/logs", headers=e).json())  # back on the list
        assert c.post(f"/api/undo/quick/{token}", headers=e).status_code == 404  # only once

        pid = c.post("/api/returns/pool", json={"medicine_name": "LIV 52", "quantity": "1"}, headers=e).json()["id"]
        r = c.post("/api/returns/pool/delete", json={"ids": [pid], "seen": {pid: {"quantity": "1", "mrp": ""}}}, headers=e).json()
        assert r["deleted"] == 1 and r["quick_undo"]
        assert c.post(f"/api/undo/quick/{r['quick_undo']}", headers=e).status_code == 200
        assert any(x["id"] == pid for x in c.get("/api/returns/pool", headers=a).json())
