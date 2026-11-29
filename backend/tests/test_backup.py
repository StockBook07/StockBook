"""Backups go to this computer and, if set, also to a USB drive / second disk."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins, PNG  # noqa: E402


def test_backup_to_usb_and_status(tmp_path, monkeypatch):
    usb = tmp_path / "usb" / "StockbookBackups"
    local = tmp_path / "local-backups"
    server = make_app(tmp_path / "data", monkeypatch)
    import backup
    monkeypatch.setattr(backup, "local_dir", lambda: local)
    monkeypatch.setenv("BACKUP_DIR", str(usb))
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        log = c.post("/api/logs", json={"medicine_name": "X", "quantity": "1", "category": "generic"}, headers=e).json()
        c.post(f"/api/logs/{log['id']}/photo", files={"file": ("a.png", PNG, "image/png")}, headers=e)

        assert c.post("/api/backup/now", headers=e).status_code == 403
        st = c.post("/api/backup/now", headers=a).json()
        assert st["extra_ok"] is True and st["extra_dir"] == str(usb)
        assert len(list(local.glob("stockbook-*.db"))) == 1 and len(list(usb.glob("stockbook-*.db"))) == 1
        assert len(list((usb / "photos").iterdir())) == 1  # photos copied to the USB too
        status = c.get("/api/backup/status", headers=a).json()
        assert status["file"] == st["file"] and status["extra_dir_setting"] == str(usb)

        # USB drive unplugged: local backup still made, problem reported
        monkeypatch.setattr(backup, "_drive_missing", lambda p: True)
        st2 = c.post("/api/backup/now", headers=a).json()
        assert st2["extra_ok"] is False and "not found" in st2["extra_error"]
        assert len(list(local.glob("stockbook-*.db"))) >= 1
        assert c.get("/api/backup/status", headers=a).json()["extra_ok"] is False


def test_set_backup_dir_writes_env(tmp_path, monkeypatch):
    import backup
    env = tmp_path / ".env"
    env.write_text("# Stockbook settings\n# BACKUP_DIR=E:\\StockbookBackups\nKEEP_BACKUPS=60\n")
    backup.set_env_value(env, "BACKUP_DIR", "F:\\StockbookBackups")
    text = env.read_text()
    assert "BACKUP_DIR=F:\\StockbookBackups" in text and "# BACKUP_DIR" not in text and "KEEP_BACKUPS=60" in text
    backup.set_env_value(env, "BACKUP_DIR", "G:\\B")
    assert env.read_text().count("BACKUP_DIR=") == 1
    # Drive-letter shortcuts
    assert str(backup.normalize_backup_dir("e")).replace("/", "\\").startswith("e:\\StockbookBackups")
    assert str(backup.normalize_backup_dir("E:")).replace("/", "\\") == "E:\\StockbookBackups"
    assert str(backup.normalize_backup_dir("E:\\")).replace("/", "\\") == "E:\\StockbookBackups"
