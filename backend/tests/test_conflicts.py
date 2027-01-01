"""Batch 4.4: two people change the same record. Nothing is overwritten silently, nothing is done twice."""
import json
import sqlite3
import sys
import threading
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from test_multishop import H, setup  # noqa: E402


@pytest.fixture
def shop(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app, raise_server_exceptions=False) as c:
        yield start(server, c)


def start(server, c):
    a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
    r = c.post("/api/users", json={"name": "Ravi", "username": "ravi", "password": "ravi-pass-77"}, headers=a)
    assert r.status_code == 200, r.text
    e = H(c.post("/api/auth/login", json={"username": "ravi", "password": "ravi-pass-77"}).json()["token"])
    return server, c, a, e


def saw(h, key=None, **values):
    out = {**h, "X-Stockbook-Seen": quote(json.dumps(values))}
    return {**out, "X-Stockbook-Change": key} if key else out


def conflict(r):
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert d["code"] == "conflict" and d["msg"]
    return {f["field"]: (f["yours"], f["theirs"]) for f in d["fields"]}


def entry(c, h, **more):
    r = c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical", "client_id": "e1", **more}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def actions(c, a):
    got = c.get("/api/activity", headers=a).json()
    return json.dumps(got, ensure_ascii=False)


def test_entry_same_field_is_a_conflict_with_both_values(shop):
    _, c, a, e = shop
    x = entry(c, e)
    assert c.put(f"/api/logs/{x['id']}", json={"quantity": "5"}, headers=saw(a, quantity="2")).status_code == 200
    r = c.put(f"/api/logs/{x['id']}", json={"quantity": "9", "order_qty": "3"}, headers=saw(e, quantity="2", order_qty=""))
    assert conflict(r) == {"quantity": ("9", "5")}
    now = c.get("/api/logs", headers=e).json()[0]
    assert (now["quantity"], now["order_qty"] or "") == ("5", "")  # nothing of it was saved
    # Their choice: the same change, now knowing the newer value
    r = c.put(f"/api/logs/{x['id']}", json={"quantity": "9", "order_qty": "3"}, headers=saw(e, quantity="5", order_qty="", _settled={"quantity": "5"}))
    assert r.status_code == 200 and r.json()["quantity"] == "9"
    assert "Settled a conflict" in actions(c, a) and "instead of “5”" in actions(c, a)


def test_entry_different_fields_are_combined(shop):
    _, c, a, e = shop
    x = entry(c, e)
    c.put(f"/api/logs/{x['id']}", json={"order_qty": "10"}, headers=saw(a, order_qty=""))
    # The form sends every field; only the quantity was changed in it
    r = c.put(f"/api/logs/{x['id']}", json={"medicine_name": "Dolo 650", "quantity": "1", "category": "ethical", "order_qty": ""},
              headers=saw(e, medicine_name=x["medicine_name"], quantity="2", category="ethical", order_qty=""))
    assert r.status_code == 200, r.text
    assert (r.json()["quantity"], r.json()["order_qty"]) == ("1", "10")


def test_an_older_app_copy_works_as_before(shop):
    _, c, a, e = shop
    x = entry(c, e)
    c.put(f"/api/logs/{x['id']}", json={"quantity": "5"}, headers=a)
    assert c.put(f"/api/logs/{x['id']}", json={"quantity": "9"}, headers=e).json()["quantity"] == "9"
    assert c.put(f"/api/logs/{x['id']}", json={"quantity": "8"}, headers={**e, "X-Stockbook-Seen": "%7Bbroken"}).status_code == 200


def test_entry_changed_meanwhile_is_not_deleted(shop):
    _, c, a, e = shop
    x = entry(c, e)
    c.put(f"/api/logs/{x['id']}", json={"quantity": "5"}, headers=a)
    r = c.delete(f"/api/logs/{x['id']}", headers=saw(e, quantity="2", ordered_supplier_id="guess"))
    assert conflict(r) == {"quantity": ("Delete", "5")}  # and nothing about suppliers, which employees never see
    assert c.delete(f"/api/logs/{x['id']}", headers=saw(e, quantity="5", _settled={"quantity": "5"})).status_code == 200


def test_ordered_elsewhere_meanwhile(shop):
    _, c, a, _ = shop
    s = [c.post("/api/suppliers", json={"name": n}, headers=a).json()["id"] for n in ("ALPHA", "BETA")]
    x = entry(c, a)
    for sid in s:
        assert c.post(f"/api/logs/{x['id']}/suppliers", json={"supplier_id": sid}, headers=a).status_code == 200
    url = f"/api/logs/{x['id']}/order"
    assert c.put(url, json={"supplier_id": s[0]}, headers=saw(a, ordered_supplier_id=None)).status_code == 200
    assert conflict(c.put(url, json={"supplier_id": s[1]}, headers=saw(a, ordered_supplier_id=None))) == {"ordered_supplier_id": ("BETA", "ALPHA")}
    assert c.put(url, json={"supplier_id": s[0]}, headers=saw(a, ordered_supplier_id=None)).status_code == 200  # both wanted the same
    move = f"/api/logs/{x['id']}/assign"
    r = c.put(move, json={"supplier_id": s[0]}, headers=saw(a, supplier_ids=[s[0]]))
    assert list(conflict(r)) == ["supplier_ids"]


def test_medicine_and_supplier(shop):
    _, c, a, _ = shop
    s = [c.post("/api/suppliers", json={"name": n}, headers=a).json() for n in ("ALPHA", "BETA", "GAMMA")]
    m = c.post("/api/medicines", json={"name": "Telma 40", "company": "Glenmark", "default_supplier_id": s[0]["id"], "pack": "15", "mrp": "100"}, headers=a).json()
    look = dict(name=m["name"], company=m["company"], default_supplier_id=s[0]["id"], pack=m["pack"], mrp=m["mrp"],
                other_supplier_ids=[x["id"] for x in m.get("other_suppliers") or []])
    form = {k: v for k, v in look.items()}
    url = f"/api/medicines/{m['id']}"
    assert c.put(url, json={**form, "default_supplier_id": s[1]["id"]}, headers=saw(a, **look)).status_code == 200
    # Another window still shows ALPHA and only changes the packing: BETA stays the default
    r = c.put(url, json={**form, "pack": "10"}, headers=saw(a, **look))
    assert r.status_code == 200, r.text
    assert (r.json()["default_supplier_id"], r.json()["pack"]) == (s[1]["id"], "10")
    r = c.put(url, json={**form, "default_supplier_id": s[2]["id"]}, headers=saw(a, **look))
    assert conflict(r) == {"default_supplier_id": ("GAMMA", "BETA")}
    assert conflict(c.delete(url, headers=saw(a, name="Telma 40", pack="15"))) == {"pack": ("Delete", "10")}

    url = f"/api/suppliers/{s[0]['id']}"
    assert c.put(url, json={"phone": "9876543210"}, headers=saw(a, phone=s[0]["phone"])).status_code == 200
    r = c.put(url, json={"phone": "9876500000"}, headers=saw(a, phone=s[0]["phone"]))
    assert conflict(r) == {"phone": ("919876500000", "919876543210")}
    assert c.put(url, json={"name": "ALPHA TWO"}, headers=saw(a, name="ALPHA")).json()["phone"] == "919876543210"


def test_return_item(shop):
    _, c, a, e = shop
    x = c.post("/api/returns", json={"medicine_name": "Azee 500", "quantity": "3", "mrp": "120"}, headers=e).json()
    url = f"/api/returns/{x['id']}"
    c.put(url, json={"mrp": "132.5"}, headers=saw(a, mrp=x["mrp"]))
    r = c.put(url, json={"medicine_name": x["medicine_name"], "company": "", "quantity": "4", "mrp": "120"},
              headers=saw(e, medicine_name=x["medicine_name"], company=x["company"], quantity="3", mrp=x["mrp"]))
    assert (r.json()["quantity"], r.json()["mrp"]) == ("4", "132.50")
    assert conflict(c.put(url, json={"mrp": "99"}, headers=saw(e, mrp=x["mrp"]))) == {"mrp": ("99.00", "132.50")}
    c.post("/api/returns/status", json={"ids": [x["id"]], "status": "returned"}, headers=a)
    assert conflict(c.delete(url, headers=saw(e, status="pending", quantity="4"))) == {"status": ("Remove", "returned")}


def test_return_kept_offline_goes_to_its_own_list(shop):
    """"List 2" can be another list by the time a kept item arrives: the list's own name decides."""
    _, c, a, e = shop
    one = c.post("/api/returns", json={"medicine_name": "One", "quantity": "1"}, headers=e).json()
    two = c.post("/api/returns", json={"medicine_name": "Two", "quantity": "1", "new_list": True}, headers=e).json()
    lists = {x["medicine_name"]: x for x in c.get("/api/returns", headers=e).json()}
    c.post("/api/returns/status", json={"ids": [one["id"]], "status": "returned"}, headers=a)
    body = {"medicine_name": "Three", "quantity": "1", "list_no": lists["Two"]["list_no"], "list_id": two["list_id"]}
    got = c.post("/api/returns", json=body, headers=e)
    assert got.status_code == 200 and got.json()["list_id"] == two["list_id"]
    c.post("/api/returns/status", json={"ids": [two["id"], got.json()["id"]], "status": "returned"}, headers=a)
    assert c.post("/api/returns", json=body, headers=e).status_code == 400  # that list is finished: the person decides


def test_money_is_never_doubled_or_overwritten(shop):
    server, c, a, e = shop
    # New customer with what they already owe: one change, all or nothing, repeated or not
    body = {"name": "Sita", "phone": "9876543210", "amount": 200, "date": "2026-12-30"}
    for _ in range(3):
        assert c.post("/api/credit/customers", json=body, headers={**e, "X-Stockbook-Change": "k1"}).status_code == 200
    cust = c.get("/api/credit", headers=a).json()["customers"]
    assert [(x["name"], x["balance"], x["last_date"]) for x in cust] == [("Sita", 200, "2026-12-30")]
    cid = cust[0]["id"]
    assert c.post("/api/credit/customers", json={"name": "Bad", "amount": -5}, headers=e).status_code == 400
    assert len(c.get("/api/credit", headers=a).json()["customers"]) == 1

    pay = {"customer_id": cid, "kind": "got", "amount": 50}
    codes = []
    ts = [threading.Thread(target=lambda: codes.append(c.post("/api/credit/entries", json=pay, headers={**e, "X-Stockbook-Change": "k2"}).status_code)) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert codes == [200] * 4
    assert c.get("/api/credit", headers=a).json()["total_due"] == 150

    # The admin removes a customer, not knowing of the payment that came in meanwhile
    r = c.delete(f"/api/credit/customers/{cid}", headers=saw(a, balance=200, entries=1))
    assert conflict(r) == {"balance": ("Remove", "₹150"), "entries": ("Remove", "2")}
    assert c.delete(f"/api/credit/customers/{cid}", headers=saw(e, balance=150, entries=2)).status_code == 403
    r = c.patch(f"/api/credit/customers/{cid}", json={"name": "Sita", "phone": "9000000000", "note": "1st"}, headers=saw(a, name="Sita", phone="9876543210", note=""))
    assert r.status_code == 200
    r = c.patch(f"/api/credit/customers/{cid}", json={"name": "Sita", "phone": "9111111111", "note": ""}, headers=saw(e, name="Sita", phone="9876543210", note=""))
    assert conflict(r) == {"phone": ("9111111111", "9000000000")}


def test_customer_order_and_refill(shop):
    _, c, a, e = shop
    o = c.post("/api/customer-orders", json={"customer": "Mohan", "medicine_name": "Insulin", "advance": "300", "note_on_board": False}, headers=e).json()
    url = f"/api/customer-orders/{o['id']}"
    assert c.patch(url, json={"status": "given"}, headers=saw(a, status="waiting")).status_code == 200
    assert conflict(c.patch(url, json={"status": "cancelled"}, headers=saw(e, status="waiting"))) == {"status": ("cancelled", "given")}
    assert c.patch(url, json={"advance": "100"}, headers=saw(a, advance="300")).status_code == 200
    assert conflict(c.patch(url, json={"advance": "500"}, headers=saw(e, advance="300"))) == {"advance": ("500", "100")}
    # Money: an employee can't decide it alone
    assert c.patch(url, json={"advance": "500"}, headers=saw(e, advance="100", _settled={"advance": "100"})).status_code == 403
    assert c.patch(url, json={"advance": "500"}, headers=saw(a, advance="100", _settled={"advance": "100"})).status_code == 200
    assert conflict(c.delete(url, headers=saw(e, status="waiting"))) == {"status": ("Delete", "given")}

    x = c.post("/api/refills", json={"customer": "Gita", "next_due": "2026-12-01"}, headers=e).json()
    assert c.patch(f"/api/refills/{x['id']}", json={"active": False}, headers=saw(a, active=1)).status_code == 200
    assert c.patch(f"/api/refills/{x['id']}", json={"active": False}, headers=saw(e, active=1)).status_code == 200


def test_two_at_the_same_moment(shop):
    """Comparing and saving is one step: of two changes at once, exactly one is told about the other."""
    _, c, a, e = shop
    x = entry(c, e)
    for n in range(8):
        before = c.get("/api/logs", headers=e).json()[0]["quantity"]
        gate, codes = threading.Barrier(2), []

        def go(h, q):
            gate.wait()
            codes.append(c.put(f"/api/logs/{x['id']}", json={"quantity": q}, headers=saw(h, quantity=before)).status_code)
        ts = [threading.Thread(target=go, args=(h, q)) for h, q in ((a, f"a{n}"), (e, f"e{n}"))]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert sorted(codes) == [200, 409]


def test_a_repeat_is_refused_where_it_cannot_be_recognised(shop):
    server, c, _, e = shop
    k = sqlite3.connect(server.DB_PATH)
    k.execute("DROP TABLE done_changes")
    k.commit()
    k.close()
    body = {"medicine_name": "Azee", "quantity": "1"}
    key = {**e, "X-Stockbook-Change": "k9"}
    assert c.post("/api/returns", json=body, headers=key).status_code == 200
    assert c.post("/api/returns", json=body, headers={**key, "X-Stockbook-Again": "1"}).status_code == 409
    assert len(c.get("/api/returns", headers=e).json()) == 1


def test_old_keys_are_cleared_only_after_very_long(shop):
    server, c, a, _ = shop
    k = sqlite3.connect(server.DB_PATH)
    k.executemany("INSERT INTO done_changes VALUES (?, ?)", [("old", "2025-01-01T00:00:00+00:00"), ("new", "2026-06-01T00:00:00+00:00")])
    k.commit()
    with server.open_db() as conn:
        server._clear_old_changes(conn, "2027-01-01T00:00:00+00:00")
    assert [r[0] for r in k.execute("SELECT key FROM done_changes WHERE key IN ('old', 'new')")] == ["new"]
    k.close()
