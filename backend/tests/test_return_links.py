"""QR code on a return list: opens exactly that list without a login, until it ends or is stopped."""
import io
import re
import sys
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def _add(c, a, name, supplier="GARG", mrp="9"):
    return c.post("/api/returns", json={"supplier_name": supplier, "medicine_name": name, "quantity": "2", "mrp": mrp}, headers=a).json()["id"]


def test_qr_opens_only_that_list(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        crocin = _add(c, a, "CROCIN <b>&")
        formula = _add(c, a, "=1+1")
        _add(c, a, "SECRET OTHER", "OTHER PARTY")
        ids = {"ids": [crocin, formula], "show_dates": False}
        for kind, extra in (("pdf", {}), ("docx", {}), ("pdf", {"for_print": True})):
            r = c.post(f"/api/returns/export/{kind}", json={**ids, **extra}, headers=a)
            assert r.status_code == 200
            if kind == "docx":
                z = zipfile.ZipFile(io.BytesIO(r.content))
                assert z.read("word/media/qr.png").startswith(b"\x89PNG") and "Scan to open" in z.read("word/document.xml").decode()
        c.post("/api/returns/export/pdf", json=ids, headers=a)  # the same list again: the same link
        assert c.post("/api/returns/links", json=ids, headers=e).status_code == 403
        links = {x["kind"]: x for x in c.post("/api/returns/links", json=ids, headers=a).json()}
        assert set(links) == {"pdf", "docx", "print"} and all(x["opened_at"] is None and x["items"] == 2 for x in links.values())

        c.put(f"/api/returns/{crocin}", json={"medicine_name": "CHANGED LATER"}, headers=a)  # the copy stays as printed
        c.cookies.clear()
        r = c.get(f"/api/list/{links['pdf']['id']}")
        assert r.content.startswith(b"%PDF") and r.headers["content-disposition"].startswith("inline") and r.headers["cache-control"] == "no-store"
        r = c.get(f"/api/list/{links['docx']['id']}")
        assert "CROCIN" in zipfile.ZipFile(io.BytesIO(r.content)).read("word/document.xml").decode()
        at = f"/api/list/{links['print']['id']}"
        page = c.get(at).text
        assert "CROCIN &lt;b&gt;&amp;" in page and "SECRET OTHER" not in page and "CHANGED LATER" not in page
        assert set(re.findall(r'href="([^"]+)"', page)) == {f"{at}/pdf", f"{at}/docx", f"{at}/xlsx"}
        sheet = load_workbook(io.BytesIO(c.get(f"{at}/xlsx").content)).active
        assert [[x.value for x in line] for line in sheet.iter_rows()] == [["Quantity", "Item Name", "MRP"], ["2", "CROCIN <b>&", 9], ["2", "=1+1", 9]]
        assert sheet["B3"].data_type == "s"
        assert c.get(f"{at}/exe").status_code == 404

        # Stop: that one ends at once, the others go on; only an admin can
        gone = links["print"]["id"]
        assert c.delete(f"/api/returns/links/{gone}", headers=e).status_code == 403
        assert c.delete(f"/api/returns/links/{gone}", headers=a).json()["ok"]
        c.cookies.clear()
        for _ in range(12):  # an old paper scanned again and again is not taken for guessing
            r = c.get(at)
            assert r.status_code == 404 and "any more" in r.text and "CROCIN" not in r.text
        assert c.get(f"/api/list/{links['pdf']['id']}").status_code == 200
        with server.open_db() as conn:
            assert conn.execute("SELECT copy FROM return_links WHERE token = ?", (gone,)).fetchone()[0] == ""
            conn.execute("UPDATE return_links SET ends_at = '2026-01-01T00:00:00+00:00' WHERE kind = 'pdf'")
        assert c.get(f"/api/list/{links['pdf']['id']}").status_code == 404
        assert [x["kind"] for x in c.post("/api/returns/links", json=ids, headers=a).json()] == ["docx"]
        # Guessing is blocked after a few tries
        assert [c.get(f"/api/list/guess{i}").status_code for i in range(10)][-1] == 429


def test_qr_link_names_its_shop(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    assert server.return_links.shop_of_path("/api/list/5.abc/pdf") == 5
    assert server.return_links.shop_of_path("/api/list/abc") is None and server.return_links.shop_of_path("/api/link/5.abc") is None
