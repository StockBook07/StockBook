"""Packing, MRP and manufacturer from Tally, safely (Prompt 2.2):
- the parser never takes a future MRP, a per-tablet MRP or a strength as packing;
- a normal sync fills only medicines Tally created and values Tally gave before; the shop's own values stay;
- the ~16,000 existing medicines are filled only by a previewed bulk run, after a checked backup,
  with rows the admin can leave out, and a field-by-field roll back that keeps later edits;
- GUID links, renamed Tally items and names that match two medicines go to review, never guessed;
- each shop only ever sees its own data."""
import gzip
import hashlib
import io
import json
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402
from tally_import import mrp_value, pack_from_text, parse_tally_stream  # noqa: E402


def item(name, group="Primary", base="", alt="", conv="", den="", mrp=None, desc="", category="", udf="", guid=""):
    mrps = "".join(f"<MRPDETAILS.LIST><FROMDATE>{d}</FROMDATE><MRPRATEDETAILS.LIST><STATENAME>Any</STATENAME>"
                   f"<MRPRATE>{r}</MRPRATE></MRPRATEDETAILS.LIST></MRPDETAILS.LIST>" for d, r in (mrp or []))
    g = f"<GUID>{guid}</GUID>" if guid else ""
    return (f'<STOCKITEM NAME="{name}">{g}<PARENT>{group}</PARENT><CATEGORY>{category}</CATEGORY>'
            f'<BASEUNITS>{base}</BASEUNITS><ADDITIONALUNITS>{alt}</ADDITIONALUNITS>'
            f'<CONVERSION>{conv}</CONVERSION><DENOMINATOR>{den}</DENOMINATOR><DESCRIPTION>{desc}</DESCRIPTION>'
            f'<CLOSINGBALANCE> 5 Strip</CLOSINGBALANCE>{mrps}{udf}</STOCKITEM>').encode()


def xml(*items):
    return b"<ENVELOPE><BODY><DATA><COLLECTION>" + b"".join(items) + b"</COLLECTION></DATA></BODY></ENVELOPE>"


def details_of(*items):
    extra = {}
    parse_tally_stream(io.BytesIO(xml(*items)), extra=extra)
    return {n: d for n, _g, d in extra["details"]}


def key_of(c, a, password="pw1234"):
    return {"X-Stockbook-Key": c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": password}).json()["key"]}


def push(c, k, *items):
    r = c.post("/api/tally/push", content=xml(*items), headers=k)
    assert r.status_code == 200, r.text
    return r.json()


def meds(c, a, q):
    return {m["name"]: m for m in c.get("/api/medicines", params={"q": q}, headers=a).json()}


def new_med(c, a, name, **kw):
    r = c.post("/api/medicines", json={"name": name, **kw}, headers=a)
    assert r.status_code == 200, r.text
    return r.json()


def preview(c, a, mode, fields=("mrp", "pack", "company")):
    r = c.post("/api/tally/runs/preview", json={"mode": mode, "fields": list(fields)}, headers=a)
    assert r.status_code == 200, r.text
    return r.json()


def rows(c, a, run_id, **kw):
    kw.setdefault("limit", 500)
    return c.get(f"/api/tally/runs/{run_id}/rows", params=kw, headers=a).json()["rows"]


def apply(c, a, run_id, confirm=""):
    return c.post(f"/api/tally/runs/{run_id}/apply", params={"wait": True}, json={"confirm": confirm}, headers=a)


# ---------- parser ----------
def test_packing_rules_strength_is_not_packing():
    assert pack_from_text("Strip of 10 Tab") == "10 TAB"
    assert pack_from_text("1x15") == "15"
    assert pack_from_text("10x10") == "10x10"
    assert pack_from_text("10'S") == "10"
    assert pack_from_text("10 CAP") == "10 CAP"
    assert pack_from_text("100 ML") == "100 ML"
    assert pack_from_text("200 ML bottle") == "200 ML"
    assert pack_from_text("20 GM") == "20 GM"
    assert pack_from_text("1 VIAL") == "1 VIAL"
    for unsure in ("Strip", "Pack of 1", "500 MG", "Box of 10 Strip(s)", "Amoxy 228.5mg/5ml susp", "Dolo 650 Tab"):
        assert pack_from_text(unsure) == "", unsure
    assert pack_from_text("DOLO 650 TAB 15'S", whole=False) == "15"
    assert pack_from_text("COUGH SYRUP 100 ML", whole=False) == ""  # an item name: only "1x10" / "10'S"


def test_mrp_rules():
    assert mrp_value("55.00/Strip") == ("55.00", "Strip", "")
    assert mrp_value("-5")[2] == "zero or negative"
    assert mrp_value("0")[2] == "zero or negative"
    assert mrp_value("abc")[2] == "not a number"
    assert mrp_value("3.30/Tab")[2] == "per tablet"
    assert mrp_value("9999999")[2] == "too large"
    d = details_of(
        item("DOLO 650", base="Tab", alt="Strip", conv="1", den="15",
             mrp=[("20250401", "30.00/Strip"), ("20991231", "40/Strip"), ("20240401", "28.00/Strip")]),
        item("FUTURE ONLY", mrp=[("20991231", "40")]),
        item("PER TAB", mrp=[("20250101", "3.30/Tab")]),
        item("PAN 40", base="Strip of 10 Tab", alt="Box", conv="1", den="10", mrp=[("20260101", "155/Strip")]),
        item("AZEE 500", base="Strip", category="Cipla Ltd", guid="g-azee",
             udf='<UDF_PACKING.LIST><UDF_PACKING>1x3</UDF_PACKING></UDF_PACKING.LIST>'
                 '<UDF_MANUFACTURER.LIST><UDF_MANUFACTURER>Cipla</UDF_MANUFACTURER></UDF_MANUFACTURER.LIST>'),
        item("AMOXY 228.5MG/5ML SUSP", base="Nos"),
    )
    # the newest MRP that applies today; the 2099 one is not today's MRP
    assert d["DOLO 650"]["mrp"]["mrp"] == "30.00" and d["DOLO 650"]["mrp"]["from"] == "2025-04-01"
    assert d["DOLO 650"]["pack"] == "15 TAB" and d["DOLO 650"]["pack_src"] == "tally-units"
    assert d["FUTURE ONLY"]["mrp"]["mrp"] == "" and d["FUTURE ONLY"]["mrp"]["issue"].startswith("only a future MRP")
    assert d["PER TAB"]["mrp"]["mrp"] == "" and d["PER TAB"]["mrp"]["issue"] == "per tablet"
    assert d["PAN 40"]["pack"] == "10 TAB" and d["PAN 40"]["mrp"]["mrp"] == "155.00"
    assert d["AZEE 500"]["pack"] == "3" and d["AZEE 500"]["maker"] == "Cipla" and d["AZEE 500"]["guid"] == "g-azee"
    assert d["AZEE 500"]["custom"] == {"PACKING": "1x3", "MANUFACTURER": "Cipla"}
    assert d["AMOXY 228.5MG/5ML SUSP"]["pack"] == ""  # a strength, not a packing


# ---------- normal sync ----------
def _sixty(mrp_of=lambda i: f"{50 + i}"):
    names = ["Sun Pharma", "Cipla", "Mankind", "Alkem", "Torrent", "Lupin"]
    return [item(f"MED {i}", group=names[i % len(names)], base="Strip of 10 Tab", mrp=[("20260401", mrp_of(i))])
            for i in range(60)]


def test_normal_sync_fills_only_what_tally_looks_after(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = key_of(c, a)
        # Two of the shop's existing medicines (like the 16,000): one with a typed company
        old = new_med(c, a, "MED 1", company="Typed Co")
        new_med(c, a, "MED 2")

        r = push(c, k, *_sixty())
        assert r["details_items"] == 60 and r["matched"] == 60
        assert r["mrp_set"] == 58 and r["pack_set"] == 58  # only the 58 medicines Tally itself created
        assert r["company_set"] == 0                      # "auto": a stock group is not a verified manufacturer
        assert r["waiting_fill"] == 4                     # MED 1 / MED 2 MRP + packing wait for an approved bulk run
        m = meds(c, a, "MED")
        assert (m["MED 1"]["mrp"], m["MED 1"]["pack"], m["MED 1"]["company"]) == ("", "", "Typed Co")
        assert (m["MED 2"]["mrp"], m["MED 2"]["pack"]) == ("", "")
        assert (m["MED 7"]["mrp"], m["MED 7"]["pack"]) == ("57.00", "10 TAB")
        assert c.get(f"/api/medicines/{old['id']}/mrps", headers=a).json() == []

        # The next sync changes nothing
        r = push(c, k, *_sixty())
        assert (r["mrp_set"], r["pack_set"], r["company_set"]) == (0, 0, 0)

        # Tally changes MED 7's MRP: Tally gave the current value, so it follows (with MRP history)
        mid7 = m["MED 7"]["id"]
        r = push(c, k, *_sixty(lambda i: "61" if i == 7 else f"{50 + i}"))
        assert r["mrp_set"] == 1 and meds(c, a, "MED 7")["MED 7"]["mrp"] == "61.00"
        assert [h["mrp"] for h in c.get(f"/api/medicines/{mid7}/mrps", headers=a).json()][:2] == ["61.00", "57.00"]

        # The shop types its own MRP for MED 8: a manual override, never touched by a normal sync
        mid8 = m["MED 8"]["id"]
        c.put(f"/api/medicines/{mid8}", json={"name": "MED 8", "mrp": "60"}, headers=a)
        r = push(c, k, *_sixty(lambda i: "62" if i == 8 else ("61" if i == 7 else f"{50 + i}")))
        assert r["mrp_set"] == 0 and r["manual_kept"] >= 1
        assert meds(c, a, "MED 8")["MED 8"]["mrp"] == "60.00"

        # A missing or invalid Tally value never blanks a good value
        items = _sixty(lambda i: "61" if i == 7 else f"{50 + i}")
        items[7] = item("MED 7", group="Torrent", base="Nos", mrp=[("20260401", "3.30/Tab")])
        r = push(c, k, *items)
        assert r["invalid_mrp"] == 1
        assert (meds(c, a, "MED 7")["MED 7"]["mrp"], meds(c, a, "MED 7")["MED 7"]["pack"]) == ("61.00", "10 TAB")

        st = c.get("/api/tally/settings", headers=a).json()
        d = st["tally_details"]
        assert d["tally_items"] == 60 and d["with"]["mrp"] == 58 and d["missing"]["mrp"] == 2
        assert d["manual_overrides"] >= 1 and d["last_sync"]["details_items"] == 60
        assert st["tally_company_from"] == "auto"
        assert "Tally updated item details" in [x["action"] for x in c.get("/api/activity", headers=a).json()]


def test_old_connector_and_basic_fields_never_wipe_values(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = key_of(c, a)
        push(c, k, item("CALPOL", base="Strip of 15 Tab", mrp=[("20250101", "20")]))
        # An old connector / an old Tally sends only names and stock
        push(c, k, b'<STOCKITEM NAME="CALPOL"><PARENT>Primary</PARENT><CLOSINGBALANCE> 5 Strip</CLOSINGBALANCE></STOCKITEM>')
        m = meds(c, a, "CALPOL")["CALPOL"]
        assert (m["mrp"], m["pack"]) == ("20.00", "15 TAB")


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
    assert any("GUID" in b for b in asked)

    def good_post(url, body):
        if "StockbookStockItems" in body:
            return xml(item("NEW TALLY ITEM", base="Strip of 15 Tab", mrp=[("20260401", "40")], guid="g-new"))
        return b"<ENVELOPE></ENVELOPE>"

    monkeypatch.setattr(tally_sync, "_post", good_post)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        r = c.post("/api/tally/sync", params={"wait": True}, headers=a)
        assert r.status_code == 200, r.text
        assert r.json()["mrp_set"] == 1 and r.json()["pack_set"] == 1
        m = meds(c, a, "NEW TALLY")["NEW TALLY ITEM"]
        assert (m["pack"], m["mrp"]) == ("15 TAB", "40.00")

        def broken(url, body):
            raise tally_sync.TallyError("Tally is not open")

        monkeypatch.setattr(tally_sync, "_post", broken)
        c.post("/api/tally/sync", params={"wait": True}, headers=a)
        st = c.get("/api/tally/settings", headers=a).json()
        assert st["tally_last_fail_at"] and "not open" in st["tally_last_fail"]
        assert meds(c, a, "NEW TALLY")["NEW TALLY ITEM"]["mrp"] == "40.00"  # a failed sync changes nothing


# ---------- matching ----------
def test_guid_link_and_renamed_item_goes_to_review(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = key_of(c, a)
        push(c, k, item("CROCIN", base="Strip of 15 Tab", guid="G-1"))
        mid = meds(c, a, "CROCIN")["CROCIN"]["id"]
        # Renamed in Tally (same GUID): not a new medicine; a review item instead
        r = push(c, k, item("CROCIN ADVANCE", base="Strip of 15 Tab", guid="G-1"))
        assert r["renamed"] == 1
        assert list(meds(c, a, "CROCIN")) == ["CROCIN"]
        rev = c.get("/api/tally/review", headers=a).json()
        assert [(x["kind"], x["tally_name"], x["medicine_id"]) for x in rev] == [("renamed", "CROCIN ADVANCE", mid)]
        # The same rename again does not add a second review item
        push(c, k, item("CROCIN ADVANCE", base="Strip of 15 Tab", guid="G-1"))
        assert len(c.get("/api/tally/review", headers=a).json()) == 1
        assert c.post(f"/api/tally/review/{rev[0]['id']}", json={"action": "rename"}, headers=e).status_code == 403
        assert c.post(f"/api/tally/review/{rev[0]['id']}", json={"action": "rename"}, headers=a).status_code == 200
        assert meds(c, a, "CROCIN")["CROCIN ADVANCE"]["id"] == mid  # same medicine, same id
        assert c.get("/api/tally/review", headers=a).json() == []


def test_same_letters_two_medicines_is_ambiguous_never_guessed(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = key_of(c, a)
        m1 = new_med(c, a, "DOLO 650")
        # Older data can hold two medicines with the same letters (the app refuses a new one like that)
        m2 = new_med(c, a, "DOLO 650 X")
        with server.open_db() as conn:
            conn.execute("UPDATE medicines SET name = 'DOLO-650' WHERE id = ?", (m2["id"],))
        r = push(c, k, item("DOLO 650", base="Strip of 15 Tab", mrp=[("20250101", "30")], guid="G-D"),
                 item("DOLO 500", base="Strip of 10 Tab", mrp=[("20250101", "20")]))
        assert r["ambiguous"] == 1
        m = meds(c, a, "DOLO")
        assert m["DOLO 650"]["mrp"] == "" and m["DOLO-650"]["mrp"] == ""
        assert m["DOLO 500"]["mrp"] == "20.00"  # another strength is another medicine
        p = preview(c, a, "full")
        assert p["counts"]["ambiguous"] == 1
        amb = rows(c, a, p["id"], action="ambiguous")
        assert len(amb) == 1 and amb[0]["excluded"] == 1 and "2 medicines" in amb[0]["note"]
        # The admin says which one it is: linked by Tally's id from now on
        rev = c.get("/api/tally/review", headers=a).json()
        assert {x["id"] for x in rev[0]["candidates"]} == {m1["id"], m2["id"]}
        r = c.post(f"/api/tally/review/{rev[0]['id']}", json={"action": "link", "medicine_id": m2["id"]}, headers=a)
        assert r.status_code == 200, r.text
        push(c, k, item("DOLO 650", base="Strip of 15 Tab", mrp=[("20250101", "30")], guid="G-D"))
        p = preview(c, a, "fill", ["mrp"])
        upd = rows(c, a, p["id"], action="update")
        assert [(x["medicine_id"], x["new"]) for x in upd] == [(m2["id"], "30.00")]


# ---------- bulk runs ----------
def _shop(c, a, k):
    ids = {n: new_med(c, a, n, **kw)["id"] for n, kw in (
        ("ALPHA", {}), ("BETA", {"mrp": "70"}), ("GAMMA", {}), ("DELTA", {"pack": "20 TAB"}), ("EPSILON", {}))}
    push(c, k,
         item("ALPHA", base="Strip of 10 Tab", mrp=[("20250101", "40")]),
         item("BETA", base="Strip of 10 Tab", mrp=[("20250101", "75")]),
         item("GAMMA", base="Strip of 10 Tab", mrp=[("20250101", "2.50/Tab")]),
         item("DELTA", base="Strip of 15 Tab", mrp=[("20250101", "90")]),
         item("EPSILON", base="Nos", mrp=[("20991231", "99")]),
         item("ZETA NEW", base="Strip of 10 Tab", mrp=[("20250101", "12")]))
    return ids


def test_preview_modes_counts_and_actions(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = key_of(c, a)
        assert c.post("/api/tally/runs/preview", json={"mode": "fill"}, headers=a).status_code == 400  # no Tally data yet
        ids = _shop(c, a, k)
        assert c.post("/api/tally/runs/preview", json={"mode": "fill"}, headers=e).status_code == 403
        assert c.post("/api/tally/runs/preview", json={"mode": "sideways"}, headers=a).status_code == 400
        assert c.post("/api/tally/runs/preview", json={"mode": "fill", "fields": []}, headers=a).status_code == 400
        before = meds(c, a, "")

        p = preview(c, a, "fill", ["mrp", "pack"])
        cn = p["counts"]
        assert cn["tally_items"] == 6 and cn["matched"] == 6 and cn["new"] == 0  # ZETA NEW was created by the sync
        assert cn["invalid"] == 1                       # GAMMA's per-tablet MRP
        assert cn["update_mrp"] == 2                    # ALPHA, DELTA (empty); BETA has its own MRP
        assert cn["update_pack"] == 3                   # ALPHA, BETA, GAMMA; DELTA has its own; EPSILON "Nos" has none
        assert cn["manual_kept"] == 2                   # BETA MRP, DELTA packing
        by = {(x["med_name"], x["field"]): x for x in rows(c, a, p["id"])}
        assert by[("BETA", "mrp")]["action"] == "keep" and by[("BETA", "mrp")]["excluded"] == 1
        assert by[("DELTA", "pack")]["action"] == "keep"
        assert by[("GAMMA", "mrp")]["action"] == "invalid" and "per tablet" in by[("GAMMA", "mrp")]["note"]
        assert ("EPSILON", "mrp") not in by             # only a future MRP: nothing proposed
        assert by[("ALPHA", "mrp")]["old"] == "" and by[("ALPHA", "mrp")]["new"] == "40.00"
        assert by[("ALPHA", "mrp")]["source"] == "tally-mrp" and by[("ALPHA", "pack")]["source"] == "tally-units"
        assert meds(c, a, "") == before                 # a preview changes nothing

        p2 = preview(c, a, "refresh", ["mrp", "pack"])
        assert c.get(f"/api/tally/runs/{p['id']}", headers=a).json()["status"] == "cancelled"  # one open preview
        by = {(x["med_name"], x["field"]): x for x in rows(c, a, p2["id"])}
        assert by[("BETA", "mrp")]["action"] == "conflict" and by[("BETA", "mrp")]["excluded"] == 1
        assert p2["counts"]["conflicts"] == 2           # BETA MRP, DELTA packing

        p3 = preview(c, a, "full", ["mrp"])
        by = {(x["med_name"], x["field"]): x for x in rows(c, a, p3["id"])}
        assert by[("BETA", "mrp")]["action"] == "update" and by[("GAMMA", "mrp")]["action"] == "invalid"
        csv = c.get(f"/api/tally/runs/{p3['id']}/report.csv", headers=a)
        assert csv.status_code == 200 and "Medicine (Stockbook)" in csv.text and "BETA" in csv.text
        assert {m["id"] for m in meds(c, a, "").values()} >= set(ids.values())  # medicines keep their ids


def test_apply_with_backup_skip_changed_rollback_keeps_later_edits(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import tally_enrich
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = key_of(c, a)
        ids = _shop(c, a, k)
        p = preview(c, a, "refresh", ["mrp", "pack"])
        # Include BETA's MRP conflict; leave ALPHA's packing out
        n = c.post(f"/api/tally/runs/{p['id']}/choose", json={"action": "conflict", "field": "mrp", "include": True}, headers=a).json()
        assert n["changed_rows"] == 1
        alpha_pack = [x for x in rows(c, a, p["id"], q="ALPHA") if x["field"] == "pack"][0]
        c.post(f"/api/tally/runs/{p['id']}/choose", json={"row_ids": [alpha_pack["id"]], "include": False}, headers=a)
        # Invalid rows can never be included
        c.post(f"/api/tally/runs/{p['id']}/choose", json={"action": "invalid", "include": True}, headers=a)
        assert all(x["excluded"] == 1 for x in rows(c, a, p["id"], action="invalid"))

        # Someone edits ALPHA's MRP after the preview: that row is skipped, not overwritten
        c.put(f"/api/medicines/{ids['ALPHA']}", json={"name": "ALPHA", "mrp": "45"}, headers=a)
        assert c.post(f"/api/tally/runs/{p['id']}/apply", params={"wait": True}, json={}, headers=e).status_code == 403
        r = apply(c, a, p["id"])
        assert r.status_code == 200, r.text
        r = c.get(f"/api/tally/runs/{p['id']}", headers=a).json()
        assert r["status"] == "applied" and r["backup"]
        assert r["result"].get("changed") == 1
        m = meds(c, a, "")
        assert m["ALPHA"]["mrp"] == "45.00" and m["ALPHA"]["pack"] == ""
        assert m["BETA"]["mrp"] == "75.00" and m["BETA"]["pack"] == "10 TAB"
        assert m["GAMMA"]["mrp"] == "" and m["GAMMA"]["pack"] == "10 TAB"
        assert m["DELTA"]["mrp"] == "90.00" and m["DELTA"]["pack"] == "20 TAB"  # its own packing was a conflict, left out
        assert [h["mrp"] for h in c.get(f"/api/medicines/{ids['BETA']}/mrps", headers=a).json()][0] == "75.00"
        assert r["backup"].endswith(".db")
        assert list(tmp_path.rglob(r["backup"])) or list(Path(server.__file__).parent.rglob(r["backup"])), "backup exists"
        # Applying twice does nothing more
        assert apply(c, a, p["id"]).status_code == 400

        # Later edit to GAMMA's packing; then roll back packing only
        c.put(f"/api/medicines/{ids['GAMMA']}", json={"name": "GAMMA", "pack": "30 TAB"}, headers=a)
        assert c.post(f"/api/tally/runs/{p['id']}/rollback", json={"fields": ["pack"]}, headers=e).status_code == 403
        rb = c.post(f"/api/tally/runs/{p['id']}/rollback", json={"fields": ["pack"]}, headers=a).json()
        assert rb["kept"] == 1 and rb["rolled_back"] == 1  # BETA's packing back; GAMMA's later edit kept
        m = meds(c, a, "")
        assert m["GAMMA"]["pack"] == "30 TAB"
        assert m["BETA"]["pack"] == "" and m["BETA"]["mrp"] == "75.00"  # MRP not rolled back yet
        assert rb["run"]["status"] == "applied"        # MRP rows still applied
        rb = c.post(f"/api/tally/runs/{p['id']}/rollback", json={"fields": ["mrp"]}, headers=a).json()
        m = meds(c, a, "")
        assert m["BETA"]["mrp"] == "70.00" and m["DELTA"]["mrp"] == ""
        assert "75.00" not in [h["mrp"] for h in c.get(f"/api/medicines/{ids['BETA']}/mrps", headers=a).json()]
        assert rb["run"]["status"] == "rolled_back"
        acts = [x["action"] for x in c.get("/api/activity", headers=a).json()]
        assert "Tally bulk update applied" in acts and "Tally bulk update rolled back" in acts

        # Full refresh needs REFRESH typed
        p = preview(c, a, "full", ["mrp"])
        assert apply(c, a, p["id"]).status_code == 400
        assert apply(c, a, p["id"], "refresh").status_code == 200
        assert meds(c, a, "BETA")["BETA"]["mrp"] == "75.00"

        # One update at a time per shop
        busy = threading.Lock()
        busy.acquire()
        monkeypatch.setattr(tally_enrich, "lock_for", lambda shop: busy)
        p = preview(c, a, "fill", ["pack"])
        assert apply(c, a, p["id"]).status_code == 409


def test_interrupted_run_continues_and_failed_rows_retry(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import tally_enrich
    monkeypatch.setattr(tally_enrich, "BATCH", 2)
    monkeypatch.setattr(tally_enrich, "PAUSE", 0)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = key_of(c, a)
        _shop(c, a, k)
        p = preview(c, a, "fill", ["mrp", "pack"])
        chosen = p["chosen"]
        assert chosen == 5
        # The server stopped in the middle (status still "applying"); one row had failed
        old = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
        with server.open_db() as conn:
            conn.execute("UPDATE tally_runs SET status = 'applying', heartbeat = ?, applied_at = ? WHERE id = ?",
                         (datetime.now(timezone.utc).isoformat(), old, p["id"]))
            first = conn.execute("SELECT id FROM tally_run_rows WHERE run_id = ? AND excluded = 0 ORDER BY id LIMIT 1",
                                 (p["id"],)).fetchone()[0]
            conn.execute("UPDATE tally_run_rows SET state = 'error', error = 'test' WHERE id = ?", (first,))
        # While it still looks alive it can't be started twice
        assert apply(c, a, p["id"]).status_code == 400
        with server.open_db() as conn:
            conn.execute("UPDATE tally_runs SET heartbeat = ? WHERE id = ?", (old, p["id"]))
        r = apply(c, a, p["id"]).json()
        assert r["status"] == "applied" and r["states"] == {"applied": chosen - 1, "error": 1}
        # Retry the failed row
        assert c.post(f"/api/tally/runs/{p['id']}/retry", params={"wait": True}, headers=e).status_code == 403
        r = c.post(f"/api/tally/runs/{p['id']}/retry", params={"wait": True}, headers=a)
        assert r.status_code == 200, r.text
        assert r.json()["states"] == {"applied": chosen}
        assert c.post(f"/api/tally/runs/{p['id']}/retry", params={"wait": True}, headers=a).status_code == 400
        d = c.get("/api/tally/settings", headers=a).json()["tally_details"]
        assert d["runs"][0]["can_roll_back"] is True


def test_preview_older_than_a_day_is_refused(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        _shop(c, a, key_of(c, a))
        p = preview(c, a, "fill", ["mrp"])
        with server.open_db() as conn:
            conn.execute("UPDATE tally_runs SET created_at = ? WHERE id = ?",
                         ((datetime.now(timezone.utc) - timedelta(hours=30)).isoformat(), p["id"]))
        r = apply(c, a, p["id"])
        assert r.status_code == 400 and "day old" in r.json()["detail"]
        assert c.post(f"/api/tally/runs/{p['id']}/cancel", headers=a).json()["status"] == "cancelled"


# ---------- manufacturer ----------
def test_manufacturer_modes_mapping_and_distributors(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = key_of(c, a)
        c.post("/api/suppliers", json={"name": "Shree Distributors"}, headers=a)
        forms = ["Tablets", "Syrup", "Injection", "General", "Primary"]
        items = [item(f"ITEM {i}", group=forms[i % 5], base="Strip of 10 Tab") for i in range(10)]
        items += [item("ITEM SUN", group="Sun Pharma", base="Nos"),
                  item("ITEM DIST", group="Shree Distributors", base="Nos"),
                  item("ITEM UDF", group="Tablets", base="Nos",
                       udf="<UDF_MFR.LIST><UDF_MFR>Zydus Cadila</UDF_MFR></UDF_MFR.LIST>")]
        push(c, k, *items)
        m = meds(c, a, "ITEM")
        assert m["ITEM SUN"]["company"] == "" and m["ITEM 1"]["company"] == ""  # auto: groups are not trusted
        assert m["ITEM UDF"]["company"] == "Zydus Cadila"                         # a manufacturer field is

        assert c.put("/api/tally/details/settings", json={"company_from": "nonsense"}, headers=a).status_code == 400
        assert c.put("/api/tally/details/settings", json={"company_from": "group"}, headers=e).status_code == 403
        st = c.put("/api/tally/details/settings", json={"company_from": "group"}, headers=a).json()
        assert st["tally_company_from"] == "group"
        p = preview(c, a, "fill", ["company"])
        new = {x["med_name"]: x["new"] for x in rows(c, a, p["id"], action="update")}
        assert new == {"ITEM SUN": "Sun Pharma"}  # not "Tablets", not the distributor

        # Mapping: "Tablets" means nothing; the "Sun Pharma" group means "Sun Pharmaceutical Industries"
        cm = c.get("/api/tally/company-map", headers=a).json()
        assert [g for g in cm["group"] if g["value"] == "Tablets"][0]["looks_generic"] is True
        c.put("/api/tally/company-map", json={"kind": "group", "value": "Sun Pharma", "company": "Sun Pharmaceutical Industries"}, headers=a)
        c.put("/api/tally/details/settings", json={"company_from": "mapping"}, headers=a)
        p = preview(c, a, "fill", ["company"])
        new = {x["med_name"]: x["new"] for x in rows(c, a, p["id"], action="update")}
        assert new == {"ITEM SUN": "Sun Pharmaceutical Industries"}
        c.put("/api/tally/details/settings", json={"company_from": "off"}, headers=a)
        p = preview(c, a, "fill", ["company"])
        assert rows(c, a, p["id"], action="update") == []
        # A missing manufacturer doesn't hold up packing
        p = preview(c, a, "fill", ["pack", "company"])
        assert p["counts"]["valid_pack"] == 10 and p["counts"]["valid_company"] == 0


# ---------- shops are kept apart ----------
def test_each_shop_sees_only_its_own_tally_data(tmp_path, monkeypatch):
    from test_multishop import setup as ms_setup, new_shop, H
    server, sent = ms_setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com", "shop_name": "Garg Medicos"})
        s = H(new_shop(c, sent)["token"])
        ka, ks = key_of(c, a), key_of(c, s, "secret1")
        assert ka != ks
        c.cookies.clear()  # the Tally computer has no login cookie; its key alone says which shop
        new_med(c, a, "SHARED NAME")
        new_med(c, s, "SHARED NAME")
        push(c, ka, item("SHARED NAME", base="Strip of 10 Tab", mrp=[("20250101", "10")]))
        push(c, ks, item("SHARED NAME", base="Strip of 15 Tab", mrp=[("20250101", "99")]), item("ONLY SECOND", base="Nos"))
        pa = preview(c, a, "fill")
        ps = preview(c, s, "fill")
        assert pa["counts"]["tally_items"] == 1 and ps["counts"]["tally_items"] == 2
        assert apply(c, a, pa["id"]).status_code == 200
        assert meds(c, a, "SHARED")["SHARED NAME"]["mrp"] == "10.00"
        assert meds(c, s, "SHARED")["SHARED NAME"]["mrp"] == ""  # the other shop's medicine is untouched
        assert c.get(f"/api/tally/runs/{ps['id']}", headers=s).json()["status"] == "preview"
        assert "ONLY SECOND" not in meds(c, a, "ONLY")


# ---------- field discovery ----------
def test_field_discovery_is_read_only_summary(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = key_of(c, a)
        assert c.post("/api/tally/discovery/request", headers=a).status_code == 400  # Tally computer not seen yet
        c.post("/api/tally/agent", json={"event": "check", "version": "5"}, headers=k)
        assert c.post("/api/tally/discovery/request", headers=e).status_code == 403
        assert c.post("/api/tally/discovery/request", headers=a).status_code == 200
        assert c.post("/api/tally/agent", json={"event": "check", "version": "5"}, headers=k).json()["request"] == "discover"
        sample = xml(*[item(f"SECRET PRICE ITEM {i}", base="Strip of 10 Tab", guid=f"G{i}", mrp=[("20250101", "12")],
                            udf="<UDF_PACKSIZE.LIST><UDF_PACKSIZE>10's</UDF_PACKSIZE></UDF_PACKSIZE.LIST>")
                       for i in range(40)])
        assert c.post("/api/tally/discovery", content=sample).status_code == 401
        r = c.post("/api/tally/discovery", content=gzip.compress(sample), headers={**k, "X-Stockbook-Version": "5"})
        assert r.status_code == 200 and r.json()["items_read"] == 30
        rep = c.get("/api/tally/discovery", headers=a).json()
        found = {f["field"]: f["found"] for f in rep["fields"]}
        assert found["Tally item id (GUID)"] and found["MRP"] and found["Base unit"] and found["Packing (Tally field)"]
        assert not found["HSN code"] and not found["Batch number"]  # not in this sample: reported, never invented
        assert rep["custom_fields"][0]["tag"].endswith("UDF_PACKSIZE") and rep["connector"] == "5"
        assert len(json.dumps(rep)) < 20000  # a short summary; the items themselves are not kept
        assert all(len(t["example"]) <= 40 for f in rep["fields"] for t in f["tags"])
        assert meds(c, a, "SECRET") == {}  # nothing was added to the medicines


# ---------- connector updates ----------
def test_connector_update_offered_only_when_approved(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = key_of(c, a)
        body, approved, sha = server._agent_offer()
        in_repo = server._agent_script()[1]
        ans = c.post("/api/tally/agent", json={"event": "check", "version": "4"}, headers=k).json()
        assert ans["script_version"] == approved
        if approved != in_repo:
            # This version is not approved yet: nothing to download, no checksum
            assert body == b"" and sha == "" and "script_sha256" not in ans
            assert c.get("/api/tally/agent-script", headers=k).status_code == 404
        monkeypatch.setattr(server, "_agent_release", lambda: in_repo)
        body, approved, sha = server._agent_offer()
        assert approved == in_repo and body and len(sha) == 64
        ans = c.post("/api/tally/agent", json={"event": "check", "version": "4"}, headers=k).json()
        assert ans["script_version"] == in_repo and ans["script_sha256"] == sha
        r = c.get("/api/tally/agent-script", headers=k)
        assert r.status_code == 200 and r.headers["X-Script-SHA256"] == sha
        assert hashlib.sha256(r.content).hexdigest() == sha
        st = c.get("/api/tally/settings", headers=a).json()["tally_connector"]
        assert st["running"] == "4" and st["offered"] == in_repo
