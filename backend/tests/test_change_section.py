"""The admin can move a noted item to another section (Ethical, Generic, Ayurvedic, Veterinary)."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_admin_moves_item_to_another_section(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        log = c.post("/api/logs", json={"medicine_name": "PAN 40", "quantity": "2", "category": "Ethical"}, headers=e).json()
        assert log["category"] == "ethical"
        # Only the employee who noted it (or the admin) can change it
        assert c.put(f"/api/logs/{log['id']}", json={"category": "generic"}, headers=m).status_code == 404
        assert c.put(f"/api/logs/{log['id']}", json={"category": "dental"}, headers=a).status_code == 400
        r = c.put(f"/api/logs/{log['id']}", json={"category": "Generic"}, headers=a).json()
        assert r["category"] == "generic" and r["quantity"] == "2" and r["medicine_name"] == "PAN 40"
        # The employee sees it under Generic now
        mine = [x for x in c.get("/api/logs", headers=e).json() if x["id"] == log["id"]][0]
        assert mine["category"] == "generic"
        acts = c.get("/api/activity", headers=a).json()
        assert acts[0]["action"] == "Moved item to another section" and "Ethical → Generic" in acts[0]["details"]
        # Name, quantity and section together
        r = c.put(f"/api/logs/{log['id']}", json={"medicine_name": "PAN 40", "quantity": "1", "category": "veterinary"}, headers=a).json()
        assert r["category"] == "veterinary" and r["quantity"] == "1"
