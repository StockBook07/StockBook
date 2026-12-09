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


def test_notebook_paid_plans(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCKBOOK_HQ_URL", "http://testserver")
    server = make_app(tmp_path, monkeypatch)
    import importlib
    import notebook
    importlib.reload(notebook)
    server = importlib.reload(server)
    sent = []

    def fake(key, model, data, mime):
        sent.append((key, model, mime))
        return ('```json\n{"items": [{"name": "Dolo 650", "qty": "2", "company": "", "section": "ethical", "unclear": false},'
                '{"name": "Telvas AM", "qty": "nil", "company": "Aristo", "section": "ethical", "unclear": true},'
                '{"name": "", "qty": "1"}]}\n```')
    monkeypatch.setattr(notebook, "call_gemini", fake)
    jpg = b"\xff\xd8\xff\xe0" + b"0" * 100
    b64 = __import__("base64").b64encode(jpg).decode()
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        # Free shop: no button, and reading is refused
        assert c.get("/api/notebook/status", headers=e).json() == {"ready": False}
        r = c.post("/api/notebook/read", files={"files": ("p.jpg", jpg, "image/jpeg")}, headers=e)
        assert r.status_code == 403 and "paid plans" in r.json()["detail"]

        # The owner's server (HQ): owner tools are there; employees can't use them
        v = c.get("/api/notebook/settings", headers=a).json()
        assert v["is_hq"] and v["owner"]["plans"] == notebook.DEFAULT_PLANS
        assert c.put("/api/notebook/settings", json={"key": "AIza" + "x" * 35}, headers=e).status_code == 403
        v = c.put("/api/notebook/settings", json={"key": "AIza" + "x" * 31 + "WXYZ"}, headers=a).json()
        assert v["owner"]["has_key"] and v["owner"]["key_end"] == "WXYZ" and "AIza" not in str(v)

        # The owner's own shop reads with no limit
        r = c.post("/api/notebook/read", files=[("files", ("p1.jpg", jpg, "image/jpeg")), ("files", ("p2.jpg", jpg, "image/jpeg"))], headers=e)
        assert r.status_code == 200, r.text
        assert r.json()["photos"] == 2 and r.json()["items"] == 4
        assert r.json()["text"].split("\n")[:3] == ["Ethical:", "Dolo 650 - 2", "Telvas AM (Aristo) - nil (?)"]
        assert c.get("/api/notebook/settings", headers=a).json()["owner"]["month_photos"] == 2

        # Plans and a paying shop
        v = c.put("/api/hq/plans", json=[{"name": "Basic", "photos": 3}, {"name": "Pro", "photos": 1000}, {"name": "Free", "photos": 0}], headers=a).json()
        assert [p["id"] for p in v["owner"]["plans"]] == ["basic", "pro", "free"]
        code = c.post("/api/hq/shops", json={"name": "Gupta Medical", "phone": "98", "plan": "basic"}, headers=a).json()["code"]
        assert code.startswith("SB-")
        assert c.post("/api/hq/shops", json={"name": "X", "plan": "basic"}, headers=e).status_code == 403

        # The shop asks the HQ with its code
        assert c.post("/api/hq/plan", json={"code": code}).json() == {"shop": "Gupta Medical", "plan_name": "Basic", "photos": 3, "used": 0, "active": True}
        assert c.post("/api/hq/plan", json={"code": "SB-WRONG-CODE1"}).status_code == 404
        r = c.post("/api/hq/read", json={"code": code, "photos": [{"data": b64}, {"data": b64}]})
        assert r.status_code == 200 and r.json()["used"] == 2 and r.json()["limit"] == 3 and "Gemini" not in r.text
        r = c.post("/api/hq/read", json={"code": code, "photos": [{"data": b64}, {"data": b64}]})
        assert r.status_code == 403 and "Only 1 photo left" in r.json()["detail"]
        c.post("/api/hq/read", json={"code": code, "photos": [{"data": b64}]})
        r = c.post("/api/hq/read", json={"code": code, "photos": [{"data": b64}]})
        assert r.status_code == 403 and "used up" in r.json()["detail"]
        shops = c.get("/api/notebook/settings", headers=a).json()["owner"]["shops"]
        assert shops[0]["used"] == 3 and shops[0]["plan_name"] == "Basic"

        # Pause, move to a free plan, new code
        c.patch(f"/api/hq/shops/{code}", json={"active": False}, headers=a)
        assert "paused" in c.post("/api/hq/read", json={"code": code, "photos": [{"data": b64}]}).json()["detail"]
        c.patch(f"/api/hq/shops/{code}", json={"active": True, "plan": "free"}, headers=a)
        assert "not part of your plan" in c.post("/api/hq/read", json={"code": code, "photos": [{"data": b64}]}).json()["detail"]
        new = c.patch(f"/api/hq/shops/{code}", json={"plan": "pro", "new_code": True}, headers=a).json()["code"]
        assert new != code and c.post("/api/hq/plan", json={"code": code}).status_code == 404

        # A problem with the owner's key: the shop gets a plain message, the owner sees what went wrong
        def broken(key, model, data, mime):
            raise notebook.HTTPException(status_code=400, detail="The Gemini key isn't working.")
        monkeypatch.setattr(notebook, "call_gemini", broken)
        r = c.post("/api/hq/read", json={"code": new, "photos": [{"data": b64}]})
        assert r.status_code == 503 and "Gemini" not in r.text
        assert "Gemini key" in c.get("/api/notebook/settings", headers=a).json()["owner"]["last_error"]

        # A shop's server: saves its code, then sends photos to the HQ (no Google key there)
        monkeypatch.setattr(notebook, "call_gemini", fake)
        c.put("/api/notebook/settings", json={"remove_key": True}, headers=a)
        calls = []

        def to_hq(path, payload, timeout=180):
            # In this test one server plays both parts: the HQ side has the key only while it answers
            calls.append(path)
            import sqlite3
            db = sqlite3.connect(str(tmp_path / "stockbook.db"))
            db.execute("UPDATE settings SET value = ? WHERE key = 'gemini_key'", ("AIza" + "k" * 35,))
            db.commit()
            res = c.post("/api" + path, json=payload)
            db.execute("UPDATE settings SET value = '' WHERE key = 'gemini_key'")
            db.commit()
            db.close()
            if res.status_code >= 400:
                raise notebook.HTTPException(status_code=res.status_code, detail=res.json()["detail"])
            return res.json()
        monkeypatch.setattr(notebook, "hq_call", to_hq)
        assert c.put("/api/notebook/settings", json={"plan_code": "bad"}, headers=a).status_code == 400
        v = c.put("/api/notebook/settings", json={"plan_code": new.lower()}, headers=a).json()
        assert v["has_code"] and v["plan"]["plan_name"] == "Pro" and v["ready"]
        assert c.get("/api/notebook/status", headers=e).json() == {"ready": True}
        r = c.post("/api/notebook/read", files={"files": ("p.jpg", jpg, "image/jpeg")}, headers=e)
        assert r.status_code == 200 and r.json()["items"] == 2 and calls[-1] == "/hq/read"
        assert c.post("/api/notebook/read", files={"files": ("x.txt", b"hello", "text/plain")}, headers=e).status_code == 400
        assert not c.put("/api/notebook/settings", json={"remove_code": True}, headers=a).json()["has_code"]
        c.delete(f"/api/hq/shops/{new}", headers=a)
        assert c.get("/api/notebook/settings", headers=a).json()["owner"]["shops"] == []
