import threading
import time

from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


def test_company_rename_changes_it_everywhere(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        c.post("/api/medicines", json={"name": "AMLOKIND 5", "company": "De. Morepen"}, headers=a)
        c.post("/api/medicines", json={"name": "CETRINE", "company": "Dr. Morepen"}, headers=a)
        c.post("/api/logs", json={"medicine_name": "BURNOL", "quantity": "1", "category": "ethical", "company": "de.  morepen"}, headers=e)
        c.post("/api/returns/pool", json={"medicine_name": "LIV 52", "company": "De. Morepen"}, headers=e)
        c.post("/api/companies/hide", json={"company": "Dr. Morepen"}, headers=a)  # removed with × earlier

        companies = c.get("/api/companies/all", headers=a).json()
        assert {"name": "De. Morepen", "count": 3} in companies   # capitals / spaces: one company
        assert c.get("/api/companies/all", headers=e).status_code == 403  # admins only

        r = c.post("/api/companies/rename", json={"old": "De. Morepen", "new": "Dr. Morepen"}, headers=a)
        assert r.status_code == 200 and r.json()["changed"] == 3
        names = {x["name"]: x["count"] for x in c.get("/api/companies/all", headers=a).json()}
        assert "De. Morepen" not in names and names["Dr. Morepen"] == 4  # joined with the one already there
        with server.open_db() as conn:
            for t in ("medicines", "logs", "return_pool"):
                assert not conn.execute(f"SELECT 1 FROM {t} WHERE lower(company) LIKE 'de.%'").fetchone(), t
        memory = c.get("/api/companies", headers=e).json()
        assert "Dr. Morepen" in memory and "De. Morepen" not in memory  # the Company boxes too
        acts = [x["action"] for x in c.get("/api/activity", headers=a).json()]
        assert "Renamed company" in acts
        assert c.post("/api/companies/rename", json={"old": "Dr. Morepen", "new": "  "}, headers=a).status_code == 400


def test_open_screens_hear_about_a_change_at_once(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        stamp = c.get("/api/changes", headers=e).json()["stamp"]
        # an old number: answered straight away
        t0 = time.time()
        assert c.get("/api/changes/wait", params={"since": "old-1"}, headers=e).json()["stamp"] == stamp
        assert time.time() - t0 < 1
        # waiting: answered as soon as something is saved elsewhere, and the change is already on disk
        got = {}

        def wait():
            got["stamp"] = c.get("/api/changes/wait", params={"since": stamp}, headers=e).json()["stamp"]
            got["at"] = time.time()
            got["names"] = [l["medicine_name"] for l in c.get("/api/logs", headers=a).json()]

        th = threading.Thread(target=wait)
        th.start()
        time.sleep(0.5)
        assert "stamp" not in got  # still waiting
        saved_at = time.time()
        c.post("/api/logs", json={"medicine_name": "DOLO 650", "quantity": "1", "category": "ethical"}, headers=a)
        th.join(5)
        assert got["stamp"] != stamp and got["at"] - saved_at < 1
        assert "DOLO 650" in got["names"]
