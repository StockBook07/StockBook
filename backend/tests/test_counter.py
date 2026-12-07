import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_supplier_screen(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        ram = c.post("/api/suppliers", json={"name": "Ramesh Pharma"}, headers=a).json()["id"]
        gup = c.post("/api/suppliers", json={"name": "Gupta Medicos"}, headers=a).json()["id"]
        kis = c.post("/api/suppliers", json={"name": "Kishoram"}, headers=a).json()["id"]
        med = c.post("/api/medicines", json={"name": "Dolo 650", "default_supplier_id": kis}, headers=a).json()
        dolo = c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": "Dolo 650", "quantity": "1", "order_qty": "10 strips", "category": "ethical"}, headers=e).json()["id"]
        pan = c.post("/api/logs", json={"medicine_name": "Pan 40", "quantity": "Nil", "category": "generic"}, headers=e).json()["id"]

        # Admin: visiting suppliers get a PIN; employees can't see or change this
        assert c.get("/api/counter/setup", headers=e).status_code == 403
        c.post("/api/counter/suppliers", json={"supplier_id": ram}, headers=a)
        pins = {x["name"]: x["pin"] for x in c.post("/api/counter/suppliers", json={"supplier_id": gup}, headers=a).json()["suppliers"]}
        assert len(pins["Ramesh Pharma"]) == 4 and pins["Ramesh Pharma"] != pins["Gupta Medicos"]

        # The tablet becomes the supplier screen; its key opens nothing else
        assert c.post("/api/counter/device", headers=e).status_code == 403
        tok = c.post("/api/counter/device", headers=a).json()["token"]
        c.cookies.clear()
        k = {"X-Counter-Token": tok}
        assert c.get("/api/counter/check", headers=k).status_code == 200
        assert c.get("/api/counter/check").status_code == 401
        assert c.get("/api/logs", headers={"Authorization": "Bearer " + tok}).status_code == 401
        assert c.get("/api/counter/setup", headers={"Authorization": "Bearer " + tok}).status_code == 401

        # Wrong PIN: nothing; right PIN: the list without any supplier info
        assert c.get("/api/counter/items", headers={**k, "X-Counter-Pin": "0000"}).status_code == 403
        rk = {**k, "X-Counter-Pin": pins["Ramesh Pharma"]}
        gk = {**k, "X-Counter-Pin": pins["Gupta Medicos"]}
        assert c.post("/api/counter/open", headers=rk).json() == {"name": "Ramesh Pharma"}
        lst = c.get("/api/counter/items", headers=rk).json()
        assert [x["name"] for x in lst["items"]] == ["Dolo 650", "Pan 40"]
        assert set(lst["items"][0]) == {"id", "name", "company", "required", "mine"} and lst["items"][0]["required"] == "10 strips"
        assert "Kishoram" not in str(lst)

        # Ramesh ticks Dolo; Gupta doesn't see Ramesh's tick
        assert c.put("/api/counter/offer", json={"log_id": dolo, "on": True}, headers=rk).json()["mine"]
        assert [x["mine"] for x in c.get("/api/counter/items", headers=rk).json()["items"]] == [True, False]
        assert [x["mine"] for x in c.get("/api/counter/items", headers=gk).json()["items"]] == [False, False]
        # The admin sees it on the board; employees never do
        board = {l["id"]: l for l in c.get("/api/logs", headers=a).json()}
        assert board[dolo]["offers"] == [{"id": ram, "name": "Ramesh Pharma"}] and board[pan]["offers"] == []
        assert all("offers" not in l for l in c.get("/api/logs", headers=e).json())
        # Untick
        c.put("/api/counter/offer", json={"log_id": dolo, "on": False}, headers=rk)
        assert {l["id"]: l for l in c.get("/api/logs", headers=a).json()}[dolo]["offers"] == []

        # Ordered items leave the supplier screen
        c.put(f"/api/logs/{dolo}/order", json={"supplier_id": kis}, headers=a)
        assert [x["name"] for x in c.get("/api/counter/items", headers=rk).json()["items"]] == ["Pan 40"]

        # A removed supplier's PIN stops working; a new PIN replaces the old one
        c.delete(f"/api/counter/suppliers/{gup}", headers=a)
        assert c.get("/api/counter/items", headers=gk).status_code == 403
        new = c.post(f"/api/counter/suppliers/{ram}/new-pin", headers=a).json()["suppliers"][0]["pin"]
        assert new != pins["Ramesh Pharma"]
        assert c.get("/api/counter/items", headers={**k, "X-Counter-Pin": new}).status_code == 200

        # Switch off every supplier screen
        c.post("/api/counter/lock-all", headers=a)
        assert c.get("/api/counter/check", headers=k).status_code == 401


def test_supplier_screen_wrong_pins_lock(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import counter
    counter._wrong.clear()
    with TestClient(server.app) as c:
        a, _e, _m = logins(c)
        tok = c.post("/api/counter/device", headers=a).json()["token"]
        k = {"X-Counter-Token": tok}
        for _ in range(counter.WRONG_PIN_LIMIT):
            assert c.post("/api/counter/open", headers={**k, "X-Counter-Pin": "1234"}).status_code == 403
        assert c.post("/api/counter/open", headers={**k, "X-Counter-Pin": "1234"}).status_code == 429
    counter._wrong.clear()
