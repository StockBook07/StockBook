"""Logins that last until the password changes, and a long (years) Tally history sync
that runs in the background, shows progress, resumes after an interruption and
handles one Tally company per financial year."""
import sys
import time
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import jwt
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_tally import tally_file, voucher  # noqa: E402
from test_categories_photos_sync import make_app, logins  # noqa: E402

ADMIN_PW = "pw1234"


def test_login_lasts_until_password_changes(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        token = e["Authorization"][7:]
        assert "exp" not in jwt.decode(token, options={"verify_signature": False})  # no expiry
        assert c.get("/api/auth/me", headers=e).status_code == 200
        ravi = [u for u in c.get("/api/users", headers=a).json() if u["username"] == "ravi"][0]
        # Admin changes Ravi's password -> Ravi's old login stops working everywhere
        c.post(f"/api/users/{ravi['id']}/reset-password", headers=a,
               json={"admin_password": ADMIN_PW, "mode": "set", "new_password": "new-pass", "must_change": False})
        r = c.get("/api/auth/me", headers=e)
        assert r.status_code == 401 and "log in again" in r.json()["detail"]
        assert c.get("/api/auth/me", headers=m).status_code == 200  # others unaffected
        new = c.post("/api/auth/login", json={"username": "ravi", "password": "new-pass"}).json()["token"]
        assert c.get("/api/auth/me", headers={"Authorization": "Bearer " + new}).status_code == 200
        # Deleting a user signs them out too
        mohan = [u for u in c.get("/api/users", headers=a).json() if u["username"] == "mohan"][0]
        c.delete(f"/api/users/{mohan['id']}", headers=a)
        assert c.get("/api/auth/me", headers=m).status_code == 401


class YearsOfTally(BaseHTTPRequestHandler):
    """Fake Tally: two companies (one per period). One purchase bill per month.
    Can be told to 'close' after N day-book requests to simulate Tally being shut."""
    calls = []
    fail_after = None
    daybook_count = 0

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8")
        YearsOfTally.calls.append(body)
        if "StockbookStockItems" in body:
            xml = b"<ENVELOPE><COLLECTION><STOCKITEM NAME=\"DOLO 650\"/></COLLECTION></ENVELOPE>"
        else:
            YearsOfTally.daybook_count += 1
            if YearsOfTally.fail_after is not None and YearsOfTally.daybook_count > YearsOfTally.fail_after:
                self.close_connection = True
                self.connection.close()  # Tally "closed"
                return
            ym = body.split("<SVFROMDATE>")[1][:6]
            company = "OLD" if "Old Books" in body else "NEW"
            # Old supplier for years (many bills); we switched to a new supplier in the last 12 months
            # (old supplier's last bill is 13+ months ago, clearly outside the "last 12 months")
            t = date.today()
            k = t.year * 12 + t.month - 1 - 13
            cutoff = f"{k // 12}{k % 12 + 1:02d}"
            party = "NEW AGENCY" if ym >= cutoff else "OLD AGENCY"
            xml = tally_file([voucher(f"{company}-{ym}", "Purchase", ym + "01", "P" + ym, party, ["DOLO 650"])])
        self.send_response(200)
        self.end_headers()
        self.wfile.write(xml)

    def log_message(self, *args):
        pass


def wait_until_done(c, a, timeout=60):
    seen_progress = False
    end = time.time() + timeout
    while time.time() < end:
        s = c.get("/api/tally/settings", headers=a).json()
        if s["tally_running"] and s["tally_progress"]:
            seen_progress = True
        if not s["tally_running"] and s["tally_last_run"]:
            return s, seen_progress
        time.sleep(0.05)
    raise AssertionError("sync did not finish")


def test_years_of_history_in_background_with_resume(tmp_path, monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), YearsOfTally)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    server = make_app(tmp_path, monkeypatch)
    try:
        with TestClient(server.app) as c:
            a, _, _ = logins(c)
            c.put("/api/tally/settings", headers=a, json={
                "tally_url": f"http://127.0.0.1:{srv.server_port}",
                "tally_company": "Old Books 2016-21; New Books 2021-27",
                "tally_auto_minutes": 0, "tally_history_days": 3650})
            s = c.get("/api/tally/settings", headers=a).json()
            assert s["tally_company"].split("\n") == ["Old Books 2016-21", "New Books 2021-27"]

            # Tally gets closed after 30 months of the first company
            YearsOfTally.fail_after = 30
            assert c.post("/api/tally/sync", headers=a).json() == {"started": True}
            s, _ = wait_until_done(c, a)
            assert s["tally_last_ok"] == "0" and "continues from here" in s["tally_last_status"]
            assert s["tally_last_sync_date"] == ""  # history not finished yet

            # Next sync continues where it stopped instead of starting 10 years back again
            YearsOfTally.fail_after = None
            YearsOfTally.daybook_count = 0
            YearsOfTally.calls.clear()
            c.post("/api/tally/sync", headers=a)
            s, seen_progress = wait_until_done(c, a)
            assert s["tally_last_ok"] == "1", s["tally_last_status"]
            assert seen_progress
            old_months = [b for b in YearsOfTally.calls if "Old Books" in b and "Day Book" in b]
            assert 85 <= len(old_months) <= 93  # ~121 months minus the 30 already done
            new_months = [b for b in YearsOfTally.calls if "New Books" in b and "Day Book" in b]
            assert 119 <= len(new_months) <= 123  # second company read in full

            meds = {m["name"]: m for m in c.get("/api/medicines", headers=a).json()}
            # Recent supplier wins over the one with years of old bills
            assert meds["DOLO 650"]["default_supplier_name"] == "NEW AGENCY"
            assert meds["DOLO 650"]["other_suppliers"] == ["OLD AGENCY"]

            # A second sync now only reads the last week or so
            YearsOfTally.calls.clear()
            c.post("/api/tally/sync?wait=true", headers=a)
            assert sum("Day Book" in b for b in YearsOfTally.calls) <= 4

            # Only one sync at a time
            server._tally_lock.acquire()
            try:
                assert c.post("/api/tally/sync", headers=a).status_code == 409
            finally:
                server._tally_lock.release()
    finally:
        srv.shutdown()
