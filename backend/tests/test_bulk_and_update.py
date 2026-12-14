"""Medicine database: counts and filters, select-all bulk delete with undo, bulk supplier;
and the Settings 'Update Stockbook' endpoints."""
import sys
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def add(c, a, name, supplier_id=None):
    return c.post("/api/medicines", json={"name": name, "company": "", "default_supplier_id": supplier_id}, headers=a).json()


def test_filters_bulk_delete_undo_and_bulk_supplier(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        sup = c.post("/api/suppliers", json={"name": "KESHO RAM"}, headers=a).json()
        for i in range(12):
            add(c, a, f"OLD ITEM {i:02d}")
        dolo = add(c, a, "DOLO 650", sup["id"])
        add(c, a, "PAN 40", sup["id"])

        assert c.get("/api/medicines/counts", headers=e).status_code == 403
        assert c.get("/api/medicines/counts", headers=a).json() == {"total": 14, "unassigned": 12, "assigned": 2}
        r = c.get("/api/medicines", params={"limit": 5}, headers=a)
        assert r.headers["X-Total-Count"] == "14" and len(r.json()) == 5
        r = c.get("/api/medicines", params={"limit": 5, "offset": 10}, headers=a)
        assert len(r.json()) == 4
        assigned = c.get("/api/medicines", params={"show": "assigned"}, headers=a).json()
        assert [m["name"] for m in assigned] == ["DOLO 650", "PAN 40"]

        # Select all matching "#OLD" -> delete -> undo
        assert c.post("/api/medicines/bulk-delete", json={"all_matching": True, "q": "OLD ITEM"}, headers=e).status_code == 403
        r = c.post("/api/medicines/bulk-delete", json={"all_matching": True, "q": "OLD ITEM"}, headers=a).json()
        assert r["deleted"] == 12
        assert c.get("/api/medicines/counts", headers=a).json()["total"] == 2
        assert c.post("/api/medicines/undo-delete", json={"undo_token": r["undo_token"]}, headers=a).json() == {"restored": 12}
        assert c.get("/api/medicines/counts", headers=a).json()["total"] == 14
        assert c.post("/api/medicines/undo-delete", json={"undo_token": r["undo_token"]}, headers=a).status_code == 404

        # Picked rows only (Ctrl/Shift selection); supplier links go too
        r = c.post("/api/medicines/bulk-delete", json={"ids": [dolo["id"]]}, headers=a).json()
        assert r["deleted"] == 1
        c.post("/api/medicines/undo-delete", json={"undo_token": r["undo_token"]}, headers=a)
        meds = {m["name"]: m for m in c.get("/api/medicines", params={"limit": 50}, headers=a).json()}
        assert meds["DOLO 650"]["default_supplier_name"] == "KESHO RAM"

        # Give all unassigned items a supplier at once
        r = c.post("/api/medicines/bulk-supplier", json={"all_matching": True, "show": "unassigned", "supplier_id": sup["id"]}, headers=a)
        assert r.json()["updated"] == 12
        assert c.get("/api/medicines/counts", headers=a).json()["unassigned"] == 0
        assert c.post("/api/medicines/bulk-supplier", json={"ids": [dolo["id"]], "supplier_id": "nope"}, headers=a).status_code == 404


def test_update_from_settings(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import updater

    # A fake "GitHub" repo and a server checkout of it
    origin = tmp_path / "origin"
    subprocess.run(["git", "init", "-q", "-b", "main", str(origin)], check=True)
    (origin / "backend").mkdir()
    (origin / "backend" / "requirements.txt").write_text("")
    (origin / "v.txt").write_text("1")
    git = ["git", "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(origin)]
    subprocess.run(git + ["add", "-A"], check=True)
    subprocess.run(git + ["commit", "-qm", "first"], check=True)
    subprocess.run(git + ["branch", "release/stable"], check=True)  # servers follow the released version
    app_dir = tmp_path / "app"
    subprocess.run(["git", "clone", "-q", str(origin), str(app_dir)], check=True)
    monkeypatch.setattr(updater, "APP_DIR", app_dir)
    monkeypatch.setattr(updater, "BACKEND_DIR", app_dir / "backend")
    monkeypatch.setattr(updater, "preflight", lambda ref: None)  # the test-start is tested in test_release_channels

    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        ev = c.get("/api/system/version", headers=e).json()  # employees see only the basics
        assert "commit" in ev and "subject" not in ev and "reason" not in ev
        monkeypatch.delenv("INVOCATION_ID", raising=False)
        monkeypatch.delenv("STOCKBOOK_SELF_UPDATE", raising=False)
        v = c.get("/api/system/version", headers=a).json()
        assert v["can_update"] is False and v["subject"] == "first"
        assert c.post("/api/system/update", headers=a).status_code == 400  # not under systemd

        monkeypatch.setenv("STOCKBOOK_SELF_UPDATE", "1")
        # Employee: refused while there is nothing new (no restart for nothing)
        r = c.post("/api/system/update", headers=e)
        assert r.status_code == 400 and "newest" in r.json()["detail"]
        (origin / "v.txt").write_text("2")
        subprocess.run(git + ["commit", "-qam", "second"], check=True)
        v = c.get("/api/system/version", params={"check": True}, headers=a).json()
        assert not v["update_available"]  # on main only: not released yet
        subprocess.run(git + ["branch", "-f", "release/stable", "main"], check=True)  # the owner releases it
        v = c.get("/api/system/version", params={"check": True}, headers=a).json()
        assert v["can_update"] and v["update_available"]

        backups = []
        assert updater.start(lambda: backups.append(1), exit_after=False) is None
        for _ in range(200):
            if not updater.status["running"]:
                break
            import time
            time.sleep(0.05)
        assert updater.status["error"] == "", updater.status
        assert backups == [1] and (app_dir / "v.txt").read_text() == "2"
        v = c.get("/api/system/version", params={"check": True}, headers=a).json()
        assert v["subject"] == "second" and not v["update_available"]
