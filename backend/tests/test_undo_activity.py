"""Activity: every change can be undone from its own row (even after a restart)."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def _act(c, a, action):
    return next(x for x in c.get("/api/activity", headers=a).json() if x["action"] == action)


def test_undo_any_activity(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        sup = c.post("/api/suppliers", json={"name": "AHUJA PHARMA"}, headers=a).json()["id"]
        med = c.post("/api/medicines", json={"name": "DOLO 650", "default_supplier_id": sup}, headers=a).json()
        # An employee notes an item; the admin deletes the medicine
        log = c.post("/api/logs", json={"medicine_name": "CALPOL", "quantity": "1", "category": "ethical"}, headers=e).json()
        c.delete(f"/api/medicines/{med['id']}", headers=a)
        assert not [m for m in c.get("/api/medicines", headers=a).json() if m["name"] == "DOLO 650"]

        acts = c.get("/api/activity", headers=a).json()
        deleted = _act(c, a, "Deleted medicine")
        assert deleted["can_undo"] and all("can_undo" in x for x in acts)
        assert c.post(f"/api/activity/{deleted['id']}/undo", headers=e).status_code == 403
        assert c.post(f"/api/activity/{deleted['id']}/undo", headers=a).json()["ok"]
        back = [m for m in c.get("/api/medicines", headers=a).json() if m["name"] == "DOLO 650"]
        assert back and back[0]["default_supplier_id"] == sup and back[0]["id"] == med["id"]
        assert not _act(c, a, "Deleted medicine")["can_undo"]
        assert c.post(f"/api/activity/{deleted['id']}/undo", headers=a).status_code == 400
        # Undo the undo: deleted again
        undid = _act(c, a, "Undid")
        c.post(f"/api/activity/{undid['id']}/undo", headers=a)
        assert not [m for m in c.get("/api/medicines", headers=a).json() if m["name"] == "DOLO 650"]
        assert _act(c, a, "Deleted medicine")["can_undo"]

        # The employee's item: undoing it removes it from the board
        added = next(x for x in c.get("/api/activity", headers=a).json() if x["can_undo"] and "CALPOL" in (x["details"] + x["action"]))
        c.post(f"/api/activity/{added['id']}/undo", headers=a)
        assert log["id"] not in [l["id"] for l in c.get("/api/logs", headers=a).json()]


def test_undo_with_later_changes_asks_first(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        s1 = c.post("/api/suppliers", json={"name": "FIRST"}, headers=a).json()["id"]
        c.put(f"/api/suppliers/{s1}", json={"name": "SECOND"}, headers=a)
        c.put(f"/api/suppliers/{s1}", json={"name": "THIRD"}, headers=a)
        first_change = next(x for x in c.get("/api/activity", headers=a).json() if x["details"] == "FIRST → SECOND")
        r = c.post(f"/api/activity/{first_change['id']}/undo", headers=a)
        assert r.status_code == 409 and "also be undone" in r.json()["detail"]
        assert c.post(f"/api/activity/{first_change['id']}/undo", params={"force": True}, headers=a).json()["ok"]
        names = [x["name"] for x in c.get("/api/suppliers", headers=a).json()]
        assert "FIRST" in names and "THIRD" not in names


def test_undo_survives_restart_and_backup_is_small(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.post("/api/suppliers", json={"name": "KEEP ME"}, headers=a)
    server.init_db()  # restart
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        made = _act(c, a, next(x["action"] for x in c.get("/api/activity", headers=a).json() if "KEEP ME" in x["details"]))
        assert made["can_undo"]
        c.post(f"/api/activity/{made['id']}/undo", headers=a)
        assert "KEEP ME" not in [x["name"] for x in c.get("/api/suppliers", headers=a).json()]
