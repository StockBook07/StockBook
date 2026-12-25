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
