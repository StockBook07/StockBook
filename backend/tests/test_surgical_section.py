from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


def test_surgical_section(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        r = c.post("/api/logs", json={"medicine_name": "BANDAGE 10CM", "quantity": "5", "category": "Surgicals"}, headers=e)
        assert r.status_code == 200 and r.json()["category"] == "surgical"
        sid = c.post("/api/suppliers", json={"name": "SHARMA SURGICALS", "deals_in": ["surgical"]}, headers=a).json()["id"]
        assert next(s for s in c.get("/api/suppliers", headers=a).json() if s["id"] == sid)["deals_in"] == ["surgical"]


def test_surgical_suppliers_seeded_once(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        s1 = c.post("/api/suppliers", json={"name": "KAPOOR SURGICAL HOUSE", "deals_in": ["ethical"]}, headers=a).json()["id"]
        s2 = c.post("/api/suppliers", json={"name": "CITY SURGICALS", "deals_in": ["generic"]}, headers=a).json()["id"]
        s3 = c.post("/api/suppliers", json={"name": "HPT", "deals_in": ["ethical"]}, headers=a).json()["id"]
    with server.open_db() as conn:
        conn.execute("DELETE FROM settings WHERE key = 'deals_seed_surgical_v1'")
        server._seed_surgical_once(conn)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        deals = {s["id"]: s["deals_in"] for s in c.get("/api/suppliers", headers=a).json()}
        assert deals[s1] == ["surgical"] and deals[s2] == ["generic", "surgical"] and deals[s3] == ["ethical"]


def test_milk_and_cereals_section(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    assert [server._category(x) for x in ("Powder Milk & Cereals", "Milk & Cereals", "cereals", "Powder milk", "milk")] == ["milk"] * 5
    assert server.section_label("milk") == "Milk & Cereals"
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        r = c.post("/api/logs", json={"medicine_name": "LACTOGEN 1", "quantity": "2", "category": "Milk & Cereals"}, headers=e)
        assert r.status_code == 200 and r.json()["category"] == "milk"
        sid = c.post("/api/suppliers", json={"name": "NESTLE DISTRIBUTOR", "deals_in": ["milk"]}, headers=a).json()["id"]
        assert next(s for s in c.get("/api/suppliers", headers=a).json() if s["id"] == sid)["deals_in"] == ["milk"]
