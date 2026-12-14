"""Full server backup (system_backup.py): every shop + accounts.db (shop list, plans, Master login, feedback),
encrypted, checked, kept with the retention plan, and restorable into a NEW empty folder where the app starts
and every login works again. Nothing here touches a real server: all data is made inside pytest's tmp folders."""
import io
import json
import os
import sqlite3
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app  # noqa: E402
from test_multishop import H, code_of, new_shop  # noqa: E402

import system_backup  # noqa: E402

PW = "correct horse battery"


def _live(tmp_path, monkeypatch):
    """A 'live' test server with two shops, Master, feedback and a plan."""
    live = tmp_path / "live"
    live.mkdir()
    server = make_app(live, monkeypatch)
    sent = []
    monkeypatch.setattr(server.monitor, "send_email", lambda cfg, subject, body: sent.append((cfg["to"], subject, body)))
    return server, sent


def _fill(server, c, sent):
    a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
    with server.open_db() as conn:
        server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com",
                                    "shop_name": "Garg Medicos"})
    assert c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "ravi-pass1"}, headers=a).status_code == 200
    assert c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical"}, headers=a).status_code == 200
    shop = new_shop(c, sent)  # shop 2: Sharma Medical, password secret1
    s = H(shop["token"])
    assert c.post("/api/logs", json={"medicine_name": "Crocin", "quantity": "5", "category": "ethical"}, headers=s).status_code == 200
    assert c.post("/api/feedback", json={"kind": "review", "text": "No more lost slips.", "name": "Raj", "public": True},
                  headers=s).status_code == 200
    assert c.post("/api/master/setup", json={"username": "boss", "password": "pw1234xx"}, headers=a).status_code == 200
    M = {"X-Master-Token": c.post("/api/master/login", json={"username": "boss", "password": "pw1234xx"}).json()["token"]}
    sid = shop["shop"]["id"]
    assert c.put(f"/api/owner/shops/{sid}", json={"action": "plan", "plan": "Plus"}, headers=M).status_code == 200
    return a, s, M, sid


def test_backup_restore_into_empty_folder_and_everything_logs_in(tmp_path, monkeypatch):
    server, sent = _live(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, s, M, sid = _fill(server, c, sent)

        # No password yet: no full backup, and the health check says so
        v = c.get("/api/master/backups", headers=M).json()
        assert v["key"]["set"] is False
        r = c.post("/api/master/backups/now", headers=M)
        assert r.status_code == 400 and "password" in r.json()["detail"]
        names = [n for n, _ in [server.monitor.check_system_backup(False, {})]]
        assert names == ["Full server backup"]
        assert server.monitor.check_system_backup(False, {})[1][0]["key"] == "system-backup-off"

        # Only Master can see or change backups; the Master password is asked again; short passwords refused
        assert c.get("/api/master/backups", headers=a).status_code == 401
        assert c.put("/api/master/backups/password", json={"master_password": "nope", "backup_password": PW},
                     headers=M).status_code == 400
        assert c.put("/api/master/backups/password", json={"master_password": "pw1234xx", "backup_password": "short"},
                     headers=M).status_code == 400
        v = c.put("/api/master/backups/password", json={"master_password": "pw1234xx", "backup_password": PW}, headers=M).json()
        assert v["key"]["set"] is True and len(v["key"]["fingerprint"]) == 12
        key_text = (server.DATA_DIR / "backup-key" / "key.json").read_text()
        assert PW not in key_text  # never the password
        kj = json.loads(key_text)
        # Only the PUBLIC half is on the server: it can lock new backups but can never open one
        assert kj["format"] == 2 and set(kj) >= {"salt", "public"} and "key" not in kj and "private" not in kj

        v = c.post("/api/master/backups/now", headers=M).json()
        st = v["status"]
        assert st["ok"] and st["encrypted"] and st["verified"] and st["shops"] == 2, st
        assert server.monitor.check_system_backup(True, st)[1] == []
        # Every Master action is recorded (never with a password)
        acts = [i["action"] for i in c.get("/api/master/activity", headers=M).json()["items"]]
        assert "Backup password set" in acts and "System backup made" in acts
        assert "Changed a shop's plan or status" in acts
        assert PW not in json.dumps(c.get("/api/master/activity", headers=M).json())

        f = c.get(f"/api/master/backups/file/{st['file']}", headers=M)
        assert f.status_code == 200
        blob = f.content
        assert c.get(f"/api/master/backups/file/{st['file']}", headers=a).status_code == 401
        assert c.get("/api/master/backups/file/..%2Fjwt_secret.txt", headers=M).status_code == 404
        live_dir = server.DATA_DIR

    # The file is encrypted: none of the shop data can be read without the password
    assert blob[:4] == b"SBK2"
    for word in (b"Crocin", b"Dolo", b"Sharma", b"boss", b"SQLite format"):
        assert word not in blob
    with pytest.raises(system_backup.BackupError):
        system_backup.verify(blob, password="wrong password here")
    # A changed byte is caught
    bad = bytearray(blob)
    bad[len(bad) // 2] ^= 1
    with pytest.raises(system_backup.BackupError):
        system_backup.verify(bytes(bad), password=PW)

    # Nothing kept on the server opens it: not key.json, not the JWT secret
    kj = json.loads((live_dir / "backup-key" / "key.json").read_text())
    for guess in (bytes.fromhex(kj["public"]) if len(kj["public"]) == 64 else kj["public"].encode(),
                  (live_dir / "jwt_secret.txt").read_bytes()[:32].ljust(32, b"0")):
        with pytest.raises(system_backup.BackupError):
            system_backup.verify(blob, key=guess)
    m = system_backup.verify(blob, password=PW)
    assert {x["id"] for x in m["shops"]} == {1, sid}
    assert set(m["files"]) == {"accounts.db", "shops/1/stockbook.db", f"shops/{sid}/stockbook.db"}
    assert "masters" in m["files"]["accounts.db"]["schema"] and "feedback" in m["files"]["accounts.db"]["schema"]
    assert "logs" in m["files"]["shops/1/stockbook.db"]["schema"]
    # No server secret is ever inside
    plain = system_backup.decrypt(blob, password=PW)
    with zipfile.ZipFile(io.BytesIO(plain)) as z:
        inside = z.namelist()
    assert not any(n.endswith((".txt", ".env", ".json")) and n != "manifest.json" for n in inside)
    secret = (live_dir / "jwt_secret.txt").read_text().strip().encode()
    assert secret not in plain

    # Never over live data: a folder with anything in it is refused
    with pytest.raises(system_backup.BackupError):
        system_backup.restore(blob, live_dir, PW, lambda i: live_dir / "x.db")

    # Restore into a NEW empty folder, the way manage.py restore-system lays it out
    new = tmp_path / "restored"
    layout = lambda i: (new / "stockbook.db") if i == 1 else new / "shops" / str(i) / "stockbook.db"  # noqa: E731
    system_backup.restore(blob, new, PW, layout)
    assert (new / "accounts.db").exists() and (new / "stockbook.db").exists()
    assert (new / "shops" / str(sid) / "stockbook.db").exists()
    assert not (new / "jwt_secret.txt").exists()

    # Start the app on the restored folder (a new server: new secret, so everyone logs in again)
    server2 = make_app(new, monkeypatch)
    sent2 = []
    monkeypatch.setattr(server2.monitor, "send_email", lambda cfg, subject, body: sent2.append((cfg["to"], subject, body)))
    with TestClient(server2.app) as c:
        assert c.get("/api/health").json()["ok"] is True
        # Shop 1 (an employee whose password was set before the backup)
        r = c.post("/api/auth/login", json={"username": "ravi", "password": "ravi-pass1"})
        assert r.status_code == 200, r.text
        a2 = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        assert [x["medicine_name"] for x in c.get("/api/logs", headers=a2).json()] == ["Dolo 650"]
        # Shop 2 by its email, sees only its own list
        r = c.post("/api/auth/login", json={"username": "sharma@example.com", "password": "secret1"})
        assert r.status_code == 200, r.text
        s2 = H(r.json()["token"])
        names = [x["medicine_name"] for x in c.get("/api/logs", headers=s2).json()]
        assert names == ["Crocin"]
        # Master, the shop list with its plan, and the feedback
        M2 = {"X-Master-Token": c.post("/api/master/login", json={"username": "boss", "password": "pw1234xx"}).json()["token"]}
        shops_list = c.get("/api/owner/shops", headers=M2).json()
        rows = shops_list["shops"] if isinstance(shops_list, dict) else shops_list
        two = next(x for x in rows if x["id"] == sid)
        assert two["plan"] == "Plus" and two["name"] == "Sharma Medical"
        fb = c.get("/api/master/feedback", headers=M2).json()["items"]
        assert [x["text"] for x in fb] == ["No more lost slips."]
        # The backup password is not on the new server (it was never in the backup): set it again there
        assert c.get("/api/master/backups", headers=M2).json()["key"]["set"] is False


def test_daily_command_backs_up_every_shop_and_the_shop_list(tmp_path, monkeypatch):
    """DAT-05 / DAT-02: the nightly `manage.py backup` used to copy only the owner's shop."""
    server, sent = _live(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        _a, _s, M, sid = _fill(server, c, sent)
        c.put("/api/master/backups/password", json={"master_password": "pw1234xx", "backup_password": PW}, headers=M)
    import manage  # noqa: E402 (uses the reloaded server module)
    monkeypatch.setattr(manage, "server", server)
    monkeypatch.setattr(server.backup, "local_dir", lambda: server.DATA_DIR / "backups")
    assert manage.cmd_backup() == 0
    d = server.DATA_DIR
    assert list((d / "backups").glob("stockbook-*.db"))
    assert list((server.shops.folder(sid) / "backups").glob("stockbook-*.db"))
    acc = list((d / "backups-accounts").glob("stockbook-*.db"))
    assert acc and sqlite3.connect(str(acc[0])).execute("SELECT COUNT(*) FROM shops").fetchone()[0] == 2
    st = system_backup.read_status(d)
    assert st["ok"] and st["shops"] == 2
    assert (d / "system-backups" / (st["file"] + ".sha256")).read_text().startswith(st["sha256"])


def test_retention_failure_status_and_offsite(tmp_path, monkeypatch):
    d = tmp_path
    folder = d / system_backup.FOLDER
    folder.mkdir()
    for day in range(1, 41):  # 40 daily files: keep the newest 14 + weekly ones
        (folder / f"stockbook-system-2026-10-{day:02d}_020000.sbk" if day <= 31 else
         folder / f"stockbook-system-2026-11-{day - 31:02d}_020000.sbk").write_bytes(b"x")
    system_backup.prune(folder)
    left = sorted(p.name for p in folder.glob("*.sbk"))
    assert 14 < len(left) < 40 and left[-1] == "stockbook-system-2026-11-09_020000.sbk"

    # A failure is recorded (and kept with the time of the last good one)
    acc = d / "accounts.db"
    sqlite3.connect(str(acc)).execute("CREATE TABLE t (x)").connection.commit()
    st = system_backup.make(d, acc, [], "test")
    assert st["ok"] is False and "password" in st["error"]
    system_backup.set_password(d, PW)
    ok = system_backup.make(d, acc, [], "test")
    assert ok["ok"] is True
    bad = system_backup.make(d, d / "missing.db", [], "test")
    assert bad["ok"] is False and bad["last_ok_at"] == ok["last_ok_at"]
    name, issues = __import__("monitor").check_system_backup(True, bad, now=__import__("time").time() + 40 * 3600)
    assert issues and issues[0]["key"] == "system-backup-stale"
    assert os.stat(system_backup.key_file(d)).st_mode & 0o077 == 0 or os.name == "nt"


def test_offsite_copy_goes_only_to_the_platform_folder(tmp_path, monkeypatch):
    """B. The full server backup is copied only to SYSTEM_BACKUP_COPY_DIR (a place StockBook controls),
    never to any shop's Gmail, and never into the data folder."""
    server, sent = _live(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        _a, _s, M, sid = _fill(server, c, sent)
        # A shop's own Gmail backup settings must not pull in the full server backup
        with server.open_db() as conn:
            server._put_settings(conn, {"gmail_user": "shop1@example.com", "gmail_backup": "1"})
        c.put("/api/master/backups/password", json={"master_password": "pw1234xx", "backup_password": PW}, headers=M)
        monkeypatch.delenv("SYSTEM_BACKUP_COPY_DIR", raising=False)
        st = c.post("/api/master/backups/now", headers=M).json()["status"]
        assert st["ok"] and st.get("offsite", "") == "" and not st.get("offsite_error")
        assert c.get("/api/master/backups", headers=M).json()["offsite_set"] is False
        # Inside the data folder: refused
        inside = server.DATA_DIR / "copies"
        inside.mkdir()
        monkeypatch.setenv("SYSTEM_BACKUP_COPY_DIR", str(inside))
        st = c.post("/api/master/backups/now", headers=M).json()["status"]
        assert st["ok"] and "outside" in st["offsite_error"] and not list(inside.iterdir())
        # Not mounted: reported, backup itself still good
        monkeypatch.setenv("SYSTEM_BACKUP_COPY_DIR", str(tmp_path / "not-mounted"))
        st = c.post("/api/master/backups/now", headers=M).json()["status"]
        assert st["ok"] and "not there" in st["offsite_error"]
        # The right place: an exact copy plus its checksum
        dest = tmp_path / "platform-copy"
        dest.mkdir()
        monkeypatch.setenv("SYSTEM_BACKUP_COPY_DIR", str(dest))
        st = c.post("/api/master/backups/now", headers=M).json()["status"]
        assert st["ok"] and st["offsite"] == "copy-dir" and not st["offsite_error"]
        assert c.get("/api/master/backups", headers=M).json()["offsite_set"] is True
        src = server.DATA_DIR / "system-backups" / st["file"]
        assert (dest / st["file"]).read_bytes() == src.read_bytes()
        assert (dest / (st["file"] + ".sha256")).exists()
        assert not list(dest.glob("*.part"))
    # No e-mail ever carried a backup file
    assert not any(".sbk" in body for _to, _subj, body in sent)
