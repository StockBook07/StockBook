"""Database versions: history, all-or-nothing steps, stopping half-way, going back to the earlier app."""
import importlib
import os
import signal
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
import migrations  # noqa: E402
from migrations import MigrationError, Step  # noqa: E402

OLD_LOGS = ("CREATE TABLE logs (id TEXT PRIMARY KEY, medicine_name TEXT NOT NULL, date TEXT NOT NULL, created_at TEXT NOT NULL)")


def _old_db(path, n=50):
    c = sqlite3.connect(path)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute(OLD_LOGS)
    # init_db makes these before the steps run
    c.execute("CREATE TABLE purchase_lines (bill_key TEXT NOT NULL, line INTEGER NOT NULL)")
    c.execute("CREATE TABLE tally_bills (key TEXT PRIMARY KEY, imported_at TEXT NOT NULL)")
    c.execute("CREATE TABLE medicines (id TEXT PRIMARY KEY, name TEXT NOT NULL, company TEXT DEFAULT '', default_supplier_id TEXT, pack TEXT DEFAULT '')")
    c.executemany("INSERT INTO logs VALUES (?, ?, '2026-12-20', '2026-12-20T05:00:00+00:00')", [(str(i), f"Med {i}") for i in range(n)])
    c.commit()
    return c


def _state(c):
    return (migrations.applied(c), c.execute("PRAGMA user_version").fetchone()[0], {r[1] for r in c.execute("PRAGMA table_info(logs)")})


def test_old_database_gets_every_step_once(tmp_path):
    c = _old_db(tmp_path / "a.db")
    before = c.execute("SELECT id, medicine_name, date, created_at FROM logs ORDER BY id").fetchall()
    assert migrations.run(c, "build1") == [s.version for s in migrations.STEPS]
    have, version, cols = _state(c)
    assert version == migrations.LATEST and set(have) == {s.version for s in migrations.STEPS}
    assert {"noted_at", "noted_at_phone", "noted_day", "time_check"} <= cols
    assert c.execute("SELECT id, medicine_name, date, created_at FROM logs ORDER BY id").fetchall() == before
    assert c.execute("SELECT COUNT(*) FROM logs WHERE noted_at IS NOT NULL").fetchone()[0] == 0  # nothing guessed
    assert {r[0] for r in c.execute("SELECT app_build FROM schema_migrations")} == {"build1"}
    assert migrations.run(c, "build2") == []  # again: nothing
    # The app before this version adds an entry without the new columns
    c.execute("INSERT INTO logs (id, medicine_name, date, created_at) VALUES ('x', 'Old app', '2026-12-21', 'now')")


@pytest.mark.parametrize("broken", ["error", "loses", "commits", "missing"])
def test_a_failing_step_leaves_nothing_behind(tmp_path, broken):
    c = _old_db(tmp_path / "a.db")

    def bad(conn):
        conn.execute("ALTER TABLE logs ADD COLUMN half TEXT")
        conn.execute("UPDATE logs SET half = 'x'")
        if broken == "error":
            raise ValueError("stop")
        if broken == "loses":
            conn.execute("DELETE FROM logs WHERE id = '1'")
        if broken == "commits":
            conn.execute("ROLLBACK")

    steps = [Step(1, "baseline", lambda conn: None), Step(2, "bad", bad, (("logs", "never_added"),) if broken == "missing" else ())]
    with pytest.raises((MigrationError, ValueError)):
        migrations.run(c, steps=steps)
    have, version, cols = _state(c)
    assert set(have) == {1} and version == 1 and "half" not in cols
    assert c.execute("SELECT COUNT(*) FROM logs").fetchone()[0] == 50
    # Repaired version of the app: goes on from there
    good = [steps[0], Step(2, "good", lambda conn: migrations.add_column(conn, "logs", "whole", "TEXT"), (("logs", "whole"),))]
    assert migrations.run(c, steps=good) == [2]


@pytest.mark.skipif(not hasattr(signal, "SIGKILL"), reason="needs kill")
def test_killed_in_the_middle(tmp_path):
    """The server is switched off inside a step: the file opens fine, nothing half, and the next start finishes."""
    db = tmp_path / "a.db"
    _old_db(db, 2000).close()
    code = textwrap.dedent(f"""
        import os, signal, sqlite3, sys
        sys.path.insert(0, {str(BACKEND)!r})
        import migrations
        def step(conn):
            migrations._entry_times(conn)
            conn.execute("UPDATE logs SET noted_day = date")
            os.kill(os.getpid(), signal.SIGKILL)
        c = sqlite3.connect({str(db)!r})
        migrations.run(c, steps=[migrations.STEPS[0], migrations.Step(2, "entry_times", step)])
    """)
    assert subprocess.run([sys.executable, "-c", code]).returncode == -signal.SIGKILL
    c = sqlite3.connect(db)
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    have, version, cols = _state(c)
    assert set(have) == {1} and version == 1 and "noted_day" not in cols
    assert migrations.run(c) == [s.version for s in migrations.STEPS[1:]]
    assert c.execute("SELECT COUNT(*) FROM logs").fetchone()[0] == 2000


def test_newer_database_with_an_earlier_app(tmp_path):
    c = _old_db(tmp_path / "a.db")
    migrations.run(c)
    assert migrations.run(c, steps=migrations.STEPS[:1]) == []  # put back: works, nothing removed
    assert _state(c)[1] == migrations.LATEST


def test_the_app_starts_on_an_old_and_a_new_database(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCKBOOK_DATA_DIR", str(tmp_path))
    import server
    importlib.reload(server)
    server.init_db()
    with server.open_db() as c:
        assert set(migrations.applied(c)) == {s.version for s in migrations.STEPS}
        # An update that stopped between steps, on a database from before this version
        for t in ("insert", "update", "delete"):
            c.execute(f"DROP TRIGGER undo_logs_{t}")
        for col, _ in migrations.LOG_TIME_COLUMNS:
            c.execute(f"ALTER TABLE logs DROP COLUMN {col}")
        c.execute("DELETE FROM schema_migrations WHERE version >= 2")
    server.init_db()
    with server.open_db() as c:
        assert set(migrations.applied(c)) == {s.version for s in migrations.STEPS}
        trigger = c.execute("SELECT sql FROM sqlite_master WHERE name = 'undo_logs_update'").fetchone()[0]
        assert "noted_day" in trigger  # Undo keeps the new columns too


def test_login_table_change_is_all_or_nothing(tmp_path, monkeypatch):
    """The one old start-up step that rebuilds a table: stopping inside it must never leave an empty login list."""
    monkeypatch.setenv("STOCKBOOK_DATA_DIR", str(tmp_path))
    import server
    importlib.reload(server)
    server.init_db()
    with server.open_db() as c:
        sql = c.execute("SELECT sql FROM sqlite_master WHERE name = 'users' AND type = 'table'").fetchone()[0]
        for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'users'").fetchall():
            c.execute(f"DROP TRIGGER {r[0]}")
        c.execute("DROP TABLE users")
        c.execute(sql.replace("('admin', 'employee', 'desk')", "('admin', 'employee')"))
        c.execute("INSERT INTO users (id, username, name, role, password_hash, created_at) VALUES ('u1', 'boss', 'Boss', 'admin', 'h', 'now')")
    real = server.connect

    class Stops(server.StockConn):
        def execute(self, q, *a):
            if q.startswith("DROP TABLE users_before_desk"):
                raise RuntimeError("power cut")
            return super().execute(q, *a)

    def stopping():
        c = sqlite3.connect(str(server.shop_db()), timeout=15, check_same_thread=False, factory=Stops)
        c.row_factory = sqlite3.Row
        c.create_function("sbkey", 1, server.search_key, deterministic=True)
        return c

    monkeypatch.setattr(server, "connect", stopping)
    with pytest.raises(RuntimeError):
        server.init_db()
    monkeypatch.setattr(server, "connect", real)
    with server.open_db() as c:
        assert [r["username"] for r in c.execute("SELECT username FROM users")] == ["boss"]
    server.init_db()
    with server.open_db() as c:
        assert [r["username"] for r in c.execute("SELECT username FROM users")] == ["boss"]
        assert not c.execute("SELECT 1 FROM sqlite_master WHERE name = 'users_before_desk'").fetchone()


# ---------- A damaged database is never updated ----------
def _damage(c):
    """An index that no longer fits its table: the app still opens and works, only the full check sees it."""
    c.execute("CREATE INDEX IF NOT EXISTS idx_damaged ON logs(medicine_name)")
    c.execute("PRAGMA writable_schema = ON")
    c.execute("UPDATE sqlite_master SET sql = 'CREATE INDEX idx_damaged ON logs(created_at)' WHERE name = 'idx_damaged'")
    c.execute("PRAGMA writable_schema = OFF")
    c.commit()


def _before_times(server):
    """Put a database back to how the app before this version leaves it."""
    with server.open_db() as c:
        for t in ("insert", "update", "delete"):
            c.execute(f"DROP TRIGGER undo_logs_{t}")
        for col, _ in migrations.LOG_TIME_COLUMNS:
            c.execute(f"ALTER TABLE logs DROP COLUMN {col}")
        c.execute("DROP TABLE schema_migrations")
        c.execute("PRAGMA user_version = 0")


def test_damaged_database_is_not_touched(tmp_path):
    c = _old_db(tmp_path / "a.db")
    _damage(c)
    c.close()
    c = sqlite3.connect(tmp_path / "a.db")
    before = list(c.iterdump()), _state(c)
    for _ in range(3):  # every start says no again
        with pytest.raises(migrations.DamagedDatabase, match="idx_damaged"):
            migrations.run(c)
    assert (list(c.iterdump()), _state(c)) == before
    c.execute("REINDEX")  # repaired: goes on
    assert migrations.run(c) == [s.version for s in migrations.STEPS]


def test_a_step_that_damages_the_database_is_cancelled(tmp_path):
    c = _old_db(tmp_path / "a.db")

    def bad(conn):
        conn.execute("ALTER TABLE logs ADD COLUMN extra TEXT")
        conn.execute("CREATE TABLE child (id TEXT CHECK (id <> 'x'))")
        conn.execute("PRAGMA ignore_check_constraints = ON")
        conn.execute("INSERT INTO child VALUES ('x')")
        conn.execute("PRAGMA ignore_check_constraints = OFF")

    with pytest.raises(migrations.DamagedDatabase):
        migrations.run(c, steps=[Step(1, "baseline", lambda conn: None), Step(2, "bad", bad)])
    have, _v, cols = _state(c)
    assert set(have) == {1} and "extra" not in cols
    assert not c.execute("SELECT 1 FROM sqlite_master WHERE name = 'child'").fetchone()


def test_two_programs_update_at_the_same_moment(tmp_path):
    """The app starting while the nightly backup command also brings the database up to date."""
    db = tmp_path / "a.db"
    _old_db(db, 3000).close()
    code = (f"import sqlite3, sys; sys.path.insert(0, {str(BACKEND)!r}); import migrations; "
            f"c = sqlite3.connect({str(db)!r}, timeout=20); migrations.run(c)")
    ps = [subprocess.Popen([sys.executable, "-c", code]) for _ in range(4)]
    assert [p.wait() for p in ps] == [0] * 4
    c = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == len(migrations.STEPS)
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert c.execute("SELECT COUNT(*) FROM logs").fetchone()[0] == 3000


def test_shop_with_a_damaged_database_keeps_working_until_a_good_backup_is_restored(tmp_path, monkeypatch):
    """The whole recovery: update refused, shop still open on the old structure, alert shown, other shops updated,
    a damaged backup refused, a good one restored, and then the update goes through."""
    from fastapi.testclient import TestClient
    from test_multishop import H, new_shop, setup
    server, sent = setup(tmp_path, monkeypatch)
    entry = {"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical"}
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "smtp_user": "x", "smtp_password": "y", "alert_email": "o@example.com"})
        second = new_shop(c, sent)["shop"]["id"]
        assert c.post("/api/logs", json=dict(entry, client_id="one"), headers=a).status_code == 200
        _before_times(server)
        with server.shops.use(second):
            _before_times(server)
        good = tmp_path / "good.db"
        src, dst = server.connect(), sqlite3.connect(good)
        src.backup(dst)
        src.close()
        dst.close()
        conn = server.connect()
        _damage(conn)
        conn.close()
    with TestClient(server.app) as c:  # the server starts with the new version
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        with server.open_db() as conn:
            assert migrations.applied(conn) == {}
        with server.shops.use(second), server.open_db() as conn:
            assert set(migrations.applied(conn)) == {s.version for s in migrations.STEPS}
        late = dict(entry, medicine_name="Crocin", client_id="two", noted_at="2026-12-01T10:00:00+00:00")
        assert c.post("/api/logs", json=late, headers=a).status_code == 200  # the shop can still work
        found = [i for i in server.run_monitor(heavy=True, send=False)["issues"] if i["key"] == "db-not-updated"]
        assert len(found) == 1 and found[0]["level"] == "critical"

        def restore(path):
            return c.post("/api/backup/restore", files={"file": ("b.db", path.read_bytes())}, headers=a)

        bad = tmp_path / "bad.db"
        src, dst = server.connect(), sqlite3.connect(bad)
        src.backup(dst)
        src.close()
        dst.close()
        r = restore(bad)
        assert r.status_code == 400 and "damaged" in r.json()["detail"]
        assert restore(good).status_code == 200
        with server.open_db() as conn:
            assert set(migrations.applied(conn)) == {s.version for s in migrations.STEPS}
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert [r[0] for r in conn.execute("SELECT client_id FROM logs")] == ["one"]
        assert not [i for i in server.run_monitor(heavy=True, send=False)["issues"] if i["key"] == "db-not-updated"]


def test_a_step_that_fails_does_not_close_the_shop(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from test_multishop import H, setup
    server, _sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app):
        _before_times(server)

    def bad(conn):
        migrations._entry_times(conn)
        raise sqlite3.OperationalError("database or disk is full")

    with monkeypatch.context() as m:
        m.setattr(server.migrations, "STEPS", [migrations.STEPS[0], Step(2, "entry_times", bad)])
        with TestClient(server.app) as c:
            a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
            assert c.post("/api/logs", json={"medicine_name": "Dolo", "quantity": "1", "category": "ethical"}, headers=a).status_code == 200
    with TestClient(server.app), server.open_db() as conn:  # the next start finishes it
        assert set(migrations.applied(conn)) == {s.version for s in migrations.STEPS}
