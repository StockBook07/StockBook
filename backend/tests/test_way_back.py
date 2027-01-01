"""Batch 4.4 taken back: a phone's late edit never replaces a newer value silently, and nothing new is lost or doubled."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from test_multishop import H, setup  # noqa: E402


@pytest.fixture
def shop(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app, raise_server_exceptions=False) as c:
        yield c, H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])


def key(h, k, **more):
    return {**h, "X-Stockbook-Change": f"q-mxyz1234-{k}", **more}


def test_late_edits_wait_for_a_person(shop):
    c, a = shop
    item = c.post("/api/returns", json={"medicine_name": "Azee", "quantity": "3", "mrp": "120"}, headers=key(a, "new")).json()
    note = c.post("/api/logs", json={"medicine_name": "Dolo", "quantity": "1", "category": "ethical"}, headers=a).json()
    o = c.post("/api/customer-orders", json={"customer": "M", "medicine_name": "X", "note_on_board": False}, headers=key(a, "ord")).json()
    r = f"/api/returns/{item['id']}"
    assert c.put(r, json={"mrp": "150"}, headers=key(a, "now", **{"X-Stockbook-Live": "1"})).status_code == 200
    late = [("PUT", r, {"mrp": "99"}), ("DELETE", r, None), ("PUT", f"/api/logs/{note['id']}", {"quantity": "9"}),
            ("PUT", f"/api/logs/{note['id']}/urgent", {"urgent": True}), ("DELETE", f"/api/logs/{note['id']}", None),
            ("POST", "/api/logs/order-bulk", {"supplier_id": "s", "log_ids": [note["id"]], "ordered": True}),
            ("PATCH", f"/api/customer-orders/{o['id']}", {"status": "given"})]
    for n, (method, url, body) in enumerate(late):
        got = c.request(method, url, json=body, headers=key(a, f"late{n}"))
        assert got.status_code == 409 and "NOT saved" in got.json()["detail"], (method, url, got.text)
    assert c.get("/api/returns", headers=a).json()[0]["mrp"] == "150.00"
    assert [(x["quantity"], x["urgent"]) for x in c.get("/api/logs", headers=a).json()] in ([("1", 0)], [("1", False)])
    # Looked at and sent again: saved
    assert c.put(r, json={"mrp": "99"}, headers=key(a, "late0", **{"X-Stockbook-Checked": "1"})).json()["mrp"] == "99.00"


def test_new_entries_go_and_only_once(shop):
    c, a = shop
    cid = c.post("/api/credit/customers", json={"name": "Sita", "amount": 200}, headers=key(a, "c")).json()["id"]
    for _ in range(2):
        assert c.post("/api/credit/entries", json={"customer_id": cid, "kind": "got", "amount": 50}, headers=key(a, "p")).status_code == 200
    assert c.get("/api/credit", headers=a).json()["total_due"] == 150


def test_an_edit_that_was_saved_before_is_recognised(shop):
    c, a = shop
    r = f"/api/returns/{c.post('/api/returns', json={'medicine_name': 'A', 'quantity': '1'}, headers=a).json()['id']}"
    assert c.put(r, json={"mrp": "5"}, headers=key(a, "e", **{"X-Stockbook-Live": "1"})).status_code == 200
    assert c.put(r, json={"mrp": "5"}, headers=key(a, "e")).status_code == 200  # the answer was lost, the phone sends it again


def test_a_kept_item_goes_to_its_own_list(shop):
    c, a = shop
    first = c.post("/api/returns", json={"medicine_name": "A", "quantity": "1", "supplier_name": "One"}, headers=a).json()
    second = c.post("/api/returns", json={"medicine_name": "B", "quantity": "1", "supplier_name": "Two"}, headers=a).json()
    c.delete(f"/api/returns/{first['id']}", headers=a)  # the second list is now List 1
    got = c.post("/api/returns", json={"medicine_name": "C", "quantity": "1", "list_no": 2, "list_id": second["list_id"]}, headers=key(a, "l"))
    assert got.status_code == 200 and got.json()["list_id"] == second["list_id"]
