"""Which Tally companies a shop takes data from.

The shop computer's connector (protocol 6 and newer) lists the companies open in Tally. An admin chooses them in
Settings. A company then goes through these states:
    seen   listed only, nothing is read from it
    count  chosen: its data is sent and only counted, nothing of it is saved
    on     the admin saw the count and said yes: its data is saved
    off    switched off; what was saved stays

From the first choice on the shop is "locked": data of any other company, of a company with another Tally ID, or from
an older connector that doesn't say the ID, is refused. A shop that never chose a company works as before.

Every bill saved this way carries its company's name (tally_bills.company). Bills from before have '': once a company
is on, they are kept but no longer used for rates, stock and expiry. The same goes for bills that were cancelled or
deleted in Tally later (tally_bills.gone_at).
"""
import json
import sqlite3
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import HTTPException

PROTOCOL = 6  # the first connector that says which company (name and Tally ID) its data is from

TABLES = (
    "CREATE TABLE IF NOT EXISTS tally_choice (name TEXT PRIMARY KEY, guid TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'seen',"
    " seen_at TEXT NOT NULL DEFAULT '', counted_at TEXT NOT NULL DEFAULT '', approved_at TEXT NOT NULL DEFAULT '',"
    " approved_by TEXT NOT NULL DEFAULT '')",
    # What a count found; emptied when the company is switched on or counted again. Only the rows of kind 'added'
    # (suppliers a sync added, until an admin has looked at them) and 'skip' (suppliers an admin deleted from that
    # list: their bills don't come in and are noted with tally_bills.gone_at = 'skip') stay.
    "CREATE TABLE IF NOT EXISTS tally_counted (company TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL,"
    " info TEXT NOT NULL DEFAULT '', PRIMARY KEY (company, kind, key)) WITHOUT ROWID",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ready(conn: sqlite3.Connection) -> bool:
    """False only while this shop's database update (step 5) was refused: it then works as before."""
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'tally_choice'").fetchone())


def locked(conn: sqlite3.Connection) -> bool:
    return ready(conn) and bool(conn.execute("SELECT 1 FROM tally_choice WHERE state != 'seen' LIMIT 1").fetchone())


def approved(conn: sqlite3.Connection) -> List[str]:
    """Companies whose data is saved here (also when switched off later). [] = the shop works as before."""
    if not ready(conn):
        return []
    return [r[0] for r in conn.execute("SELECT name FROM tally_choice WHERE approved_at != '' ORDER BY name")]


def only_ours(conn: sqlite3.Connection, column: str = "bill_key"):
    """(SQL, values) that leaves out bills of other companies and from before the choice."""
    names = approved(conn)
    if not names:
        return "", []
    return f" AND {column} IN (SELECT key FROM tally_bills WHERE gone_at = '' AND company IN ({','.join('?' * len(names))}))", names


def _clean(company) -> tuple:
    if not isinstance(company, dict):
        return "", ""
    return " ".join(str(company.get("name") or "").split())[:200], str(company.get("guid") or "").strip()[:100]


def seen(conn: sqlite3.Connection, companies: list):
    """The connector's list of the companies open in Tally."""
    if not ready(conn):
        return
    for name, guid in map(_clean, (companies or [])[:50]):
        if not name or not guid:
            continue
        conn.execute("INSERT INTO tally_choice (name, guid, seen_at) VALUES (?, ?, ?) ON CONFLICT(name) DO UPDATE SET"
                     " seen_at = CASE WHEN guid = excluded.guid OR state = 'seen' THEN excluded.seen_at ELSE seen_at END,"
                     " guid = CASE WHEN state = 'seen' THEN excluded.guid ELSE guid END", (name, guid, _now()))


def state_for(conn: sqlite3.Connection, name: str, guid: str) -> str:
    """May this company's data come in? "" = the shop isn't locked, "count" or "on"; otherwise it is refused."""
    if not locked(conn):
        return ""
    name = " ".join((name or "").split())
    r = conn.execute("SELECT guid, state FROM tally_choice WHERE name = ?", (name,)).fetchone()
    if not guid:
        why = "This Tally connector is too old. Nothing was saved."
    elif not r or r["state"] not in ("count", "on"):
        why = f"{name or 'This company'} is not chosen in Stockbook (Settings, Tally connection). Nothing was saved from it."
    elif r["guid"] != guid.strip():
        why = f"Another Tally company with the name {name} is open. Nothing was saved from it."
    else:
        return r["state"]
    raise HTTPException(status_code=409, detail=why)


def bill_key(conn: sqlite3.Connection, key: str, company: str) -> str:
    """The key to keep a bill under. Copies of a Tally company give different bills the same ID, so a bill whose ID
    belongs to another company gets its own key."""
    if not company:
        return key
    r = conn.execute("SELECT company FROM tally_bills WHERE key = ?", (key,)).fetchone()
    return key if not r or r["company"] == company else f"{key}@{company}"


def same_old_bill(conn: sqlite3.Connection, bill) -> bool:
    """Is this the very bill that came before companies were chosen (the same ID, day, party and medicines)?"""
    r = conn.execute("SELECT company FROM tally_bills WHERE key = ?", (bill.key,)).fetchone()
    if not r or r["company"]:
        return False
    old = conn.execute("SELECT date, party, item FROM purchase_lines WHERE bill_key = ?", (bill.key,)).fetchall()
    return bool(old) and {(x["date"], x["party"]) for x in old} == {(bill.date, bill.party)} and {x["item"] for x in old} == set(bill.items)


# ---------- Counting ----------
def _forget_count(conn: sqlite3.Connection, company: str):
    conn.execute("DELETE FROM tally_counted WHERE company = ? AND kind NOT IN ('added', 'skip')", (company,))


def old_count(conn: sqlite3.Connection, company: str) -> bool:
    """A count by the first connector: without the suppliers' names, and only of the year open in Tally."""
    return bool(conn.execute("SELECT 1 FROM tally_counted WHERE company = ? AND kind = 'supplier' LIMIT 1", (company,)).fetchone())


def parties(conn: sqlite3.Connection, company: str = "") -> list:
    """(company, name in Tally) of the suppliers found by a count."""
    if not ready(conn):
        return []
    return [(r["company"], r["info"]) for r in conn.execute(
        "SELECT company, info FROM tally_counted WHERE kind = 'party' AND (company = ? OR ? = '') ORDER BY info", (company, company))]


def added(conn: sqlite3.Connection) -> list:
    """Suppliers a sync added that no admin has looked at yet: [{company, id, name, party}]."""
    if not ready(conn):
        return []
    return [dict(r) for r in conn.execute("SELECT c.company, s.id, s.name, c.info AS party FROM tally_counted c"
                                          " JOIN suppliers s ON s.id = c.key WHERE c.kind = 'added' ORDER BY s.name")]


def looked_at(conn: sqlite3.Connection, supplier_id: str):
    conn.execute("DELETE FROM tally_counted WHERE kind = 'added' AND key = ?", (supplier_id,))


def skipped(conn: sqlite3.Connection) -> dict:
    """Suppliers from Tally an admin deleted: {key: name in Tally}."""
    if not ready(conn):
        return {}
    return {r["key"]: r["info"] for r in conn.execute("SELECT key, info FROM tally_counted WHERE kind = 'skip'")}


def skip_party(conn: sqlite3.Connection, key: str, party: str, key_of):
    """From now on nothing of this supplier comes in, and its bills that are here are no longer used."""
    conn.execute("INSERT OR REPLACE INTO tally_counted (company, kind, key, info) VALUES ('', 'skip', ?, ?)", (key, party))
    names = [r["party"] for r in conn.execute("SELECT DISTINCT party FROM purchase_lines") if key_of(r["party"]) == key]
    conn.executemany("UPDATE tally_bills SET gone_at = 'skip' WHERE company != '' AND key IN"
                     " (SELECT bill_key FROM purchase_lines WHERE party = ?)", [(n,) for n in names])


def unskip_party(conn: sqlite3.Connection, key: str):
    """Its bills are forgotten, so the next full list (each night, or Sync now) finds them missing and reads them again."""
    conn.execute("DELETE FROM tally_counted WHERE kind = 'skip' AND key = ?", (key,))
    conn.execute("DELETE FROM tally_bills WHERE gone_at = 'skip'")


def add_count(conn: sqlite3.Connection, company: str, kind: str, rows):
    """rows: (key, info). Sent again, a thing is still counted once."""
    conn.executemany("INSERT OR REPLACE INTO tally_counted (company, kind, key, info) VALUES (?, ?, ?, ?)",
                     [(company, kind, k, info) for k, info in rows if k])


def count_done(conn: sqlite3.Connection, companies: list):
    if ready(conn):
        for name in companies[:50]:
            conn.execute("UPDATE tally_choice SET counted_at = ? WHERE name = ? AND state = 'count'",
                         (_now(), " ".join(str(name).split())))


def count_mark(conn: sqlite3.Connection, company: str, reached: int = 0) -> int:
    """How far (Tally's change number) the count has come, so a broken-off count goes on from there."""
    r = conn.execute("SELECT info FROM tally_counted WHERE company = ? AND kind = 'mark'", (company,)).fetchone()
    known = int(r["info"]) if r else 0
    if reached > known:
        add_count(conn, company, "mark", [("alter", str(reached))])
    return max(known, reached)


def _count_of(conn: sqlite3.Connection, name: str, known) -> dict:
    n = {(r["kind"], r["info"]): r["n"] for r in conn.execute(
        "SELECT kind, CASE WHEN kind = 'item' THEN info ELSE '' END AS info, COUNT(*) AS n FROM tally_counted WHERE company = ?"
        " GROUP BY 1, 2", (name,))}
    days = conn.execute("SELECT MIN(NULLIF(info, '')) AS a, MAX(info) AS b FROM tally_counted WHERE company = ? AND kind = 'bill'", (name,)).fetchone()

    def total(kind):
        return sum(v for (k, _), v in n.items() if k == kind)
    return {"bills": total("bill"), "first_bill": days["a"] or "", "last_bill": days["b"] or "",
            "medicines": total("item"), "medicines_new": n.get(("item", "new"), 0), "medicines_deleted": n.get(("item", "deleted"), 0),
            "suppliers": total("party"), "suppliers_new": sum(1 for _, p in parties(conn, name) if not known(conn, p))}


# ---------- For the screen and the connector ----------
def listing(conn: sqlite3.Connection, known) -> dict:
    """known(conn, name): the supplier a bill under this name goes to, or None."""
    if not ready(conn):
        return {"companies": [], "old_bills": 0}
    out = []
    for r in conn.execute("SELECT * FROM tally_choice ORDER BY state = 'seen', name"):
        out.append({"name": r["name"], "state": r["state"], "seen_at": r["seen_at"], "approved_at": r["approved_at"],
                    "counted_at": r["counted_at"], "count": _count_of(conn, r["name"], known)
                    if r["state"] == "count" and r["counted_at"] and not old_count(conn, r["name"]) else None,
                    "bills": conn.execute("SELECT COUNT(*) FROM tally_bills WHERE gone_at = '' AND company = ?", (r["name"],)).fetchone()[0]})
    return {"companies": out, "old_bills": conn.execute("SELECT COUNT(*) FROM tally_bills WHERE company = ''").fetchone()[0]}


def jobs_for(conn: sqlite3.Connection) -> Optional[list]:
    """What the connector should read: [{name, guid, mode}]. None = no company was chosen yet."""
    if not locked(conn):
        return None
    for r in conn.execute("SELECT name FROM tally_choice WHERE state = 'count'").fetchall():
        if old_count(conn, r["name"]):  # count it again, this time in full
            _forget_count(conn, r["name"])
            conn.execute("UPDATE tally_choice SET counted_at = '' WHERE name = ?", (r["name"],))
    return [{"name": r["name"], "guid": r["guid"], "mode": r["state"]} for r in conn.execute(
        "SELECT name, guid, state FROM tally_choice WHERE state = 'on' OR (state = 'count' AND counted_at = '') ORDER BY name")]


def choose(conn: sqlite3.Connection, name: str) -> str:
    """Tick a company: counted first; one that was on before goes on again."""
    r = conn.execute("SELECT state, approved_at FROM tally_choice WHERE name = ?", (name,)).fetchone() if ready(conn) else None
    if not r:
        raise HTTPException(status_code=404, detail="This company has not been seen in Tally yet. Open it in Tally on the shop computer.")
    state = "on" if r["approved_at"] else "count"
    _forget_count(conn, name)
    conn.execute("UPDATE tally_choice SET state = ?, counted_at = '' WHERE name = ?", (state, name))
    return state


def approve(conn: sqlite3.Connection, name: str, by: str):
    r = conn.execute("SELECT state, counted_at FROM tally_choice WHERE name = ?", (name,)).fetchone() if ready(conn) else None
    if not r or r["state"] != "count" or not r["counted_at"] or old_count(conn, name):
        raise HTTPException(status_code=409, detail="Count this company first")
    _forget_count(conn, name)
    conn.execute("UPDATE tally_choice SET state = 'on', approved_at = ?, approved_by = ? WHERE name = ?", (_now(), by, name))


def switch_off(conn: sqlite3.Connection, name: str):
    if ready(conn):
        _forget_count(conn, name)
        conn.execute("UPDATE tally_choice SET state = 'off', counted_at = '' WHERE name = ? AND state IN ('count', 'on')", (name,))


def check_list(conn: sqlite3.Connection, company: str, bills: list) -> dict:
    """bills: [[Tally ID, 1 if cancelled]] of every purchase bill of the company now. Bills that were cancelled or
    deleted in Tally are no longer used here (kept, and used again if they come back). Only bills inside the days the
    list covers are judged, and nothing is changed when too many would go: then the list is probably not whole."""
    listed = {str(b[0]): bool(b[1]) for b in bills if isinstance(b, (list, tuple)) and len(b) > 1 and b[0]}
    suffix = f"@{company}"
    have = {}
    for r in conn.execute("SELECT b.key, b.gone_at, (SELECT MAX(date) FROM purchase_lines WHERE bill_key = b.key) AS day"
                          " FROM tally_bills b WHERE b.company = ?", (company,)):
        have[r["key"][:-len(suffix)] if r["key"].endswith(suffix) else r["key"]] = r
    days = [r["day"] for g, r in have.items() if g in listed and r["day"]]
    first, last = (min(days), max(days)) if days else ("9", "")
    gone = [r["key"] for g, r in have.items() if not r["gone_at"] and
            (listed[g] if g in listed else bool(r["day"]) and first <= r["day"] <= last)]
    back = [r["key"] for g, r in have.items() if r["gone_at"] and r["gone_at"] != "skip" and listed.get(g) is False]
    missing = [g for g, off in listed.items() if not off and g not in have]
    if len(gone) > max(5, len(have) // 20):
        return {"gone": 0, "held": len(gone), "missing": missing}
    conn.executemany("UPDATE tally_bills SET gone_at = ? WHERE key = ?", [(_now(), k) for k in gone] + [("", k) for k in back])
    return {"gone": len(gone), "held": 0, "missing": missing}


def note_refused(conn: sqlite3.Connection, put, why: str):
    put(conn, {"tally_refused": json.dumps({"at": _now(), "text": why[:300]})})
