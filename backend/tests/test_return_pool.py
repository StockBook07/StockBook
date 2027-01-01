"""Item Return List → Unsorted items: noted without a supplier, sorted by the admin, saved with one Save."""
from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


def test_unsorted_items_are_saved_only_with_save(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        hind = c.post("/api/suppliers", json={"name": "HIND PHARMACEUTICAL TRADERS"}, headers=a).json()["id"]
        c.post("/api/medicines", json={"name": "LUMA SIP GLOW", "default_supplier_id": hind}, headers=a)
        meds = lambda: {m["name"] for m in c.get("/api/medicines", headers=a).json()["items"]} if isinstance(
            c.get("/api/medicines", headers=a).json(), dict) else {m["name"] for m in c.get("/api/medicines", headers=a).json()}
        before = meds()

        # An employee notes items one by one and pastes many at once (Excel tabs, commas, a heading row)
        r = c.post("/api/returns/pool", json={"medicine_name": "LUMA SIP GLOW", "quantity": "2×15", "mrp": "120"}, headers=e)
        assert r.status_code == 200 and "supplier_name" not in r.json()
        pasted = "Name\tQty\tPacking\tMRP\nBERBERIS VULGARIS Q\t1\t\t95\nNEWCURE 500 TAB, 3, 10, 45.5\nPLAIN ITEM\n"
        assert c.post("/api/returns/pool/paste", json={"text": pasted}, headers=e).json() == {"added": 3}
        items = c.get("/api/returns/pool", headers=a).json()
        assert [i["medicine_name"] for i in items] == ["LUMA SIP GLOW", "BERBERIS VULGARIS Q", "NEWCURE 500 TAB", "PLAIN ITEM"]
        assert items[2]["quantity"] == "3×10" and items[2]["mrp"] == "45.50"
        assert items[0]["suggested_name"] == "HIND PHARMACEUTICAL TRADERS"  # admin sees the usual supplier
        assert "suggested_name" not in c.get("/api/returns/pool", headers=e).json()[0]
        # Employees can't sort or save
        assert c.post("/api/returns/pool/assign", json={"ids": [items[1]["id"]], "supplier_name": "X"}, headers=e).status_code == 403
        assert c.post("/api/returns/pool/save", headers=e).status_code == 403

        # Sorting: suggested ones, a new party typed in, nothing saved yet
        assert c.post("/api/returns/pool/suggested", headers=a).json() == {"moved": 1}
        got = c.post("/api/returns/pool/assign", json={"ids": [items[1]["id"], items[2]["id"]], "supplier_name": "Kesho Ram"}, headers=a).json()
        assert got["supplier_id"] is None and got["supplier_name"] == "KESHO RAM"
        assert meds() == before
        assert c.get("/api/returns", headers=a).json() == []
        assert "KESHO RAM" not in {s["name"] for s in c.get("/api/suppliers", headers=a).json()}

        # Save: sorted items go to the suppliers' return lists and the Medicine Database; PLAIN ITEM stays
        out = c.post("/api/returns/pool/save", headers=a).json()
        assert (out["saved"], out["suppliers"], out["new"], out["left"]) == (3, 2, 2, 1)
        lists = {}
        for r in c.get("/api/returns", headers=a).json():
            lists.setdefault(r["supplier_name"], []).append(r["medicine_name"])
        assert lists == {"HIND PHARMACEUTICAL TRADERS": ["LUMA SIP GLOW"], "KESHO RAM": ["BERBERIS VULGARIS Q", "NEWCURE 500 TAB"]}
        assert {"BERBERIS VULGARIS Q", "NEWCURE 500 TAB"} <= meds() and "PLAIN ITEM" not in meds()
        assert [i["medicine_name"] for i in c.get("/api/returns/pool", headers=a).json()] == ["PLAIN ITEM"]

        # Undo of Save (Activity) puts everything back as it was
        act = next(x for x in c.get("/api/activity", headers=a).json()["items"] if x["action"] == "Saved sorted return items") \
            if isinstance(c.get("/api/activity", headers=a).json(), dict) else \
            next(x for x in c.get("/api/activity", headers=a).json() if x["action"] == "Saved sorted return items")
        assert c.post(f"/api/activity/{act['id']}/undo", headers=a).status_code == 200
        assert len(c.get("/api/returns/pool", headers=a).json()) == 4
        assert c.get("/api/returns", headers=a).json() == []
        assert "NEWCURE 500 TAB" not in meds()


def test_unsorted_items_edit_and_delete(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        p = c.post("/api/returns/pool", json={"medicine_name": "ITEM ONE", "quantity": "1"}, headers=e).json()
        q = c.put(f"/api/returns/pool/{p['id']}", json={"medicine_name": "ITEM TWO", "mrp": "₹1,200"}, headers=e).json()
        assert (q["medicine_name"], q["mrp"]) == ("ITEM TWO", "1200.00")
        c.post("/api/returns/pool", json={"medicine_name": "ITEM THREE"}, headers=a)
        assert c.post("/api/returns/pool/delete", json={"ids": [p["id"]]}, headers=e).status_code == 409  # an older app copy
        assert c.post("/api/returns/pool/delete", json={"ids": [p["id"]], "seen": {p["id"]: {"quantity": "1", "mrp": "1200.00"}}}, headers=e).json()["deleted"] == 1
        assert [i["medicine_name"] for i in c.get("/api/returns/pool", headers=a).json()] == ["ITEM THREE"]
        assert c.post("/api/returns/pool/save", headers=a).status_code == 400  # nothing sorted


def test_return_days_for_pdf(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    from datetime import datetime
    d4 = datetime(2026, 12, 4, 12, 0).astimezone().isoformat()
    d5 = datetime(2026, 12, 5, 9, 0).astimezone().isoformat()
    items = [{"medicine_name": "E", "created_at": d5}, {"medicine_name": "A", "created_at": d4}, {"medicine_name": "B", "created_at": d4}]
    days = server.return_days(items)
    assert [(day, [i["medicine_name"] for i in g]) for day, g in days] == [("4 December 2026", ["A", "B"]), ("5 December 2026", ["E"])]
    assert server.returns_pdf("Return List — X", "today", items)[:4] == b"%PDF"
    import io, zipfile
    doc = zipfile.ZipFile(io.BytesIO(server.returns_docx("Return List — X", "today", items))).read("word/document.xml").decode()
    assert doc.index("4 December 2026") < doc.index(">A<") < doc.index(">B<") < doc.index("5 December 2026") < doc.index(">E<")
