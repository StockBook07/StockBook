"""Pharmacy helpers: Tally batches/expiry/stock/dues coming in, expiry list, customer orders, refills,
salt substitutes, H1 register, credit notes and two-way Tally jobs."""
import sys
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402
from tally_import import tally_expiry, tally_number, parse_tally_stream  # noqa: E402
import pharmacy  # noqa: E402


def bill(guid, day, number, party, lines):
    inv = "".join(f"""<ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>{item}</STOCKITEMNAME>
        <RATE>{rate}/Strip</RATE><ACTUALQTY> {qty} Strip</ACTUALQTY><BILLEDQTY> {paid} Strip</BILLEDQTY>
        <BATCHALLOCATIONS.LIST><BATCHNAME>{batch}</BATCHNAME><EXPIRYPERIOD JD="1">{exp}</EXPIRYPERIOD>
        <ACTUALQTY> {qty} Strip</ACTUALQTY><BILLEDQTY> {paid} Strip</BILLEDQTY><AMOUNT>-{rate * paid:.2f}</AMOUNT></BATCHALLOCATIONS.LIST>
        </ALLINVENTORYENTRIES.LIST>""" for item, batch, exp, qty, paid, rate in lines)
    return f"""<TALLYMESSAGE><VOUCHER VCHTYPE="Purchase" ACTION="Create"><DATE>{day}</DATE><GUID>{guid}</GUID>
      <VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME><VOUCHERNUMBER>{number}</VOUCHERNUMBER>
      <PARTYLEDGERNAME>{party}</PARTYLEDGERNAME><ISCANCELLED>No</ISCANCELLED>
      <LEDGERENTRIES.LIST><LEDGERNAME>{party}</LEDGERNAME><ISPARTYLEDGER>Yes</ISPARTYLEDGER></LEDGERENTRIES.LIST>
      {inv}</VOUCHER></TALLYMESSAGE>"""


def envelope(body):
    return f"<ENVELOPE><BODY><IMPORTDATA><REQUESTDATA>{body}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>".encode()


def stock(items):
    return "".join(f'<STOCKITEM NAME="{n}"><PARENT>Tablets</PARENT><CLOSINGBALANCE> {q} Strip</CLOSINGBALANCE></STOCKITEM>' for n, q in items)


def dues(items):
    return "".join(f'<LEDGER NAME="{n}"><PARENT>Sundry Creditors</PARENT><CLOSINGBALANCE>{a}</CLOSINGBALANCE></LEDGER>' for n, a in items)


def ymd(d):
    return d.strftime("%Y%m%d")


def test_parsers():
    assert tally_expiry("1-Mar-2027") == "2027-03-01"
    assert tally_expiry("Mar-2027") == "2027-03-31"
    assert tally_expiry("03/2027") == "2027-03-31"
    assert tally_expiry("") == ""
    assert tally_number("1,234.50 Strip") == 1234.5
    assert tally_number("-12") == -12
    import io
    extra = {}
    today = date.today()
    raw = envelope(bill("g1", ymd(today), "P1", "Kishoram Agencies",
                        [("Dolo 650", "B1", "1-Mar-2027", 12, 10, 25.5)]) + stock([("Dolo 650", 7)]) + dues([("Kishoram Agencies", "12500.00")]))
    bills, items = parse_tally_stream(io.BytesIO(raw), extra=extra)
    ln = bills[0].lines[0]
    assert (ln["item"], ln["batch"], ln["expiry"], ln["qty"], ln["free_qty"], ln["rate"]) == ("Dolo 650", "B1", "2027-03-01", 12, 2, 25.5)
    assert extra["stock"] == [("Dolo 650", 7.0, "Strip")]
    assert extra["dues"][0][0] == "Kishoram Agencies" and abs(extra["dues"][0][1]) == 12500
    assert pharmacy.salt_key("Paracetamol 650 mg + Caffeine") == pharmacy.salt_key("caffeine+paracetamol 650MG")
    assert pharmacy.order_qty_number("10 strips") == 10 and pharmacy.order_qty_number("") == 1
    assert pharmacy.tally_answer("<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS></RESPONSE>")["ok"]
    bad = pharmacy.tally_answer("<RESPONSE><CREATED>0</CREATED><ERRORS>1</ERRORS><LINEERROR>Ledger 'X' does not exist!</LINEERROR></RESPONSE>")
    assert not bad["ok"] and "does not exist" in bad["message"]


def test_expiry_from_tally_and_supplier_money(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        k = {"X-Stockbook-Key": c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]}
        today = date.today()
        soon = (today + timedelta(days=40)).strftime("%d-%b-%Y")
        later = (today + timedelta(days=400)).strftime("%d-%b-%Y")
        gone = (today - timedelta(days=5)).strftime("%d-%b-%Y")
        body = (bill("g1", ymd(today - timedelta(days=60)), "P1", "Kishoram Agencies", [("Dolo 650", "OLD1", gone, 10, 10, 20)])
                + bill("g2", ymd(today - timedelta(days=10)), "P2", "Kishoram Agencies",
                       [("Dolo 650", "NEW1", soon, 10, 10, 20), ("Pan 40", "PN", soon, 5, 5, 50)])
                + bill("g3", ymd(today - timedelta(days=3)), "P3", "Shree Medicos", [("Crocin", "C1", later, 4, 4, 30)])
                + stock([("Dolo 650", 15), ("Pan 40", 0), ("Crocin", 4)])
                + dues([("Kishoram Agencies", "-12500.00"), ("Shree Medicos", "-800")]))
        r = c.post("/api/tally/push", content=envelope(body), headers={**k, "X-Stockbook-Company": "Shop 2026-27"})
        assert r.status_code == 200, r.text
        assert r.json()["stock_levels"] == 3

        # 15 Dolo on the shelf: 10 from the newest bill (NEW1) and 5 from the old one (OLD1, expired). Pan sold out.
        assert c.get("/api/expiry", headers=e).status_code == 403
        ex = c.get("/api/expiry?months=3", headers=a).json()
        assert ex["have_stock"] and ex["have_batches"]
        got = {(x["item"], x["batch"]): x for x in ex["items"]}
        assert set(got) == {("Dolo 650", "OLD1"), ("Dolo 650", "NEW1")}
        assert got[("Dolo 650", "OLD1")]["qty"] == 5 and got[("Dolo 650", "OLD1")]["expired"]
        assert got[("Dolo 650", "NEW1")]["qty"] == 10 and got[("Dolo 650", "NEW1")]["supplier"] == "Kishoram Agencies"
        assert len(c.get("/api/expiry?months=24", headers=a).json()["items"]) == 3
        # Hand-written batch, then marking things done
        assert c.post("/api/expiry", json={"medicine_name": "Syrup X", "expiry": "02/2020"}, headers=a).json()["expiry"] == "2020-02-29"
        keys = [got[("Dolo 650", "OLD1")]["key"]]
        c.post("/api/expiry/done", json={"keys": keys, "action": "returned"}, headers=a)
        left = [x["batch"] or x["item"] for x in c.get("/api/expiry?months=3", headers=a).json()["items"]]
        assert "OLD1" not in left and "Syrup X" in left
        c.post("/api/expiry/done", json={"keys": keys, "action": "undo"}, headers=a)
        assert "OLD1" in [x["batch"] for x in c.get("/api/expiry?months=3", headers=a).json()["items"]]

        # An old-year company with old stock doesn't count: the newest bills decide the company
        old = stock([("Dolo 650", 999)])
        assert c.post("/api/tally/push", content=envelope(old), headers={**k, "X-Stockbook-Company": "Shop 2025-26"}).status_code == 200
        dolo = [x for x in c.get("/api/expiry?months=3", headers=a).json()["items"] if x["item"] == "Dolo 650"]
        assert sum(x["qty"] for x in dolo) == 15

        # Supplier dues + credit notes for returned items
        sups = {s["name"]: s["id"] for s in c.get("/api/suppliers", headers=a).json()}
        ret = c.post("/api/returns", json={"supplier_name": "Kishoram Agencies", "medicine_name": "Dolo 650", "quantity": "5", "mrp": "30"},
                     headers=a).json()
        rid = ret["id"] if isinstance(ret, dict) else ret[0]["id"]
        c.post("/api/returns/status", json={"ids": [rid], "status": "returned"}, headers=a)
        rep = {s["name"]: s for s in c.get("/api/reports/suppliers", headers=a).json()["suppliers"]}
        assert abs(rep["Kishoram Agencies"]["due"]) == 12500 and abs(rep["Shree Medicos"]["due"]) == 800
        assert rep["Kishoram Agencies"]["credit_value"] == 150 and len(rep["Kishoram Agencies"]["credit_pending"]) == 1
        c.post("/api/returns-credit", json={"ids": [rid], "amount": "150", "note": "CN-9"}, headers=a)
        rep = {s["name"]: s for s in c.get("/api/reports/suppliers", headers=a).json()["suppliers"]}
        assert rep["Kishoram Agencies"]["credit_pending"] == []


def test_orders_refills_salts_h1_lost_sales(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        # Customer special order: goes on the board too
        o = c.post("/api/customer-orders", json={"customer": "Sharma ji", "phone": "+91 98765 43210", "medicine_name": "Thyronorm 50",
                                                 "quantity": "2", "category": "ethical"}, headers=e).json()
        assert o["phone"] == "9876543210" and o["status"] == "waiting" and o["log_id"]
        assert any(l["id"] == o["log_id"] for l in c.get("/api/logs", headers=a).json())
        o = c.patch(f"/api/customer-orders/{o['id']}", json={"status": "arrived"}, headers=e).json()
        assert o["arrived_at"]
        c.patch(f"/api/customer-orders/{o['id']}", json={"status": "given"}, headers=e)
        assert c.get("/api/customer-orders", headers=e).json() == []
        assert len(c.get("/api/customer-orders?show=done", headers=e).json()) == 1

        # Refill reminder
        rf = c.post("/api/refills", json={"customer": "Gupta", "phone": "9999988888", "medicines": "Glycomet 500", "every_days": 30,
                                          "next_due": date.today().isoformat()}, headers=e).json()
        rf = c.post(f"/api/refills/{rf['id']}/done", headers=e).json()
        assert rf["next_due"] == (date.today() + timedelta(days=30)).isoformat() and rf["last_done"] == date.today().isoformat()
        assert c.post("/api/refills", json={"customer": "X", "next_due": "31-12-2026"}, headers=e).status_code == 400

        # Salts and substitutes
        meds = {}
        for n in ("Dolo 650", "Calpol 650", "Crocin 650", "Pan 40"):
            meds[n] = c.post("/api/medicines", json={"name": n}, headers=a).json()["id"]
        r = c.post("/api/medicines-salt/paste", json={"text": "Dolo 650\tParacetamol 650mg\nCalpol 650 ; paracetamol 650 MG\nNope X\tY\nPan 40\tPantoprazole 40\tH1"},
                   headers=a).json()
        assert r["updated"] == 3 and r["not_found"] == ["Nope X"]
        c.put("/api/medicines-salt", json={"medicine_id": meds["Crocin 650"], "salt": "Paracetamol 650"}, headers=a)
        sub = c.get(f"/api/substitutes?medicine_id={meds['Dolo 650']}", headers=e).json()
        assert sorted(x["name"] for x in sub["items"]) == ["Calpol 650", "Crocin 650"]
        assert c.get("/api/substitutes?name=pan 40", headers=e).json()["items"] == []
        assert c.get("/api/h1/medicines", headers=e).json() == ["Pan 40"]
        assert c.post("/api/medicines-salt/paste", json={"text": "a\tb"}, headers=e).status_code == 403

        # H1 register
        h = c.post("/api/h1", json={"patient": "Ramesh", "doctor": "Dr. Rao", "medicine_name": "Azithral 500", "quantity": "1 strip"}, headers=e).json()
        month = c.get("/api/h1", headers=e).json()
        assert month["items"][0]["id"] == h["id"]
        assert c.delete(f"/api/h1/{h['id']}", headers=e).status_code == 403
        assert c.delete(f"/api/h1/{h['id']}", headers=a).status_code == 200

        # Lost sales: noted items counted by how often they were asked for
        for _ in range(3):
            c.post("/api/logs", json={"medicine_name": "Rare Syrup", "quantity": "1", "category": "ethical"}, headers=e)
        rep = c.get("/api/reports/lost-sales?days=30", headers=a).json()
        top = rep["items"][0]
        assert top["name"].lower().startswith("rare syrup") and top["times"] >= 1
        assert c.get("/api/reports/lost-sales", headers=e).status_code == 403


def test_two_way_tally_jobs(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        k = {"X-Stockbook-Key": c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]}
        # Tally's item list arrives: the medicine Tally lacks is "new"
        c.post("/api/medicines", json={"name": "Brand New Tab"}, headers=a)
        assert c.post("/api/tally/push", content=envelope(stock([("Dolo 650", 3)])), headers=k).status_code == 200
        new = c.get("/api/tally/new-medicines", headers=a).json()
        assert new["known"] and [x["name"] for x in new["items"]] == ["Brand New Tab"]
        job = c.post("/api/tally/send-medicines", json={"medicine_ids": [new["items"][0]["id"]]}, headers=a).json()["job"]

        # The Tally computer is told there's work, takes it and reports back
        chk = c.post("/api/tally/agent", json={"event": "check", "version": "3"}, headers=k).json()
        assert chk["jobs"] == 1 and chk["script_version"]
        assert c.get("/api/tally/agent-jobs", headers={"X-Stockbook-Key": "nope"}).status_code == 401
        jobs = c.get("/api/tally/agent-jobs", headers=k).json()["jobs"]
        assert jobs[0]["id"] == job and "Brand New Tab" in jobs[0]["xml"]
        assert c.get("/api/tally/agent-jobs", headers=k).json()["jobs"] == []  # not given twice
        c.post("/api/tally/agent-jobs/result", json={"id": job, "error": "TALLY_CLOSED"}, headers=k)
        assert c.get("/api/tally/agent-jobs", headers=k).json()["jobs"][0]["id"] == job
        c.post("/api/tally/agent-jobs/result", json={"id": job, "answer": "<RESPONSE><CREATED>1</CREATED><ERRORS>0</ERRORS></RESPONSE>"}, headers=k)
        assert c.get("/api/tally/jobs", headers=a).json()["jobs"][0]["status"] == "done"
        assert c.get("/api/tally/new-medicines", headers=a).json()["items"] == []

        # Purchase order for one supplier's list
        sid = c.post("/api/suppliers", json={"name": "Kishoram Agencies"}, headers=a).json()["id"]
        lg = c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "10 strips"}, headers=a).json()
        res = c.post("/api/tally/send-order", json={"supplier_id": sid, "log_ids": [lg["id"]]}, headers=a).json()
        xml = [j for j in c.get("/api/tally/agent-jobs", headers=k).json()["jobs"] if j["id"] == res["job"]][0]["xml"]
        assert "Purchase Order" in xml and "<PARTYLEDGERNAME>Kishoram Agencies</PARTYLEDGERNAME>" in xml and "<ACTUALQTY> 10</ACTUALQTY>" in xml
        c.post("/api/tally/agent-jobs/result", json={"id": res["job"], "answer": "<LINEERROR>Ledger 'Kishoram Agencies' does not exist!</LINEERROR>"}, headers=k)
        j = [x for x in c.get("/api/tally/jobs", headers=a).json()["jobs"] if x["id"] == res["job"]][0]
        assert j["status"] == "failed" and "does not exist" in j["result"]

        # The script the Tally computer updates itself from
        assert c.get("/api/tally/agent-script").status_code == 401
        # Only a version the owner approved (Tally-Export/agent-release.json) is handed out
        if server._agent_release() != server._agent_script()[1]:
            assert c.get("/api/tally/agent-script", headers=k).status_code == 404
        monkeypatch.setattr(server, "_agent_release", lambda: server._agent_script()[1])
        s = c.get("/api/tally/agent-script", headers=k)
        assert s.status_code == 200 and b"$AgentVersion" in s.content


def test_names_for_phone_search_and_quiet_agent(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        sid = c.post("/api/suppliers", json={"name": "Kishoram Agencies"}, headers=a).json()["id"]
        c.post("/api/medicines", json={"name": "Dolo 650", "company": "Micro", "default_supplier_id": sid}, headers=a)
        full = c.get("/api/medicines/names", headers=a).json()
        assert full["items"][0][1:] == ["Dolo 650", "Micro", sid]
        assert c.get("/api/medicines/names", params={"v": full["v"]}, headers=a).json() == {"v": full["v"], "same": True}
        emp = c.get("/api/medicines/names", headers=e).json()
        assert emp["items"][0][1:] == ["Dolo 650", "Micro"] and emp["v"] != full["v"]  # employees never get supplier info
        c.post("/api/medicines", json={"name": "Pan 40"}, headers=a)
        assert "items" in c.get("/api/medicines/names", params={"v": full["v"]}, headers=a).json()
        # The Tally computer checking in doesn't make every screen fetch its lists again
        k = {"X-Stockbook-Key": c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]}
        before = c.get("/api/changes", headers=a).json()["stamp"]
        c.post("/api/tally/agent", json={"event": "check"}, headers=k)
        c.post("/api/tally/agent", json={"event": "progress", "text": "Reading"}, headers=k)
        assert c.get("/api/changes", headers=a).json()["stamp"] == before
        c.post("/api/logs", json={"medicine_name": "X", "quantity": "1"}, headers=a)
        assert c.get("/api/changes", headers=a).json()["stamp"] != before


def test_employee_quantity_required(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        lid = c.post("/api/logs", json={"medicine_name": "Softvisc 10ml", "quantity": "Nil", "order_qty": "5 bottles", "category": "ethical"}, headers=e).json()["id"]
        row = [x for x in c.get("/api/logs", headers=a).json() if x["id"] == lid][0]
        assert row["order_qty"] == "5 bottles"  # shows in the admin's Required box
        assert "5 bottles" in c.get("/api/quantities", params={"kind": "order"}, headers=e).json()  # its own memory
        assert "5 bottles" not in c.get("/api/quantities", params={"kind": "left"}, headers=e).json()
        # The employee can change it on their own item, not on someone else's
        assert c.put(f"/api/logs/{lid}", json={"order_qty": "10 bottles"}, headers=e).status_code == 200
        assert c.put(f"/api/logs/{lid}", json={"order_qty": "1"}, headers=m).status_code in (403, 404)
        row = [x for x in c.get("/api/logs", headers=a).json() if x["id"] == lid][0]
        assert row["order_qty"] == "10 bottles"


def test_whatsapp_list_leaves_out_ordered_items(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        sid = c.post("/api/suppliers", json={"name": "Kishoram"}, headers=a).json()["id"]
        ids = []
        for n in ("Dolo 650", "Pan 40"):
            med = c.post("/api/medicines", json={"name": n, "default_supplier_id": sid}, headers=a).json()
            ids.append(c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": n, "quantity": "1", "category": "ethical"}, headers=e).json()["id"])
        c.post("/api/logs/order-bulk", json={"supplier_id": sid, "log_ids": ids, "ordered": True}, headers=a)
        r = c.get("/api/logs/export/text", params={"supplier_id": sid}, headers=a).json()
        assert r["count"] == 0 and r["ordered"] == 2 and "Dolo" not in r["text"]
        # A new item noted the same evening: only it goes in the next list
        med = c.post("/api/medicines", json={"name": "Softvisc 10ml", "default_supplier_id": sid}, headers=a).json()
        c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": "Softvisc 10ml", "quantity": "Nil", "order_qty": "5 bottles", "category": "ethical"}, headers=e)
        r = c.get("/api/logs/export/text", params={"supplier_id": sid}, headers=a).json()
        assert r["count"] == 1 and "1. Softvisc 10ml — 5 bottles" in r["text"] and "Dolo" not in r["text"] and "Pan 40" not in r["text"]
        assert "Softvisc" in c.get("/api/logs/export/text", headers=a).json()["text"]
        assert c.get("/api/logs/export/pdf", headers=a).status_code == 200


def test_send_to_another_supplier_makes_it_the_default(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        wrong = c.post("/api/suppliers", json={"name": "Kishoram"}, headers=a).json()["id"]
        right = c.post("/api/suppliers", json={"name": "Mahaveer"}, headers=a).json()["id"]
        med = c.post("/api/medicines", json={"name": "Softvisc 10ml", "default_supplier_id": wrong}, headers=a).json()
        lid = c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": "Softvisc 10ml", "quantity": "Nil", "category": "ethical"}, headers=e).json()["id"]
        r = c.put(f"/api/logs/{lid}/assign", json={"supplier_id": right, "from_supplier_id": wrong, "remember": True, "forget_from": True}, headers=a).json()
        assert [s["id"] for s in r["suppliers"]] == [right] and r["learned"]
        m = [x for x in c.get("/api/medicines", headers=a).json() if x["id"] == med["id"]][0]
        assert m["default_supplier_name"] == "Mahaveer" and m["other_suppliers"] == []  # the wrong one is forgotten
        # Next time it is noted it goes to the right list by itself
        l2 = c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": "Softvisc 10ml", "quantity": "1", "category": "ethical"}, headers=e).json()["id"]
        assert [s["id"] for s in [x for x in c.get("/api/logs", headers=a).json() if x["id"] == l2][0]["suppliers"]] == [right]
        # Undo puts everything back
        assert c.post(f"/api/undo/{r['undo']}", headers=a).status_code == 200
        m = [x for x in c.get("/api/medicines", headers=a).json() if x["id"] == med["id"]][0]
        assert m["default_supplier_name"] == "Kishoram"


def test_deletes_can_be_undone(tmp_path, monkeypatch):
    """Customer orders, refills, H1 entries and credit entries: delete with no "Are you sure?", Undo puts them back."""
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        o = c.post("/api/customer-orders", json={"customer": "Sharma ji", "phone": "9876543210", "medicine_name": "Thyronorm 50", "quantity": "2", "category": "ethical"}, headers=e).json()
        tok = c.delete(f"/api/customer-orders/{o['id']}", headers=e).json()["quick_undo"]
        assert c.get("/api/customer-orders", headers=e).json() == []
        assert c.post(f"/api/undo/quick/{tok}", headers=e).status_code == 200
        assert [x["id"] for x in c.get("/api/customer-orders", headers=e).json()] == [o["id"]]

        rf = c.post("/api/refills", json={"customer": "Gupta", "phone": "9999988888", "medicines": "Glycomet 500", "every_days": 30,
                                          "next_due": date.today().isoformat()}, headers=e).json()
        tok = c.delete(f"/api/refills/{rf['id']}", headers=e).json()["quick_undo"]
        assert c.post(f"/api/undo/quick/{tok}", headers=e).status_code == 200
        assert any(x["id"] == rf["id"] for x in c.get("/api/refills", headers=e).json())

        h = c.post("/api/h1", json={"patient": "Ramesh", "medicine_name": "Azithral 500", "quantity": "1"}, headers=e).json()
        tok = c.delete(f"/api/h1/{h['id']}", headers=a).json()["quick_undo"]
        assert c.get("/api/h1", headers=a).json()["items"] == []
        assert c.post(f"/api/undo/quick/{tok}", headers=a).status_code == 200
        assert c.get("/api/h1", headers=a).json()["items"][0]["id"] == h["id"]

        cu = c.post("/api/credit/customers", json={"name": "Verma"}, headers=e).json()
        det = c.post("/api/credit/entries", json={"customer_id": cu["id"], "kind": "gave", "amount": 250}, headers=e).json()
        eid = det["history"][0]["id"]
        r = c.delete(f"/api/credit/entries/{eid}", headers=e).json()
        assert r["balance"] == 0 and r["quick_undo"]
        assert c.post(f"/api/undo/quick/{r['quick_undo']}", headers=e).status_code == 200
        assert c.get(f"/api/credit/customers/{cu['id']}", headers=e).json()["balance"] == 250


def test_one_search_for_everything(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        sup = c.post("/api/suppliers", json={"name": "Dolo Distributors"}, headers=a).json()
        c.post("/api/medicines", json={"name": "Dolo 650", "default_supplier_id": sup["id"]}, headers=a)
        c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical"}, headers=e)
        c.post("/api/customer-orders", json={"customer": "Dolly", "phone": "9876543210", "medicine_name": "Thyronorm", "quantity": "1",
                                             "category": "ethical"}, headers=e)
        c.post("/api/credit/customers", json={"name": "Verma", "phone": "9123456789"}, headers=e)
        r = c.get("/api/find?q=dolo", headers=a).json()
        assert r["medicines"][0]["name"] == "Dolo 650" and r["medicines"][0]["supplier"] == "Dolo Distributors"
        assert r["items"][0]["medicine_name"] == "Dolo 650"
        assert r["suppliers"][0]["name"] == "Dolo Distributors"
        r = c.get("/api/find?q=dolo", headers=e).json()
        assert r["suppliers"] == [] and "supplier" not in r["medicines"][0] and "default_supplier_id" not in r["medicines"][0]
        assert c.get("/api/find?q=dolly", headers=e).json()["orders"][0]["customer"] == "Dolly"
        assert c.get("/api/find?q=91234", headers=e).json()["customers"][0]["name"] == "Verma"
        assert c.get("/api/find?q=d", headers=e).json()["medicines"] == []
