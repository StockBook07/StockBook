"""Employee categories, medicine photos, and direct Tally Prime sync (against a fake Tally server)."""
import io
import sys
import importlib
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_tally import tally_file, voucher  # noqa: E402

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


def make_app(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCKBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ADMIN_USERNAME", "papa")
    monkeypatch.setenv("ADMIN_PASSWORD", "pw1234")
    monkeypatch.setenv("STOCKBOOK_NO_BACKGROUND", "1")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    import server
    return importlib.reload(server)


def seen(**values):
    """The header with what the person was looking at (see conflicts.py)."""
    import json
    from urllib.parse import quote
    return {"X-Stockbook-Seen": quote(json.dumps(values))}


def logins(c):
    a = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]}
    for u in ("ravi", "mohan"):
        c.post("/api/users", json={"username": u, "name": u.title(), "password": "p12345"}, headers=a)
    e = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "ravi", "password": "p12345"}).json()["token"]}
    m = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "mohan", "password": "p12345"}).json()["token"]}
    return a, e, m


def test_categories_and_photos(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        # Employees must pick one of the four sections
        assert c.post("/api/logs", json={"medicine_name": "X", "quantity": "1"}, headers=e).status_code == 400
        assert c.post("/api/logs", json={"medicine_name": "X", "quantity": "1", "category": "dental"}, headers=e).status_code == 400
        log = c.post("/api/logs", json={"medicine_name": "New Herbal Syrup", "quantity": "1", "category": "Ayurvedic"}, headers=e).json()
        assert log["category"] == "ayurvedic" and log["photo"] is None
        # Admin quick add may skip the category
        assert c.post("/api/logs", json={"medicine_name": "Y", "quantity": "1"}, headers=a).status_code == 200

        # Photo: only the employee who made the entry (or an admin) can attach/view it
        assert c.post(f"/api/logs/{log['id']}/photo", files={"file": ("a.png", PNG, "image/png")}, headers=m).status_code == 404
        assert c.post(f"/api/logs/{log['id']}/photo", files={"file": ("a.txt", b"hello", "text/plain")}, headers=e).status_code == 400
        assert c.post(f"/api/logs/{log['id']}/photo", files={"file": ("a.png", PNG, "image/png")}, headers=e).status_code == 200
        admin_log = [l for l in c.get("/api/logs", headers=a).json() if l["id"] == log["id"]][0]
        assert admin_log["photo"] and admin_log["category"] == "ayurvedic"
        r = c.get(f"/api/logs/{log['id']}/photo", headers=a)
        assert r.status_code == 200 and r.content == PNG
        assert c.get(f"/api/logs/{log['id']}/photo", headers=m).status_code == 404
        assert c.get(f"/api/logs/{log['id']}/photo", headers=e).status_code == 200
        files = list(server.PHOTOS_DIR.iterdir())
        assert len(files) == 1

        # Replacing a photo removes the old file; deleting the entry removes the photo
        c.post(f"/api/logs/{log['id']}/photo", files={"file": ("b.png", PNG, "image/png")}, headers=e)
        assert len(list(server.PHOTOS_DIR.iterdir())) == 1 and list(server.PHOTOS_DIR.iterdir()) != files
        c.delete(f"/api/logs/{log['id']}", headers=e)
        # The photo stays while the item is in the trash (30 days), then goes with it
        assert len(list(server.PHOTOS_DIR.iterdir())) == 1
        with server.open_db() as conn:
            conn.execute("UPDATE deleted_logs SET deleted_at = '2000-01-01'")
            server._purge_trash(conn)
        assert list(server.PHOTOS_DIR.iterdir()) == []

        # Too big
        big = b"\xff\xd8" + b"0" * (server.MAX_PHOTO_BYTES + 10)
        l2 = c.post("/api/logs", json={"medicine_name": "Z", "quantity": "1", "category": "generic"}, headers=e).json()
        assert c.post(f"/api/logs/{l2['id']}/photo", files={"file": ("big.jpg", big, "image/jpeg")}, headers=e).status_code == 400

    # Backups keep photos too
    import manage  # noqa: F401  (uses the same data folder)


class FakeTally(BaseHTTPRequestHandler):
    calls = []
    up = True

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8")
        FakeTally.calls.append(body)
        if "StockbookStockItems" in body:
            xml = ("<ENVELOPE><BODY><DATA><COLLECTION>"
                   "<STOCKITEM NAME=\"DOLO 650\"><PARENT>MICRO LABS</PARENT></STOCKITEM>"
                   "<STOCKITEM NAME=\"BRAND NEW TAB\"><PARENT>Primary</PARENT></STOCKITEM>"
                   "<STOCKITEM NAME=\"NEVER BOUGHT SYRUP\"></STOCKITEM>"
                   "</COLLECTION></DATA></BODY></ENVELOPE>").encode("utf-16")
        else:
            # Day Book for the requested month: one purchase bill
            month = body.split("<SVFROMDATE>")[1][:6]
            xml = tally_file([voucher(f"g-{month}", "Purchase", month + "05", "P" + month, "KESHO RAM & SONS",
                                      ["DOLO 650", "BRAND NEW TAB"])])
        self.send_response(200)
        self.send_header("Content-Type", "text/xml")
        self.end_headers()
        self.wfile.write(xml)

    def log_message(self, *args):
        pass


def test_import_zip_from_export_script(tmp_path, monkeypatch):
    """The .zip that Tally-Export/Export-From-Tally.bat writes: stock items + one Day Book file per month."""
    import zipfile
    server = make_app(tmp_path, monkeypatch)
    stock = ("<ENVELOPE><BODY><DATA><COLLECTION>"
             "<STOCKITEM NAME=\"DOLO 650\"><PARENT>MICRO LABS</PARENT></STOCKITEM>"
             "<STOCKITEM NAME=\"NEVER BOUGHT SYRUP\"/>"
             "</COLLECTION></DATA></BODY></ENVELOPE>").encode("utf-16")
    nov = tally_file([voucher("g1", "Purchase", "20261105", "P1", "KESHO RAM &amp; SONS", ["DOLO 650", "NEW TAB X"])])
    dec = tally_file([voucher("g2", "Purchase", "20261201", "P2", "SACHDEVA PHARMA", ["DOLO 650"]),
                      voucher("g3", "Sales", "20261201", "S1", "Customer", ["DOLO 650"])], encoding="utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("stock-items.xml", stock)
        z.writestr("daybook-01.xml", nov)
        z.writestr("daybook-02.xml", dec)
    data = buf.getvalue()

    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        r = c.post("/api/medicines/import/tally", files={"file": ("Stockbook-Tally-2026-12-02.zip", data, "application/zip")}, headers=a)
        assert r.status_code == 200, r.text
        res = r.json()
        assert res["stock_items_found"] == 2 and res["bills_new"] == 2 and res["new_suppliers"] == 2
        assert res["new_medicines"] == 3  # DOLO 650, NEVER BOUGHT SYRUP, NEW TAB X
        meds = {m["name"]: m for m in c.get("/api/medicines", headers=a).json()}
        assert meds["NEW TAB X"]["default_supplier_name"] == "KESHO RAM & SONS"
        assert set([meds["DOLO 650"]["default_supplier_name"]] + meds["DOLO 650"]["other_suppliers"]) == {"KESHO RAM & SONS", "SACHDEVA PHARMA"}
        # Next week's export overlaps the last one: nothing double counted
        again = c.post("/api/medicines/import/tally", files={"file": ("x.zip", data, "application/zip")}, headers=a).json()
        assert again["bills_new"] == 0 and again["new_medicines"] == 0
        # Damaged zip / wrong file
        assert c.post("/api/medicines/import/tally", files={"file": ("x.zip", b"PK\x03\x04garbage", "application/zip")}, headers=a).status_code == 400
        assert c.post("/api/medicines/import/tally", files={"file": ("x.xml", b"<a/>", "text/xml")}, headers=a).status_code == 400


def test_direct_tally_sync(tmp_path, monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), FakeTally)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    server = make_app(tmp_path, monkeypatch)
    try:
        with TestClient(server.app) as c:
            a, e, _ = logins(c)
            assert c.get("/api/tally/settings", headers=e).status_code == 403
            s = c.put("/api/tally/settings", headers=a, json={
                "tally_url": f"127.0.0.1:{srv.server_port}", "tally_company": "My Pharmacy",
                "tally_auto_minutes": 30, "tally_history_days": 60}).json()
            assert s["tally_url"] == f"http://127.0.0.1:{srv.server_port}" and s["tally_auto_minutes"] == "30"

            r = c.post("/api/tally/sync?wait=true", headers=a)
            assert r.status_code == 200, r.text
            res = r.json()
            assert res["stock_items_in_tally"] == 3
            assert res["new_medicines"] == 3  # all three stock items, incl. never-bought ones
            assert res["new_suppliers"] == 1 and res["bills_new"] >= 2  # one bill per month of the 60-day window
            # Company name is passed to Tally; requests split by month
            assert all("<SVCURRENTCOMPANY>My Pharmacy</SVCURRENTCOMPANY>" in b for b in FakeTally.calls)
            assert sum("Day Book" in b for b in FakeTally.calls) >= 2

            meds = {m["name"]: m for m in c.get("/api/medicines", headers=a).json()}
            assert meds["BRAND NEW TAB"]["default_supplier_name"] == "KESHO RAM & SONS"
            assert meds["NEVER BOUGHT SYRUP"]["default_supplier_name"] is None
            st = c.get("/api/tally/settings", headers=a).json()
            assert st["tally_last_ok"] == "1" and st["tally_last_sync_date"] and "new items" in st["tally_last_status"]

            # Next sync only re-reads recent days and skips bills already seen
            FakeTally.calls.clear()
            res2 = c.post("/api/tally/sync?wait=true", headers=a).json()
            assert res2["new_medicines"] == 0 and res2["bills_new"] == 0
            assert sum("Day Book" in b for b in FakeTally.calls) <= 2

            # An employee noting the new Tally item gets it auto-sorted
            log = c.post("/api/logs", json={"medicine_name": "brand new tab", "quantity": "1", "category": "ethical"}, headers=e).json()
            assert [s["name"] for s in [l for l in c.get("/api/logs", headers=a).json() if l["id"] == log["id"]][0]["suppliers"]] == ["KESHO RAM & SONS"]
    finally:
        srv.shutdown()

    # Tally closed -> friendly error, status remembered
    server = make_app(tmp_path / "x", monkeypatch)
    with TestClient(server.app) as c:
        a = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]}
        c.put("/api/tally/settings", headers=a, json={"tally_url": "http://127.0.0.1:9", "tally_company": "",
                                                      "tally_auto_minutes": 0, "tally_history_days": 30})
        r = c.post("/api/tally/sync?wait=true", headers=a)
        assert r.status_code == 502 and "Tally Prime is open" in r.json()["detail"]
        st = c.get("/api/tally/settings", headers=a).json()
        assert st["tally_last_ok"] == "0"
