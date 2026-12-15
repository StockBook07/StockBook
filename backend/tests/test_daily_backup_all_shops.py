"""Emergency fix (DAT-02 / DAT-05): the nightly `manage.py backup` used to copy only the owner's shop.
Now it copies every shop into that shop's own folder and makes a checked copy of the shop list (accounts.db),
and those copies together can be put back into a NEW empty folder where every shop logs in again.
Nothing here touches a real server: all data is made inside pytest's tmp folders."""
import shutil
import sqlite3
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app  # noqa: E402
from test_multishop import H, new_shop  # noqa: E402


def _live(tmp_path, monkeypatch):
    live = tmp_path / "live"
    live.mkdir()
    server = make_app(live, monkeypatch)
    sent = []
    monkeypatch.setattr(server.monitor, "send_email", lambda cfg, subject, body: sent.append((cfg["to"], subject, body)))
    # the owner's shop keeps its daily copies in backend/backups: send them to the test folder instead
    monkeypatch.setattr(server.backup, "local_dir", lambda: live / "backups")
    return server, sent


def _fill(server, c, sent):
    a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
    with server.open_db() as conn:
        server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com",
                                    "shop_name": "Garg Medicos"})
    assert c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "ravi-pass1"}, headers=a).status_code == 200
    assert c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical"}, headers=a).status_code == 200
    two = new_shop(c, sent)  # Sharma Medical, password secret1
    assert c.post("/api/logs", json={"medicine_name": "Crocin", "quantity": "5", "category": "ethical"},
                  headers=H(two["token"])).status_code == 200
    three = new_shop(c, sent, name="City Pharmacy", mobile="91234 56789", email="city@example.com", password="secret3")
    assert c.post("/api/logs", json={"medicine_name": "Pan 40", "quantity": "1", "category": "ethical"},
                  headers=H(three["token"])).status_code == 200
    assert c.post("/api/master/setup", json={"username": "boss", "password": "pw1234xx"}, headers=a).status_code == 200
    return two["shop"]["id"], three["shop"]["id"]


def _newest(folder: Path) -> Path:
    files = sorted(folder.glob("stockbook-*.db"))
    assert files, f"no backup in {folder}"
    return files[-1]


def test_nightly_backup_covers_every_shop_and_the_shop_list_and_restores(tmp_path, monkeypatch):
    server, sent = _live(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        s2, s3 = _fill(server, c, sent)

    import manage  # noqa: E402
    monkeypatch.setattr(manage, "server", server)
    assert manage.cmd_backup() == 0

    d = server.DATA_DIR
    main_copy = _newest(d / "backups")
    shop_copies = {sid: _newest(server.shops.folder(sid) / "backups") for sid in (s2, s3)}
    acc_copy = _newest(d / "backups-accounts")
    con = sqlite3.connect(str(acc_copy))
    assert con.execute("SELECT count(*) FROM shops").fetchone()[0] == 3
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    con.close()
    # each shop's copy holds only that shop's data
    names = {sid: {r[0] for r in sqlite3.connect(str(p)).execute("SELECT medicine_name FROM logs")} for sid, p in shop_copies.items()}
    assert names == {s2: {"Crocin"}, s3: {"Pan 40"}}
    assert {r[0] for r in sqlite3.connect(str(main_copy)).execute("SELECT medicine_name FROM logs")} == {"Dolo 650"}

    # Before an update (_backup_all) the shop list is copied too
    before = len(list((d / "backups-accounts").glob("stockbook-*.db")))
    import time
    time.sleep(1.1)  # file names carry the second
    server._backup_all()
    assert len(list((d / "backups-accounts").glob("stockbook-*.db"))) == before + 1

    # Put the copies into a NEW empty folder (never the live one) and start the app there
    new = tmp_path / "restored"
    (new / "shops").mkdir(parents=True)
    shutil.copy2(main_copy, new / "stockbook.db")
    shutil.copy2(acc_copy, new / "accounts.db")
    for sid, p in shop_copies.items():
        (new / "shops" / str(sid)).mkdir()
        shutil.copy2(p, new / "shops" / str(sid) / "stockbook.db")
    restored = make_app(new, monkeypatch)
    with TestClient(restored.app) as c:
        a = c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"})
        assert a.status_code == 200 and a.json()["shop"]["id"] == 1
        assert [l["medicine_name"] for l in c.get("/api/logs", headers=H(a.json()["token"])).json()] == ["Dolo 650"]
        assert c.post("/api/auth/login", json={"username": "ravi", "password": "ravi-pass1"}).status_code == 200
        two = c.post("/api/auth/login", json={"username": "sharma@example.com", "password": "secret1"})
        assert two.status_code == 200 and two.json()["shop"]["id"] == s2
        assert [l["medicine_name"] for l in c.get("/api/logs", headers=H(two.json()["token"])).json()] == ["Crocin"]
        three = c.post("/api/auth/login", json={"username": "city@example.com", "password": "secret3"})
        assert three.status_code == 200 and three.json()["shop"]["id"] == s3
        assert [l["medicine_name"] for l in c.get("/api/logs", headers=H(three.json()["token"])).json()] == ["Pan 40"]
        assert c.post("/api/master/login", json={"username": "boss", "password": "pw1234xx"}).status_code == 200


def test_one_shop_failing_does_not_stop_the_others(tmp_path, monkeypatch):
    server, sent = _live(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        s2, s3 = _fill(server, c, sent)
    import manage  # noqa: E402
    monkeypatch.setattr(manage, "server", server)
    real = server._backup_shop

    def flaky():
        if server.shops.current() == s2:
            raise OSError("disk problem")
        return real()
    monkeypatch.setattr(server, "_backup_shop", flaky)
    assert manage.cmd_backup() == 3  # the timer shows it as failed
    assert _newest(server.shops.folder(s3) / "backups")
    assert _newest(server.DATA_DIR / "backups-accounts")
