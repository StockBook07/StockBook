"""Batch 4: backups made before a shop had a backup password (plain .zip, as every backup made by the live
version up to PR #146) still restore after the password is set, without asking for it; a wrong password
given with a plain backup does not matter; a locked backup still needs the right one. Restoring any backup
keeps the backup password that is set now, so later backups do not quietly go out unlocked."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_multishop import H, setup  # noqa: E402

import backup_lock  # noqa: E402


def _login(c):
    return H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])


def test_old_plain_backup_restores_after_password_is_set(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = _login(c)
        for i in range(20):
            c.post("/api/logs", json={"medicine_name": f"Old entry {i}", "quantity": "1", "category": "ethical"}, headers=a)
        plain = c.get("/api/backup/download", headers=a).content
        assert plain[:2] == b"PK" and not backup_lock.is_locked(plain)
        assert c.put("/api/backup/lock", json={"admin_password": "pw1234", "password": "new-backup-pw1"}, headers=a).status_code == 200
        c.post("/api/logs", json={"medicine_name": "After the password", "quantity": "1", "category": "ethical"}, headers=a)
        locked = c.get("/api/backup/download", headers=a).content
        assert backup_lock.is_locked(locked)
        # The old plain backup restores with no password
        r = c.post("/api/backup/restore", files={"file": ("old.zip", plain, "application/zip")}, headers=a)
        assert r.status_code == 200, r.text
        a = _login(c)
        t = c.get("/api/logs", headers=a).text
        assert "Old entry 19" in t and "After the password" not in t
        # ...and the backup password set now stays set (next backups stay locked)
        assert c.get("/api/backup/lock", headers=a).json()["set"] is True
        assert backup_lock.unlock(c.get("/api/backup/download", headers=a).content, "new-backup-pw1")
        # The locked one still needs the right password, and restores with it
        f = {"file": ("new.zip.sblock", locked, "application/octet-stream")}
        assert c.post("/api/backup/restore", files=f, data={"password": "wrong-pw-000"}, headers=a).status_code == 400
        assert c.post("/api/backup/restore", files=f, data={"password": "new-backup-pw1"}, headers=a).status_code == 200
        a = _login(c)
        assert "After the password" in c.get("/api/logs", headers=a).text
