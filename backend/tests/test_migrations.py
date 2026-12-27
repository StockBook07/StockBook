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
    assert migrations.run(c) == [2]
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
