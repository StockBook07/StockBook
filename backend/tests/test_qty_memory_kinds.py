from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


def test_each_qty_box_has_its_own_memory(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        c.post("/api/returns", json={"medicine_name": "X", "quantity": "1pc×50g"}, headers=e)
        c.post("/api/returns/pool", json={"medicine_name": "Y", "quantity": "1 strip", "mrp": "5"}, headers=e)
        log = c.post("/api/logs", json={"medicine_name": "Z", "quantity": "Nil", "category": "ethical"}, headers=e).json()
        c.post("/api/logs", json={"medicine_name": "W", "quantity": "1 strip", "category": "ethical"}, headers=e)
        c.put(f"/api/logs/{log['id']}", json={"order_qty": "10 strips"}, headers=a)
        mem = lambda kind: c.get("/api/quantities", params={"kind": kind}, headers=e).json()
        assert mem("return") == ["1 strip", "1pc×50g"] or set(mem("return")) == {"1 strip", "1pc×50g"}
        assert set(mem("left")) == {"Nil", "1 strip"}
        assert mem("order") == ["10 strips"]
        # × removes a suggestion from that box only
        assert c.post("/api/quantities/hide", json={"kind": "left", "quantity": "1 strip"}, headers=e).json() == {"ok": True}
        assert mem("left") == ["Nil"]
        assert "1 strip" in mem("return")
        # typed again later: it comes back
        c.post("/api/logs", json={"medicine_name": "V", "quantity": "1 strip", "category": "ethical"}, headers=e)
        assert "1 strip" in mem("left")
        assert c.post("/api/quantities/hide", json={"kind": "bad", "quantity": "x"}, headers=e).status_code == 400
