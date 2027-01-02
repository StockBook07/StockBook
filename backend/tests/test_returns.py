"""Item Return List: employees and admin note items to give back, grouped by supplier."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins, seen  # noqa: E402


def test_return_list(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        hpt = c.post("/api/suppliers", json={"name": "HIND PHARMACEUTICAL TRADERS"}, headers=a).json()["id"]
        med = c.post("/api/medicines", json={"name": "ARIP MT 2", "default_supplier_id": hpt}, headers=a).json()
        assert [s["name"] for s in c.get("/api/returns/suppliers", headers=a).json()] == ["HIND PHARMACEUTICAL TRADERS"]
        assert c.get("/api/returns/suppliers", headers=e).json() == []  # employees never see supplier names

        # An employee's items go on a list without a supplier (the admin picks it); MRP is tidied
        r1 = c.post("/api/returns", json={"medicine_id": med["id"], "medicine_name": "ARIP MT 2", "quantity": "2*15", "mrp": "120"}, headers=e).json()
        assert "supplier_name" not in r1 and "supplier_id" not in r1 and r1["mrp"] == "120.00" and r1["quantity"] == "2*15"
        assert [x["supplier_name"] for x in c.get("/api/returns", headers=a).json()] == [""]
        # Typed supplier: matched case-insensitively, or kept as typed
        r2 = c.post("/api/returns", json={"supplier_name": "hind pharmaceutical traders", "medicine_name": "Lumigan 0.01 (E/D)", "quantity": "2pc", "mrp": "₹745.08"}, headers=a).json()
        assert r2["supplier_id"] == hpt and r2["mrp"] == "745.08"
        r3 = c.post("/api/returns", json={"supplier_name": "new party", "medicine_name": "X", "quantity": "1"}, headers=a).json()
        # A new party name is added as a supplier (so the medicine can remember it)
        assert r3["supplier_id"] and r3["supplier_name"] == "NEW PARTY"
        # Employee typing a party is ignored (no supplier for X)
        r4 = c.post("/api/returns", json={"supplier_name": "HIND PHARMACEUTICAL TRADERS", "medicine_name": "Y"}, headers=e).json()
        assert c.delete(f"/api/returns/{r4['id']}", headers={**a, **seen(quantity=r4["quantity"], mrp=r4["mrp"])}).json()["ok"]
        emp_list = c.get("/api/returns", headers=m).json()
        assert len(emp_list) == 3 and all("supplier_name" not in x for x in emp_list)  # everyone sees the items, not the parties

        # Edit / delete: anyone in the team, also items someone else added
        assert c.put(f"/api/returns/{r1['id']}", json={"mrp": "121"}, headers={**m, **seen(mrp=r1["mrp"])}).json()["mrp"] == "121.00"
        assert c.put(f"/api/returns/{r1['id']}", json={"quantity": "3*15"}, headers={**e, **seen(quantity=r1["quantity"])}).json()["quantity"] == "3*15"
        assert c.delete(f"/api/returns/{r3['id']}", headers={**a, **seen(quantity=r3["quantity"], mrp=r3["mrp"])}).json()["ok"]
        assert len(c.get("/api/returns", headers=a).json()) == 2
        c.post("/api/returns/status", json={"ids": [r3["id"]], "status": "pending"}, headers=e)  # undo delete
        assert len(c.get("/api/returns", headers=a).json()) == 3

        # Given back to the party: moves to Returned; can be put back
        assert c.post("/api/returns/status", json={"ids": [r1["id"]], "status": "returned"}, headers=e).status_code == 403
        assert c.post("/api/returns/status", json={"ids": [r1["id"], r2["id"]], "status": "returned"}, headers=a).json()["updated"] == 2
        assert [x["id"] for x in c.get("/api/returns", headers=a).json()] == [r3["id"]]
        assert {x["id"] for x in c.get("/api/returns", params={"status": "returned"}, headers=a).json()} == {r1["id"], r2["id"]}
        c.post("/api/returns/status", json={"ids": [r2["id"]], "status": "pending"}, headers=a)
        assert len(c.get("/api/returns", headers=a).json()) == 2


def test_return_list_numbers(tmp_path, monkeypatch):
    """Lists are numbered (List 1, List 2 …) so employees can tell them apart without supplier names."""
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        ahuja = c.post("/api/suppliers", json={"name": "AHUJA ASSOCIATES"}, headers=a).json()["id"]
        hind = c.post("/api/suppliers", json={"name": "HIND PHARMACEUTICAL TRADERS"}, headers=a).json()["id"]
        m1 = c.post("/api/medicines", json={"name": "STROMAXX-P", "default_supplier_id": ahuja}, headers=a).json()
        m2 = c.post("/api/medicines", json={"name": "ATARAX 10MG", "default_supplier_id": hind}, headers=a).json()
        x = c.post("/api/returns", json={"medicine_id": m1["id"], "medicine_name": "STROMAXX-P", "quantity": "2x10"}, headers=e).json()
        # The supplier is not picked from the first item: the employee's items stay on their own list
        x2 = c.post("/api/returns", json={"medicine_id": m2["id"], "medicine_name": "ATARAX 10MG", "quantity": "1"}, headers=e).json()
        y = c.post("/api/returns", json={"medicine_name": "CALPOL", "quantity": "5*15", "new_list": True}, headers=e).json()
        assert (x["list_no"], x2["list_no"], y["list_no"]) == (1, 1, 2) and "supplier_name" not in y
        # Employee "Add items" on List 2 goes to that list
        z = c.post("/api/returns", json={"medicine_name": "DOLO 650", "list_no": 2}, headers=e).json()
        assert z["list_no"] == 2
        admin_view = {r["medicine_name"]: (r["list_no"], r["supplier_name"]) for r in c.get("/api/returns", headers=a).json()}
        assert admin_view["DOLO 650"] == (2, "") and admin_view["STROMAXX-P"] == (1, "") and admin_view["ATARAX 10MG"] == (1, "")
        # The admin picks the supplier of List 2; the employee's list keeps its number
        c.post("/api/returns/move", json={"ids": [y["id"], z["id"]], "supplier_name": "HIND PHARMACEUTICAL TRADERS"}, headers=a)
        admin_view = {r["medicine_name"]: (r["list_no"], r["supplier_name"]) for r in c.get("/api/returns", headers=a).json()}
        assert admin_view["DOLO 650"] == (2, "HIND PHARMACEUTICAL TRADERS") and admin_view["CALPOL"] == (2, "HIND PHARMACEUTICAL TRADERS")
        assert [r["list_no"] for r in c.get("/api/returns", headers=e).json()] == [1, 1, 2, 2]
        assert c.post("/api/returns", json={"medicine_name": "X", "list_no": 9}, headers=e).status_code == 400
        # List 1 given back: the next list becomes List 1
        c.post("/api/returns/status", json={"ids": [x["id"], x2["id"]], "status": "returned"}, headers=a)
        assert {r["list_no"] for r in c.get("/api/returns", headers=e).json()} == {1}



def test_return_memory_mrp_and_pack(tmp_path, monkeypatch):
    """Suggestions on the return list remember the last MRP and the packing (2×10 -> pack 10)."""
    server = make_app(tmp_path, monkeypatch)
    assert [server.pack_of(q) for q in ("2×10", "1*15", "2x10", "3 X 30", "2pc", "")] == ["10", "15", "10", "30", "", ""]
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        med = c.post("/api/medicines", json={"name": "STROMAXX-500 (TAB)"}, headers=a).json()
        c.post("/api/returns", json={"medicine_name": "stromaxx 500 tab", "quantity": "2×10", "mrp": "725"}, headers=e)
        s = c.get("/api/medicines/suggest", params={"q": "stroma", "returns": True}, headers=e).json()
        assert s[0]["id"] == med["id"] and s[0]["last_mrp"] == "725.00" and s[0]["pack"] == "10"
        assert "last_mrp" not in c.get("/api/medicines/suggest", params={"q": "stroma"}, headers=e).json()[0]


def test_return_details_follow_the_medicine_database(tmp_path, monkeypatch):
    """The MRP and packing filled in for a chosen medicine: the Medicine Database's, right after an edit."""
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        mid = c.post("/api/medicines", json={"name": "PROPYDERM NF CREAM", "company": "H&H"}, headers=a).json()["id"]
        details = lambda h=e: c.get(f"/api/medicines/{mid}/return-details", headers=h).json()
        assert details() == {}
        c.post("/api/returns", json={"medicine_name": "PROPYDERM NF CREAM", "quantity": "2×10", "mrp": "150"}, headers=e)
        assert details() == {"last_mrp": "150.00", "pack": "10"}
        r = c.put(f"/api/medicines/{mid}", json={"name": "PROPYDERM NF CREAM", "company": "H&H", "pack": "10GM", "mrp": "199"}, headers={**a, **seen(mrp="150.00")})
        assert r.status_code == 200
        assert details() == details(a) == {"last_mrp": "199.00", "pack": "10GM"}  # no supplier for employees
        assert c.get("/api/medicines/nope/return-details", headers=e).json() == {}
        c.cookies.clear()  # not logged in: refused
        assert c.get(f"/api/medicines/{mid}/return-details").status_code == 401


def test_put_back_list_stays_apart_until_merged(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        add = lambda name, party="GARG": c.post("/api/returns", json={"supplier_name": party, "medicine_name": name, "quantity": "1"}, headers=a).json()
        status = lambda items, s: c.post("/api/returns/status", json={"ids": [i["id"] for i in items], "status": s}, headers=a)
        merge = lambda items, h=a: c.post("/api/returns/merge", json={"ids": [i["id"] for i in items]}, headers=h)
        lists = lambda: {r["medicine_name"]: r["list_id"] for r in c.get("/api/returns", headers=a).json()}
        old = [add("OLD A"), add("OLD B")]
        status(old, "returned")
        new = add("NEW A")
        assert new["list_id"] != old[0]["list_id"]
        assert merge([new]).status_code == 400  # nothing to merge
        status(old, "pending")  # put back: the same supplier now has two lists
        assert lists()["OLD A"] == lists()["OLD B"] == old[0]["list_id"] != lists()["NEW A"]
        new2 = add("NEW B")  # a new item goes on the newest list, not the one put back
        assert new2["list_id"] == new["list_id"]

        other = add("OTHER", "GUPTA")
        assert merge([new, other]).status_code == 400  # different suppliers
        assert merge(old + [new], e).status_code == 403
        noted = {r["medicine_name"]: r["created_at"] for r in c.get("/api/returns", headers=a).json()}
        m = merge(old + [new]).json()  # NEW B isn't named, but it is on the same list
        assert (m["merged"], m["items"]) == (2, 4)
        now = lists()
        assert {now[n] for n in ("OLD A", "OLD B", "NEW A", "NEW B")} == {m["list_id"]} and now["OTHER"] == other["list_id"]
        assert noted == {r["medicine_name"]: r["created_at"] for r in c.get("/api/returns", headers=a).json()}  # days kept
        assert c.post(f"/api/activity/{m['activity_id']}/undo", params={"force": True}, headers=a).status_code == 200
        assert lists()["OLD A"] == old[0]["list_id"] and lists()["NEW A"] == lists()["NEW B"] == new["list_id"]


def test_export_with_or_without_item_dates(tmp_path, monkeypatch):
    """show_dates false: no heading for each day in the Word and PDF files, only today's date at the top."""
    import io
    import zipfile
    import entry_times
    server = make_app(tmp_path, monkeypatch)
    items = [{"medicine_name": "LATER", "quantity": "1", "mrp": "5", "created_at": "2026-12-09T06:00:00+00:00"},
             {"medicine_name": "FIRST", "quantity": "2", "mrp": "9", "created_at": "2026-12-04T06:00:00+00:00"}]
    assert [(d, [r["medicine_name"] for r in g]) for d, g in server.return_days(items)] == [
        ("4 December 2026", ["FIRST"]), ("9 December 2026", ["LATER"])]
    assert [(d, [r["medicine_name"] for r in g]) for d, g in server.return_days(items, False)] == [("", ["FIRST", "LATER"])]
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        rid = c.post("/api/returns", json={"supplier_name": "GARG", "medicine_name": "CROCIN", "quantity": "2", "mrp": "9"}, headers=a).json()["id"]
        now = entry_times.shop_now()
        day, top = f"{now.day} {now.strftime('%B %Y')}", now.strftime("%d %b %Y")

        def word(**extra):
            r = c.post("/api/returns/export/docx", json={"ids": [rid], **extra}, headers=a)
            return zipfile.ZipFile(io.BytesIO(r.content)).read("word/document.xml").decode()
        for doc in (word(), word(show_dates=True)):  # an older app that doesn't send the choice: as before
            assert "w:gridSpan" in doc and f">{day}<" in doc
        doc = word(show_dates=False)
        assert "w:gridSpan" not in doc and f">{top}<" in doc and "CROCIN" in doc
        r = c.post("/api/returns/export/pdf", json={"ids": [rid], "show_dates": False}, headers=a)
        assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_delete_whole_list_and_word_export(tmp_path, monkeypatch):
    import io
    import zipfile
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        ids = [c.post("/api/returns", json={"supplier_name": "KESHO RAM & SONS", "medicine_name": n, "quantity": q, "mrp": m}, headers=a).json()["id"]
               for n, q, m in (("REJOINT-T TAB", "2×15", "588.18"), ("Febustat 20", "7×15", "226.46"))]
        # Word file: table with bold headings, no total
        r = c.post("/api/returns/export/docx", json={"ids": ids}, headers=a)
        assert r.status_code == 200 and "return-list-KESHO-RAM-SONS.docx" in r.headers["content-disposition"]
        doc = zipfile.ZipFile(io.BytesIO(r.content)).read("word/document.xml").decode()
        assert "<w:tbl>" in doc and "Quantity" in doc and "Item Name" in doc and ">REJOINT-T<" in doc and ">TAB<" in doc
        assert "KESHO RAM &amp; SONS" in doc and "Total" not in doc and "2,761.58" not in doc
        # Small PDF with the same table, no total
        r = c.post("/api/returns/export/pdf", json={"ids": ids}, headers=a)
        assert r.status_code == 200 and r.content.startswith(b"%PDF") and len(r.content) < 6000
        assert "return-list-KESHO-RAM-SONS.pdf" in r.headers["content-disposition"]
        assert c.post("/api/returns/export/pdf", json={"ids": ids}, headers=e).status_code == 403
        assert c.post("/api/returns/export/docx", json={"ids": ids}, headers=e).status_code == 403
        # Delete the whole list; Undo brings it back
        assert c.post("/api/returns/bulk-delete", json={"ids": ids}, headers=e).status_code == 403
        d = c.post("/api/returns/bulk-delete", json={"ids": ids}, headers=a).json()
        assert d == {"deleted": 2, "previous": "pending"} and c.get("/api/returns", headers=a).json() == []
        c.post("/api/returns/status", json={"ids": ids, "status": "pending"}, headers=a)
        assert len(c.get("/api/returns", headers=a).json()) == 2


def test_change_supplier_of_whole_list(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        c.post("/api/suppliers", json={"name": "Gupta Medical Agencies"}, headers=a)
        ids = [c.post("/api/returns", json={"supplier_name": "KESHO RAM & SONS", "medicine_name": n, "quantity": "1", "mrp": "10"}, headers=a).json()["id"]
               for n in ("ONE TAB", "TWO TAB")]
        assert c.post("/api/returns/move", json={"ids": ids, "supplier_name": "gupta medical agencies"}, headers=e).status_code == 403
        r = c.post("/api/returns/move", json={"ids": ids, "supplier_name": "gupta medical agencies"}, headers=a).json()
        assert {k: r[k] for k in ("moved", "supplier_name", "previous", "learned")} == {
            "moved": 2, "supplier_name": "Gupta Medical Agencies", "previous": "KESHO RAM & SONS", "learned": 2}
        got = c.get("/api/returns", headers=a).json()
        assert {x["supplier_name"] for x in got} == {"Gupta Medical Agencies"} and all(x["supplier_id"] for x in got)
        # A new party name typed in, then no supplier
        assert c.post("/api/returns/move", json={"ids": ids, "supplier_name": "new party"}, headers=a).json()["supplier_name"] == "NEW PARTY"
        c.post("/api/returns/move", json={"ids": ids, "supplier_name": ""}, headers=a)
        assert {x["supplier_name"] for x in c.get("/api/returns", headers=a).json()} == {""}


def test_admin_supplier_is_remembered_with_mrp_and_packing(tmp_path, monkeypatch):
    """Employee list -> admin picks the supplier -> it becomes the medicines' default supplier; the MRP and
    packing are remembered on the medicine (old MRPs kept) and can be edited in the Medicine Database."""
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        hind = c.post("/api/suppliers", json={"name": "HIND PHARMACEUTICAL TRADERS"}, headers=a).json()["id"]
        old = c.post("/api/suppliers", json={"name": "OLD AGENCY"}, headers=a).json()["id"]
        med = c.post("/api/medicines", json={"name": "ARIP MT 2", "default_supplier_id": old}, headers=a).json()
        r1 = c.post("/api/returns", json={"medicine_id": med["id"], "medicine_name": "ARIP MT 2", "quantity": "2×15", "mrp": "268.12"}, headers=e).json()
        r2 = c.post("/api/returns", json={"medicine_name": "BRAND NEW SYRUP", "quantity": "1", "mrp": "99"}, headers=e).json()
        # Packing and MRP typed on the return list are in the Medicine Database straight away
        m = c.get("/api/medicines", params={"q": "ARIP"}, headers=a).json()[0]
        assert (m["pack"], m["mrp"], m["mrp_count"]) == ("15", "268.12", 1)
        # Admin picks the supplier for the employee's list
        res = c.post("/api/returns/move", json={"ids": [r1["id"], r2["id"]], "supplier_name": "HIND PHARMACEUTICAL TRADERS"}, headers=a).json()
        assert res["learned"] == 2
        meds = {x["name"]: x for x in c.get("/api/medicines", headers=a).json()}
        # It already had a default supplier: that stays, the return supplier is "also available from"
        assert meds["ARIP MT 2"]["default_supplier_id"] == old and meds["ARIP MT 2"]["other_supplier_ids"] == [hind]
        # A new item: added with the return supplier as its default
        assert meds["BRAND NEW SYRUP"]["default_supplier_id"] == hind and meds["BRAND NEW SYRUP"]["mrp"] == "99.00"
        # Next time: MRP and packing are suggested
        s = c.get("/api/medicines/suggest", params={"q": "arip", "returns": True}, headers=a).json()[0]
        assert (s["last_mrp"], s["pack"]) == ("268.12", "15")
        # A year later the MRP goes up: the new one is current, the old one is kept
        up = c.put(f"/api/medicines/{med['id']}", json={"name": "ARIP MT 2", "default_supplier_id": hind, "mrp": "289.50", "pack": "10"}, headers={**a, **seen(mrp="268.12")}).json()
        assert (up["mrp"], up["pack"], up["mrp_count"]) == ("289.50", "10", 2)
        hist = c.get(f"/api/medicines/{med['id']}/mrps", headers=a).json()
        assert [h["mrp"] for h in hist] == ["289.50", "268.12"] and hist[1]["source"] == "Return list"
        # A wrong MRP can be removed: the one before becomes current again
        after = c.delete(f"/api/medicines/{med['id']}/mrps/{hist[0]['id']}", headers=a).json()
        assert after["mrp"] == "268.12" and after["mrp_count"] == 1
        assert c.get(f"/api/medicines/{med['id']}/mrps", headers=e).status_code == 403


def test_admin_list_items_go_into_medicine_database(tmp_path, monkeypatch):
    """Admin makes a list for KESHO RAM: a new item is added with KESHO RAM as default supplier; an item that
    already has a default (JANKI DASS) keeps it and gets KESHO RAM under "Also available from"; MRP and packing saved.
    Items typed under 'Kesho Ram and Sons' use the existing supplier KESHO RAM & SONS."""
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        janki = c.post("/api/suppliers", json={"name": "JANKI DASS MEDICAL HOUSE"}, headers=a).json()["id"]
        kesho = c.post("/api/suppliers", json={"name": "KESHO RAM & SONS"}, headers=a).json()["id"]
        gtn = c.post("/api/medicines", json={"name": "GTN SORBITRATE CR 2.6MG", "default_supplier_id": janki}, headers=a).json()
        first = c.post("/api/returns", json={"supplier_name": "Kesho Ram and Sons", "medicine_name": "REJOINT-T TAB",
                                             "quantity": "2×15", "mrp": "588.18"}, headers=a).json()
        assert first["supplier_id"] == kesho and first["supplier_name"] == "KESHO RAM & SONS"
        # "Add items" on that list (also by an employee)
        c.post("/api/returns", json={"list_no": first["list_no"], "medicine_name": "GTN SORBITRATE CR 2.6MG",
                                     "quantity": "6 pc", "mrp": "345.15"}, headers=e)
        meds = {x["name"]: x for x in c.get("/api/medicines", headers=a).json()}
        new = meds["REJOINT-T TAB"]
        assert (new["default_supplier_id"], new["pack"], new["mrp"]) == (kesho, "15", "588.18")
        g = meds["GTN SORBITRATE CR 2.6MG"]
        assert g["id"] == gtn["id"] and g["default_supplier_id"] == janki and g["other_suppliers"] == ["KESHO RAM & SONS"]
        assert g["mrp"] == "345.15"


def test_old_return_lists_are_saved_once(tmp_path, monkeypatch):
    """Lists made before the memory existed are put into the Medicine Database at the next start."""
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.post("/api/returns", json={"supplier_name": "KESHO RAM & SONS", "medicine_name": "OCABILE 5 TAB", "quantity": "1×10", "mrp": "236"}, headers=a)
    with server.open_db() as conn:  # as it was before: nothing remembered, flag not set
        conn.execute("DELETE FROM medicines")
        conn.execute("UPDATE returns SET medicine_id = NULL, supplier_id = NULL")
        conn.execute("DELETE FROM settings WHERE key = 'returns_learn_v2'")
    server.init_db()
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        m = c.get("/api/medicines", params={"q": "OCABILE"}, headers=a).json()[0]
        assert (m["default_supplier_name"], m["pack"], m["mrp"]) == ("KESHO RAM & SONS", "10", "236.00")
        act = next(x for x in c.get("/api/activity", headers=a).json() if x["action"] == "Saved return-list items in the Medicine Database")
        assert act["can_undo"] and "1 new" in act["details"]



def test_qty_memory_is_its_own(tmp_path, monkeypatch):
    """QTY boxes have their own memory: quantities typed before, not tied to any item."""
    server = make_app(tmp_path, monkeypatch)
    assert [server.qty_of(q) for q in ("2×10", "1*15", "2pc", " 1  strip ", "")] == ["2", "1", "2pc", "1 strip", ""]
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        assert c.get("/api/quantities", headers=e).json() == []
        med = c.post("/api/medicines", json={"name": "LUMIVOID ULTRA 30GM"}, headers=a).json()
        c.post("/api/returns", json={"medicine_id": med["id"], "medicine_name": "LUMIVOID ULTRA 30GM", "quantity": "2×10", "mrp": "999"}, headers=e)
        c.post("/api/returns", json={"medicine_name": "X", "quantity": "1pc"}, headers=e)
        c.post("/api/returns/pool", json={"medicine_name": "Y", "quantity": "1PC", "mrp": "5"}, headers=e)
        c.post("/api/returns/pool", json={"medicine_name": "Z", "quantity": "1 strip", "mrp": "5"}, headers=e)
        # Most used first ("1pc" twice, any case), then the newest; the packing part is left out
        assert c.get("/api/quantities", headers=e).json() == ["1pc", "1 strip", "2"]
        # Item suggestions no longer carry a QTY
        s = c.get("/api/medicines/suggest", params={"q": "lumivoid", "returns": True}, headers=e).json()[0]
        assert "last_qty" not in s and s["pack"] == "10"


def test_packing_is_read_from_a_quantity_said_with_a_word():
    import server
    cases = {"2×10": "10", "1*15": "15", "2x10": "10", "2 strips×10": "10", "1 piece×15": "15", "2 boxes×10": "10", "1 bottle×100 ml": "100",
             "2pc": "", "2 box": "", "2 box 10": "", "": ""}
    assert {q: server.pack_of(q) for q in cases} == cases
    kept = {"2×10": "2", "2 strips×10": "2 strips", "1 bottle×100 ml": "1 bottle", "2pc": "2pc", "2 box": "2 box"}
    assert {q: server.qty_of(q) for q in kept} == kept
