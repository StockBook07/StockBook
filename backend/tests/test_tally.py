"""Tally Prime purchase-bill import + copy-to-another-supplier."""
import sys
import importlib
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tally_import import parse_purchase_bills  # noqa: E402


def voucher(guid, vtype, date, number, party, items, cancelled="No"):
    inv = "".join(
        f"""<ALLINVENTORYENTRIES.LIST>
              <STOCKITEMNAME>{i}</STOCKITEMNAME>
              <ACTUALQTY> 10 Strip</ACTUALQTY>
              <BATCHALLOCATIONS.LIST><BATCHNAME>B1</BATCHNAME></BATCHALLOCATIONS.LIST>
            </ALLINVENTORYENTRIES.LIST>"""
        for i in items
    )
    return f"""<TALLYMESSAGE xmlns:UDF="TallyUDF">
      <VOUCHER REMOTEID="{guid}" VCHTYPE="{vtype}" ACTION="Create">
        <DATE>{date}</DATE>
        <GUID>{guid}</GUID>
        <VOUCHERTYPENAME>{vtype}</VOUCHERTYPENAME>
        <VOUCHERNUMBER>{number}</VOUCHERNUMBER>
        <PARTYLEDGERNAME>{party}</PARTYLEDGERNAME>
        <ISCANCELLED>{cancelled}</ISCANCELLED>
        <NARRATION>Bill&#4; ref</NARRATION>
        <UDF:VCHREMARK.LIST DESC="`Remark`"><UDF:VCHREMARK>x</UDF:VCHREMARK></UDF:VCHREMARK.LIST>
        <LEDGERENTRIES.LIST><LEDGERNAME>{party}</LEDGERNAME><ISPARTYLEDGER>Yes</ISPARTYLEDGER></LEDGERENTRIES.LIST>
        {inv}
      </VOUCHER>
    </TALLYMESSAGE>"""


def tally_file(vouchers, encoding="utf-16"):
    body = "".join(vouchers)
    xml = f"""<?xml version="1.0" encoding="UTF-16"?>
<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER>
<BODY><IMPORTDATA><REQUESTDESC><REPORTNAME>Vouchers</REPORTNAME></REQUESTDESC>
<REQUESTDATA>{body}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>"""
    return xml.encode(encoding)


SAMPLE = tally_file([
    voucher("g1", "Purchase", "20261101", "P-1", "Kishoram Agencies", ["Dolo 650", "Pan 40"]),
    voucher("g2", "Purchase", "20261105", "P-2", "Kishoram Agencies", ["Dolo 650"]),
    voucher("g3", "Purchase", "20261110", "P-3", "Shree Medicos", ["Dolo 650", "Crocin Advance"]),
    voucher("g4", "Purchase", "20261111", "P-4", "Ghost Traders", ["Cancelled Item"], cancelled="Yes"),
    voucher("g5", "Purchase Order", "20261112", "PO-1", "Order Only Co", ["Ordered Item"]),
    voucher("g6", "Sales", "20261112", "S-1", "Some Customer", ["Dolo 650"]),
])


def test_parser_handles_tally_quirks():
    bills = list(parse_purchase_bills(SAMPLE))
    assert [b.party for b in bills] == ["Kishoram Agencies", "Kishoram Agencies", "Shree Medicos"]
    assert bills[0].items == ["Dolo 650", "Pan 40"]
    assert bills[0].date == "2026-11-01"
    # also plain UTF-8 without declaration
    utf8 = tally_file([voucher("x", "Purchase", "20260101", "1", "A", ["B"])], encoding="utf-8")
    assert [b.items for b in parse_purchase_bills(utf8)] == [["B"]]


def test_tally_import_and_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCKBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ADMIN_USERNAME", "papa")
    monkeypatch.setenv("ADMIN_PASSWORD", "pw1234")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    import server
    server = importlib.reload(server)

    with TestClient(server.app) as c:
        a = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]}
        c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "p12345"}, headers=a)
        e = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "ravi", "password": "p12345"}).json()["token"]}

        # A medicine that already has a default supplier set by the admin
        manual = c.post("/api/suppliers", json={"name": "Manual Choice"}, headers=a).json()["id"]
        c.post("/api/medicines", json={"name": "Pan 40", "company": "Alkem", "default_supplier_id": manual}, headers=a)

        r = c.post("/api/medicines/import/tally", files={"file": ("DayBook.xml", SAMPLE)}, headers=a)
        assert r.status_code == 200, r.text
        res = r.json()
        assert res["bills_found"] == 3 and res["bills_new"] == 3
        assert res["new_suppliers"] == 2  # Kishoram, Shree (cancelled/order/sales ignored)
        assert res["new_medicines"] == 2  # Dolo 650, Crocin Advance (Pan 40 existed)

        meds = {m["name"]: m for m in c.get("/api/medicines", headers=a).json()}
        assert set(meds) == {"Dolo 650", "Pan 40", "Crocin Advance"}
        # Dolo: 2 bills from Kishoram, 1 from Shree -> default Kishoram, Shree remembered as other
        assert meds["Dolo 650"]["default_supplier_name"] == "Kishoram Agencies"
        assert meds["Dolo 650"]["other_suppliers"] == ["Shree Medicos"]
        # Admin's own choice is respected; Tally party added as an alternative
        assert meds["Pan 40"]["default_supplier_name"] == "Manual Choice"
        assert meds["Pan 40"]["other_suppliers"] == ["Kishoram Agencies"]

        # Importing the same file again doesn't double count
        again = c.post("/api/medicines/import/tally", files={"file": ("DayBook.xml", SAMPLE)}, headers=a).json()
        assert again["bills_new"] == 0 and again["bills_already_imported"] == 3

        # Opt-in: make defaults follow Tally's most-used party
        newer = tally_file([voucher(f"n{i}", "Purchase", "20261113", f"N{i}", "Kishoram Agencies", ["Pan 40"]) for i in range(2)])
        c.post("/api/medicines/import/tally", files={"file": ("x.xml", newer)}, data={"update_defaults": "true"}, headers=a)
        pan = [m for m in c.get("/api/medicines", params={"q": "Pan 40"}, headers=a).json()][0]
        assert pan["default_supplier_name"] == "Kishoram Agencies"

        # Bad file
        assert c.post("/api/medicines/import/tally", files={"file": ("x.xml", b"not xml")}, headers=a).status_code == 400

        # Employee notes Dolo -> it goes into its default supplier's list; the others show as "also from"
        log = c.post("/api/logs", json={"medicine_name": "dolo 650", "quantity": "2", "category": "ethical"}, headers=e).json()
        sups = {s["name"]: s["id"] for s in c.get("/api/suppliers", headers=a).json()}
        assert "supplier_id" not in log and "ordered_supplier_id" not in log  # employee sees no supplier info
        names = lambda l: [s["name"] for s in l["suppliers"]]
        admin_log = c.get("/api/logs", headers=a).json()[0]
        assert names(admin_log) == ["Kishoram Agencies"]
        assert [s["name"] for s in admin_log["alt_suppliers"]] == ["Shree Medicos"]
        # One tap adds it to Shree's list too
        admin_log = c.post(f"/api/logs/{admin_log['id']}/suppliers", json={"supplier_id": sups["Shree Medicos"]}, headers=a).json()
        assert names(admin_log) == ["Kishoram Agencies", "Shree Medicos"]
        assert admin_log["ordered_supplier_id"] is None
        emp_view = c.get("/api/logs", headers=e).json()[0]
        assert not any(k in emp_view for k in ("suppliers", "alt_suppliers", "ordered_supplier_id", "supplier_id"))

        def export(sid=None):
            return c.get("/api/logs/export/text", params={"supplier_id": sid} if sid else {}, headers=a).json()["text"]
        assert "Dolo 650" in export(sups["Kishoram Agencies"]) and "Dolo 650" in export(sups["Shree Medicos"])

        # Tick "ordered" in Shree's list -> other lists show it crossed out; export only under Shree
        assert c.put(f"/api/logs/{log['id']}/order", json={"supplier_id": sups["Shree Medicos"]}, headers=e).status_code == 403
        o = c.put(f"/api/logs/{log['id']}/order", json={"supplier_id": sups["Shree Medicos"]}, headers=a).json()
        assert o["ordered_supplier_name"] == "Shree Medicos" and o["ordered_by_name"] == "Admin" and o["ordered_at"]
        # Once ordered it is left out of every WhatsApp list (so it isn't sent again)
        assert "Dolo 650" not in export(sups["Shree Medicos"]) and "Dolo 650" not in export(sups["Kishoram Agencies"])
        full = export()
        assert "Dolo 650" not in full and "*Kishoram Agencies*" not in full
        # Can't tick for a supplier the item isn't listed under
        assert c.put(f"/api/logs/{log['id']}/order", json={"supplier_id": sups["Manual Choice"]}, headers=a).status_code == 400
        # Untick -> back in both lists
        c.put(f"/api/logs/{log['id']}/order", json={"supplier_id": None}, headers=a)
        assert export().count("Dolo 650") == 2

        # Drag from Kishoram's list to Manual Choice: only that list changes
        moved = c.put(f"/api/logs/{log['id']}/assign",
                      json={"supplier_id": sups["Manual Choice"], "from_supplier_id": sups["Kishoram Agencies"]}, headers=a).json()
        assert names(moved) == ["Manual Choice", "Shree Medicos"]
        assert [s["name"] for s in moved["alt_suppliers"]] == ["Kishoram Agencies"]
        # Add it back to Kishoram's list too; never touches the medicine's default
        added = c.post(f"/api/logs/{log['id']}/suppliers", json={"supplier_id": sups["Kishoram Agencies"]}, headers=a).json()
        assert names(added) == ["Manual Choice", "Shree Medicos", "Kishoram Agencies"]
        dolo = c.get("/api/medicines", params={"q": "Dolo"}, headers=a).json()[0]
        assert dolo["default_supplier_name"] == "Kishoram Agencies"

        # Ordered to Shree, then Shree removed from the list -> tick cleared
        c.put(f"/api/logs/{log['id']}/order", json={"supplier_id": sups["Shree Medicos"]}, headers=a)
        r = c.delete(f"/api/logs/{log['id']}/suppliers/{sups['Shree Medicos']}", headers=a).json()
        assert names(r) == ["Manual Choice", "Kishoram Agencies"] and r["ordered_supplier_id"] is None

        # Clearing one supplier's column only takes items out of that list
        assert c.delete("/api/logs", params={"supplier_id": sups["Manual Choice"]}, headers=a).json()["deleted"] == 1
        assert names(c.get("/api/logs", headers=a).json()[0]) == ["Kishoram Agencies"]
        # Removing it from its last list deletes the item
        assert c.delete(f"/api/logs/{log['id']}/suppliers/{sups['Kishoram Agencies']}", headers=a).json()["deleted"] is True
        assert c.get("/api/logs", headers=a).json() == []

        # Dragging to Unassigned takes it out of every list
        l2 = c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "1"}, headers=a).json()
        assert names(l2) == ["Kishoram Agencies"]  # default list only
        un = c.put(f"/api/logs/{l2['id']}/assign", json={"supplier_id": None, "from_supplier_id": sups["Shree Medicos"]}, headers=a).json()
        assert un["suppliers"] == [] and un["status"] == "unassigned"
        # Deleting a supplier removes it from item lists
        c.post(f"/api/logs/{l2['id']}/suppliers", json={"supplier_id": sups["Shree Medicos"]}, headers=a)
        c.post(f"/api/logs/{l2['id']}/suppliers", json={"supplier_id": sups["Manual Choice"]}, headers=a)
        c.delete(f"/api/suppliers/{sups['Shree Medicos']}", headers=a)
        assert names(c.get("/api/logs", headers=a).json()[0]) == ["Manual Choice"]
