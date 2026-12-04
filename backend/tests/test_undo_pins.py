"""Undo on the board and in the medicine database, pinned suppliers, and editing "also from" suppliers."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_undo_board_changes(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        alpha = c.post("/api/suppliers", json={"name": "ALPHA"}, headers=a).json()["id"]
        beta = c.post("/api/suppliers", json={"name": "BETA"}, headers=a).json()["id"]
        log = c.post("/api/logs", json={"medicine_name": "BRAND NEW 50/1000/1 TAB", "quantity": "1", "category": "ethical"}, headers=a).json()
        meds = lambda: c.get("/api/medicines", params={"q": "brand new"}, headers=a).json()  # noqa: E731
        get = lambda: [l for l in c.get("/api/logs", headers=a).json() if l["id"] == log["id"]]  # noqa: E731
        assert meds() == []

        # Dropped into the wrong list by mistake: undo takes it back AND forgets what it learned
        r = c.put(f"/api/logs/{log['id']}/assign", json={"supplier_id": alpha}, headers=a).json()
        assert r["learned"] and meds()[0]["default_supplier_id"] == alpha
        assert c.post(f"/api/undo/{r['undo']}", headers=a).status_code == 200
        assert get()[0]["suppliers"] == [] and meds() == []
        assert c.post(f"/api/undo/{r['undo']}", headers=a).status_code == 404  # only once

        # Copied to a second list, then undone
        c.put(f"/api/logs/{log['id']}/assign", json={"supplier_id": alpha}, headers=a)
        r = c.post(f"/api/logs/{log['id']}/suppliers", json={"supplier_id": beta}, headers=a).json()
        assert {s["id"] for s in r["suppliers"]} == {alpha, beta}
        c.post(f"/api/undo/{r['undo']}", headers=a)
        assert [s["id"] for s in get()[0]["suppliers"]] == [alpha]
        assert meds()[0]["other_supplier_ids"] == []

        # Section change undone
        r = c.put(f"/api/logs/{log['id']}", json={"category": "generic"}, headers=a).json()
        c.post(f"/api/undo/{r['undo']}", headers=a)
        assert get()[0]["category"] == "ethical"

        # Deleted (last list) then brought back with its supplier list
        r = c.delete(f"/api/logs/{log['id']}/suppliers/{alpha}", headers=a).json()
        assert r["deleted"] and get() == []
        c.post(f"/api/undo/{r['undo']}", headers=a)
        assert [s["id"] for s in get()[0]["suppliers"]] == [alpha]
        assert c.get("/api/trash", headers=a).json() == [] or all(t.get("id") != log["id"] for t in c.get("/api/trash", headers=a).json())

        # Clear the whole day, then undo
        r = c.delete("/api/logs", headers=a).json()
        assert get() == []
        c.post(f"/api/undo/{r['undo']}", headers=a)
        assert len(get()) == 1


def test_medicine_also_from_and_undo(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        s = {n: c.post("/api/suppliers", json={"name": n}, headers=a).json()["id"] for n in ("HPT", "JAI SHREE", "MITTAL")}
        m = c.post("/api/medicines", json={"name": "ARIP MT 2", "default_supplier_id": s["HPT"]}, headers=a).json()
        r = c.put(f"/api/medicines/{m['id']}", json={"name": "ARIP MT 2", "default_supplier_id": s["HPT"],
                                                     "other_supplier_ids": [s["JAI SHREE"], s["MITTAL"]]}, headers=a).json()
        assert set(r["other_supplier_ids"]) == {s["JAI SHREE"], s["MITTAL"]} and r["undo"]
        # Change default to MITTAL, drop JAI SHREE (HPT stays as also-from)
        r2 = c.put(f"/api/medicines/{m['id']}", json={"name": "ARIP-MT 2", "default_supplier_id": s["MITTAL"],
                                                      "other_supplier_ids": [s["HPT"]]}, headers=a).json()
        assert r2["default_supplier_name"] == "MITTAL" and r2["other_suppliers"] == ["HPT"]
        # Leaving other_supplier_ids out keeps them
        r3 = c.put(f"/api/medicines/{m['id']}", json={"name": "ARIP-MT 2", "company": "X", "default_supplier_id": s["MITTAL"]}, headers=a).json()
        assert r3["other_suppliers"] == ["HPT"]
        # Undo twice: back to HPT default with JAI SHREE + MITTAL
        c.post(f"/api/undo/{r3['undo']}", headers=a)
        c.post(f"/api/undo/{r2['undo']}", headers=a)
        back = c.get("/api/medicines", params={"q": "arip"}, headers=a).json()[0]
        assert back["name"] == "ARIP MT 2" and back["default_supplier_name"] == "HPT"
        assert set(back["other_supplier_ids"]) == {s["JAI SHREE"], s["MITTAL"]}
        # Bulk supplier set, then undo
        r = c.post("/api/medicines/bulk-supplier", json={"ids": [m["id"]], "supplier_id": None}, headers=a).json()
        assert c.get("/api/medicines", params={"q": "arip"}, headers=a).json()[0]["default_supplier_id"] is None
        c.post(f"/api/undo/{r['undo']}", headers=a)
        assert c.get("/api/medicines", params={"q": "arip"}, headers=a).json()[0]["default_supplier_name"] == "HPT"


def test_pins(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        x = c.post("/api/suppliers", json={"name": "X"}, headers=a).json()["id"]
        y = c.post("/api/suppliers", json={"name": "Y"}, headers=a).json()["id"]
        assert c.get("/api/board/pins", headers=a).json()["ids"] == []
        assert c.put("/api/board/pins", json={"ids": [y, x, y, "nope"]}, headers=a).json()["ids"] == [y, x]
        assert c.get("/api/board/pins", headers=a).json()["ids"] == [y, x]
        c.delete(f"/api/suppliers/{y}", headers=a)
        assert c.get("/api/board/pins", headers=a).json()["ids"] == [x]
        assert c.get("/api/board/pins", headers=e).status_code in (401, 403)
