"""Running Stockbook on an internet server: login protection, Tally upload from the
Tally computer with a key, full backup download (admin or backup key) and restore."""
import io
import sys
import zipfile
import importlib
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_tally import tally_file, voucher  # noqa: E402
from test_categories_photos_sync import make_app, logins, PNG  # noqa: E402


def test_login_protection(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        logins(c)
        for _ in range(server.LOGIN_MAX_PER_USER):
            assert c.post("/api/auth/login", json={"username": "ravi", "password": "wrong"}).status_code == 401
        r = c.post("/api/auth/login", json={"username": "ravi", "password": "p12345"})
        assert r.status_code == 429 and "Try again in" in r.json()["detail"]  # even the right password waits
        # Other users are not blocked by Ravi's attempts
        assert c.post("/api/auth/login", json={"username": "mohan", "password": "p12345"}).status_code == 200


def test_tally_push_with_key(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        assert c.get("/api/keys", headers=e).status_code == 403
        show = lambda n: c.post(f"/api/keys/{n}/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]
        key = show("tally_push_key")
        assert len(key) > 20 and show("backup_key") != key

        month = tally_file([voucher("p1", "Purchase", "20261105", "P1", "KESHO RAM &amp; SONS", ["DOLO 650"])])
        assert c.post("/api/tally/push", content=month).status_code == 401
        assert c.post("/api/tally/push", content=month, headers={"X-Stockbook-Key": "nope"}).status_code == 401
        r = c.post("/api/tally/push", content=month, headers={"X-Stockbook-Key": key, "Content-Type": "application/xml"})
        assert r.status_code == 200, r.text
        assert r.json()["bills_new"] == 1
        # gzip-compressed upload (the Tally computer compresses big months)
        import gzip as _gz
        month2 = tally_file([voucher("p2", "Purchase", "20261106", "P2", "KESHO RAM &amp; SONS", ["CROCIN"])])
        r = c.post("/api/tally/push", content=_gz.compress(month2), headers={"X-Stockbook-Key": key, "Content-Type": "application/gzip"})
        assert r.status_code == 200, r.text
        assert r.json()["bills_new"] == 1 and r.json()["first_bill_date"] == "2026-11-06"
        assert c.post("/api/tally/push", content=b"\x1f\x8bjunk", headers={"X-Stockbook-Key": key}).status_code == 400
        # The Tally computer asks which bills the server already has (Tally AlterID)
        assert c.get("/api/tally/push-state").status_code == 401
        assert c.get("/api/tally/push-state", headers={"X-Stockbook-Key": key}).json() == {"max_alter_id": 0}
        coll = (b'<ENVELOPE><BODY><DATA><COLLECTION>'
                b'<VOUCHER><DATE>20190412</DATE><GUID>g-a</GUID><ALTERID> 5120</ALTERID><VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME>'
                b'<PARTYLEDGERNAME>OLD AGENCY</PARTYLEDGERNAME><ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>AZEE 500</STOCKITEMNAME></ALLINVENTORYENTRIES.LIST></VOUCHER>'
                b'<VOUCHER><DATE>20260101</DATE><GUID>g-b</GUID><ALTERID>9001</ALTERID><VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME>'
                b'<PARTYLEDGERNAME>OLD AGENCY</PARTYLEDGERNAME><ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>AZEE 500</STOCKITEMNAME></ALLINVENTORYENTRIES.LIST></VOUCHER>'
                b'</COLLECTION></DATA></BODY></ENVELOPE>')
        r = c.post("/api/tally/push", content=coll.decode().encode("utf-16"), headers={"X-Stockbook-Key": key}).json()
        assert r["bills_new"] == 2 and r["max_alter_id"] == 9001 and r["first_bill_date"] == "2019-04-12"
        assert c.get("/api/tally/push-state", headers={"X-Stockbook-Key": key}).json() == {"max_alter_id": 9001}
        # A month with no purchase bills is fine (the agent sends every month)
        empty = tally_file([voucher("s1", "Sales", "20261106", "S1", "Customer", ["DOLO 650"])])
        assert c.post("/api/tally/push", content=empty, headers={"X-Stockbook-Key": key}).json()["bills_new"] == 0
        # Stock items list
        items = b'<ENVELOPE><COLLECTION><STOCKITEM NAME="NEW SYRUP"/></COLLECTION></ENVELOPE>'
        assert c.post("/api/tally/push", content=items, headers={"X-Stockbook-Key": key}).json()["new_medicines"] == 1
        meds = {m["name"]: m for m in c.get("/api/medicines", headers=a).json()}
        assert meds["DOLO 650"]["default_supplier_name"] == "KESHO RAM & SONS" and "NEW SYRUP" in meds
        st = c.get("/api/tally/settings", headers=a).json()
        assert "Upload from Tally computer" in st["tally_last_status"]

        # New key: the old one stops working
        newk = c.post("/api/keys/tally_push_key/new", headers=a, json={"admin_password": "pw1234"}).json()["key"]
        assert newk != key
        assert c.post("/api/tally/push", content=month, headers={"X-Stockbook-Key": key}).status_code == 401


def test_backup_download_and_restore(tmp_path, monkeypatch):
    server = make_app(tmp_path / "one", monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        log = c.post("/api/logs", json={"medicine_name": "Kept Item", "quantity": "3", "category": "ethical"}, headers=e).json()
        c.post(f"/api/logs/{log['id']}/photo", files={"file": ("a.png", PNG, "image/png")}, headers=e)
        assert c.get("/api/backup/download", headers=e).status_code == 403
        assert c.get("/api/backup/download", headers={"X-Stockbook-Key": "nope"}).status_code == 401
        bkey = c.post("/api/keys/backup_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]
        r = c.get("/api/backup/download", headers={"X-Stockbook-Key": bkey})
        assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
        z = zipfile.ZipFile(io.BytesIO(r.content))
        assert "stockbook.db" in z.namelist() and any(n.startswith("photos/") for n in z.namelist())
        backup_zip = c.get("/api/backup/download", headers=a).content

    # A fresh server (e.g. the new internet server) restores the laptop's backup
    server2 = make_app(tmp_path / "two", monkeypatch)
    with TestClient(server2.app) as c:
        a2 = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]}
        assert c.post("/api/backup/restore", files={"file": ("x.txt", b"hello")}, headers=a2).status_code == 400
        r = c.post("/api/backup/restore", files={"file": ("backup.zip", backup_zip, "application/zip")}, headers=a2)
        assert r.status_code == 200, r.text and r.json()["photos"] == 1
        # Old login is gone (different user records) -> log in again with the restored accounts
        a3 = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]}
        logs = c.get("/api/logs", headers=a3).json()
        assert [l["medicine_name"] for l in logs] == ["Kept Item"]
        assert c.get(f"/api/logs/{logs[0]['id']}/photo", headers=a3).content == PNG
        assert c.post("/api/auth/login", json={"username": "ravi", "password": "p12345"}).status_code == 200
