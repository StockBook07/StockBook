import sqlite3
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def _desk_login(c, a):
    assert c.post("/api/users", json={"username": "counter", "name": "Counter", "password": "desk99", "role": "desk"}, headers=a).status_code == 200
    r = c.post("/api/auth/login", json={"username": "counter", "password": "desk99"}).json()
    assert r["role"] == "desk"
    return {"Authorization": "Bearer " + r["token"]}


def test_desk_login(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        ram = c.post("/api/suppliers", json={"name": "Ramesh Pharma"}, headers=a).json()["id"]
        gup = c.post("/api/suppliers", json={"name": "Gupta Medicos"}, headers=a).json()["id"]
        kis = c.post("/api/suppliers", json={"name": "Kishoram"}, headers=a).json()["id"]
        med = c.post("/api/medicines", json={"name": "Dolo 650", "default_supplier_id": kis}, headers=a).json()
        dolo = c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": "Dolo 650", "quantity": "1", "order_qty": "10 strips", "category": "ethical"}, headers=e).json()["id"]
        pan = c.post("/api/logs", json={"medicine_name": "Pan 40", "quantity": "Nil", "category": "generic"}, headers=e).json()["id"]
        k = _desk_login(c, a)
        c.cookies.clear()

        # The Desk login opens nothing else in Stockbook
        for path in ("/api/logs", "/api/suppliers", "/api/medicines", "/api/users", "/api/changes", "/api/features", "/api/desk/setup"):
            assert c.get(path, headers=k).status_code == 403, path
        assert c.post("/api/logs", json={"medicine_name": "X", "quantity": "1", "category": "generic"}, headers=k).status_code == 403
        assert c.delete(f"/api/logs/{dolo}", headers=k).status_code == 403
        assert c.get("/api/auth/me", headers=k).json()["role"] == "desk"
        # …and employees can't use the Desk
        assert c.get("/api/desk/suppliers", headers=e).status_code == 403

        # Visiting suppliers come first (the admin picks them in Settings)
        c.post("/api/desk/visiting", json={"supplier_id": ram}, headers=a)
        s = c.get("/api/desk/suppliers", headers=k).json()
        assert s["visiting"] == [{"id": ram, "name": "Ramesh Pharma"}] and len(s["all"]) == 3

        # A supplier's page: today's items still to order, nothing about suppliers
        lst = c.get("/api/desk/items", params={"supplier_id": ram}, headers=k).json()
        assert lst["name"] == "Ramesh Pharma" and [x["name"] for x in lst["items"]] == ["Dolo 650", "Pan 40"]
        assert set(lst["items"][0]) == {"id", "name", "form", "company", "required", "mine"} and lst["items"][0]["required"] == "10 strips"
        assert "Kishoram" not in str(lst)

        # Ramesh ticks Dolo; Gupta's page doesn't show Ramesh's tick
        c.put("/api/desk/offer", json={"supplier_id": ram, "log_id": dolo, "on": True}, headers=k)
        assert [x["mine"] for x in c.get("/api/desk/items", params={"supplier_id": ram}, headers=k).json()["items"]] == [True, False]
        assert [x["mine"] for x in c.get("/api/desk/items", params={"supplier_id": gup}, headers=k).json()["items"]] == [False, False]
        board = {l["id"]: l for l in c.get("/api/logs", headers=a).json()}
        assert board[dolo]["offers"] == [{"id": ram, "name": "Ramesh Pharma"}] and board[pan]["offers"] == []
        assert all("offers" not in l for l in c.get("/api/logs", headers=e).json())
        c.put("/api/desk/offer", json={"supplier_id": ram, "log_id": dolo, "on": False}, headers=k)
        assert {l["id"]: l for l in c.get("/api/logs", headers=a).json()}[dolo]["offers"] == []

        # Ordered items leave the list
        c.put(f"/api/logs/{dolo}/order", json={"supplier_id": kis}, headers=a)
        assert [x["name"] for x in c.get("/api/desk/items", params={"supplier_id": ram}, headers=k).json()["items"]] == ["Pan 40"]

        # Unlock needs the Desk account's own password
        assert c.post("/api/desk/unlock", json={"password": "nope"}, headers=k).status_code == 403
        assert c.post("/api/desk/unlock", json={"password": "desk99"}, headers=k).json() == {"ok": True}

        c.delete(f"/api/desk/visiting/{ram}", headers=a)
        assert c.get("/api/desk/suppliers", headers=k).json()["visiting"] == []


def test_old_database_gets_the_desk_role(tmp_path, monkeypatch):
    # A shop database from before the Desk login: users may only be admin or employee
    db = sqlite3.connect(str(tmp_path / "stockbook.db"))
    db.execute("""CREATE TABLE users (id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, name TEXT NOT NULL,
                  role TEXT NOT NULL CHECK (role IN ('admin', 'employee')), password_hash TEXT NOT NULL, created_at TEXT NOT NULL)""")
    db.commit()
    db.close()
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)  # the admin made at start, and the employees, still log in
        assert {u["username"] for u in c.get("/api/users", headers=a).json()} == {"papa", "ravi", "mohan"}
        _desk_login(c, a)
