"""Batch 4: controlled release. Off by default (the server follows main, as before). When Stockbook Master
approves one exact version (full commit id, with password + 2-step code), the server only ever puts in
that version: a newer push to main waits, and the update itself refuses any other version."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_multishop import H, setup  # noqa: E402

APPROVED = "b" * 40
OTHER = "c" * 40


def test_server_waits_for_the_approved_version(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    up = server.updater
    started = []
    monkeypatch.setattr(up, "can_update", lambda: (True, ""))
    monkeypatch.setattr(up, "current_version", lambda: {"commit": "aaaaaaa", "can_update": True, "reason": ""})
    latest = {"v": "ccccccc"}
    monkeypatch.setattr(up, "latest_commit", lambda: latest["v"])
    monkeypatch.setattr(up, "start", lambda make_backup, exit_after=True, approved="": started.append(approved))
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        M = {"X-Master-Token": c.post("/api/master/setup", json={"username": "boss", "password": "boss-pass-1"},
                                      headers=a).json()["token"]}
        c.cookies.clear()
        # Off: as before, the newest on main goes in
        assert server.auto_update_once({}) == "started" and started == [""]
        # Only Master, with its password, can approve; a shop admin can't
        assert c.put("/api/master/release-pin", json={"commit": APPROVED, "password": "pw1234"}, headers=a).status_code in (401, 403)
        assert c.put("/api/master/release-pin", json={"commit": APPROVED, "password": "wrong"}, headers=M).status_code in (400, 401, 403)
        assert c.put("/api/master/release-pin", json={"commit": "bbbbbbb", "password": "boss-pass-1"}, headers=M).status_code == 400
        assert c.put("/api/master/release-pin", json={"commit": APPROVED, "password": "boss-pass-1"}, headers=M).status_code == 200
        assert c.get("/api/system/version", headers=M).json()["release_pin"] == APPROVED
        # A different newer version waits: not by itself, not from the shop's Update button, not shown as ready
        assert server.auto_update_once({}) == "waiting for approval" and len(started) == 1
        r = c.post("/api/system/update", headers=a)
        assert r.status_code == 400 and "approval" in r.json()["detail"]
        assert c.get("/api/system/version?check=true", headers=a).json()["update_available"] is False
        # ...and Master is told that it waits, instead of "this is the newest version"; shops are not
        v = c.get("/api/system/version?check=true", headers=M).json()
        assert v["waits_for_approval"] is True and v["update_available"] is False
        assert "waits_for_approval" not in c.get("/api/system/version?check=true", headers=a).json()
        # The approved one goes in, and the update is told the exact version
        latest["v"] = APPROVED[:7]
        v = c.get("/api/system/version?check=true", headers=M).json()
        assert v["waits_for_approval"] is False and v["update_available"] is True
        assert server.auto_update_once({}) == "started" and started[-1] == APPROVED
        acts = [x["action"] for x in c.get("/api/master/activity", headers=M).json()["items"]]
        assert "Approved a release" in acts
        # Turned off again
        assert c.put("/api/master/release-pin", json={"commit": "", "password": "boss-pass-1"}, headers=M).status_code == 200
        latest["v"] = "ddddddd"
        assert server.auto_update_once({}) == "started" and started[-1] == ""


def test_update_refuses_a_version_that_is_not_the_approved_one(monkeypatch):
    import updater
    calls = []
    monkeypatch.setattr(updater, "_from_github", lambda *a, **k: calls.append("fetch") or "")
    monkeypatch.setattr(updater, "_git", lambda *a, **k: OTHER if a[0] == "rev-parse" else calls.append(a) or "")
    backups = []
    assert updater._lock.acquire(blocking=False)
    updater.status.update(running=True, error="")
    updater._run(lambda: backups.append(1), exit_after=False, approved=APPROVED)
    assert "not the approved release" in updater.status["error"]
    assert not backups and not any(x and x[0] == "reset" for x in calls if isinstance(x, tuple))  # nothing changed
