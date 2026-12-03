"""Supplier phone (WhatsApp), urgent items + notification feed, offline entries sent twice,
barcodes, carry-forward of unordered items, history & reports, activity log and trash."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_supplier_phone_urgent_offline_barcode(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        sup = c.post("/api/suppliers", json={"name": "KESHO RAM", "phone": "098765 43210"}, headers=a).json()
        assert sup["phone"] == "919876543210"
        r = c.put(f"/api/suppliers/{sup['id']}", json={"phone": "+91 99999 11111"}, headers=a).json()
        assert r["phone"] == "919999911111" and r["name"] == "KESHO RAM"
        other = c.post("/api/suppliers", json={"name": "OTHER"}, headers=a).json()
        assert c.put(f"/api/suppliers/{other['id']}", json={"name": "kesho ram"}, headers=a).status_code == 400
        assert [s["phone"] for s in c.get("/api/suppliers", headers=a).json() if s["name"] == "KESHO RAM"] == ["919999911111"]
        c.post("/api/medicines", json={"name": "DOLO 650", "company": "", "default_supplier_id": sup["id"]}, headers=a)

        # Notification feed: nothing for the first call, then new items since then
        assert c.get("/api/logs/feed", headers=e).status_code == 403
        since = c.get("/api/logs/feed", headers=a).json()["now"]
        body = {"medicine_name": "DOLO 650", "quantity": "2", "category": "ethical", "urgent": True,
                "client_id": "phone-1-abc", "barcode": "8901234567890"}
        first = c.post("/api/logs", json=body, headers=e).json()
        assert first["urgent"] == 1 and "supplier_id" not in first
        # The phone lost the answer and sends the same entry again: still one entry
        again = c.post("/api/logs", json=body, headers=e).json()
        assert again["id"] == first["id"]
        assert len(c.get("/api/logs", headers=a).json()) == 1
        feed = c.get("/api/logs/feed", params={"since": since}, headers=a).json()
        assert [(i["medicine_name"], i["urgent"]) for i in feed["items"]] == [("DOLO 650", 1)]
        assert c.get("/api/logs/feed", params={"since": feed["now"]}, headers=a).json()["items"] == []

        # Urgent can be switched off by the person who noted it (or an admin), not by others
        assert c.put(f"/api/logs/{first['id']}/urgent", json={"urgent": False}, headers=m).status_code == 404
        assert c.put(f"/api/logs/{first['id']}/urgent", json={"urgent": False}, headers=e).json()["urgent"] == 0

        # The scanned barcode is remembered
        assert c.get("/api/barcodes/8901234567890", headers=m).json()["medicine_name"] == "DOLO 650"
        assert c.get("/api/barcodes/000", headers=m).status_code == 404


def test_carry_forward_history_reports_activity_trash(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        sup = c.post("/api/suppliers", json={"name": "KESHO RAM"}, headers=a).json()
        c.post("/api/medicines", json={"name": "DOLO 650", "company": "", "default_supplier_id": sup["id"]}, headers=a)
        l1 = c.post("/api/logs", json={"medicine_name": "DOLO 650", "quantity": "2", "category": "ethical"}, headers=e).json()
        l2 = c.post("/api/logs", json={"medicine_name": "PAN 40", "quantity": "1", "category": "generic"}, headers=e).json()
        c.put(f"/api/logs/{l1['id']}/order", json={"supplier_id": sup["id"]}, headers=a)

        # Pretend both were noted yesterday: the unordered one comes to today's board, the ordered one stays
        yesterday = "2026-01-01"
        with server.open_db() as conn:
            conn.execute("UPDATE logs SET date = ?", (yesterday,))
            conn.execute("UPDATE settings SET value = ? WHERE key = 'carry_forward_since'", (yesterday,))
        today = [l["medicine_name"] for l in c.get("/api/logs", headers=a).json()]
        assert today == ["PAN 40"]
        assert [l["medicine_name"] for l in c.get("/api/logs", params={"date": yesterday}, headers=a).json()] == ["DOLO 650"]
        # Switched off: nothing moves
        assert c.put("/api/board-settings", json={"carry_forward": False}, headers=a).json() == {"carry_forward": False}
        assert c.get("/api/board-settings", headers=a).json() == {"carry_forward": False}

        # History across days and reports
        r = c.get("/api/history", headers=a)
        assert r.headers["X-Total-Count"] == "2"
        assert [h["medicine_name"] for h in c.get("/api/history", params={"status": "ordered"}, headers=a).json()] == ["DOLO 650"]
        assert c.get("/api/history", params={"status": "ordered"}, headers=a).json()[0]["ordered_supplier_name"] == "KESHO RAM"
        rep = c.get("/api/reports", headers=a).json()
        assert rep["totals"]["items"] == 2 and rep["totals"]["ordered"] == 1
        assert rep["by_supplier"] == [{"name": "KESHO RAM", "ordered": 1}]
        assert {t["name"] for t in rep["top_items"]} == {"DOLO 650", "PAN 40"}
        assert rep["by_person"][0]["items"] == 2
        assert c.get("/api/reports", headers=e).status_code == 403

        # Delete -> trash -> bring back (with its supplier list)
        c.delete(f"/api/logs/{l1['id']}", headers=a)
        assert [t["medicine_name"] for t in c.get("/api/trash", headers=a).json()] == ["DOLO 650"]
        assert c.post(f"/api/trash/{l1['id']}/restore", headers=a).json()["ok"] is True
        back = c.get("/api/logs", params={"date": yesterday}, headers=a).json()[0]
        assert back["medicine_name"] == "DOLO 650" and back["suppliers"][0]["name"] == "KESHO RAM"
        assert back["ordered_supplier_name"] == "KESHO RAM"
        assert c.get("/api/trash", headers=a).json() == []
        assert c.post(f"/api/trash/{l1['id']}/restore", headers=a).status_code == 404

        acts = [x["action"] for x in c.get("/api/activity", headers=a).json()]
        for wanted in ("Noted item", "Ordered", "Deleted item", "Brought back deleted item", "Added supplier"):
            assert wanted in acts, (wanted, acts)
        assert c.get("/api/activity", params={"q": "PAN 40"}, headers=a).json()[0]["user_name"]
        assert c.get("/api/activity", headers=e).status_code == 403
