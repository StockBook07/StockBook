"""Credit book (udhaar khata): money customers owe the shop.

- Each customer has a running balance: what was given on credit minus what they paid back.
- Anyone logged in (admin or staff) can add entries; only an admin (or the person who added an
  entry, within 15 minutes) can delete one. Every change can be undone from Activity.
- "Remind on WhatsApp" opens a polite message with the amount due.
"""
import conflicts
import entry_times
import money as exact
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

SCHEMA = """
CREATE TABLE IF NOT EXISTS credit_customers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    added_by_name TEXT NOT NULL DEFAULT '',
    reminded_at TEXT
);
-- kind: gave = sold on credit (they owe more), got = they paid (they owe less)
CREATE TABLE IF NOT EXISTS credit_entries (
    id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('gave', 'got')),
    amount REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    by_id TEXT NOT NULL DEFAULT '',
    by_name TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_credit_entries_customer ON credit_entries(customer_id, date);
"""

TABLES = ("credit_customers", "credit_entries")
MAX_AMOUNT = 10_00_000
OWN_DELETE_MINUTES = 15


def migrate(conn: sqlite3.Connection):
    conn.executescript(SCHEMA)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clean_phone(p: str) -> str:
    digits = re.sub(r"\D", "", p or "")
    return digits[-10:] if len(digits) == 12 and digits.startswith("91") else digits[:15]


def money(x: float) -> str:
    """12345.5 -> "12,345.50"; 500 -> "500" (Indian grouping)."""
    neg = x < 0
    whole, frac = divmod(abs(exact.paise(x)), 100)
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        s = f"{head},{tail}"
    return ("-" if neg else "") + s + (f".{frac:02d}" if frac else "")


class CustomerIn(BaseModel):
    name: str
    phone: str = ""
    note: str = ""
    amount: Optional[float] = None  # what they already owe: saved together with the customer, or not at all
    date: Optional[str] = None
    # When it was written, for what arrives later than that (see entry_times.py)
    noted_at: Optional[str] = None
    seen_server: Optional[str] = None
    seen_phone: Optional[str] = None


class CustomerPatch(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    note: Optional[str] = None


class EntryIn(BaseModel):
    customer_id: str
    kind: str
    amount: float
    note: str = ""
    date: Optional[str] = None
    noted_at: Optional[str] = None
    seen_server: Optional[str] = None
    seen_phone: Optional[str] = None


def make_router(d) -> APIRouter:
    r = APIRouter()
    get_db, user_dep, log, new_id = d["get_db"], d["get_current_user"], d["log_activity"], d["new_id"]
    quick_undo = d.get("quick_undo", lambda aid, user: None)

    def staff_dep(user: dict = Depends(user_dep)) -> dict:
        if user.get("role") not in ("admin", "employee"):
            raise HTTPException(status_code=403, detail="Not allowed")
        return user

    def _customer(conn, cid: str) -> dict:
        c = conn.execute("SELECT * FROM credit_customers WHERE id = ?", (cid,)).fetchone()
        if not c:
            raise HTTPException(status_code=404, detail="Customer not found")
        return dict(c)

    def _balances(conn, cid: Optional[str] = None):
        q = ("SELECT c.*, COALESCE(SUM(CASE e.kind WHEN 'gave' THEN {p} ELSE -{p} END), 0) AS balance,"
             " MAX(e.date) AS last_date, COUNT(e.id) AS entries,"
             " MAX(CASE WHEN e.kind = 'got' THEN e.date END) AS last_paid"
             " FROM credit_customers c LEFT JOIN credit_entries e ON e.customer_id = c.id")
        q = q.replace("{p}", exact.SQL_PAISE.format("e.amount"))  # in whole paise: fractions never add up to a wrong paisa
        if cid:
            return conn.execute(q + " WHERE c.id = ? GROUP BY c.id", (cid,)).fetchone()
        return conn.execute(q + " GROUP BY c.id").fetchall()

    def _out(x) -> dict:
        o = dict(x)
        o["balance"] = exact.rupees(o["balance"])
        return o

    def _detail(conn, cid: str) -> dict:
        _customer(conn, cid)
        c = _out(_balances(conn, cid))
        c["history"] = [dict(e) for e in conn.execute(
            "SELECT * FROM credit_entries WHERE customer_id = ? ORDER BY date DESC, created_at DESC", (cid,))]
        return c

    def _day(p, sent: Optional[str]):
        """The day this money belongs to, and what to say about it in the activity log when it isn't simply today.
        A wrong phone clock never moves money to another day without a word about it, and a day that could not be
        checked is always noted, also when it comes out as today."""
        now = entry_times.utc_now()
        today = said = entry_times.shop_day(now)
        if p.date:
            try:
                said = datetime.strptime(p.date[:10], "%Y-%m-%d").strftime("%Y-%m-%d")
            except ValueError:
                raise HTTPException(status_code=400, detail="Date must look like 2026-12-31")
        day, sure = min(said, today), said == today  # money is never dated ahead; another day without a time can't be checked
        if p.noted_at:
            w = entry_times.work_out(now, p.noted_at, sent, p.seen_server, p.seen_phone)
            day, sure = w.noted_day, w.time_check in ("verified", "corrected")
        about = [f"dated {day}"] if day != today or not sure else []  # e.g. written without internet and sent the next day
        if said != day:
            about.append(f"the phone said {said}")
        if not sure:
            about.append("the phone's clock could not be checked")
        return day, f" ({', '.join(about)})" if about else ""

    def _new_entry(conn, user: dict, c, kind: str, p, note: str, sent: Optional[str]):
        if kind not in ("gave", "got"):
            raise HTTPException(status_code=400, detail="Choose Gave on credit or Got payment")
        amount = exact.round_to(p.amount)
        if not (0 < amount <= MAX_AMOUNT):
            raise HTTPException(status_code=400, detail="Type the amount, e.g. 450")
        day, about = _day(p, sent)
        conn.execute("INSERT INTO credit_entries (id, customer_id, kind, amount, note, date, created_at, by_id, by_name)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (new_id(), c["id"], kind, amount, (note or "").strip()[:200], day, _now(), user["id"], user["name"]))
        what = "gave on credit" if kind == "gave" else "got payment"
        log(conn, user, f"Credit book: {what}", f"₹{money(amount)} — {c['name']}{about}")

    @r.get("/credit")
    def list_credit(_: dict = Depends(staff_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Every customer with their balance: who owes the most first, then settled ones."""
        people = [_out(x) for x in _balances(conn)]
        people.sort(key=lambda c: (c["balance"] <= 0, -c["balance"], c["name"].lower()))
        due = [c for c in people if c["balance"] > 0]
        return {"customers": people, "total_due": exact.rupees(sum(exact.paise(c["balance"]) for c in due)), "owing": len(due)}

    @r.get("/credit/customers/{cid}")
    def one_customer(cid: str, _: dict = Depends(staff_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        return _detail(conn, cid)

    @r.post("/credit/customers")
    def add_customer(p: CustomerIn, sent: Optional[str] = Header(None, alias="X-Stockbook-Sent"), user: dict = Depends(staff_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        name = " ".join((p.name or "").split())[:80]
        if not name:
            raise HTTPException(status_code=400, detail="Type the customer's name")
        phone = clean_phone(p.phone)
        same = conn.execute("SELECT id FROM credit_customers WHERE name = ? COLLATE NOCASE AND phone = ?", (name, phone)).fetchone()
        if same:
            raise HTTPException(status_code=409, detail=f"{name} is already in the credit book")
        cid = new_id()
        conn.execute("INSERT INTO credit_customers (id, name, phone, note, created_at, added_by_name) VALUES (?, ?, ?, ?, ?, ?)",
                     (cid, name, phone, (p.note or "").strip()[:200], _now(), user["name"]))
        log(conn, user, "Credit book: new customer", name)
        if p.amount:
            _new_entry(conn, user, {"id": cid, "name": name}, "gave", p, "", sent)
        return _detail(conn, cid)

    @r.patch("/credit/customers/{cid}")
    def change_customer(cid: str, p: CustomerPatch, user: dict = Depends(staff_dep), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        c = _customer(conn, cid)
        sets = {}
        if p.name is not None:
            name = " ".join(p.name.split())[:80]
            if not name:
                raise HTTPException(status_code=400, detail="Type the customer's name")
            sets["name"] = name
        if p.phone is not None:
            sets["phone"] = clean_phone(p.phone)
        if p.note is not None:
            sets["note"] = p.note.strip()[:200]
        sets = conflicts.combine(conn, log, user, saw, c["name"], c, sets, {"name": "Name", "phone": "Phone", "note": "Note"})
        if sets:
            conn.execute(f"UPDATE credit_customers SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?", (*sets.values(), cid))
            log(conn, user, "Credit book: changed customer", sets.get("name", c["name"]))
        return _detail(conn, cid)

    @r.delete("/credit/customers/{cid}")
    def delete_customer(cid: str, user: dict = Depends(staff_dep), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        if user.get("role") != "admin":
            raise HTTPException(status_code=403, detail="Only an admin can remove a customer")
        c = _customer(conn, cid)
        now = _out(_balances(conn, cid))
        bal = now["balance"]
        conflicts.still_same(conn, log, user, saw, c["name"], now, {"balance": "Balance", "entries": "Entries"}, action="Remove",
                             show=lambda f, v: f"₹{money(v or 0)}" if f == "balance" and isinstance(v, (int, float)) else v, money=("balance", "entries"),
                             rec=f"credit:{cid}", need_seen=("balance", "entries"))
        conn.execute("DELETE FROM credit_entries WHERE customer_id = ?", (cid,))
        conn.execute("DELETE FROM credit_customers WHERE id = ?", (cid,))
        aid = log(conn, user, "Credit book: removed customer", f"{c['name']}" + (f" (₹{money(bal)} was due)" if bal else ""))
        return {"ok": True, "quick_undo": quick_undo(aid, user)}

    @r.post("/credit/entries")
    def add_entry(p: EntryIn, sent: Optional[str] = Header(None, alias="X-Stockbook-Sent"), user: dict = Depends(staff_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        c = _customer(conn, p.customer_id)
        _new_entry(conn, user, c, p.kind, p, p.note, sent)
        return _detail(conn, c["id"])

    @r.delete("/credit/entries/{eid}")
    def delete_entry(eid: str, user: dict = Depends(staff_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        e = conn.execute("SELECT * FROM credit_entries WHERE id = ?", (eid,)).fetchone()
        if not e:
            raise HTTPException(status_code=404, detail="Not found")
        if user.get("role") != "admin":
            fresh = datetime.now(timezone.utc) - datetime.fromisoformat(e["created_at"]) < timedelta(minutes=OWN_DELETE_MINUTES)
            if e["by_id"] != user["id"] or not fresh:
                raise HTTPException(status_code=403, detail="Ask your admin to delete this entry")
        c = _customer(conn, e["customer_id"])
        conn.execute("DELETE FROM credit_entries WHERE id = ?", (eid,))
        aid = log(conn, user, "Credit book: deleted entry", f"₹{money(e['amount'])} — {c['name']}")
        return {**_detail(conn, c["id"]), "quick_undo": quick_undo(aid, user)}

    @r.post("/credit/customers/{cid}/reminded")
    def reminded(cid: str, _: dict = Depends(staff_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        _customer(conn, cid)
        conn.execute("UPDATE credit_customers SET reminded_at = ? WHERE id = ?", (_now(), cid))
        return _detail(conn, cid)

    return r
