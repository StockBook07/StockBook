"""Health & threat monitor with email alerts; supplier 'deals in'; select all on the board."""
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402
import monitor  # noqa: E402


def test_alert_settings_and_emails(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    sent = []
    monkeypatch.setattr(monitor, "send_email", lambda cfg, subject, body: sent.append((cfg, subject, body)))
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        assert c.get("/api/monitor", headers=e).status_code == 403
        assert c.post("/api/monitor/test-email", headers=a).status_code == 400  # nothing set yet
        bad = {"alert_email": "not-an-email", "smtp_host": "smtp.gmail.com"}
        assert c.put("/api/monitor/settings", json=bad, headers=a).status_code == 400
        st = c.put("/api/monitor/settings", headers=a, json={
            "alert_email": "owner@example.com", "smtp_host": "smtp.gmail.com", "smtp_port": 587,
            "smtp_user": "shop@example.com", "smtp_password": "abcd efgh ijkl mnop", "site_host": "shop.example.org"}).json()
        assert st["password_saved"] and st["email_ready"] and "smtp_password" not in st
        assert "abcd" not in str(c.get("/api/monitor", headers=a).json())  # the password never comes back
        assert c.post("/api/monitor/test-email", headers=a).json() == {"ok": True}
        assert sent[-1][0]["password"] == "abcdefghijklmnop" and sent[-1][0]["to"] == "owner@example.com"
        # Saving again without a password keeps the saved one
        c.put("/api/monitor/settings", headers=a, json={"alert_email": "owner@example.com", "smtp_host": "smtp.gmail.com",
                                                        "smtp_user": "shop@example.com", "site_host": "shop.example.org"})
        c.post("/api/monitor/test-email", headers=a)
        assert sent[-1][0]["password"] == "abcdefghijklmnop"

        monkeypatch.setattr(monitor, "check_certificate", lambda host, now=None: ("HTTPS certificate", []))
        first = c.post("/api/monitor/check", headers=a).json()["last"]
        assert {ch["name"] for ch in first["checks"]} >= {"Disk space", "Backups", "Database health", "Login attacks"}
        n = len(sent)
        # A new admin login and many wrong passwords: one email with both
        c.post("/api/users", json={"username": "boss2", "name": "Boss Two", "password": "x1234", "role": "admin"}, headers=a)
        for _ in range(25):
            c.post("/api/auth/login", json={"username": "papa", "password": "wrong"}, headers={"X-Forwarded-For": "9.9.9.9"})
        last = c.post("/api/monitor/check", headers=a).json()["last"]
        titles = [i["title"] for i in last["issues"]]
        assert "A new admin login was added" in titles and "Someone is trying to guess passwords" in titles
        assert len(sent) == n + 1
        subject, body = sent[-1][1], sent[-1][2]
        assert "Stockbook alert" in subject and "Boss Two" in body and "Download a full backup" in body
        assert "https://shop.example.org/settings" in body
        # The same problems are not emailed again straight away
        c.post("/api/monitor/check", headers=a)
        assert len(sent) == n + 1


def test_monitor_checks():
    now = time.time()
    name, found = monitor.check_backups({}, "", db_age_days=10, now=now)
    assert {i["key"] for i in found} == {"backup-none", "backup-offsite"}
    old = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now - 40 * 3600))
    assert [i["key"] for i in monitor.check_backups({"time": old}, "", 1, now)[1]] == ["backup-stale"]
    assert monitor.check_logins([(now, "1.2.3.4", "papa")] * 5, now)[1] == []
    assert monitor.check_logins([(now, "1.2.3.4", "papa")] * 120, now)[1][0]["level"] == "critical"
    drop = monitor.compare_counts({"medicines": 1000, "suppliers": 50, "users": 4}, {"medicines": 400, "suppliers": 50, "users": 4})
    assert len(drop) == 1 and "medicines" in drop[0]["title"]
    pw = monitor.compare_admins({"u1": {"name": "Papa", "username": "papa", "v": 0}}, {"u1": {"name": "Papa", "username": "papa", "v": 1}})
    assert pw[0]["title"] == "An admin password was changed"
    subject, body = monitor.alert_email(drop + pw, "")
    assert subject.startswith("URGENT") and "(+1 more)" in subject


def test_supplier_deals_in_and_select_all(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        s = c.post("/api/suppliers", json={"name": "Vet House", "deals_in": ["vet", "Ayurvedic", "junk"]}, headers=a).json()
        assert s["deals_in"] == ["ayurvedic", "veterinary"]
        both = c.post("/api/suppliers", json={"name": "Pharma One"}, headers=a).json()
        assert both["deals_in"] == []
        assert c.put(f"/api/suppliers/{both['id']}", json={"deals_in": ["generic", "ethical"]}, headers=a).json()["deals_in"] == ["ethical", "generic"]
        assert c.put(f"/api/suppliers/{both['id']}", json={"phone": "9876543210"}, headers=a).json()["deals_in"] == ["ethical", "generic"]
        listed = {x["name"]: x["deals_in"] for x in c.get("/api/suppliers", headers=a).json()}
        assert listed == {"Vet House": ["ayurvedic", "veterinary"], "Pharma One": ["ethical", "generic"]}
        # Merging keeps the sections of both
        c.post(f"/api/suppliers/{s['id']}/merge", json={"into_id": both["id"]}, headers=a)
        assert c.get("/api/suppliers", headers=a).json()[0]["deals_in"] == ["ethical", "generic", "ayurvedic", "veterinary"]

        # Select all: tick every item in a supplier's column, leave items ordered elsewhere alone
        other = c.post("/api/suppliers", json={"name": "Other"}, headers=a).json()
        ids = [c.post("/api/logs", json={"medicine_name": n, "quantity": "1", "category": "ethical"}, headers=a).json()["id"]
               for n in ("Alpha", "Beta", "Gamma")]
        for i in ids:
            c.post(f"/api/logs/{i}/suppliers", json={"supplier_id": both["id"]}, headers=a)
        c.post(f"/api/logs/{ids[2]}/suppliers", json={"supplier_id": other["id"]}, headers=a)
        c.put(f"/api/logs/{ids[2]}/order", json={"supplier_id": other["id"]}, headers=a)
        assert c.post("/api/logs/order-bulk", json={"supplier_id": both["id"], "log_ids": ids}, headers=e).status_code == 403
        r = c.post("/api/logs/order-bulk", json={"supplier_id": both["id"], "log_ids": ids, "ordered": True}, headers=a).json()
        assert r["changed"] == 2
        logs = {l["id"]: l for l in c.get("/api/logs", headers=a).json()}
        assert [logs[i]["ordered_supplier_id"] for i in ids] == [both["id"], both["id"], other["id"]]
        r = c.post("/api/logs/order-bulk", json={"supplier_id": both["id"], "log_ids": ids, "ordered": False}, headers=a).json()
        assert r["changed"] == 2
        logs = {l["id"]: l for l in c.get("/api/logs", headers=a).json()}
        assert [logs[i]["ordered_supplier_id"] for i in ids] == [None, None, other["id"]]
