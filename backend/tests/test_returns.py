"""Item Return List: employees and admin note items to give back, grouped by supplier."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_return_list(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        hpt = c.post("/api/suppliers", json={"name": "HIND PHARMACEUTICAL TRADERS"}, headers=a).json()["id"]
        med = c.post("/api/medicines", json={"name": "ARIP MT 2", "default_supplier_id": hpt}, headers=a).json()
        assert [s["name"] for s in c.get("/api/returns/suppliers", headers=e).json()] == ["HIND PHARMACEUTICAL TRADERS"]

        # Empty supplier = the medicine's usual supplier; MRP is tidied
        r1 = c.post("/api/returns", json={"medicine_id": med["id"], "medicine_name": "ARIP MT 2", "quantity": "2*15", "mrp": "120"}, headers=e).json()
        assert r1["supplier_name"] == "HIND PHARMACEUTICAL TRADERS" and r1["mrp"] == "120.00" and r1["quantity"] == "2*15"
        # Typed supplier: matched case-insensitively, or kept as typed
        r2 = c.post("/api/returns", json={"supplier_name": "hind pharmaceutical traders", "medicine_name": "Lumigan 0.01 (E/D)", "quantity": "2pc", "mrp": "₹745.08"}, headers=a).json()
        assert r2["supplier_id"] == hpt and r2["mrp"] == "745.08"
        r3 = c.post("/api/returns", json={"supplier_name": "new party", "medicine_name": "X", "quantity": "1"}, headers=e).json()
        assert r3["supplier_id"] is None and r3["supplier_name"] == "NEW PARTY"
        assert len(c.get("/api/returns", headers=m).json()) == 3  # everyone sees the list

        # Edit / delete: anyone in the team, also items someone else added
        assert c.put(f"/api/returns/{r1['id']}", json={"mrp": "121"}, headers=m).json()["mrp"] == "121.00"
        assert c.put(f"/api/returns/{r1['id']}", json={"quantity": "3*15"}, headers=e).json()["quantity"] == "3*15"
        assert c.delete(f"/api/returns/{r3['id']}", headers=a).json()["ok"]
        assert len(c.get("/api/returns", headers=a).json()) == 2
        c.post("/api/returns/status", json={"ids": [r3["id"]], "status": "pending"}, headers=e)  # undo delete
        assert len(c.get("/api/returns", headers=a).json()) == 3

        # Given back to the party: moves to Returned; can be put back
        assert c.post("/api/returns/status", json={"ids": [r1["id"], r2["id"]], "status": "returned"}, headers=e).json()["updated"] == 2
        assert [x["id"] for x in c.get("/api/returns", headers=a).json()] == [r3["id"]]
        assert {x["id"] for x in c.get("/api/returns", params={"status": "returned"}, headers=e).json()} == {r1["id"], r2["id"]}
        c.post("/api/returns/status", json={"ids": [r2["id"]], "status": "pending"}, headers=a)
        assert len(c.get("/api/returns", headers=a).json()) == 2
