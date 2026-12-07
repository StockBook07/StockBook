"""Employees edit their own items; the admin's quantity to order goes into the WhatsApp list."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_employee_edit_and_order_qty(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, e2 = logins(c)
        sup = c.post("/api/suppliers", json={"name": "HPT"}, headers=a).json()["id"]
        med = c.post("/api/medicines", json={"name": "ARIP-MT 2", "company": "MICRO", "default_supplier_id": sup}, headers=a).json()
        log = c.post("/api/logs", json={"medicine_name": "k", "quantity": "1", "category": "ayurvedic"}, headers=e).json()

        # The employee fixes a typo: it becomes the database medicine
        r = c.put(f"/api/logs/{log['id']}", json={"medicine_name": "ARIP-MT 2", "quantity": "2 strips", "category": "ethical"}, headers=e)
        assert r.status_code == 200, r.text
        r = r.json()
        assert r["medicine_name"] == "ARIP-MT 2" and r["medicine_id"] == med["id"] and r["category"] == "ethical"
        assert "suppliers" not in r and "ordered_supplier_id" not in r and "undo" not in r
        # Can't take away the section, can't edit someone else's
        assert c.put(f"/api/logs/{log['id']}", json={"category": ""}, headers=e).status_code == 400
        assert c.put(f"/api/logs/{log['id']}", json={"order_qty": "5"}, headers=e).json()["order_qty"] == "5"  # employees: quantity required on their own items
        if e2:
            assert c.put(f"/api/logs/{log['id']}", json={"quantity": "9"}, headers=e2).status_code == 404

        # Admin: order quantity, shown in the WhatsApp text
        r = c.put(f"/api/logs/{log['id']}", json={"order_qty": "10 strips"}, headers=a).json()
        assert r["order_qty"] == "10 strips" and r["undo"]
        txt = c.get("/api/logs/export/text", params={"supplier_id": sup}, headers=a).json()["text"]
        assert "1. ARIP-MT 2 (MICRO) — 10 strips" in txt and "Qty left" not in txt
        assert c.get("/api/logs/export/pdf", headers=a).status_code == 200
