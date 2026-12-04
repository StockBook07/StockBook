"""Stockbook remembers: putting a noted item in a supplier's list teaches the medicine its supplier."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_board_teaches_suppliers(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        alpha = c.post("/api/suppliers", json={"name": "ALPHA"}, headers=a).json()["id"]
        beta = c.post("/api/suppliers", json={"name": "BETA"}, headers=a).json()["id"]
        known = c.post("/api/medicines", json={"name": "ARIP-MT 2 (TAB)"}, headers=a).json()
        has_default = c.post("/api/medicines", json={"name": "DOLO 650", "default_supplier_id": beta}, headers=a).json()
        med = lambda mid: [m for m in c.get("/api/medicines", headers=a).json() if m["id"] == mid][0]  # noqa: E731

        # An unassigned medicine dropped into ALPHA's list: ALPHA becomes its supplier
        log = c.post("/api/logs", json={"medicine_name": "ARIP-MT 2 (TAB)", "medicine_id": known["id"], "quantity": "1", "category": "Ethical"}, headers=a).json()
        assert log["suppliers"] == []
        r = c.put(f"/api/logs/{log['id']}/assign", json={"supplier_id": alpha}, headers=a).json()
        assert r["learned"] is True
        assert med(known["id"])["default_supplier_id"] == alpha
        # ...so the next time it is noted it goes to ALPHA by itself
        again = c.post("/api/logs", json={"medicine_name": "ARIP-MT 2 (TAB)", "medicine_id": known["id"], "quantity": "2", "category": "Ethical"}, headers=a).json()
        assert [s["id"] for s in again["suppliers"]] == [alpha]

        # A medicine typed freely (not in the database) is added with that supplier
        free = c.post("/api/logs", json={"medicine_name": "NEW SYRUP 100ML", "quantity": "1", "category": "Ethical"}, headers=a).json()
        assert c.put(f"/api/logs/{free['id']}/assign", json={"supplier_id": beta}, headers=a).json()["learned"] is True
        found = c.get("/api/medicines", params={"q": "new syrup"}, headers=a).json()
        assert found[0]["default_supplier_id"] == beta

        # A medicine that already has a default keeps it; the new supplier is remembered as "also from"
        d = c.post("/api/logs", json={"medicine_name": "DOLO 650", "medicine_id": has_default["id"], "quantity": "1", "category": "Ethical"}, headers=a).json()
        r = c.post(f"/api/logs/{d['id']}/suppliers", json={"supplier_id": alpha}, headers=a).json()
        assert r["learned"] is False
        m = med(has_default["id"])
        assert m["default_supplier_id"] == beta and "ALPHA" in m["other_suppliers"]

        # Moving to Unassigned teaches nothing
        r = c.put(f"/api/logs/{d['id']}/assign", json={"supplier_id": None}, headers=a).json()
        assert r["learned"] is False and med(has_default["id"])["default_supplier_id"] == beta


def test_first_list_is_default_others_are_also_from(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        ids = {n: c.post("/api/suppliers", json={"name": n}, headers=a).json()["id"] for n in ("FIRST", "SECOND", "THIRD")}
        log = c.post("/api/logs", json={"medicine_name": "PAN 40", "quantity": "1", "category": "Ethical"}, headers=a).json()
        assert c.put(f"/api/logs/{log['id']}/assign", json={"supplier_id": ids["FIRST"]}, headers=a).json()["learned"] is True
        assert c.post(f"/api/logs/{log['id']}/suppliers", json={"supplier_id": ids["SECOND"]}, headers=a).json()["learned"] is False
        assert c.post(f"/api/logs/{log['id']}/suppliers", json={"supplier_id": ids["THIRD"]}, headers=a).json()["learned"] is False
        m = c.get("/api/medicines", params={"q": "pan 40"}, headers=a).json()[0]
        assert m["default_supplier_name"] == "FIRST"
        assert sorted(m["other_suppliers"]) == ["SECOND", "THIRD"]
        # Next time: only in the default (first) list; the other two show as "also from" on the card
        again = c.post("/api/logs", json={"medicine_name": "PAN 40", "medicine_id": m["id"], "quantity": "1", "category": "Ethical"}, headers=a).json()
        assert [s["name"] for s in again["suppliers"]] == ["FIRST"]
        assert sorted(s["name"] for s in again["alt_suppliers"]) == ["SECOND", "THIRD"]
