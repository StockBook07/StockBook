import json
import os
import subprocess
import time
from pathlib import Path

from fastapi.testclient import TestClient

import backup
import monitor
import updater
import upkeep
from tests.test_categories_photos_sync import make_app, logins


def _sh(cwd, *args):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


def _hub_with_app(tmp_path: Path, code: int) -> tuple:
    """A 'GitHub' with main + an apk-files branch (as the Build APK action makes it), and the server's copy."""
    hub, work, app = tmp_path / "hub.git", tmp_path / "work", tmp_path / "app"
    _sh(tmp_path, "git", "init", "-q", "--bare", "-b", "main", str(hub))
    _sh(tmp_path, "git", "clone", "-q", str(hub), str(work))
    for cmd in (["git", "config", "user.email", "t@t"], ["git", "config", "user.name", "t"]):
        _sh(work, *cmd)
    (work / "README").write_text("x")
    _sh(work, "git", "add", "."); _sh(work, "git", "commit", "-qm", "main"); _sh(work, "git", "push", "-q", "origin", "main")
    _sh(tmp_path, "git", "clone", "-q", "--depth", "1", f"file://{hub}", str(app))
    _push_app(tmp_path, hub, code)
    return hub, app


def _push_app(tmp_path, hub, code, master=False):
    d = tmp_path / f"apk{code}"
    d.mkdir()
    (d / "Stockbook.apk").write_bytes(b"PK-fake-apk-" + str(code).encode() * 1000)
    (d / "version.json").write_text(json.dumps({"versionCode": code, "versionName": f"1.{code}", "apk": "https://github.com/x"}))
    if master:  # Stockbook Master's phone app, built with it
        (d / "StockbookMaster.apk").write_bytes(b"PK-fake-master-" + str(code).encode() * 1000)
        (d / "master-version.json").write_text(json.dumps({"versionCode": code, "versionName": f"1.{code}", "apk": "https://github.com/x"}))
    _sh(d, "git", "init", "-q", "-b", "apk-files")
    for cmd in (["git", "config", "user.email", "t@t"], ["git", "config", "user.name", "t"]):
        _sh(d, *cmd)
    _sh(d, "git", "add", "."); _sh(d, "git", "commit", "-qm", "app"); _sh(d, "git", "push", "-q", "-f", str(hub), "apk-files")


def test_phone_app_comes_from_this_server(tmp_path, monkeypatch):
    hub, app = _hub_with_app(tmp_path, 41)
    server = make_app(tmp_path / "data", monkeypatch)
    monkeypatch.setattr(updater, "APP_DIR", app)
    monkeypatch.setattr(updater, "KEY_DIR", tmp_path / "keys")
    with TestClient(server.app) as c:
        assert c.get("/api/app/version.json").status_code == 404  # not copied yet
        assert upkeep.refresh_apk(server.APK_DIR)["changed"] is True
        v = c.get("/api/app/version.json").json()  # no login needed: phones ask before logging in
        assert v["versionCode"] == 41 and v["apk"].endswith("/api/app/Stockbook.apk")
        r = c.get("/api/app/Stockbook.apk")
        assert r.status_code == 200 and r.content.startswith(b"PK-fake-apk-41")
        assert r.headers["content-type"] == "application/vnd.android.package-archive"
        assert upkeep.refresh_apk(server.APK_DIR)["changed"] is False  # same app: nothing downloaded
        assert c.get("/api/app/master-version.json").status_code == 404  # this build had no Master app
        _push_app(tmp_path, hub, 42, master=True)
        assert upkeep.refresh_apk(server.APK_DIR)["changed"] is True
        assert c.get("/api/app/version.json").json()["versionCode"] == 42
        mv = c.get("/api/app/master-version.json").json()
        assert mv["versionCode"] == 42 and mv["apk"].endswith("/api/app/StockbookMaster.apk")
        r = c.get("/api/app/StockbookMaster.apk")
        assert r.status_code == 200 and r.content.startswith(b"PK-fake-master-42")
        assert not subprocess.run(["git", "-C", str(app), "show-ref", "refs/stockbook/apk"], capture_output=True).stdout  # nothing left over
        a, e, _ = logins(c)
        st = c.get("/api/system/storage", headers=a).json()
        assert st["phone_app"]["versionCode"] == 42 and {p["key"] for p in st["parts"]} >= {"data", "photos", "backups", "app", "phone_app"}
        assert c.get("/api/system/storage", headers=e).status_code == 403
        res = c.post("/api/system/cleanup", headers=a).json()
        assert "freed" in res and res["last_clean"]


def test_health_check_quiet_while_github_is_private():
    assert monitor.check_android_app(local={"versionCode": 3}) == ("Phone app updates", [])
    import monitor as m
    real = m._fetch
    m._fetch = lambda url, timeout=12, method="GET": (404, b"")
    try:
        assert m.check_android_app(problem=None)[1] == []  # no app built since the change: nothing to warn about
        issue = m.check_android_app(problem="GitHub refused")[1][0]
        assert issue["key"] == "android-update" and "GitHub refused" in issue["detail"]
    finally:
        m._fetch = real


def test_backups_keep_a_long_history_in_few_files(tmp_path, monkeypatch):
    monkeypatch.delenv("KEEP_BACKUPS", raising=False)
    folder = tmp_path / "b"
    folder.mkdir()
    day = 86400
    start = time.mktime((2026, 12, 6, 21, 0, 0, 0, 0, -1))
    for i in range(400):  # one backup a day for 400 days
        t = time.localtime(start - i * day)
        (folder / time.strftime("stockbook-%Y-%m-%d_210000.db", t)).write_text("x")
    backup._prune(folder, backup.keep_count())
    left = sorted(f.name for f in folder.glob("stockbook-*.db"))
    assert 25 <= len(left) <= 36
    assert left[-1] == "stockbook-2026-12-06_210000.db" and "stockbook-2026-11-23_210000.db" in left  # last 14 days all there
    assert left[0] < "stockbook-2026-01-01"  # about a year back
    monkeypatch.setenv("KEEP_BACKUPS", "5")
    backup._prune(folder, backup.keep_count())
    assert len(list(folder.glob("stockbook-*.db"))) == 5


def test_backup_photos_take_no_extra_space(tmp_path):
    photos, dst = tmp_path / "photos", tmp_path / "backups" / "photos"
    photos.mkdir()
    (photos / "a.jpg").write_bytes(b"a" * 5000)
    (photos / "b.jpg").write_bytes(b"b" * 5000)
    dst.mkdir(parents=True)
    (dst / "b.jpg").write_bytes(b"b" * 5000)  # an old full copy
    backup._sync_photos(photos, dst, link=True)
    assert os.path.samefile(photos / "a.jpg", dst / "a.jpg") and os.path.samefile(photos / "b.jpg", dst / "b.jpg")
    assert upkeep._photo_backup_extra(photos, dst) == 0
    (photos / "a.jpg").unlink()  # deleted in the app: the backup keeps it for a while
    backup._sync_photos(photos, dst, link=True)
    assert (dst / "a.jpg").exists()
    book = json.loads((dst / ".deleted.json").read_text())
    book["a.jpg"] -= (backup.ORPHAN_DAYS + 1) * 86400
    (dst / ".deleted.json").write_text(json.dumps(book))
    backup._sync_photos(photos, dst, link=True)
    assert not (dst / "a.jpg").exists() and (dst / "b.jpg").exists()
