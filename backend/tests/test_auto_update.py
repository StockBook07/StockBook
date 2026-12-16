import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_board_hide_ordered_items_switch(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        st = c.get("/api/board-settings", headers=a).json()
        assert st["hide_ordered_items"] is False  # off unless turned on
        carry = st["carry_forward"]
        r = c.put("/api/board-settings", json={"hide_ordered_items": True}, headers=a).json()
        assert r == {"carry_forward": carry, "hide_ordered_items": True}
        # Changing one switch leaves the other alone (old screens send only carry_forward)
        r = c.put("/api/board-settings", json={"carry_forward": not carry}, headers=a).json()
        assert r == {"carry_forward": not carry, "hide_ordered_items": True}
        assert c.put("/api/board-settings", json={"hide_ordered_items": True}, headers=e).status_code == 403


def test_update_by_itself(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    started = []
    up = server.updater
    monkeypatch.setattr(up, "can_update", lambda: (True, ""))
    monkeypatch.setattr(up, "current_version", lambda: {"commit": "aaaaaaa"})
    latest = {"v": "aaaaaaa"}
    monkeypatch.setattr(up, "latest_commit", lambda: latest["v"])
    monkeypatch.setattr(up, "start", lambda make_backup, exit_after=True, approved="": started.append(1))
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        assert c.get("/api/system/version", headers=a).json()["auto_update"] is True  # on unless turned off
        assert "auto_update" not in c.get("/api/system/version", headers=e).json()
        failed = {}
        assert server.auto_update_once(failed) == "newest" and not started
        latest["v"] = "bbbbbbb"
        assert server.auto_update_once(failed) == "started" and len(started) == 1
        # The same version isn't tried again and again if that update failed
        assert server.auto_update_once(failed) == "failed before" and len(started) == 1
        # Turned off in Settings: nothing happens
        assert c.put("/api/system/auto-update", json={"on": False}, headers=e).status_code == 403
        assert c.put("/api/system/auto-update", json={"on": False}, headers=a).json() == {"auto_update": False}
        assert server.auto_update_once({}) == "off" and len(started) == 1
        assert c.get("/api/system/version", headers=a).json()["auto_update"] is False

        # GitHub says "new version": no login needed, it only wakes the server to look now
        server._update_wake.clear()
        server._new_version_told_at[0] = 0
        assert c.post("/api/system/new-version").json() == {"ok": True}
        assert server._update_wake.is_set()
        server._update_wake.clear()
        assert c.post("/api/system/new-version").status_code == 200  # again at once: ignored
        assert not server._update_wake.is_set()
