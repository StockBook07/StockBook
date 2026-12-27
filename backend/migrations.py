"""Database versions (Prompt 4, Batch 4.3a).

Every shop's database remembers which steps it has had (table schema_migrations, and SQLite's own user_version),
so an update that stopped half-way is noticed and finished at the next start.

Rules for a step:
- it runs in one transaction together with its line in the history: all of it is saved, or none of it;
- running the whole list again does nothing;
- a step only adds (tables, columns, indexes). Columns are never renamed, dropped or given another meaning in the
  release that starts using their replacement, so the previous version of the app still works on the new database;
- a step never deletes a shop's records: a table with fewer rows afterwards cancels the step;
- inside a step use conn.execute only (executescript would save half the step).

Version 1 is the database as server.init_db() brings it up to date (all steps from before this file existed).
"""
import logging
import re
import sqlite3
import time
from datetime import datetime, timezone
from typing import Callable, List, NamedTuple, Optional

logger = logging.getLogger("stockbook.migrations")


class Step(NamedTuple):
    version: int
    name: str
    run: Callable[[sqlite3.Connection], None]
    needs: tuple = ()  # (table, column) that must be there afterwards


class MigrationError(RuntimeError):
    pass


def _columns(conn: sqlite3.Connection, table: str) -> set:
    return {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}


def add_column(conn: sqlite3.Connection, table: str, column: str, kind: str):
    if not re.fullmatch(r"[a-z_]+", table) or not re.fullmatch(r"[a-z_]+", column):
        raise MigrationError("Bad table or column name")
    if column not in _columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


# ---------- The steps ----------
def _baseline(conn: sqlite3.Connection):
    """Nothing to change: marks the database as up to date with everything init_db() does."""


LOG_TIME_COLUMNS = (
    ("noted_at", "TEXT"),        # when the person wrote it (UTC, corrected if the phone's clock was wrong)
    ("noted_at_phone", "TEXT"),  # the same moment exactly as the phone's clock said it
    ("noted_day", "TEXT"),       # the shop's day it was written; unlike logs.date it never moves to a later day
    ("time_check", "TEXT"),      # ok / corrected (phone clock was wrong) / unknown (arrival time used)
)


def _entry_times(conn: sqlite3.Connection):
    """When a shortage entry was really written. logs.created_at stays what it always was: when the server got it.
    Older entries keep these empty (nothing is guessed for them)."""
    for col, kind in LOG_TIME_COLUMNS:
        add_column(conn, "logs", col, kind)


STEPS: List[Step] = [
    Step(1, "baseline", _baseline),
    Step(2, "entry_times", _entry_times, tuple(("logs", c) for c, _ in LOG_TIME_COLUMNS)),
]
LATEST = STEPS[-1].version

HISTORY = ("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, "
           "applied_at TEXT NOT NULL, took_ms INTEGER NOT NULL DEFAULT 0, app_build TEXT NOT NULL DEFAULT '')")
# Bookkeeping that start-up is allowed to shorten
_NOT_COUNTED = {"undo_rows", "sqlite_sequence", "schema_migrations"}


def applied(conn: sqlite3.Connection) -> dict:
    """{version: name} of the steps this database has had."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'").fetchone():
        return {}
    return {r[0]: r[1] for r in conn.execute("SELECT version, name FROM schema_migrations ORDER BY version")}


def _counts(conn: sqlite3.Connection) -> dict:
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    return {n: conn.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names if n not in _NOT_COUNTED}


def run(conn: sqlite3.Connection, build: str = "", finish: Optional[Callable] = None, steps: Optional[List[Step]] = None) -> List[int]:
    """Bring this database to the newest version. Returns the versions done now ([] = nothing to do).
    finish(conn): part of each step's transaction (e.g. rebuild the triggers that list the columns)."""
    steps = STEPS if steps is None else steps
    have = applied(conn)
    newest = steps[-1].version
    if have and max(have) > newest:
        # The app was put back to an earlier version: steps only add, so it still works
        logger.warning("This database is from a newer Stockbook (version %s, this app knows %s)", max(have), newest)
    todo = [s for s in steps if s.version not in have]
    if not todo:
        return []
    if conn.in_transaction:
        raise MigrationError("Save the open changes first")
    problems = [r[0] for r in conn.execute("PRAGMA quick_check(5)")]
    if problems != ["ok"]:
        # Adding a column doesn't touch the records, and refusing would close the shop: say it loudly and go on
        logger.error("Database check before the update found a problem: %s", "; ".join(problems))
    done = []
    for s in todo:
        t0 = time.perf_counter()
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute(HISTORY)
            if conn.execute("SELECT 1 FROM schema_migrations WHERE version = ?", (s.version,)).fetchone():
                conn.execute("ROLLBACK")  # another process did it while this one waited
                continue
            before = _counts(conn)
            s.run(conn)
            if finish:
                finish(conn)
            if not conn.in_transaction:
                raise MigrationError(f"Step {s.version} saved half of its work")
            missing = [f"{t}.{c}" for t, c in s.needs if c not in _columns(conn, t)]
            if missing:
                raise MigrationError(f"Step {s.version} did not add {', '.join(missing)}")
            after = _counts(conn)
            fewer = [f"{t}: {n} to {after.get(t, 0)}" for t, n in before.items() if after.get(t, 0) < n]
            if fewer:
                raise MigrationError(f"Step {s.version} would lose records ({'; '.join(fewer)})")
            conn.execute("INSERT INTO schema_migrations (version, name, applied_at, took_ms, app_build) VALUES (?, ?, ?, ?, ?)",
                         (s.version, s.name, datetime.now(timezone.utc).isoformat(), int((time.perf_counter() - t0) * 1000), build))
            conn.execute(f"PRAGMA user_version = {int(s.version)}")
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        done.append(s.version)
    if done:
        logger.info("Database brought to version %s (steps %s)", done[-1], ", ".join(map(str, done)))
    return done
