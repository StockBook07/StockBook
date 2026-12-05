"""Changing a medicine's supplier in the Medicine Database moves its items on today's board at once."""
from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


def _lists(c, a, log_id):
    log = next(l for l in c.get("/api/logs", headers=a).json() if l["id"] == log_id)
    return [s["name"] for s in log["suppliers"]]


def test_new_default_supplier_moves_board_item(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        hpt = c.post("/api/suppliers", json={"name": "HPT"}, headers=a).json()["id"]
        mittal = c.post("/api/suppliers", json={"name": "MITTAL MEDICAL AGENCY"}, headers=a).json()["id"]
        other = c.post("/api/suppliers", json={"name": "OTHER"}, headers=a).json()["id"]
        med = c.post("/api/medicines", json={"name": "HERPEX OINTMENT", "default_supplier_id": hpt}, headers=a).json()
        log = c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": "HERPEX OINTMENT", "quantity": "2", "category": "ethical"}, headers=e).json()
        assert _lists(c, a, log["id"]) == ["HPT"]
        stamp = c.get("/api/changes", headers=a).json()["stamp"]

        # Default HPT -> MITTAL, and HPT taken off "Also from"
        r = c.put(f"/api/medicines/{med['id']}", json={"name": "HERPEX OINTMENT", "default_supplier_id": mittal, "other_supplier_ids": []}, headers=a).json()
        assert r["board_moved"] == 1
        assert _lists(c, a, log["id"]) == ["MITTAL MEDICAL AGENCY"]
        assert c.get("/api/changes", headers=a).json()["stamp"] != stamp  # open screens refresh

        # The Undo of that change puts the item back too
        assert c.post(f"/api/undo/{r['undo']}", headers=a).status_code == 200
        assert _lists(c, a, log["id"]) == ["HPT"]

        # An item the admin put in another supplier's list by hand stays there
        log2 = c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": "HERPEX OINTMENT", "quantity": "1", "category": "ethical"}, headers=e).json()
        c.put(f"/api/logs/{log2['id']}/assign", json={"from_supplier_id": hpt, "supplier_id": other}, headers=a)
        assert _lists(c, a, log2["id"]) == ["OTHER"]
        c.put(f"/api/medicines/{med['id']}", json={"name": "HERPEX OINTMENT", "default_supplier_id": mittal, "other_supplier_ids": [other]}, headers=a)
        assert _lists(c, a, log["id"]) == ["MITTAL MEDICAL AGENCY"]
        assert _lists(c, a, log2["id"]) == ["OTHER"]


def test_bulk_supplier_moves_board_items(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        hpt = c.post("/api/suppliers", json={"name": "HPT"}, headers=a).json()["id"]
        mittal = c.post("/api/suppliers", json={"name": "MITTAL"}, headers=a).json()["id"]
        med = c.post("/api/medicines", json={"name": "ITEM X", "default_supplier_id": hpt}, headers=a).json()
        log = c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": "ITEM X", "quantity": "1", "category": "ethical"}, headers=e).json()
        r = c.post("/api/medicines/bulk-supplier", json={"ids": [med["id"]], "supplier_id": mittal}, headers=a).json()
        assert r["board_moved"] == 1
        assert _lists(c, a, log["id"]) == ["MITTAL"]
