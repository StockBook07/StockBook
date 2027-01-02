"""QR code on a return list: opens exactly that list without a login, until it ends or is stopped."""
import io
import re
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def _add(c, a, name, supplier="GARG", mrp="9"):
    return c.post("/api/returns", json={"supplier_name": supplier, "medicine_name": name, "quantity": "2", "mrp": mrp}, headers=a).json()["id"]


def _links(c, a, **body):
    return c.post("/api/returns/links", json=body, headers=a).json()


def test_qr_opens_only_that_list(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        crocin = _add(c, a, "CROCIN <b>&")
        formula = _add(c, a, "=1+1")
        _add(c, a, "SECRET OTHER", "OTHER PARTY")
        ids = {"ids": [crocin, formula], "show_dates": False}
        # Off at first: no QR code and no link is made
        plain = c.post("/api/returns/export/docx", json=ids, headers=a).content
        assert "word/media/qr.png" not in zipfile.ZipFile(io.BytesIO(plain)).namelist() and _links(c, a) == []
        list_id = next(x["list_id"] for x in c.get("/api/returns", headers=a).json() if x["id"] == crocin)
        assert c.put(f"/api/returns/qr-lists/{list_id}", json={"on": True}, headers=e).status_code == 403
        assert c.put("/api/returns/qr-lists/nope", json={"on": True}, headers=a).status_code == 404
        assert c.put(f"/api/returns/qr-lists/{list_id}", json={"on": True}, headers=a).json() == {"on": True}
        assert c.get("/api/returns/qr-lists", headers=a).json() == [list_id]
        for kind, extra in (("pdf", {}), ("docx", {}), ("pdf", {"for_print": True})):
            r = c.post(f"/api/returns/export/{kind}", json={**ids, **extra}, headers=a)
            assert r.status_code == 200
            if kind == "docx":
                z = zipfile.ZipFile(io.BytesIO(r.content))
                assert z.read("word/media/qr.png").startswith(b"\x89PNG") and "Scan to save" in z.read("word/document.xml").decode()
        c.post("/api/returns/export/pdf", json=ids, headers=a)  # the same list again: the same link
        assert c.post("/api/returns/links", json=ids, headers=e).status_code == 403
        links = {x["kind"]: x for x in _links(c, a, ids=[crocin])}
        assert set(links) == {"pdf", "docx", "print"} and all(x["opened_at"] is None and x["items"] == 2 and x["state"] == "on" for x in links.values())
        assert len(_links(c, a)) == 3 and _links(c, a, ids=["other"]) == []
        left = datetime.fromisoformat(links["pdf"]["ends_at"]) - datetime.now(timezone.utc)
        assert timedelta(days=6, hours=23) < left <= timedelta(days=7)

        c.put(f"/api/returns/{crocin}", json={"medicine_name": "CHANGED LATER"}, headers=a)  # the copy stays as printed
        c.cookies.clear()
        r = c.get(f"/api/list/{links['pdf']['id']}")
        assert r.content.startswith(b"%PDF") and r.headers["content-disposition"].startswith("attachment") and b"Stockbook" not in r.content and r.headers["cache-control"] == "no-store"
        z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/list/{links['docx']['id']}").content))
        assert "CROCIN" in z.read("word/document.xml").decode() and "word/media/qr.png" not in z.namelist()  # the opened list has no QR code
        at = f"/api/list/{links['print']['id']}"
        page = c.get(at).text
        assert "Return List — GARG" in page and "Stockbook" not in page and "SECRET OTHER" not in page and "CHANGED LATER" not in page
        assert set(re.findall(r'<a [^>]*href="([^"]+)"', page)) == {f"{at}/pdf", f"{at}/docx", f"{at}/xlsx"}
        sheet = load_workbook(io.BytesIO(c.get(f"{at}/xlsx").content)).active
        assert [[x.value for x in line] for line in sheet.iter_rows()] == [["Quantity", "Item Name", "Form", "MRP"], ["2", "CROCIN <b>&", None, 9], ["2", "=1+1", None, 9]]
        assert sheet["B3"].data_type == "s"
        assert c.get(f"{at}/exe").status_code == 404

        # Off again: the next print has no code, the ones given out go on
        c.put(f"/api/returns/qr-lists/{list_id}", json={"on": False}, headers=a)
        c.post("/api/returns/export/docx", json=ids, headers=a)
        assert len(_links(c, a)) == 3 and c.get(at).status_code == 200


def test_stop_end_extend_and_the_shops_own_way_in(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        rid = _add(c, a, "CROCIN")
        c.put(f"/api/returns/qr-lists/{c.get('/api/returns', headers=a).json()[0]['list_id']}", json={"on": True}, headers=a)
        c.post("/api/returns/export/pdf", json={"ids": [rid], "for_print": True}, headers=a)
        token = _links(c, a)[0]["id"]
        at, mine = f"/api/list/{token}", f"/api/returns/links/{token}"

        def ended():  # shut for the supplier, open for the shop's admin, also when the list itself is gone
            c.cookies.clear()
            for _ in range(12):  # an old paper scanned again and again is not taken for guessing
                r = c.get(at)
                assert r.status_code == 404 and "any more" in r.text and "CROCIN" not in r.text
                assert c.get(f"{at}/pdf").status_code == 404
            assert c.get(f"{mine}/pdf").status_code == 401 and c.get(f"{mine}/pdf", headers=e).status_code == 403
            for kind, start in (("pdf", b"%PDF"), ("docx", b"PK"), ("xlsx", b"PK")):
                assert c.get(f"{mine}/{kind}", headers=a).content.startswith(start)
        assert c.delete(mine, headers=e).status_code == 403
        assert c.delete(mine, headers=a).json()["state"] == "stopped"
        c.post("/api/returns/bulk-delete", json={"ids": [rid]}, headers=a)
        ended()
        assert c.post(f"{mine}/extend", json={"days": 7}, headers=e).status_code == 403
        assert c.post(f"{mine}/extend", json={"days": 9999}, headers=a).status_code == 400
        assert c.post(f"{mine}/extend", json={"days": 7}, headers=a).json()["state"] == "on" and c.get(at).status_code == 200
        with server.open_db() as conn:
            conn.execute("UPDATE return_links SET ends_at = '2026-01-01T00:00:00+00:00'")
        assert _links(c, a)[0]["state"] == "ended"
        ended()
        one = c.post(f"{mine}/extend", json={"days": 7}, headers=a).json()["ends_at"]  # ended: from now
        two = c.post(f"{mine}/extend", json={"days": 30}, headers=a).json()["ends_at"]  # working: added on top
        assert timedelta(days=6, hours=23) < datetime.fromisoformat(one) - datetime.now(timezone.utc) <= timedelta(days=7)
        assert datetime.fromisoformat(two) - datetime.fromisoformat(one) == timedelta(days=30) and c.get(at).status_code == 200
        # Guessing is blocked after a few tries
        assert [c.get(f"/api/list/guess{i}").status_code for i in range(10)][-1] == 429


def test_qr_link_names_its_shop(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    assert server.return_links.shop_of_path("/api/list/5.abc/pdf") == 5
    assert server.return_links.shop_of_path("/api/list/abc") == server.shops.MAIN and server.return_links.shop_of_path("/api/link/5.abc") is None
