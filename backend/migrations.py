"""Database versions (Prompt 4, Batch 4.3).

Every shop's database remembers which steps it has had (table schema_migrations, and SQLite's own user_version),
so an update that stopped half-way is noticed and finished at the next start.

Rules for a step:
- it runs in one transaction together with its line in the history: all of it is saved, or none of it;
- running the whole list again does nothing;
- a step only adds (tables, columns, indexes). Columns are never renamed, dropped or given another meaning in the
  release that starts using their replacement, so the previous version of the app still works on the new database;
- a step never deletes a shop's records: a table with fewer rows afterwards cancels the step;
- the whole database is checked before the first step and again inside each step. Damage stops the update: the
  database stays exactly as it was, the shop keeps working on the old structure, the owner gets an alert, and every
  start tries again. What to do then: docs/DATABASE_UPDATE_RECOVERY.md;
- inside a step use conn.execute only (executescript would save half the step).

Version 1 is the database as server.init_db() brings it up to date (all steps from before this file existed).
accounts.db (shops and logins) has its own list, ACCOUNT_STEPS, run by server._update_accounts().
"""
import logging
import re
import sqlite3
import time
from datetime import datetime, timezone
from typing import Callable, List, NamedTuple, Optional

import med_forms
import tally_choice

logger = logging.getLogger("stockbook.migrations")


class Step(NamedTuple):
    version: int
    name: str
    run: Callable[[sqlite3.Connection], None]
    needs: tuple = ()  # (table, column) that must be there afterwards


class MigrationError(RuntimeError):
    pass


class DamagedDatabase(MigrationError):
    """The full check found damage; nothing was changed."""


def damage(conn: sqlite3.Connection) -> str:
    """What SQLite's full check finds wrong, as text ("" = the database is whole). Reads only."""
    try:
        found = [str(r[0]) for r in conn.execute("PRAGMA integrity_check(5)")]
    except sqlite3.DatabaseError as e:
        return str(e) or "The database can't be read"
    return "" if found == ["ok"] else "; ".join(found) or "The check gave no answer"


def columns(conn: sqlite3.Connection, table: str) -> set:
    return {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}


def add_column(conn: sqlite3.Connection, table: str, column: str, kind: str):
    if not re.fullmatch(r"[a-z_]+", table) or not re.fullmatch(r"[a-z_]+", column):
        raise MigrationError("Bad table or column name")
    if column not in columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


# ---------- The steps ----------
def _baseline(conn: sqlite3.Connection):
    """Nothing to change: marks the database as up to date with everything init_db() does."""


LOG_TIME_COLUMNS = (
    ("noted_at", "TEXT"),        # when the person wrote it (UTC, corrected if the phone's clock was wrong)
    ("noted_at_phone", "TEXT"),  # the same moment exactly as the phone's clock said it
    ("noted_day", "TEXT"),       # the shop's day it was written; unlike logs.date it never moves to a later day
    ("time_check", "TEXT"),      # verified / corrected / uncertain / arrival (see entry_times.py)
    ("sent_at_phone", "TEXT"),   # the phone's clock when it was sent, exactly as the phone said it
)


def _entry_times(conn: sqlite3.Connection):
    """When a shortage entry was really written. logs.created_at stays what it always was: when the server got it.
    Older entries keep these empty (nothing is guessed for them)."""
    for col, kind in LOG_TIME_COLUMNS:
        add_column(conn, "logs", col, kind)


def _done_changes(conn: sqlite3.Connection):
    """The keys of changes that phones sent from their waiting list, so none is done twice (see server.get_db)."""
    conn.execute("CREATE TABLE IF NOT EXISTS done_changes (key TEXT PRIMARY KEY, done_at TEXT NOT NULL) WITHOUT ROWID")


def _bill_discount(conn: sqlite3.Connection):
    """The discount on a whole Tally bill (percent), kept with its lines. Bills already here keep 0 until Tally sends
    them again."""
    add_column(conn, "purchase_lines", "bill_discount", "REAL NOT NULL DEFAULT 0")


def _tally_choice(conn: sqlite3.Connection):
    """Which Tally companies were chosen, and each bill's company. Bills already here keep '' (from before)."""
    for sql in tally_choice.TABLES:
        conn.execute(sql)
    add_column(conn, "tally_bills", "company", "TEXT NOT NULL DEFAULT ''")
    add_column(conn, "tally_bills", "gone_at", "TEXT NOT NULL DEFAULT ''")


def _change_details(conn: sqlite3.Connection):
    """Whose change each key was, and which one exactly, so a key never stands for anything else (see server.get_db).
    money_conflicts: values two people disagree about that only an admin may decide (see conflicts.py)."""
    for col in ("user_id", "action", "body_hash"):
        add_column(conn, "done_changes", col, "TEXT")
    conn.execute("CREATE TABLE IF NOT EXISTS money_conflicts (record TEXT NOT NULL, field TEXT NOT NULL, wanted TEXT NOT NULL, "
                 "by_id TEXT NOT NULL, by_name TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (record, field))")


def _medicine_form(conn: sqlite3.Connection):
    """The form (TAB, SYRUP...) apart from the name, see med_form.py. Medicines already here keep NULL: not split yet.
    The search list on the phones is renewed when one changes too."""
    add_column(conn, "medicines", "title", "TEXT")
    add_column(conn, "medicines", "form", "TEXT")
    conn.execute(med_forms.TABLE)
    conn.execute("DROP TRIGGER IF EXISTS med_version_u")
    conn.execute("CREATE TRIGGER med_version_u AFTER UPDATE OF name, company, default_supplier_id, title, form, pack ON medicines "
                 "BEGIN UPDATE med_version SET n = n + 1; END")


STEPS: List[Step] = [
    Step(1, "baseline", _baseline),
    Step(2, "entry_times", _entry_times, tuple(("logs", c) for c, _ in LOG_TIME_COLUMNS)),
    Step(3, "done_changes", _done_changes, (("done_changes", "key"),)),
    Step(4, "bill_discount", _bill_discount, (("purchase_lines", "bill_discount"),)),
    Step(5, "tally_choice", _tally_choice, (("tally_bills", "company"), ("tally_bills", "gone_at"), ("tally_choice", "state"), ("tally_counted", "key"))),
    Step(6, "change_details", _change_details, (("done_changes", "user_id"), ("done_changes", "action"),
                                                ("done_changes", "body_hash"), ("money_conflicts", "record"))),
    Step(7, "medicine_form", _medicine_form, (("medicines", "title"), ("medicines", "form"), ("form_moved", "medicine_id"))),
]
LATEST = STEPS[-1].version

# accounts.db: the list of shops, logins, devices and sessions. Its own list of steps, the same rules.
ACCOUNT_STEPS: List[Step] = [
    Step(1, "baseline", _baseline, (("shops", "deleted_at"), ("logins", "user_id"), ("sessions", "user_id"))),
]

HISTORY = ("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, "
           "applied_at TEXT NOT NULL, took_ms INTEGER NOT NULL DEFAULT 0, app_build TEXT NOT NULL DEFAULT '')")
# Bookkeeping that start-up is allowed to shorten
_NOT_COUNTED = {"undo_rows", "sqlite_sequence", "schema_migrations"}


def applied(conn: sqlite3.Connection) -> dict:
    """{version: name} of the steps this database has had."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'").fetchone():
        return {}
    return {r[0]: r[1] for r in conn.execute("SELECT version, name FROM schema_migrations ORDER BY version")}


def waiting(conn: sqlite3.Connection, steps: Optional[List[Step]] = None) -> List[Step]:
    """The steps this database hasn't had yet."""
    have = applied(conn)
    return [s for s in (STEPS if steps is None else steps) if s.version not in have]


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
    todo = waiting(conn, steps)
    if not todo:
        return []
    if conn.in_transaction:
        raise MigrationError("Save the open changes first")
    problem = damage(conn)
    if problem:
        raise DamagedDatabase(f"The database is damaged, so it was not updated: {problem}")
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
            missing = [f"{t}.{c}" for t, c in s.needs if c not in columns(conn, t)]
            if missing:
                raise MigrationError(f"Step {s.version} did not add {', '.join(missing)}")
            after = _counts(conn)
            fewer = [f"{t}: {n} to {after.get(t, 0)}" for t, n in before.items() if after.get(t, 0) < n]
            if fewer:
                raise MigrationError(f"Step {s.version} would lose records ({'; '.join(fewer)})")
            problem = damage(conn)  # also sees what this step has not saved yet
            if problem:
                raise DamagedDatabase(f"Step {s.version} would leave a damaged database: {problem}")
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
