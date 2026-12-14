"""Packing, MRP and company from Tally's stock items: read on every sync, for new and existing items,
without undoing what the shop typed in Stockbook, plus the "fill all items again" button."""
import io
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402
from tally_import import pack_from_text, parse_tally_stream  # noqa: E402


def item(name, group="Primary", base="", alt="", conv="", den="", mrp=None, desc="", category="", udf=""):
    mrps = "".join(f"<MRPDETAILS.LIST><FROMDATE>{d}</FROMDATE><MRPRATEDETAILS.LIST><STATENAME>Any</STATENAME>"
                   f"<MRPRATE>{r}</MRPRATE></MRPRATEDETAILS.LIST></MRPDETAILS.LIST>" for d, r in (mrp or []))
    return (f'<STOCKITEM NAME="{name}"><PARENT>{group}</PARENT><CATEGORY>{category}</CATEGORY>'
            f'<BASEUNITS>{base}</BASEUNITS><ADDITIONALUNITS>{alt}</ADDITIONALUNITS>'
            f'<CONVERSION>{conv}</CONVERSION><DENOMINATOR>{den}</DENOMINATOR><DESCRIPTION>{desc}</DESCRIPTION>'
            f'<CLOSINGBALANCE> 5 Strip</CLOSINGBALANCE>{mrps}{udf}</STOCKITEM>').encode()


def xml(*items):
    return b"<ENVELOPE><BODY><DATA><COLLECTION>" + b"".join(items) + b"</COLLECTION></DATA></BODY></ENVELOPE>"


def details_of(*items):
    extra = {}
    parse_tally_stream(io.BytesIO(xml(*items)), extra=extra)
    return {n: d for n, _g, d in extra["details"]}


def test_packing_from_text():
    assert pack_from_text("Strip of 10 Tab") == "10 TAB"
    assert pack_from_text("1x15") == "15"
    assert pack_from_text("10'S") == "10"
    assert pack_from_text("100 ML") == "100 ML"
    assert pack_from_text("Strip") == ""
    assert pack_from_text("Pack of 1") == ""
    assert pack_from_text("DOLO 650 TAB 15'S", whole=False) == "15"
    assert pack_from_text("COUGH SYRUP 100 ML", whole=False) == ""  # an item name: only "1x10" / "10'S"


def test_details_read_from_stock_items():
    d = details_of(
        item("DOLO 650", base="Tab", alt="Strip", conv="1", den="15",
             mrp=[("20250401", "30.00/Strip"), ("20260401", "33.50/Strip"), ("20240401", "28.00/Strip")]),
        item("PAN 40", base="Strip of 10 Tab", alt="Box", conv="1", den="10", mrp=[("20260101", "155/Strip")]),
        item("BENADRYL", base="Nos", desc="100 ML bottle"),
        item("AZEE 500", base="Strip", category="Cipla Ltd",
             udf='<UDF_PACKING.LIST><UDF_PACKING>1x3</UDF_PACKING></UDF_PACKING.LIST>'
                 '<UDF_MANUFACTURER.LIST><UDF_MANUFACTURER>Cipla</UDF_MANUFACTURER></UDF_MANUFACTURER.LIST>'),
        item("CROCIN 10'S", base="Strip"),
        item("PLAIN ITEM", base="Nos", category="Not Applicable"),
    )
    assert d["DOLO 650"]["pack"] == "15 TAB" and d["DOLO 650"]["mrp"] == "33.50"  # newest MRP date wins
    assert d["PAN 40"]["pack"] == "10 TAB" and d["PAN 40"]["mrp"] == "155.00"  # the unit itself, not the box
    assert d["BENADRYL"]["pack"] == "100 ML"
    assert d["AZEE 500"] == {"pack": "3", "mrp": "", "company": "Cipla", "category": "Cipla Ltd"}
    assert d["CROCIN 10'S"]["pack"] == "10"
    assert d["PLAIN ITEM"] == {"pack": "", "mrp": "", "company": "", "category": ""}


def _companies(n=60):
    """A Tally where stock groups are company names (the usual way pharmacies keep it)."""
    names = ["Sun Pharma", "Cipla", "Mankind", "Alkem", "Torrent", "Lupin"]
    return [item(f"MED {i}", group=names[i % len(names)], base="Strip of 10 Tab", mrp=[("20260401", f"{50 + i}")])
            for i in range(n)]


def meds(c, a, q):
    return {m["name"]: m for m in c.get("/api/medicines", params={"q": q}, headers=a).json()}


def test_new_and_existing_items_get_details(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = {"X-Stockbook-Key": c.get("/api/keys", headers=a).json()["tally_push_key"]["key"]}
        # An item already in Stockbook (one of the 16,000), with a company typed by the shop
        old = c.post("/api/medicines", json={"name": "MED 1", "company": "Typed Co"}, headers=a).json()
        c.post("/api/medicines", json={"name": "MED 2"}, headers=a)

        r = c.post("/api/tally/push", content=xml(*_companies()), headers=k).json()
        assert r["details_items"] == 60 and r["mrp_set"] == 60 and r["pack_set"] == 60
        assert r["company_set"] == 59  # every item but the one with a typed company
        m = meds(c, a, "MED")
        assert m["MED 1"]["company"] == "Typed Co" and m["MED 1"]["mrp"] == "51.00" and m["MED 1"]["pack"] == "10 TAB"
        assert m["MED 2"]["company"] == "Mankind" and m["MED 2"]["mrp"] == "52.00"
        assert m["MED 7"]["company"] == "Cipla"
        hist = c.get(f"/api/medicines/{old['id']}/mrps", headers=a).json()
        assert [(h["mrp"], h["source"]) for h in hist] == [("51.00", "Tally")]

        # The next sync (every 30 minutes) changes nothing and adds no MRP history
        r = c.post("/api/tally/push", content=xml(*_companies()), headers=k).json()
        assert (r["mrp_set"], r["pack_set"], r["company_set"]) == (0, 0, 0)

        # The shop changes packing / MRP in Stockbook: kept, until Tally's own value changes
        c.put(f"/api/medicines/{old['id']}", json={"name": "MED 1", "company": "Typed Co", "pack": "15", "mrp": "60"}, headers=a)
        c.post("/api/tally/push", content=xml(*_companies()), headers=k)
        assert meds(c, a, "MED 1")["MED 1"]["pack"] == "15" and meds(c, a, "MED 1")["MED 1"]["mrp"] == "60.00"
        items = _companies()
        items[1] = item("MED 1", group="Cipla", base="Strip of 10 Tab", mrp=[("20261201", "58")])
        r = c.post("/api/tally/push", content=xml(*items), headers=k).json()
        assert r["mrp_set"] == 1 and meds(c, a, "MED 1")["MED 1"]["mrp"] == "58.00"
        assert meds(c, a, "MED 1")["MED 1"]["pack"] == "15"  # Tally's packing didn't change
        assert [h["mrp"] for h in c.get(f"/api/medicines/{old['id']}/mrps", headers=a).json()][:2] == ["58.00", "60.00"]

        # Settings shows how many items have details; the activity says what was filled
        st = c.get("/api/tally/settings", headers=a).json()
        assert st["tally_details"]["mrp"] == 60 and st["tally_details"]["company"] == 60
        acts = [x["action"] for x in c.get("/api/activity", headers=a).json()]
        assert "Tally filled item details" in acts


def test_fill_all_again_and_company_choice(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = {"X-Stockbook-Key": c.get("/api/keys", headers=a).json()["tally_push_key"]["key"]}
        c.post("/api/tally/push", content=xml(*_companies()), headers=k)
        mid = meds(c, a, "MED 3")["MED 3"]["id"]
        c.put(f"/api/medicines/{mid}", json={"name": "MED 3", "company": "Wrong Co", "pack": "1", "mrp": "1"}, headers=a)

        # Employees can't; the admin asks, and the Tally computer is told to sync
        assert c.post("/api/tally/details", json={"refill": True}, headers=e).status_code == 403
        c.post("/api/tally/agent", json={"event": "check"}, headers=k)
        r = c.post("/api/tally/details", json={"refill": True}, headers=a).json()
        assert r["queued"] is True and r["tally_details_force"] == "1" and r["tally_agent_request"] == "new"
        assert c.post("/api/tally/agent", json={"event": "check"}, headers=k).json()["request"] == "new"
        res = c.post("/api/tally/push", content=xml(*_companies()), headers=k).json()
        assert (res["mrp_set"], res["pack_set"], res["company_set"]) == (1, 1, 1)
        m = meds(c, a, "MED 3")["MED 3"]
        assert (m["company"], m["pack"], m["mrp"]) == ("Alkem", "10 TAB", "53.00")
        c.post("/api/tally/agent", json={"event": "done", "text": "OK"}, headers=k)
        assert c.get("/api/tally/settings", headers=a).json()["tally_details_force"] == ""

        # Company: "Off" leaves companies alone; a bad choice is refused
        assert c.post("/api/tally/details", json={"company_from": "nonsense"}, headers=a).status_code == 400
        assert c.post("/api/tally/details", json={"company_from": "off"}, headers=a).json()["tally_company_from"] == "off"
        c.put(f"/api/medicines/{mid}", json={"name": "MED 3", "company": ""}, headers=a)
        c.post("/api/tally/push", content=xml(*_companies()), headers=k)
        assert meds(c, a, "MED 3")["MED 3"]["company"] == ""


def test_groups_that_are_not_companies_are_ignored(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = {"X-Stockbook-Key": c.get("/api/keys", headers=a).json()["tally_push_key"]["key"]}
        forms = ["Tablets", "Syrup", "Injection", "General", "Primary"]
        items = [item(f"ITEM {i}", group=forms[i % 5], base="Strip of 10 Tab") for i in range(60)]
        items.append(item("ITEM X", group="Tablets", category="Zydus Cadila", base="Nos"))
        r = c.post("/api/tally/push", content=xml(*items), headers=k).json()
        m = meds(c, a, "ITEM")
        assert m["ITEM 1"]["company"] == "" and m["ITEM 1"]["pack"] == "10 TAB"
        assert m["ITEM X"]["company"] == "Zydus Cadila"  # a stock category that is a company name
        assert r["company_set"] == 1


def test_direct_sync_reads_details_and_falls_back_on_old_tally(tmp_path, monkeypatch):
    import tally_sync
    server = make_app(tmp_path, monkeypatch)
    asked = []

    def fake_post(url, body):
        asked.append(body)
        if "StockbookStockItems" in body:
            if "MRPDetails" in body:
                return b"<ENVELOPE><LINEERROR>Unknown field MRPDetails</LINEERROR></ENVELOPE>"
            return xml(item("OLD TALLY ITEM"))
        return b"<ENVELOPE></ENVELOPE>"

    monkeypatch.setattr(tally_sync, "_post", fake_post)
    items, stock, details = tally_sync.fetch_items_and_stock("http://localhost:9000")
    assert [n for n, _g in items] == ["OLD TALLY ITEM"] and len(details) == 1
    assert sum("StockbookStockItems" in b for b in asked) == 2  # asked again with the basic fields

    def good_post(url, body):
        if "StockbookStockItems" in body:
            return xml(item("NEW TALLY ITEM", base="Strip of 15 Tab", mrp=[("20260401", "40")]))
        return b"<ENVELOPE></ENVELOPE>"

    monkeypatch.setattr(tally_sync, "_post", good_post)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        r = c.post("/api/tally/sync", params={"wait": True}, headers=a)
        assert r.status_code == 200, r.text
        assert r.json()["mrp_set"] == 1 and r.json()["pack_set"] == 1
        m = meds(c, a, "NEW TALLY")["NEW TALLY ITEM"]
        assert (m["pack"], m["mrp"]) == ("15 TAB", "40.00")
