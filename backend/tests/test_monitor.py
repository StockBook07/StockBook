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
        c.post("/api/users", json={"username": "boss2", "name": "Boss Two", "password": "x12345", "role": "admin"}, headers=a)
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


def test_supplier_sections_seed_and_items_follow_supplier(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        names = ["RAMA AYURVEDIC", "VED PRAKASH & SONS", "MONU PHARMA", "N.GEE PHARMA", "KIRAN MEDICINES TRADERS",
                 "DURGA MEDICAL HALL", "SHARMA DRUG HOUSE", "Already Set"]
        ids = {n: c.post("/api/suppliers", json={"name": n}, headers=a).json()["id"] for n in names}
        c.put(f"/api/suppliers/{ids['Already Set']}", json={"deals_in": ["generic"]}, headers=a)
        # A note made before the sections are set: Ethical, from Rama Ayurvedic
        med = c.post("/api/medicines", json={"name": "ASHWAGANDHA CHURNA", "default_supplier_id": ids["RAMA AYURVEDIC"]}, headers=a).json()
        early = c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": med["name"], "quantity": "1", "category": "ethical"}, headers=e).json()
        with server.open_db() as conn:
            conn.execute("DELETE FROM settings WHERE key = 'deals_seed_v1'")
        server.init_db()  # what happens once when the new version starts
        got = {s["name"]: s["deals_in"] for s in c.get("/api/suppliers", headers=a).json()}
        assert got == {"RAMA AYURVEDIC": ["ayurvedic"], "VED PRAKASH & SONS": ["ayurvedic"], "MONU PHARMA": ["generic"],
                       "N.GEE PHARMA": ["generic"], "KIRAN MEDICINES TRADERS": ["generic"], "DURGA MEDICAL HALL": ["veterinary"],
                       "SHARMA DRUG HOUSE": ["ethical"], "Already Set": ["generic"]}
        logs = {l["id"]: l for l in c.get("/api/logs", headers=a).json()}
        assert logs[early["id"]]["category"] == "ayurvedic"  # moved to its supplier's section
        server.init_db()  # only once: a change made later stays
        c.put(f"/api/suppliers/{ids['SHARMA DRUG HOUSE']}", json={"deals_in": ["ethical", "generic"]}, headers=a)
        server.init_db()
        assert {s["name"]: s["deals_in"] for s in c.get("/api/suppliers", headers=a).json()}["SHARMA DRUG HOUSE"] == ["ethical", "generic"]

        # A new note in the wrong section goes to the supplier's section (employee and admin)
        r = c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": med["name"], "quantity": "2", "category": "generic"}, headers=e).json()
        assert r["category"] == "ayurvedic"
        # Moving it to Ethical by hand: it stays in Ayurvedic
        assert c.put(f"/api/logs/{r['id']}", json={"category": "ethical"}, headers=a).json()["category"] == "ayurvedic"
        # Put into Durga's list as the only supplier -> Veterinary
        plain = c.post("/api/logs", json={"medicine_name": "SOME VET POWDER", "quantity": "1", "category": "ethical"}, headers=a).json()
        assert c.put(f"/api/logs/{plain['id']}/assign", json={"supplier_id": ids["DURGA MEDICAL HALL"]}, headers=a).status_code == 200
        logs = {l["id"]: l for l in c.get("/api/logs", headers=a).json()}
        assert logs[plain["id"]]["category"] == "veterinary"
        # Changing a supplier's sections moves today's items with it
        c.put(f"/api/suppliers/{ids['DURGA MEDICAL HALL']}", json={"deals_in": ["generic"]}, headers=a)
        logs = {l["id"]: l for l in c.get("/api/logs", headers=a).json()}
        assert logs[plain["id"]]["category"] == "generic"


def test_gmail_backup(tmp_path, monkeypatch):
    import io
    import zipfile
    from datetime import datetime
    import gmail_backup
    server = make_app(tmp_path, monkeypatch)
    saved = []
    monkeypatch.setattr(gmail_backup, "upload", lambda user, pw, data, name, body, keep=1: saved.append((user, pw, data, name, body)) or {"removed": 0})
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        assert c.get("/api/gbackup", headers=e).status_code == 403
        assert c.post("/api/gbackup/now", headers=a).status_code == 400  # no account yet
        # Uses the alert email's Gmail account when the card has none of its own
        c.put("/api/monitor/settings", headers=a, json={"alert_email": "owner@example.com", "smtp_host": "smtp.gmail.com",
                                                        "smtp_user": "shop@gmail.com", "smtp_password": "abcd efgh ijkl mnop"})
        st = c.put("/api/gbackup/settings", json={"on": True}, headers=a).json()
        assert st["user"] == "shop@gmail.com" and st["password_saved"] and not st["own_account"]
        r = c.post("/api/gbackup/now", headers=a).json()
        assert r["last_ok"] and r["result"]["photos"] is True and not r["error"]
        user, pw, data, name, body = saved[-1]
        assert (user, pw) == ("shop@gmail.com", "abcdefghijklmnop") and name.endswith(".zip") and "Restore from a backup file" in body
        z = zipfile.ZipFile(io.BytesIO(data))
        assert "stockbook.db" in z.namelist()  # the same .zip Restore takes
        assert c.post("/api/backup/restore", files={"file": ("b.zip", data, "application/zip")}, headers=a).json()["ok"]
        # Its own account
        a = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]}
        st = c.put("/api/gbackup/settings", json={"on": True, "user": "backup@gmail.com", "password": "wxyz wxyz wxyz wxyz"}, headers=a).json()
        assert st["user"] == "backup@gmail.com" and st["own_account"] and "wxyz" not in str(st)
        c.post("/api/gbackup/now", headers=a)
        assert saved[-1][:2] == ("backup@gmail.com", "wxyzwxyzwxyzwxyz")
        # A Gmail error is shown, not hidden
        def fail(*args, **kw):
            raise RuntimeError("Gmail did not accept the login")
        monkeypatch.setattr(gmail_backup, "upload", fail)
        r = c.post("/api/gbackup/now", headers=a)
        assert r.status_code == 400 and "Gmail did not accept" in r.json()["detail"]
        assert "Gmail did not accept" in c.get("/api/gbackup", headers=a).json()["error"]

        # Due once a day from midnight
        with server.open_db() as conn:
            st = server._get_settings(conn, server.GBACKUP_KEYS)
        st = {**st, "gbackup_on": "1", "gbackup_last_try": ""}
        now = datetime(2026, 12, 5, 0, 1)
        assert server._gbackup_due({**st, "gbackup_last_ok": "2026-12-04T12:05:00"}, now)
        assert not server._gbackup_due({**st, "gbackup_last_ok": "2026-12-05T00:00:30"}, now)
        noon = datetime(2026, 12, 5, 12, 2)  # and again at 12:00 PM
        assert server._gbackup_due({**st, "gbackup_last_ok": "2026-12-05T00:00:30"}, noon)
        assert not server._gbackup_due({**st, "gbackup_last_ok": "2026-12-05T12:00:40"}, datetime(2026, 12, 5, 23, 59))
        assert not server._gbackup_due({**st, "gbackup_on": "0", "gbackup_last_ok": ""}, now)
    name, found = monitor.check_gmail_backup(True, "", "Gmail did not accept the login")
    assert found and found[0]["key"] == "gmail-backup"


def test_gmail_account_card(tmp_path, monkeypatch):
    import gmail_backup
    server = make_app(tmp_path, monkeypatch)
    checked = []
    monkeypatch.setattr(gmail_backup, "check_login", lambda u, p: checked.append((u, p)))
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        assert c.get("/api/gmail-account", headers=e).status_code == 403
        assert c.put("/api/gmail-account", json={"user": "shop@gmail.com", "password": "short"}, headers=a).status_code == 400
        r = c.put("/api/gmail-account", json={"user": "shop@gmail.com", "password": "abcd efgh ijkl mnop"}, headers=a).json()
        assert r["user"] == "shop@gmail.com" and r["password_saved"] is True and "abcdefghijklmnop" not in str(r)
        # The saved app password is never shown (no "eye" any more)
        assert c.get("/api/gmail-account/password", headers=a).status_code in (404, 405)
        # Used by the Gmail backup and by the alert emails
        assert c.get("/api/gbackup", headers=a).json()["user"] == "shop@gmail.com"
        m = c.get("/api/monitor", headers=a).json()
        assert m["smtp_user"] == "shop@gmail.com" and m["smtp_host"] == "smtp.gmail.com" and m["password_saved"]
        # Test button signs in to Gmail with it
        assert c.post("/api/gmail-account/test", headers=a).json()["ok"] and checked[-1] == ("shop@gmail.com", "abcdefghijklmnop")
        # Changing only the address needs the owner's explicit OK to keep the password (it belongs to one
        # account); resetting replaces it
        assert c.put("/api/gmail-account", json={"user": "other@gmail.com"}, headers=a).status_code == 400
        c.put("/api/gmail-account", json={"user": "other@gmail.com", "keep_password": True}, headers=a)
        c.post("/api/gmail-account/test", headers=a)
        assert checked[-1] == ("other@gmail.com", "abcdefghijklmnop")
        c.put("/api/gmail-account", json={"user": "other@gmail.com", "password": "qrstuvwxyzabcdef"}, headers=a)
        c.post("/api/gmail-account/test", headers=a)
        assert checked[-1] == ("other@gmail.com", "qrstuvwxyzabcdef")


def test_auto_health_check_every_6_hours_and_switch(tmp_path, monkeypatch):
    import time as _t
    server = make_app(tmp_path, monkeypatch)
    base = _t.mktime((2026, 12, 5, 0, 0, 0, 0, 0, -1))
    assert [server._monitor_slot(base + h * 3600)[-2:] for h in (0, 5, 6, 11, 12, 17, 18, 23)] == \
        ["00", "00", "06", "06", "12", "12", "18", "18"]
    nxt = server.datetime.fromisoformat(server._monitor_next(base + 7 * 3600)).timestamp()
    assert nxt == base + 12 * 3600
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        st = c.get("/api/monitor", headers=a).json()
        assert st["auto"] is True and st["every_hours"] == 6 and st["next_full"]
        assert c.put("/api/monitor/auto", json={"on": False}, headers=e).status_code == 403
        off = c.put("/api/monitor/auto", json={"on": False}, headers=a).json()
        assert off["auto"] is False and off["next_full"] is None
        assert c.put("/api/monitor/auto", json={"on": True}, headers=a).json()["auto"] is True
        # A check now includes the website and the phone app update checks
        monkeypatch.setattr(server.monitor, "check_website", lambda host: ("Website", []))
        monkeypatch.setattr(server.monitor, "check_android_app", lambda **kw: ("Phone app updates", []))
        names = [x["name"] for x in c.post("/api/monitor/check", headers=a).json()["last"]["checks"]]
        assert "Website" in names and "Phone app updates" in names


def test_website_and_app_checks(monkeypatch):
    import monitor
    monkeypatch.setattr(monitor, "_fetch", lambda url, timeout=12, method="GET": (502, b"") if "api" in url else (200, b"<div id=root>"))
    assert monitor.check_website("shop.example.org")[1][0]["key"] == "website-down"
    monkeypatch.setattr(monitor, "_fetch", lambda url, timeout=12, method="GET": (200, b"<title>Stockbook</title>"))
    assert monitor.check_website("shop.example.org") == ("Website", [])
    assert monitor.check_website("") == ("Website", [])

    def boom(*a, **k):
        raise OSError("no route")
    monkeypatch.setattr(monitor, "_fetch", boom)
    assert monitor.check_website("shop.example.org") == ("Website", []) and monitor.check_android_app()[1] == []
    monkeypatch.setattr(monitor, "_fetch", lambda url, timeout=12, method="GET": (404, b""))
    assert monitor.check_android_app()[1][0]["key"] == "android-update"
    monkeypatch.setattr(monitor, "_fetch", lambda url, timeout=12, method="GET": (200, b'{"version": "1.8"}'))
    assert monitor.check_android_app() == ("Phone app updates", [])


def test_failed_nightly_backup_of_any_shop_is_emailed_at_once(tmp_path, monkeypatch):
    """Batch 4: a failed nightly backup is an alert straight away (not only when it is 30 hours old)."""
    name, found = monitor.check_every_shop_backup([("A", "ok"), ("B", "failed"), ("C", "unverifiable")], ["D"])
    keys = {i["key"]: i for i in found}
    assert set(keys) == {"backup-failed", "backup-unverifiable", "backup-password-reset"}
    assert keys["backup-failed"]["level"] == "critical" and "B" in keys["backup-failed"]["detail"]
    assert monitor.check_every_shop_backup([("A", "ok"), ("B", "missing")], [])[1] == []

    import backup
    server = make_app(tmp_path, monkeypatch)
    sent = []
    monkeypatch.setattr(monitor, "send_email", lambda cfg, subject, body: sent.append((cfg, subject, body)))
    monkeypatch.setattr(monitor, "check_certificate", lambda host, now=None: ("HTTPS certificate", []))
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        c.put("/api/monitor/settings", headers=a, json={
            "alert_email": "owner@example.com", "smtp_host": "smtp.gmail.com", "smtp_port": 587,
            "smtp_user": "shop@example.com", "smtp_password": "abcd efgh ijkl mnop", "site_host": "shop.example.org"})
        c.post("/api/monitor/check", headers=a)
        n = len(sent)
        backup.record_failure(server.DATA_DIR, RuntimeError("disk full"))
        last = c.post("/api/monitor/check", headers=a).json()["last"]
        assert "Nightly backup failed" in [i["title"] for i in last["issues"]]
        assert len(sent) == n + 1 and "Nightly backup failed" in sent[-1][1]


def test_offsite_backup_status():
    now = time.time()
    assert monitor.check_offsite({}, now)[1] == []  # not set up: nothing to alert
    ok = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now - 3600))
    assert monitor.check_offsite({"ok": True, "last_ok": ok}, now)[1] == []
    bad = monitor.check_offsite({"ok": False, "message": "upload refused (HTTP 403)", "last_ok": ok}, now)[1]
    assert bad[0]["key"] == "offsite-failed" and "403" in bad[0]["detail"]
    old = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now - 50 * 3600))
    assert monitor.check_offsite({"ok": True, "last_ok": old}, now)[1][0]["key"] == "offsite-stale"
    small = {"ok": True, "last_ok": ok, "bytes": 2_879_501}  # the real first copy: 2.8 MB
    assert monitor.check_offsite(small, now)[1] == []
    big = monitor.check_offsite({"ok": True, "last_ok": ok, "bytes": 300 * 1024 ** 2}, now)[1]
    assert big[0]["key"] == "offsite-space" and "300 MB" in big[0]["detail"]
