"""Stockbook Tally audit, server part. READ ONLY. Runs on the Stockbook server as the app's own user.

How reading only is enforced (three independent locks, checked before anything is read):
  1. the database file is opened with SQLite's mode=ro;
  2. PRAGMA query_only = ON;
  3. an authorizer that refuses every action except reading.
Only the tables and settings named below are read. Keys, passwords, users, notes, customer orders and
supplier balances are never read. Prints one JSON line per record, then an "end" line with the counts."""
import json
import sqlite3
import sys

DB = sys.argv[1] if len(sys.argv) > 1 else "/var/lib/stockbook/stockbook.db"
# Only these settings (no key, no password, no address)
SETTINGS = ("tally_agent_seen", "tally_agent_version", "tally_agent_auto", "tally_agent_request", "tally_agent_requested_at",
            "tally_agent_running", "tally_agent_started", "tally_agent_asked", "tally_agent_skip", "tally_agent_stop",
            "tally_agent_tally", "tally_agent_progress", "tally_auto_minutes", "tally_history_days", "tally_last_run",
            "tally_last_status", "tally_last_ok", "tally_last_sync_date", "tally_items_seen_at", "tally_company")
TABLES = {
    "medicine": ("medicines", ("id", "name", "company", "pack", "mrp", "default_supplier_id", "default_manual", "in_tally")),
    "deleted_medicine": ("deleted_medicines", ("name", "deleted_at", "merged_into")),
    "supplier": ("suppliers", ("id", "name")),
    "alias": ("supplier_aliases", ("name_key", "supplier_id")),
    "link": ("medicine_suppliers", ("medicine_id", "supplier_id", "bills", "last_date")),
    "bill": ("tally_bills", ("key", "imported_at")),
    "line": ("purchase_lines", ("bill_key", "line", "date", "party", "item", "item_key", "batch", "expiry", "qty",
                                "free_qty", "unit", "rate", "amount")),
    "stock": ("stock_levels", ("company", "item_key", "item", "qty", "unit", "updated_at")),
    "company": ("tally_companies", ("company", "last_bill", "updated_at")),
    "job": ("tally_jobs", ("kind", "status", "created_at", "sent_at", "done_at")),
}
READS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_TRANSACTION}


def guard(action, a, b, *_):
    if action == sqlite3.SQLITE_PRAGMA:  # only asking for a table's columns
        return sqlite3.SQLITE_OK if a == "table_info" else sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK if action in READS else sqlite3.SQLITE_DENY


def connect(path):
    c = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=15, isolation_level=None)
    c.execute("PRAGMA query_only = ON")
    if c.execute("PRAGMA query_only").fetchone()[0] != 1:
        raise SystemExit("STOPPED: could not lock the database for reading only")
    c.set_authorizer(guard)
    for sql in ("CREATE TABLE audit_probe (x)", "DELETE FROM settings WHERE 0", "UPDATE settings SET value = value WHERE 0"):
        try:
            c.execute(sql)
        except sqlite3.DatabaseError:
            continue
        raise SystemExit("STOPPED: the reading-only lock did not hold")
    return c


def out(kind, **values):
    sys.stdout.write(json.dumps(dict(k=kind, **values), ensure_ascii=True, separators=(",", ":")) + "\n")


def main():
    c = connect(DB)
    c.execute("BEGIN")  # one moment in time for every table
    counts = {}
    out("meta", tool=1, now=c.execute("SELECT strftime('%Y-%m-%dT%H:%M:%SZ', 'now')").fetchone()[0])
    have = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    for kind, (table, wanted) in TABLES.items():
        if table not in have:
            out("missing_table", table=table)
            continue
        cols = {r[1] for r in c.execute("PRAGMA table_info(%s)" % table)}
        use = [x for x in wanted if x in cols]
        n = 0
        for row in c.execute("SELECT %s FROM %s" % (", ".join(use), table)):
            out(kind, **dict(zip(use, row)))
            n += 1
        counts[kind] = n
    marks = ",".join("?" * len(SETTINGS))
    for k, v in c.execute("SELECT key, value FROM settings WHERE key IN (%s)" % marks, SETTINGS):
        out("setting", key=k, value=v)
    for k, v in c.execute("SELECT key, value FROM settings WHERE key = 'tally_push_alter_id' OR key LIKE 'tally\\_push\\_alter\\_id:%' ESCAPE '\\'"):
        out("alter", company=k.partition(":")[2], value=v)
    # Only whether a key exists, never the key
    out("key", set=bool(c.execute("SELECT value != '' FROM settings WHERE key = 'tally_push_key'").fetchone() or [0]))
    # What was pressed about Tally, and when (no names, no details)
    for at, action in c.execute("SELECT at, action FROM activity WHERE action LIKE '%Tally%' OR action LIKE '%computer key%' ORDER BY id"):
        out("activity", at=at, action=action)
    c.execute("ROLLBACK")
    if c.total_changes:
        raise SystemExit("STOPPED: something was changed; this must never happen")
    out("end", counts=counts, changes=c.total_changes)


main()
