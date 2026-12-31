"""Batch 4.3b: versions for the shops-and-logins file, the report on broken links, and a busy database."""
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_check  # noqa: E402
import migrations  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from test_multishop import H, new_shop, setup  # noqa: E402

ENTRY = {"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical"}


def _login(c):
    return H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])


def _dump(path):
    c = sqlite3.connect(path)
    try:
        return list(c.iterdump())
    finally:
        c.close()


# ---------- accounts.db ----------
def test_shops_and_logins_get_a_history_once(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "smtp_user": "x", "smtp_password": "y", "alert_email": "o@example.com"})
        new_shop(c, sent)
    with server.shops.accounts() as c:  # as the version before this one leaves it
        c.execute("DROP TABLE schema_migrations")
        c.execute("PRAGMA user_version = 0")
    before = _dump(server.shops.BASE / "accounts.db")
    server._update_accounts()
    with server.shops.accounts() as c:
        assert migrations.applied(c) == {1: "baseline"} and c.execute("PRAGMA user_version").fetchone()[0] == 1
        c.execute("UPDATE schema_migrations SET app_build = 'first'")
    server._update_accounts()
    after = [x for x in _dump(server.shops.BASE / "accounts.db") if "schema_migrations" not in x]
    assert after == before  # no shop, login or session touched
    with server.shops.accounts() as c:
        assert [r[0] for r in c.execute("SELECT app_build FROM schema_migrations")] == ["first"]
    with TestClient(server.app) as c:
        assert c.get("/api/auth/me", headers=_login(c)).status_code == 200


def test_damaged_logins_file_is_left_alone_and_reported(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app):
        pass
    c = sqlite3.connect(server.shops.BASE / "accounts.db")
    c.execute("DROP TABLE schema_migrations")
    c.execute("PRAGMA writable_schema = ON")
    c.execute("UPDATE sqlite_master SET sql = 'CREATE INDEX idx_logins_user ON logins(user_id, shop_id)' WHERE name = 'idx_logins_user'")
    c.execute("PRAGMA writable_schema = OFF")
    c.commit()
    c.close()
    with TestClient(server.app) as c:
        a = _login(c)  # people still get in
        assert c.post("/api/logs", json=dict(ENTRY, client_id="one"), headers=a).status_code == 200
        with server.shops.accounts() as conn:
            assert migrations.applied(conn) == {}
        found = [i for i in server.run_monitor(heavy=True, send=False)["issues"] if i["key"] == "db-not-updated"]
        assert len(found) == 1 and "Shops and logins" in str(found[0])
        with server.shops.accounts() as conn:
            conn.execute("REINDEX")
        server._update_accounts()
        assert not [i for i in server.run_monitor(heavy=True, send=False)["issues"] if i["key"] == "db-not-updated"]


# ---------- The report ----------
def test_report_finds_broken_links_and_changes_nothing(tmp_path, monkeypatch, capsys):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = _login(c)
        assert c.post("/api/logs", json=dict(ENTRY, client_id="one"), headers=a).status_code == 200
    capsys.readouterr()
    assert data_check.main(server.DATA_DIR) == 0
    assert "broken links: none" in capsys.readouterr().out
    with server.open_db() as conn:
        conn.execute("INSERT INTO log_suppliers (log_id, supplier_id) VALUES ('gone', 'nobody')")
        conn.execute("UPDATE logs SET medicine_id = 'deleted-one', photo = 'lost.jpg'")
        conn.execute("INSERT INTO suppliers (id, name) VALUES (NULL, 'Secret Pharma')")
    before = _dump(server.DB_PATH), server.DB_PATH.read_bytes()
    assert data_check.main(server.DATA_DIR) == 4
    out = capsys.readouterr().out
    assert "log_suppliers.log_id -> logs: 1" in out and "log_suppliers.supplier_id -> suppliers: 1" in out
    assert "logs.medicine_id -> medicines: 1" in out.split("(normal)")[1]
    assert "records without an id: suppliers: 1" in out and "photo file is missing: 1" in out
    assert "Dolo" not in out and "Secret" not in out and "papa" not in out  # numbers only
    assert (_dump(server.DB_PATH), server.DB_PATH.read_bytes()) == before
    conn = data_check.open_read_only(server.DB_PATH)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM logs")
    conn.close()
    assert data_check.main(server.DATA_DIR, str(tmp_path / "missing.db")) == 2


def test_every_link_in_the_report_exists(tmp_path, monkeypatch):
    """A renamed table or column must not quietly drop out of the report, and a new "..._id" column must be thought about."""
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app):
        pass
    not_links = {("undo_rows", "rid"), ("logs", "client_id"), ("returns", "list_id"), ("return_qr_lists", "list_id"),
                 ("return_pool", "added_by_id"), ("credit_entries", "by_id"), ("return_links", "list_id")}
    with server.open_db() as conn:
        have = {(t, x) for t in data_check._tables(conn) for x in migrations.columns(conn, t)}
    known = {(k.table, k.column) for k in data_check.SHOP_LINKS}
    assert known <= have
    assert {(t, x) for t, x in have if x.endswith("_id")} - known - not_links == set()


# ---------- Many people at once ----------
def _hold(server, seconds):
    ready = threading.Event()

    def job():
        k = server.connect()
        k.execute("BEGIN IMMEDIATE")
        ready.set()
        time.sleep(seconds)
        k.rollback()
        k.close()
    t = threading.Thread(target=job)
    t.start()
    ready.wait()
    return t


def _impatient(server, monkeypatch):
    real = server.connect

    def connect():
        k = real()
        k.execute("PRAGMA busy_timeout = 100")
        return k
    monkeypatch.setattr(server, "connect", connect)


def test_busy_database_says_try_again_and_saves_nothing(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = _login(c)
        _impatient(server, monkeypatch)
        t = _hold(server, 0.6)
        r = c.post("/api/logs", json=dict(ENTRY, client_id="busy-1"), headers=a)
        t.join()
        assert r.status_code == 503 and "busy" in r.json()["detail"] and r.headers["retry-after"]
        assert c.post("/api/logs", json=dict(ENTRY, client_id="busy-1"), headers=a).status_code == 200  # sent again
        with server.open_db() as conn:
            assert conn.execute("SELECT COUNT(*) FROM logs").fetchone()[0] == 1


def test_busy_after_a_part_was_saved_is_not_repeated_by_itself(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)

    @server.app.post("/api/test-two-saves")
    def two():
        with server.open_db() as conn:
            server._put_settings(conn, {"x": "1"})
        raise sqlite3.OperationalError("database is locked")

    @server.app.post("/api/test-other-error")
    def other():
        raise sqlite3.OperationalError("no such table: x")
    server.app.router.routes.insert(0, server.app.router.routes.pop())
    server.app.router.routes.insert(0, server.app.router.routes.pop())
    with TestClient(server.app, raise_server_exceptions=False) as c:
        assert c.post("/api/test-two-saves").status_code == 500
        assert c.post("/api/test-other-error").status_code == 500


def test_many_people_save_at_the_same_moment(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = _login(c)
        got = []

        def person(i):
            for j in range(5):
                got.append(c.post("/api/logs", json=dict(ENTRY, medicine_name=f"Med {i} {j}", client_id=f"p{i}-{j}"), headers=a).status_code)
        people = [threading.Thread(target=person, args=(i,)) for i in range(10)]
        [t.start() for t in people]
        [t.join() for t in people]
        assert got == [200] * 50
        with server.open_db() as conn:
            assert conn.execute("SELECT COUNT(*), COUNT(DISTINCT client_id), COUNT(DISTINCT id) FROM logs").fetchone()[:] == (50, 50, 50)
            assert migrations.damage(conn) == ""


# ---------- Restore from the server's command line ----------
def test_command_line_restore(tmp_path, monkeypatch, capsys):
    server, _ = setup(tmp_path, monkeypatch)
    import manage
    monkeypatch.setattr(manage, "server", server)
    monkeypatch.setattr(manage, "cmd_backup", lambda: 0)
    good, bad = tmp_path / "good.db", tmp_path / "bad.db"

    def names():
        with server.open_db() as conn:
            return [r[0] for r in conn.execute("SELECT client_id FROM logs ORDER BY client_id")]

    with TestClient(server.app) as c:
        a = _login(c)
        assert c.post("/api/logs", json=dict(ENTRY, client_id="one"), headers=a).status_code == 200
        for to in (good, bad):
            src, dst = server.connect(), sqlite3.connect(to)
            src.backup(dst)
            src.close()
            if to == bad:
                dst.execute("PRAGMA writable_schema = ON")
                dst.execute("UPDATE sqlite_master SET sql = 'CREATE INDEX idx_logs_date ON logs(created_at)' WHERE name = 'idx_logs_date'")
                dst.commit()
            dst.close()
        assert c.post("/api/logs", json=dict(ENTRY, client_id="two"), headers=a).status_code == 200
        with server.open_db() as conn:
            conn.execute("UPDATE med_version SET n = 77")
    assert manage.cmd_restore(str(bad)) == 1 and "damaged" in capsys.readouterr().out
    assert names() == ["one", "two"]  # nothing changed
    assert manage.cmd_restore(str(good)) == 0
    assert names() == ["one"]
    with server.open_db() as conn:
        assert conn.execute("SELECT n FROM med_version").fetchone()[0] > 77  # phones fetch their list again
    # The data being replaced is unreadable: it is kept, and the good backup still goes in
    for suffix in ("-wal", "-shm"):
        Path(str(server.DB_PATH) + suffix).unlink(missing_ok=True)
    server.DB_PATH.write_bytes(b"not a database at all" * 500)

    def cannot():
        raise RuntimeError("cannot read it")
    monkeypatch.setattr(manage, "cmd_backup", cannot)
    assert manage.cmd_restore(str(good)) == 0
    assert names() == ["one"] and list(server.DB_PATH.parent.glob("stockbook-before-restore-*.db"))
