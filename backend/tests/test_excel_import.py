"""Excel import in the shape of a Tally 'supplier-wise item list' workbook:
a summary sheet first, then Supplier/Item pairs, a grouped sheet with blank
supplier cells, and a names-only sheet."""
import io
import sys
import importlib
from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient


def workbook() -> bytes:
    wb = openpyxl.Workbook()
    s = wb.active
    s.title = "Supplier Summary"
    s.append(["Supplier Name", "Distinct Items Purchased"])
    s.append(["AHUJA PHARMA", 3])
    s.append(["JAI SHREE MEDICOS", 2])
    pairs = wb.create_sheet("Supplier-Item Details")
    pairs.append(["Supplier Name", "Distinct Item"])
    for sup, item in [
        ("AHUJA PHARMA", "AMLONG 5MG (30TAB)"), ("AHUJA PHARMA", "AVAS-20MG (TAB)"), ("AHUJA PHARMA", "BRIGREL TAB"),
        ("JAI SHREE MEDICOS", "AMLONG 5MG (30TAB)"), ("JAI SHREE MEDICOS", "ONLY JAI ITEM"),
        ("SMALL  AGENCY", "AVAS-20MG (TAB)"),
    ]:
        pairs.append([sup, item])
    grouped = wb.create_sheet("Distinct Item List")
    grouped.append(["Supplier Name", "Distinct Item"])
    grouped.append(["AHUJA PHARMA", "AMLONG 5MG (30TAB)"])
    grouped.append([None, "AVAS-20MG (TAB)"])
    names = wb.create_sheet("Unique Medicine List")
    names.append(["Unique Item Name"])
    names.append(["AMLONG 5MG (30TAB)"])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def grouped_only() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Party Name", "Item Name", "Company"])
    ws.append(["KESHO RAM & SONS", "DOLO 650", "Micro Labs"])
    ws.append([None, "PAN 40", "Alkem"])
    ws.append(["SACHDEVA PHARMA", "CROCIN", "GSK"])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_excel_supplier_item_workbook(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCKBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ADMIN_USERNAME", "papa")
    monkeypatch.setenv("ADMIN_PASSWORD", "pw1234")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import server
    server = importlib.reload(server)

    with TestClient(server.app) as c:
        a = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]}
        # Admin already chose a default for AVAS before importing
        jai = c.post("/api/suppliers", json={"name": "Jai Shree Medicos"}, headers=a).json()["id"]  # different case
        c.post("/api/medicines", json={"name": "Avas-20mg (tab)", "default_supplier_id": jai}, headers=a)

        res = c.post("/api/medicines/import/xlsx", files={"file": ("list.xlsx", workbook())}, headers=a).json()
        # Picked the Supplier-Item Details sheet (has supplier column, most rows)
        assert res["added"] == 3 and res["updated"] == 1 and res["multi_supplier_items"] == 2, res
        sups = sorted(s["name"] for s in c.get("/api/suppliers", headers=a).json())
        assert sups == ["AHUJA PHARMA", "Jai Shree Medicos", "SMALL AGENCY"]  # case-insensitive match, spaces tidied
        meds = {m["name"].upper(): m for m in c.get("/api/medicines", headers=a).json()}
        # Several suppliers: the one with the most items in the file becomes default
        assert meds["AMLONG 5MG (30TAB)"]["default_supplier_name"] == "AHUJA PHARMA"
        assert meds["AMLONG 5MG (30TAB)"]["other_suppliers"] == ["Jai Shree Medicos"]
        assert meds["ONLY JAI ITEM"]["default_supplier_name"] == "Jai Shree Medicos"
        # Admin's existing default wasn't in the file's suppliers for AVAS -> replaced by heaviest
        assert meds["AVAS-20MG (TAB)"]["default_supplier_name"] == "AHUJA PHARMA"
        assert set(meds["AVAS-20MG (TAB)"]["other_suppliers"]) == {"SMALL AGENCY", "Jai Shree Medicos"}

        # If the admin's chosen default IS one of the listed suppliers, it's kept on re-import
        amlong = meds["AMLONG 5MG (30TAB)"]
        c.put(f"/api/medicines/{amlong['id']}", json={"name": amlong["name"], "company": "", "default_supplier_id": jai}, headers=a)
        again = c.post("/api/medicines/import/xlsx", files={"file": ("list.xlsx", workbook())}, headers=a).json()
        assert again["added"] == 0
        m = c.get("/api/medicines", params={"q": "AMLONG"}, headers=a).json()[0]
        assert m["default_supplier_name"] == "Jai Shree Medicos"

        # Grouped layout: blank supplier cell = same supplier as the row above; company column kept
        r = c.post("/api/medicines/import/xlsx", files={"file": ("g.xlsx", grouped_only())}, headers=a).json()
        assert r["added"] == 3
        pan = c.get("/api/medicines", params={"q": "PAN 40"}, headers=a).json()[0]
        assert pan["default_supplier_name"] == "KESHO RAM & SONS" and pan["company"] == "Alkem"

        # A sheet without any item column is refused with a clear message
        wb = openpyxl.Workbook(); wb.active.append(["Foo", "Bar"]); b = io.BytesIO(); wb.save(b)
        bad = c.post("/api/medicines/import/xlsx", files={"file": ("bad.xlsx", b.getvalue())}, headers=a)
        assert bad.status_code == 400 and "column" in bad.json()["detail"]
