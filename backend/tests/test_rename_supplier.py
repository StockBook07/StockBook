"""Renaming a supplier: the new name shows everywhere, and the old name still finds it (Tally bills)."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_rename_supplier(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        sid = c.post("/api/suppliers", json={"name": "HIND PHARMA"}, headers=a).json()["id"]
        other = c.post("/api/suppliers", json={"name": "KESHO RAM"}, headers=a).json()["id"]
        c.post("/api/returns", json={"supplier_name": "HIND PHARMA", "medicine_name": "ARIP MT 2", "quantity": "1", "mrp": "5"}, headers=a)

        # Employees can't rename; a name another supplier has is refused
        assert c.put(f"/api/suppliers/{sid}", json={"name": "X"}, headers=e).status_code == 403
        assert c.put(f"/api/suppliers/{sid}", json={"name": "kesho ram"}, headers=a).status_code == 400

        out = c.put(f"/api/suppliers/{sid}", json={"name": "  HIND  PHARMACEUTICAL TRADERS "}, headers=a).json()
        assert out["name"] == "HIND PHARMACEUTICAL TRADERS"
        assert [s["name"] for s in c.get("/api/suppliers", headers=a).json()] == ["HIND PHARMACEUTICAL TRADERS", "KESHO RAM"]
        # The return list shows the new name
        assert [r["supplier_name"] for r in c.get("/api/returns", headers=a).json()] == ["HIND PHARMACEUTICAL TRADERS"]
        # The old name (a Tally bill, a typed party, "Add a supplier") still finds the same supplier
        with server.open_db() as conn:
            assert server._get_or_create_supplier(conn, "Hind Pharma") == sid
        assert c.post("/api/suppliers", json={"name": "HIND PHARMA"}, headers=a).json()["id"] == sid
        r = c.post("/api/returns", json={"supplier_name": "hind pharma", "medicine_name": "Y", "quantity": "1", "mrp": "5"}, headers=a).json()
        assert r["supplier_id"] == sid and r["supplier_name"] == "HIND PHARMACEUTICAL TRADERS"
        assert len(c.get("/api/suppliers", headers=a).json()) == 2

        # Merged away: its name finds the kept one; deleted: old names are forgotten
        assert c.post(f"/api/suppliers/{other}/merge", json={"into_id": sid}, headers=a).status_code == 200
        with server.open_db() as conn:
            assert server._get_or_create_supplier(conn, "KESHO RAM") == sid
        c.delete(f"/api/suppliers/{sid}", headers=a)
        with server.open_db() as conn:
            assert server._get_or_create_supplier(conn, "HIND PHARMA") != sid
