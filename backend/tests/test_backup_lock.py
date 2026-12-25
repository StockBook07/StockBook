"""Batch 4: the shop's backup password locks the Gmail backup and the downloaded full backup (AES-256-GCM, key
from the password with scrypt). Wrong password or a changed file never opens; the file opens on another
computer with only the password (server lost); one shop's backup never opens with another shop's password;
the password is never kept or shown; setting it needs the owner's own password and is a security record."""
import io
import subprocess
import sys
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_multishop import H, new_shop, setup  # noqa: E402

import backup_lock  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]


def _login(c):
    return H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])


def test_lock_and_unlock_plain():
    salt = backup_lock.new_salt()
    blob = backup_lock.lock(b"hello data", backup_lock.key_of("good-pass-1", salt), salt)
    assert backup_lock.is_locked(blob) and b"hello data" not in blob
    assert backup_lock.unlock(blob, "good-pass-1") == b"hello data"
    assert backup_lock.unlock(blob, "wrong-pass-1") is None
    bad = bytearray(blob)
    bad[-1] ^= 1
    assert backup_lock.unlock(bytes(bad), "good-pass-1") is None  # a changed file does not open
    bad = bytearray(blob)
    bad[3] ^= 1
    assert backup_lock.unlock(bytes(bad), "good-pass-1") is None  # nor a changed header
    # Two locks of the same data differ (fresh nonce)
    assert backup_lock.lock(b"x", backup_lock.key_of("p" * 8, salt), salt) != backup_lock.lock(b"x", backup_lock.key_of("p" * 8, salt), salt)


def test_download_is_locked_and_restores_only_with_the_password(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = _login(c)
        c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical"}, headers=a)
        assert c.get("/api/backup/lock", headers=a).json()["set"] is False
        # Plain until a password is set (nothing silently changes for shops that have none)
        r = c.get("/api/backup/download", headers=a)
        assert r.content[:2] == b"PK" and r.headers["x-stockbook-locked"] == "0"
        # Setting it: own password needed, not the login password, at least 8
        assert c.put("/api/backup/lock", json={"admin_password": "nope", "password": "shop-backup-9"}, headers=a).status_code == 403
        assert c.put("/api/backup/lock", json={"admin_password": "pw1234", "password": "short"}, headers=a).status_code == 400
        assert c.put("/api/backup/lock", json={"admin_password": "pw1234", "password": "pw1234"}, headers=a).status_code == 400
        assert c.put("/api/backup/lock", json={"admin_password": "pw1234", "password": "shop-backup-9"}, headers=a).status_code == 200
        st = c.get("/api/backup/lock", headers=a).json()
        assert st["set"] is True and "shop-backup-9" not in str(st)
        # The password itself is never kept; only the sealed key
        with server.open_db() as conn:
            stored = " ".join(r[0] for r in conn.execute("SELECT value FROM settings"))
        assert "shop-backup-9" not in stored
        r = c.get("/api/backup/download", headers=a)
        assert r.headers["x-stockbook-locked"] == "1" and ".sblock" in r.headers["content-disposition"]
        blob = r.content
        assert backup_lock.is_locked(blob) and b"Dolo 650" not in blob
        inside = backup_lock.unlock(blob, "shop-backup-9")
        assert zipfile.ZipFile(io.BytesIO(inside)).read("stockbook.db")
        # Restore: no password / wrong password refused, data untouched; right password restores
        c.post("/api/logs", json={"medicine_name": "Added later", "quantity": "1", "category": "ethical"}, headers=a)
        f = {"file": ("b.zip.sblock", blob, "application/octet-stream")}
        assert c.post("/api/backup/restore", files=f, headers=a).status_code == 400
        assert c.post("/api/backup/restore", files=f, data={"password": "wrong-pass-0"}, headers=a).status_code == 400
        assert "Added later" in c.get("/api/logs", headers=a).text
        assert c.post("/api/backup/restore", files=f, data={"password": "shop-backup-9"}, headers=a).status_code == 200
        a = _login(c)
        names = c.get("/api/logs", headers=a).text
        assert "Dolo 650" in names and "Added later" not in names
        acts = c.get("/api/activity", headers=a).text
        assert "Set the backup password" in acts or "Restored a backup" in acts
        assert "shop-backup-9" not in acts


def test_staff_cannot_set_or_remove_it(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = _login(c)
        c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "ravi-pass-1", "must_change": False}, headers=a)
        s = H(c.post("/api/auth/login", json={"username": "ravi", "password": "ravi-pass-1"}).json()["token"])
        c.cookies.clear()
        assert c.get("/api/backup/lock", headers=s).status_code == 403
        assert c.put("/api/backup/lock", json={"admin_password": "ravi-pass-1", "password": "shop-backup-9"}, headers=s).status_code == 403
        assert c.post("/api/backup/lock/remove", json={"admin_password": "ravi-pass-1"}, headers=s).status_code == 403


def test_gmail_backup_is_locked_and_each_shop_uses_its_own_password(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    got = []
    monkeypatch.setattr(server.gmail_backup, "upload", lambda user, pw, data, name, body: got.append((data, name, body)) or {})
    with TestClient(server.app) as c:
        a = _login(c)
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com",
                                        "gbackup_user": "one@gmail.com", "gbackup_password": "abcdabcdabcdabcd"})
        two = new_shop(c, sent)
        c.cookies.clear()
        s2 = H(two["token"])
        assert c.put("/api/backup/lock", json={"admin_password": "pw1234", "password": "shop-one-pass"}, headers=a).status_code == 200
        c.cookies.clear()
        assert c.put("/api/backup/lock", json={"admin_password": "secret1", "password": "shop-two-pass"}, headers=s2).status_code == 200
        c.cookies.clear()
        server.run_gmail_backup()  # shop 1
        with server.shops.use(two["shop"]["id"]):
            with server.open_db() as conn:
                server._put_settings(conn, {"gbackup_user": "two@gmail.com", "gbackup_password": "efghefghefghefgh"})
            server.run_gmail_backup()
        (b1, n1, body1), (b2, n2, _) = got
        assert n1.endswith(".sblock") and "backup password" in body1
        assert backup_lock.unlock(b1, "shop-one-pass") and backup_lock.unlock(b2, "shop-two-pass")
        assert backup_lock.unlock(b1, "shop-two-pass") is None and backup_lock.unlock(b2, "shop-one-pass") is None
        g = c.get("/api/gbackup", headers=a).json()
        assert g["locked"] is True and g["last_locked"] is True


def test_opens_without_the_server(tmp_path):
    """Server lost: the file opens on any computer with only the backup password (backup_lock.py alone)."""
    salt = backup_lock.new_salt()
    f = tmp_path / "stockbook-backup.zip.sblock"
    f.write_bytes(backup_lock.lock(b"PK-the-backup", backup_lock.key_of("remember-me-1", salt), salt))
    code = ("import sys,getpass; pw=sys.argv[2]; getpass.getpass=lambda p='': pw; sys.argv=sys.argv[:2]; "
            "import runpy; runpy.run_path(%r, run_name='__main__')" % str(BACKEND / "backup_lock.py"))
    out = subprocess.run([sys.executable, "-I", "-c", code, str(f), "remember-me-1"], capture_output=True, text=True, cwd=tmp_path)
    assert out.returncode == 0, out.stderr
    assert (tmp_path / "stockbook-backup.zip").read_bytes() == b"PK-the-backup"
    out = subprocess.run([sys.executable, "-I", "-c", code, str(f), "wrong-pass-1"], capture_output=True, text=True, cwd=tmp_path)
    assert out.returncode == 2


def test_moved_to_a_new_server_asks_to_set_the_password_again(tmp_path, monkeypatch):
    """B4-11: after a restore onto a server with another secret file, the saved key can't be opened. Backups
    must not go out unlocked: the download and Gmail backup stop, and Settings and Master's checklist say to set
    the password again."""
    server, sent = setup(tmp_path, monkeypatch)
    import secretbox
    with TestClient(server.app) as c:
        a = _login(c)
        assert c.put("/api/backup/lock", json={"admin_password": "pw1234", "password": "shop-backup-9"}, headers=a).status_code == 200
        st = c.get("/api/backup/lock", headers=a).json()
        assert st["set"] is True and st["broken"] is False
        old = secretbox._master
        monkeypatch.setattr(secretbox, "_master", old + "-another-server")  # the new server's own secret file
        st = c.get("/api/backup/lock", headers=a).json()
        assert st["set"] is False and st["broken"] is True
        items = server._security_checks(1, [])
        bad = [x for x in items if "must be set again" in x["text"]]
        assert bad and bad[0]["ok"] is False
        # Never a fall-back to an unlocked file: the download and the Gmail backup stop with a clear message
        r = c.get("/api/backup/download", headers=a)
        assert r.status_code == 409 and "set again" in r.json()["detail"]
        got = []
        monkeypatch.setattr(server.gmail_backup, "upload", lambda *x: got.append(x) or {})
        with server.open_db() as conn:
            server._put_settings(conn, {"gbackup_user": "one@gmail.com", "gbackup_password": "abcdabcdabcdabcd"})
        try:
            server.run_gmail_backup()
            raise AssertionError("an unlocked Gmail backup was sent")
        except server.BackupLockBroken:
            pass
        assert got == []
        assert "set again" in (c.get("/api/gbackup", headers=a).json()["error"] or "")
        # Setting it again fixes it
        monkeypatch.setattr(secretbox, "_master", old + "-another-server")
        assert c.put("/api/backup/lock", json={"admin_password": "pw1234", "password": "shop-backup-10"}, headers=a).status_code == 200
        st = c.get("/api/backup/lock", headers=a).json()
        assert st["set"] is True and st["broken"] is False
        assert not [x for x in server._security_checks(1, []) if "must be set again" in x["text"]]
