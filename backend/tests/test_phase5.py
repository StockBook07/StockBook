import io
from datetime import date, timedelta
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def _send(c, a, name, data):
    return c.post("/api/medicines/import/file", files={"file": (name, data)}, headers=a)


def _meds(c, a):
    return {m["name"]: m for m in c.get("/api/medicines", headers=a).json()}


def test_marg_busy_import(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    from openpyxl import Workbook
    with TestClient(server.app) as c:
        a, e, _m = logins(c)

        # Marg-style Excel: title rows on top, then titles, a total row at the bottom
        wb = Workbook()
        ws = wb.active
        ws.append(["SHIV MEDICAL STORE"])
        ws.append(["Item Master List"])
        ws.append([])
        ws.append(["S.No", "Item Description", "Mfg Name", "Purchased From"])
        ws.append([1, "DOLO 650 TAB", "MICRO LABS", "Ramesh Pharma"])
        ws.append([2, "PAN 40", "ALKEM", ""])  # supplier repeats down
        ws.append([None, "Grand Total", None, None])
        buf = io.BytesIO()
        wb.save(buf)
        r = _send(c, a, "items.xlsx", buf.getvalue())
        assert r.status_code == 200, r.text
        assert r.json()["added"] == 2 and r.json()["suppliers_added"] == 1
        meds = _meds(c, a)
        assert "Grand Total" not in meds
        assert meds["PAN 40"]["company"] == "ALKEM"

        # An "Excel" file that is really a web page (Marg does this), with a purchase register's rates
        d1, d2, d3 = [(date.today() - timedelta(days=n)).strftime("%d-%m-%Y") for n in (8, 4, 6)]
        html = ("<html><body><table><tr><td colspan=5>Purchase Register</td></tr>"
                "<tr><th>Date</th><th>Party Name</th><th>Item Name</th><th>Qty</th><th>Free</th><th>Rate</th></tr>"
                "<tr><td>" + d1 + "</td><td>Gupta Medicos</td><td>DOLO 650 TAB</td><td>10</td><td>1</td><td>33.00</td></tr>"
                "<tr><td>" + d2 + "</td><td>Gupta Medicos</td><td>DOLO 650 TAB</td><td>10</td><td>0</td><td>31.50</td></tr>"
                "<tr><td>" + d3 + "</td><td>Ramesh Pharma</td><td>PAN 40</td><td>5</td><td></td><td>80</td></tr>"
                "</table></body></html>").encode()
        r = _send(c, a, "register.xls", html)
        assert r.status_code == 200, r.text
        assert r.json()["rates_saved"] == 2
        rates = c.get("/api/rates", params={"name": "DOLO 650 TAB"}, headers=a).json()
        rows = rates["rates"] if isinstance(rates, dict) else rates
        gupta = [x for x in rows if x["supplier"] == "Gupta Medicos"]
        assert gupta and gupta[0]["rate"] == 31.5 and gupta[0]["date"] == (date.today() - timedelta(days=4)).strftime("%Y-%m-%d")

        # Old Excel (.xls), Busy-style titles
        xlwt = pytest.importorskip("xlwt")
        book = xlwt.Workbook()
        sh = book.add_sheet("Items")
        for i, row in enumerate([["Busy Report"], ["Name of Item", "Manufacturer Name", "Supplier Name"],
                                 ["AZITHRAL 500", "ALEMBIC", "Gupta Medicos"]]):
            for j, v in enumerate(row):
                sh.write(i, j, v)
        buf = io.BytesIO()
        book.save(buf)
        r = _send(c, a, "busy.xls", buf.getvalue())
        assert r.status_code == 200, r.text
        assert r.json()["added"] == 1 and "AZITHRAL 500" in _meds(c, a)

        # Tab-separated text
        r = _send(c, a, "list.txt", "Product Name\tCompany\nCROCIN ADVANCE\tGSK\n".encode())
        assert r.status_code == 200 and r.json()["added"] == 1

        # Nothing that looks like a list
        r = _send(c, a, "x.csv", b"hello,world\n1,2\n")
        assert r.status_code == 400 and "medicine name" in r.json()["detail"]
        assert _send(c, e, "x.csv", b"name\nA\n").status_code == 403
        assert any(x["action"] == "Imported a medicine file" for x in c.get("/api/activity", headers=a).json())


def test_notebook_photo_to_list(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import notebook
    sent = []

    def fake(key, model, data, mime):
        sent.append((key, model, mime))
        return ('```json\n{"items": [{"name": "Dolo 650", "qty": "2", "company": "", "section": "ethical", "unclear": false},'
                '{"name": "Telvas AM", "qty": "nil", "company": "Aristo", "section": "ethical", "unclear": true},'
                '{"name": "", "qty": "1"}]}\n```')
    monkeypatch.setattr(notebook, "call_gemini", fake)
    jpg = b"\xff\xd8\xff\xe0" + b"0" * 100
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        assert c.get("/api/notebook/status", headers=e).json() == {"ready": False}
        r = c.post("/api/notebook/read", files={"files": ("p.jpg", jpg, "image/jpeg")}, headers=e)
        assert r.status_code == 400 and "Settings" in r.json()["detail"]

        assert c.put("/api/notebook/settings", json={"key": "short"}, headers=a).status_code == 400
        assert c.put("/api/notebook/settings", json={"key": "AIza" + "x" * 35}, headers=e).status_code == 403
        st = c.put("/api/notebook/settings", json={"key": "AIza" + "x" * 31 + "WXYZ"}, headers=a).json()
        assert st["has_key"] and st["key_end"] == "WXYZ" and "AIza" not in str(st)
        assert c.get("/api/notebook/status", headers=e).json() == {"ready": True}

        r = c.post("/api/notebook/read", files=[("files", ("p1.jpg", jpg, "image/jpeg")), ("files", ("p2.jpg", jpg, "image/jpeg"))], headers=e)
        assert r.status_code == 200, r.text
        assert r.json()["photos"] == 2 and r.json()["items"] == 4
        assert r.json()["text"].split("\n")[:3] == ["Ethical:", "Dolo 650 - 2", "Telvas AM (Aristo) - nil (?)"]
        assert sent[0][1] == notebook.DEFAULT_MODEL and sent[0][2] == "image/jpeg"
        assert c.get("/api/notebook/settings", headers=a).json()["month_photos"] == 2

        assert c.post("/api/notebook/read", files={"files": ("x.txt", b"hello", "text/plain")}, headers=e).status_code == 400
        c.put("/api/notebook/settings", json={"model": "gemini-x"}, headers=a)
        c.post("/api/notebook/read", files={"files": ("p.jpg", jpg, "image/jpeg")}, headers=a)
        assert sent[-1][1] == "gemini-x"
        assert not c.put("/api/notebook/settings", json={"remove_key": True}, headers=a).json()["has_key"]
