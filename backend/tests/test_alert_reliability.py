"""Alert email reliability (after the 25 Dec finding: the alert emails kept an old copy of the Gmail app password,
so they stopped silently when the password was changed).
- one shared Gmail login (by reference) for the Gmail backup and the alert emails; another address keeps its own;
- start-up migration of the old two-copy settings, safe to run again; no password is copied between accounts;
- every dependent service is checked after a password change, and once a day; failures are shown on screen
  (Settings, Master), never emailed (email is what is broken), passwords never echoed;
- last sent / last checked times; a daily cap on alert emails;
- off-site status: never set up vs set up but missing, unreadable or damaged."""
import json
import sqlite3
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins  # noqa: E402

A, B, C = "aaaabbbbccccdddd", "eeeeffffgggghhhh", "iiiijjjjkkkkllll"


def cfg_now(server):
    with server.open_db() as conn:
        return server._email_cfg(server._get_settings(conn, server.MONITOR_KEYS))


def raw(tmp_path):
    conn = sqlite3.connect(tmp_path / "stockbook.db")
    try:
        return dict(conn.execute("SELECT key, value FROM settings").fetchall())
    finally:
        conn.close()


def test_changing_the_gmail_backup_password_also_changes_the_alert_login(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        c.put("/api/monitor/settings", headers=a, json={"alert_email": "owner@example.com", "smtp_host": "smtp.gmail.com",
                                                        "smtp_user": "shop@gmail.com", "smtp_password": A})
        assert cfg_now(server)["password"] == A and raw(tmp_path)["smtp_password"] == ""
        # The 25 Dec case: the password is changed on the Gmail backup card only
        c.put("/api/gbackup/settings", headers=a, json={"on": True, "user": "shop@gmail.com", "password": B})
        assert cfg_now(server)["password"] == B and cfg_now(server)["user"] == "shop@gmail.com"
        # ... or on the alert settings: the backup follows too
        c.put("/api/monitor/settings", headers=a, json={"alert_email": "owner@example.com", "smtp_host": "smtp.gmail.com",
                                                        "smtp_user": "shop@gmail.com", "smtp_password": C})
        with server.open_db() as conn:
            assert server._gbackup_creds(server._get_settings(conn, server.GBACKUP_KEYS)) == ("shop@gmail.com", C)
        m = c.get("/api/monitor", headers=a).json()
        assert m["shared_gmail_login"] and m["password_saved"] and C not in json.dumps(m)
        assert c.get("/api/gmail-account", headers=a).json()["used_by_alerts"] is True


def test_another_address_keeps_its_own_login_and_nothing_is_copied_across(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.put("/api/gmail-account", headers=a, json={"user": "shop@gmail.com", "password": A})
        # The backup moves to another address: the alerts keep shop@gmail.com with its own password
        c.put("/api/gbackup/settings", headers=a, json={"on": True, "user": "backup@gmail.com", "password": B})
        assert (cfg_now(server)["user"], cfg_now(server)["password"]) == ("shop@gmail.com", A)
        with server.open_db() as conn:
            assert server._gbackup_creds(server._get_settings(conn, server.GBACKUP_KEYS)) == ("backup@gmail.com", B)
        assert raw(tmp_path)["alert_login"] == "own"
        # Alerts switched to a third address without a password: the backup's password is NOT taken
        c.put("/api/monitor/settings", headers=a, json={"alert_email": "owner@example.com", "smtp_host": "smtp.gmail.com",
                                                        "smtp_user": "alerts@gmail.com"})
        assert cfg_now(server)["user"] == "alerts@gmail.com" and cfg_now(server)["password"] not in (A, B)


def test_start_up_moves_the_old_copy_into_one_shared_login(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import secretbox
    with TestClient(server.app):
        pass  # start-up made the database
    with server.open_db() as conn:  # settings as an older version saved them: two copies, the alert one stale
        server._put_settings(conn, {"smtp_host": "smtp.gmail.com", "smtp_user": "Shop@gmail.com", "smtp_password": A,
                                    "gbackup_user": "shop@gmail.com", "gbackup_password": B, "alert_login": "",
                                    "alert_email": "owner@example.com"})
    for _ in range(2):  # safe to run again
        with server.open_db() as conn:
            server._share_gmail_login(conn)
    st = raw(tmp_path)
    assert st["alert_login"] == "gmail" and st["smtp_password"] == "" and secretbox.is_sealed(st["gbackup_password"])
    assert cfg_now(server)["password"] == B
    # Only the alert copy (no backup password saved): it becomes the shared login
    with server.open_db() as conn:
        server._put_settings(conn, {"smtp_password": A, "gbackup_password": "", "gbackup_user": "", "alert_login": ""})
        server._share_gmail_login(conn)
    assert cfg_now(server)["password"] == A and raw(tmp_path)["smtp_password"] == ""
    # Different accounts: nothing moves
    with server.open_db() as conn:
        server._put_settings(conn, {"smtp_user": "alerts@gmail.com", "smtp_password": C, "gbackup_user": "shop@gmail.com",
                                    "gbackup_password": B, "alert_login": ""})
        server._share_gmail_login(conn)
    assert raw(tmp_path)["alert_login"] == "own" and cfg_now(server)["password"] == C
    # Not Gmail: its own login
    with server.open_db() as conn:
        server._put_settings(conn, {"smtp_host": "mail.example.com", "alert_login": ""})
        server._share_gmail_login(conn)
    assert raw(tmp_path)["alert_login"] == "own"


def test_refused_alert_login_is_shown_on_screen_not_emailed(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import monitor
    sent = []
    monkeypatch.setattr(monitor, "send_email", lambda cfg, subject, body: sent.append(subject))

    def refused(cfg):
        raise RuntimeError(f"refused {cfg['password']}")
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        c.put("/api/gmail-account", headers=a, json={"user": "shop@gmail.com", "password": A})
        c.put("/api/monitor/settings", headers=a, json={"alert_email": "owner@example.com", "smtp_host": "smtp.gmail.com",
                                                        "smtp_user": "shop@gmail.com"})
        # The Test button checks every service that uses the login
        r = c.post("/api/gmail-account/test", headers=a).json()
        assert [x["service"] for x in r["checks"]] == ["Gmail backup", "Alert emails"] and all(x["ok"] for x in r["checks"])
        monkeypatch.setattr(monitor, "check_login", refused)
        assert c.post("/api/monitor/check-logins", headers=e).status_code == 403
        r = c.post("/api/monitor/check-logins", headers=a).json()
        alert = [x for x in r["checks"] if x["service"] == "Alert emails"][0]
        assert alert["ok"] is False and A not in json.dumps(r) and r["login_ok"] is False and r["login_checked_at"]
        res = server.run_monitor(heavy=False)
        keys = [i["key"] for i in res["issues"]]
        assert "alert-email-login" in keys and not sent  # nothing emailed about the broken email itself
        line = server._security_checks(0, [])[-1]
        assert line["ok"] is False and "ALERT EMAILS CAN'T BE SENT" in line["text"] and A not in line["text"]
        # Fixed: the next check clears it
        monkeypatch.setattr(monitor, "check_login", lambda cfg: None)
        c.post("/api/monitor/check-logins", headers=a)
        assert server._security_checks(0, [])[-1]["ok"] is True
        assert "last checked" in server._security_checks(0, [])[-1]["text"]


def test_daily_login_check_and_failed_send_are_recorded(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import monitor
    calls = []
    monkeypatch.setattr(monitor, "check_login", lambda cfg: calls.append(1))

    def fail(cfg, subject, body):
        raise RuntimeError(f"Gmail said no to {cfg['password']}")
    monkeypatch.setattr(monitor, "send_email", fail)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.put("/api/gmail-account", headers=a, json={"user": "shop@gmail.com", "password": A})
        c.put("/api/monitor/settings", headers=a, json={"alert_email": "owner@example.com", "smtp_host": "smtp.gmail.com",
                                                        "smtp_user": "shop@gmail.com"})
        server.run_monitor(heavy=False)
        server.run_monitor(heavy=False)
        assert len(calls) == 1  # once a day, not every 15 minutes
        with server.open_db() as conn:
            server._put_settings(conn, {"alert_check_at": "2026-01-01T00:00:00+00:00"})
        server.run_monitor(heavy=False)
        assert len(calls) == 2
        # A failed alert email is kept (without the password) and shown
        monkeypatch.setattr(monitor, "check_disk", lambda d: ("Disk space", [monitor.issue("disk", "warning", "Disk", "x")]))
        server.run_monitor(heavy=False)
        st = c.get("/api/monitor", headers=a).json()
        assert st["email_error"] and A not in st["email_error"]
        assert server._security_checks(0, [])[-1]["ok"] is False


def test_at_most_six_alert_emails_a_day(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import monitor
    sent = []
    monkeypatch.setattr(monitor, "send_email", lambda cfg, subject, body: sent.append(subject))
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.put("/api/gmail-account", headers=a, json={"user": "shop@gmail.com", "password": A})
        c.put("/api/monitor/settings", headers=a, json={"alert_email": "owner@example.com", "smtp_host": "smtp.gmail.com",
                                                        "smtp_user": "shop@gmail.com"})
        for n in range(9):  # a new problem each time (an old one is only repeated after its repeat time)
            monkeypatch.setattr(monitor, "check_disk",
                                lambda d, n=n: ("Disk space", [monitor.issue(f"disk-{n}", "warning", "Disk", "x")]))
            server.run_monitor(heavy=False)
        assert len(sent) == server.ALERT_EMAILS_PER_DAY
        st = c.get("/api/monitor", headers=a).json()
        assert "not emailed" in st["email_held"]
        # the problems are still on screen
        assert any(i["key"] == "disk-8" for i in st["last"]["issues"])


def test_offsite_status_states(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import monitor
    with TestClient(server.app):
        pass  # start-up made the database
    new = tmp_path / "offsite-status" / "offsite_status.json"
    monkeypatch.setattr(server, "OFFSITE_STATUS_FILE", new)
    assert server._offsite_status() == {}                        # never set up: no warning
    assert monitor.check_offsite({})[1] == []
    assert [x for x in server._security_checks(0, []) if "ff-site" in x["text"]][0]["ok"] is None
    new.parent.mkdir()
    assert server._offsite_status() == {"_state": "missing"}     # folder there, no status: set up but unknown
    new.write_text("{not json")
    assert server._offsite_status() == {"_state": "damaged"}
    new.write_text(json.dumps(["x"]))
    assert server._offsite_status() == {"_state": "damaged"}
    new.unlink()
    new.mkdir()                                                   # can't be read as a file
    assert server._offsite_status() == {"_state": "unreadable"}
    new.rmdir()
    new.write_text(json.dumps({"ok": True, "last_ok": time.strftime("%Y-%m-%dT%H:%M:%S"), "object": "x.age"}))
    assert server._offsite_status()["ok"] is True
    new.unlink()
    new.parent.rmdir()
    assert server._offsite_status() == {"_state": "missing"}     # it worked here once: gone = a problem
    for state in ("missing", "damaged", "unreadable"):
        found = monitor.check_offsite({"_state": state})[1]
        assert found and found[0]["level"] == "warning" and found[0]["key"] == "offsite-" + state
        lines = [x for x in server._security_checks(0, []) if "ff-site" in x["text"]]
        assert lines and lines[0]["ok"] is False


# ---------- review fixes (26 Dec) ----------
def alerts(c, a, user, pw=None, host="smtp.gmail.com"):
    body = {"alert_email": "owner@example.com", "smtp_host": host, "smtp_user": user}
    if pw is not None:
        body["smtp_password"] = pw
    return c.put("/api/monitor/settings", headers=a, json=body)


def test_new_backup_account_leaves_independent_alert_login_alone(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.put("/api/gmail-account", headers=a, json={"user": "shop@gmail.com", "password": A})
        alerts(c, a, "alerts@gmail.com", C)
        assert raw(tmp_path)["alert_login"] == "own"
        c.put("/api/gmail-account", headers=a, json={"user": "backup2@gmail.com", "password": B})
        assert (cfg_now(server)["user"], cfg_now(server)["password"]) == ("alerts@gmail.com", C)
        assert raw(tmp_path)["alert_login"] == "own"
        # A shared alert login does follow the shop's Gmail account
        alerts(c, a, "backup2@gmail.com")
        c.put("/api/gmail-account", headers=a, json={"user": "backup3@gmail.com", "password": A})
        assert (cfg_now(server)["user"], cfg_now(server)["password"]) == ("backup3@gmail.com", A)


def test_shared_gmail_login_only_goes_to_googles_server(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.put("/api/gmail-account", headers=a, json={"user": "shop@gmail.com", "password": A})
        assert server._is_gmail_smtp("smtp.gmail.com") and server._is_gmail_smtp("SMTP.Gmail.com.")
        for evil in ("gmail.evil.example", "smtp.gmail.com.evil.example", "evilgmail.com", "smtp-gmail.com"):
            assert not server._is_gmail_smtp(evil)
            alerts(c, a, "shop@gmail.com", host=evil)
            cfg = cfg_now(server)
            assert cfg["host"] == evil and cfg["password"] != A  # the Gmail login is not sent there
            # even if "shared" was saved before the server was changed
            with server.open_db() as conn:
                server._put_settings(conn, {"alert_login": "gmail"})
            assert cfg_now(server)["password"] != A
            with server.open_db() as conn:  # and the backup does not borrow a login meant for another server
                st = server._get_settings(conn, server.GBACKUP_KEYS)
                server._put_settings(conn, {"gbackup_password": ""})
                assert server._gbackup_creds(server._get_settings(conn, server.GBACKUP_KEYS))[1] == ""
                server._put_settings(conn, {"gbackup_password": A})
        # Shared: always Google's server, and only Google's ports (a saved other port gets no Gmail login)
        alerts(c, a, "shop@gmail.com", host="smtp.gmail.com")
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_port": "2525"})
        assert cfg_now(server)["password"] != A


def test_changed_address_never_reuses_another_accounts_password(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.put("/api/gmail-account", headers=a, json={"user": "shop@gmail.com", "password": A})
        r = c.put("/api/gmail-account", headers=a, json={"user": "new@gmail.com"})
        assert r.status_code == 400 and "another Gmail address" in r.json()["detail"]
        assert cfg_now(server)["user"] == "shop@gmail.com"
        assert c.put("/api/gmail-account", headers=a, json={"user": "SHOP@gmail.com"}).status_code == 200  # same account
        # Gmail backup card: another address without a password -> no password, not the old one
        c.put("/api/gbackup/settings", headers=a, json={"on": True, "user": "other@gmail.com"})
        with server.open_db() as conn:
            assert server._gbackup_creds(server._get_settings(conn, server.GBACKUP_KEYS)) == ("other@gmail.com", "")
        # Alerts on their own server: changing the server without a password drops the old password
        alerts(c, a, "me@example.com", "own-pass", host="mail.example.com")
        alerts(c, a, "me@example.com", host="mail.other.example")
        assert cfg_now(server)["password"] == ""


def test_migration_restart_repeat_and_rollback(tmp_path, monkeypatch):
    import importlib.util
    import secretbox
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app):
        pass
    with server.open_db() as conn:  # an older version's two copies (the alert one stale)
        server._put_settings(conn, {"smtp_host": "smtp.gmail.com", "smtp_user": "shop@gmail.com", "smtp_password": A,
                                    "gbackup_user": "shop@gmail.com", "gbackup_password": B, "alert_login": "",
                                    "alert_email": "owner@example.com"})
    for _ in range(3):  # restart = start-up again
        with TestClient(server.app):
            pass
    st = raw(tmp_path)
    assert st["alert_login"] == "gmail" and st["smtp_password"] == "" and cfg_now(server)["password"] == B
    # Rollback to an older version: it reads only smtp_password -> the helper puts the locked copy back
    spec = importlib.util.spec_from_file_location(
        "rollback", Path(__file__).resolve().parents[2] / "server-setup" / "alert-login-for-older-version.py")
    rb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rb)
    assert "would put" in rb.fix(tmp_path / "stockbook.db", apply=False) and raw(tmp_path)["smtp_password"] == ""
    assert "put back" in rb.fix(tmp_path / "stockbook.db", apply=True)
    st = raw(tmp_path)
    assert secretbox.is_sealed(st["smtp_password"]) and B not in json.dumps(st)
    assert secretbox.plain_of("smtp_password", st["smtp_password"]) == B  # what the older version would use
    assert "already there" in rb.fix(tmp_path / "stockbook.db", apply=True)
    # Forward again: the copy is removed again, alerts keep working
    with TestClient(server.app):
        pass
    assert raw(tmp_path)["smtp_password"] == "" and cfg_now(server)["password"] == B


def test_legacy_status_file_cannot_hide_a_problem_in_the_protected_place(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app):
        pass
    good = json.dumps({"ok": True, "last_ok": time.strftime("%Y-%m-%dT%H:%M:%S"), "object": "old.age"})
    (tmp_path / "offsite_status.json").write_text(good)  # the old place (before PR #148)
    new = tmp_path / "protected" / "offsite_status.json"
    monkeypatch.setattr(server, "OFFSITE_STATUS_FILE", new)
    assert server._offsite_status()["object"] == "old.age"  # protected place never used yet: old one is read
    new.parent.mkdir()
    assert server._offsite_status() == {"_state": "missing"}
    new.mkdir()
    assert server._offsite_status() == {"_state": "unreadable"}
    new.rmdir()
    new.write_text(json.dumps({"ok": True, "last_ok": time.strftime("%Y-%m-%dT%H:%M:%S"), "object": "new.age"}))
    assert server._offsite_status()["object"] == "new.age"
    new.unlink()
    new.parent.rmdir()  # even the folder gone: the old file still doesn't count
    assert server._offsite_status() == {"_state": "missing"}


def test_new_urgent_problem_is_emailed_past_the_daily_limit(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import monitor
    sent = []
    monkeypatch.setattr(monitor, "send_email", lambda cfg, subject, body: sent.append(subject))
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.put("/api/gmail-account", headers=a, json={"user": "shop@gmail.com", "password": A})
        alerts(c, a, "shop@gmail.com")

        def problem(key, level):
            monkeypatch.setattr(monitor, "check_disk", lambda d: ("Disk space", [monitor.issue(key, level, key, "x")]))
            server.run_monitor(heavy=False)
        for n in range(server.ALERT_EMAILS_PER_DAY):
            problem(f"w{n}", "warning")
        assert len(sent) == 6
        problem("w-more", "warning")
        assert len(sent) == 6 and "not emailed" in c.get("/api/monitor", headers=a).json()["email_held"]
        problem("db-corrupt-new", "critical")  # new and urgent: still emailed
        assert len(sent) == 7 and "db-corrupt-new" in sent[-1]
        with server.open_db() as conn:  # the same urgent problem again within its repeat time: not again
            server._put_settings(conn, {"monitor_sent": json.dumps({"db-corrupt-new": time.time()})})
        problem("db-corrupt-new", "critical")
        assert len(sent) == 7
        for n in range(10):  # a hard ceiling even for urgent ones
            problem(f"crit{n}", "critical")
        assert len(sent) == server.ALERT_EMAILS_PER_DAY_URGENT


def test_stale_login_check_and_stopped_health_check_are_warned(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import monitor
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.put("/api/gmail-account", headers=a, json={"user": "shop@gmail.com", "password": A})
        alerts(c, a, "shop@gmail.com")
        c.post("/api/monitor/check-logins", headers=a)
        server.run_monitor(heavy=False, send=False)
        lines = {x["text"].split(" (")[0]: x["ok"] for x in server._security_checks(0, [])}
        assert lines.get("Alert emails work") is True
        assert any(t.startswith("Automatic health check is running") for t in lines)
        old = "2026-01-01T00:00:00+00:00"
        with server.open_db() as conn:
            server._put_settings(conn, {"alert_check_at": old,
                                        "monitor_last": json.dumps({"checked_at": old, "checks": [], "issues": []})})
            st = server._get_settings(conn, server.MONITOR_KEYS)
        checks = server._security_checks(0, [])
        assert any(x["ok"] is False and "AUTOMATIC HEALTH CHECK IS NOT RUNNING" in x["text"] for x in checks)
        assert any(x["ok"] is False and "not checked for" in x["text"] for x in checks)
        assert monitor.check_alert_email(st)[1][0]["key"] == "alert-email-unchecked"
        m = c.get("/api/monitor", headers=a).json()
        assert m["login_checked_at"] == old and m["login_stale_hours"] == 48 and m["check_stale_hours"] == 2


def test_check_overlapping_a_newer_change_is_not_kept(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import monitor
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.put("/api/gmail-account", headers=a, json={"user": "shop@gmail.com", "password": A})
        alerts(c, a, "shop@gmail.com")
        c.post("/api/monitor/check-logins", headers=a)
        assert raw(tmp_path)["alert_check_ok"] == "1"

        def slow_refused(cfg):  # while this old login is checked, the owner saves a new password
            with server.open_db() as other:
                server._email_changed(other)
            raise RuntimeError("refused")
        monkeypatch.setattr(monitor, "check_login", slow_refused)
        r = c.post("/api/monitor/check-logins", headers=a).json()
        assert all(x.get("stale") for x in r["checks"])
        assert raw(tmp_path)["alert_check_ok"] == "1"  # the out-of-date "refused" was not kept
        # A save is committed before its check starts
        v = int(raw(tmp_path)["email_cfg_v"])
        alerts(c, a, "shop@gmail.com", C)
        assert int(raw(tmp_path)["email_cfg_v"]) == v + 1


def test_shared_gmail_login_only_on_ports_587_and_465(tmp_path, monkeypatch):
    import subprocess
    import sys
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.put("/api/gmail-account", headers=a, json={"user": "shop@gmail.com", "password": A})
        body = {"alert_email": "owner@example.com", "smtp_host": "smtp.gmail.com", "smtp_user": "shop@gmail.com"}
        # Setting it up: Gmail with any other port is refused, nothing saved
        for bad in (25, 2525, 8587, 1, 65535):
            r = c.put("/api/monitor/settings", headers=a, json={**body, "smtp_port": bad})
            assert r.status_code == 400 and "587" in r.json()["detail"]
        assert raw(tmp_path)["smtp_port"] == "587" and not raw(tmp_path).get("alert_email")  # nothing saved
        for good in (587, 465):
            assert c.put("/api/monitor/settings", headers=a, json={**body, "smtp_port": good}).status_code == 200
            cfg = cfg_now(server)
            assert (cfg["host"], cfg["port"], cfg["password"]) == ("smtp.gmail.com", good, A)
        # Using it: a bad port saved some other way never gets the Gmail login
        for bad in ("2525", "25", "abc", "0"):
            with server.open_db() as conn:
                server._put_settings(conn, {"smtp_port": bad})
            assert cfg_now(server)["password"] != A
        # Another mail server keeps any port it needs, with its own login
        r = c.put("/api/monitor/settings", headers=a, json={"alert_email": "owner@example.com", "smtp_host": "mail.example.com",
                                                          "smtp_port": 2525, "smtp_user": "me@example.com",
                                                          "smtp_password": "own-pass"})
        assert r.status_code == 200
        cfg = cfg_now(server)
        assert (cfg["host"], int(cfg["port"]), cfg["user"], cfg["password"]) == ("mail.example.com", 2525, "me@example.com", "own-pass")

    # Migration of an older save: Gmail server but a wrong port -> not shared, the backup login stays out of it
    with server.open_db() as conn:
        server._put_settings(conn, {"smtp_host": "smtp.gmail.com", "smtp_port": "2525", "smtp_user": "shop@gmail.com",
                                    "smtp_password": B, "gbackup_user": "shop@gmail.com", "gbackup_password": A,
                                    "alert_login": ""})
    with TestClient(server.app):
        pass
    st = raw(tmp_path)
    assert st["alert_login"] == "own" and cfg_now(server)["password"] == B  # its own old copy, not the shared one
    with server.open_db() as conn:
        assert server._gbackup_creds(server._get_settings(conn, server.GBACKUP_KEYS))[1] == A  # backup unchanged

    # The rollback helper works on its own, copied out of the code folder, and skips a wrong port
    script = Path(__file__).resolve().parents[2] / "server-setup" / "alert-login-for-older-version.py"
    out = tmp_path / "elsewhere"
    out.mkdir()
    (out / script.name).write_bytes(script.read_bytes())
    run = subprocess.run([sys.executable, "-I", str(out / script.name), str(tmp_path)], capture_output=True, text=True,
                         cwd=out, timeout=60)
    assert run.returncode == 0 and "nothing to do" in run.stdout and A not in run.stdout and B not in run.stdout
    with server.open_db() as conn:
        server._put_settings(conn, {"smtp_port": "465", "alert_login": "gmail", "smtp_password": ""})
    run = subprocess.run([sys.executable, "-I", str(out / script.name), str(tmp_path), "--apply"], capture_output=True,
                         text=True, cwd=out, timeout=60)
    assert run.returncode == 0 and "put back" in run.stdout and A not in run.stdout
