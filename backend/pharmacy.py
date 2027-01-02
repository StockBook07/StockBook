"""Tools for the daily problems of a pharmacy (all on top of what Stockbook already knows):

- Lost sales: what customers asked for that wasn't in stock (every noted item is one), most asked first.
- Customer orders: a customer's special order, WhatsApp them when it arrives.
- Refill reminders: regular customers (BP, sugar...) reminded when their medicines are due.
- Expiry: batches bought from Tally purchase bills, still likely in stock, expiring soon -> return
  them to the party in time (plus batches typed in by hand).
- Substitutes: medicines with the same salt (composition).
- Schedule H1 register: the register the law asks for, quick to fill and print.
- Supplier dues and credit notes: what Tally says is owed to each party; credit notes still to come
  for returned items.
- Two-way Tally: new medicines and supplier orders sent to Tally (the Tally computer's upload script
  takes them and puts them in Tally), with the answer from Tally shown here.
"""
import conflicts
import entry_times
import json
import money
import re
import sqlite3
import tally_choice
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

# Deletes here can be undone (Undo button / Activity)
UNDO_TABLES = ("customer_orders", "refills", "h1_register")

SCHEMA = """
CREATE TABLE IF NOT EXISTS customer_orders (
    id TEXT PRIMARY KEY,
    customer TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    medicine_id TEXT,
    medicine_name TEXT NOT NULL,
    quantity TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    advance TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'waiting',      -- waiting / arrived / given / cancelled
    log_id TEXT,                                  -- noted on the daily board for ordering
    created_at TEXT NOT NULL,
    added_by_name TEXT NOT NULL DEFAULT '',
    arrived_at TEXT,
    told_at TEXT,
    done_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_custorders_status ON customer_orders(status);
CREATE TABLE IF NOT EXISTS refills (
    id TEXT PRIMARY KEY,
    customer TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    medicines TEXT NOT NULL DEFAULT '',
    every_days INTEGER NOT NULL DEFAULT 30,
    next_due TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    added_by_name TEXT NOT NULL DEFAULT '',
    reminded_at TEXT,
    last_done TEXT
);
CREATE INDEX IF NOT EXISTS idx_refills_due ON refills(active, next_due);
-- Tally purchase bills, line by line (one row per batch): for expiry, schemes and rates
CREATE TABLE IF NOT EXISTS purchase_lines (
    bill_key TEXT NOT NULL,
    line INTEGER NOT NULL,
    date TEXT NOT NULL DEFAULT '',
    party TEXT NOT NULL DEFAULT '',
    item TEXT NOT NULL,
    item_key TEXT NOT NULL,
    batch TEXT NOT NULL DEFAULT '',
    expiry TEXT NOT NULL DEFAULT '',
    qty REAL NOT NULL DEFAULT 0,
    free_qty REAL NOT NULL DEFAULT 0,
    unit TEXT NOT NULL DEFAULT '',
    rate REAL NOT NULL DEFAULT 0,
    amount REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (bill_key, line)
);
CREATE INDEX IF NOT EXISTS idx_plines_item ON purchase_lines(item_key, date);
CREATE INDEX IF NOT EXISTS idx_plines_expiry ON purchase_lines(expiry);
-- Closing stock of each item, from Tally (per Tally company: older years are often kept as
-- separate companies; only the current one counts, see current_company)
CREATE TABLE IF NOT EXISTS stock_levels (
    company TEXT NOT NULL DEFAULT '',
    item_key TEXT NOT NULL,
    item TEXT NOT NULL,
    qty REAL NOT NULL DEFAULT 0,
    unit TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (company, item_key)
);
-- What each supplier's ledger says in Tally (positive = we have to pay them)
CREATE TABLE IF NOT EXISTS supplier_dues (
    company TEXT NOT NULL DEFAULT '',
    name_key TEXT NOT NULL,
    ledger TEXT NOT NULL,
    amount REAL NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (company, name_key)
);
-- Tally companies seen, with their newest purchase bill (the newest one is the current year)
CREATE TABLE IF NOT EXISTS tally_companies (
    company TEXT PRIMARY KEY,
    last_bill TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
-- Expiry batches typed in by hand, and what was done with the near-expiry ones
CREATE TABLE IF NOT EXISTS expiry_items (
    id TEXT PRIMARY KEY,
    medicine_name TEXT NOT NULL,
    batch TEXT NOT NULL DEFAULT '',
    expiry TEXT NOT NULL,
    qty TEXT NOT NULL DEFAULT '',
    supplier_name TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    added_by_name TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS expiry_done (
    key TEXT PRIMARY KEY,           -- "bill:<bill_key>:<line>" or "own:<id>"
    action TEXT NOT NULL,           -- returned / sold / ignore
    at TEXT NOT NULL,
    by_name TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS h1_register (
    id TEXT PRIMARY KEY,
    date TEXT NOT NULL,
    patient TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    doctor TEXT NOT NULL DEFAULT '',
    medicine_name TEXT NOT NULL,
    quantity TEXT NOT NULL DEFAULT '',
    batch TEXT NOT NULL DEFAULT '',
    bill_no TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    added_by_name TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_h1_date ON h1_register(date);
-- Things to put into Tally; the Tally computer's upload script takes them (two-way Tally)
CREATE TABLE IF NOT EXISTS tally_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,             -- items / order
    title TEXT NOT NULL,
    xml TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'waiting',   -- waiting / sent / done / failed
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    sent_at TEXT,
    done_at TEXT,
    result TEXT NOT NULL DEFAULT '',
    ref TEXT NOT NULL DEFAULT ''    -- e.g. the medicine ids sent
);
"""

MED_COLUMNS = {"salt": "TEXT NOT NULL DEFAULT ''", "h1": "INTEGER NOT NULL DEFAULT 0",
               "in_tally": "INTEGER NOT NULL DEFAULT 0"}
RETURN_COLUMNS = {"credit_status": "TEXT NOT NULL DEFAULT ''",  # '' / received
                  "credit_amount": "TEXT NOT NULL DEFAULT ''", "credit_note": "TEXT NOT NULL DEFAULT ''",
                  "credit_at": "TEXT"}


def migrate(conn: sqlite3.Connection):
    conn.executescript(SCHEMA)
    for table, cols in (("medicines", MED_COLUMNS), ("returns", RETURN_COLUMNS)):
        have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        for col, kind in cols.items():
            if col not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_medicines_salt ON medicines(salt) WHERE salt != ''")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _today() -> str:
    return entry_times.shop_now().strftime("%Y-%m-%d")


def clean_phone(p: str) -> str:
    digits = re.sub(r"\D", "", p or "")
    return digits[-10:] if len(digits) >= 10 and digits.startswith("91") and len(digits) == 12 else digits


def salt_key(salt: str) -> str:
    """Same salt written differently: "Paracetamol 650 mg + Caffeine" == "caffeine+paracetamol 650MG"."""
    parts = [re.sub(r"[^a-z0-9.]", "", p.lower().replace("mg", "")) for p in re.split(r"[+,/&]", salt or "")]
    return "+".join(sorted(p for p in parts if p))


# ---------- Tally data coming in ----------
def keeps_bill_discount(conn: sqlite3.Connection) -> bool:
    """False only while this shop's database update (step 4) was refused: it then works on the old structure."""
    return any(r[1] == "bill_discount" for r in conn.execute("PRAGMA table_info(purchase_lines)"))


def save_purchase_lines(conn: sqlite3.Connection, bill, key_fn, gentle_rest=None):
    """Every batch line of a Tally purchase bill (replaced when the bill comes again, e.g. edited)."""
    if not getattr(bill, "lines", None):
        return
    conn.execute("DELETE FROM purchase_lines WHERE bill_key = ?", (bill.key,))
    off = float(getattr(bill, "discount", 0) or 0)
    more = ", bill_discount" if keeps_bill_discount(conn) else ""
    conn.executemany(
        "INSERT INTO purchase_lines (bill_key, line, date, party, item, item_key, batch, expiry, qty, free_qty, unit, rate, amount"
        f"{more}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?{', ?' if more else ''})",
        [(bill.key, i, bill.date, bill.party, ln["item"], key_fn(ln["item"]), ln["batch"], ln["expiry"],
          ln["qty"], ln["free_qty"], ln["unit"], ln["rate"], ln["amount"], *((off,) if more else ())) for i, ln in enumerate(bill.lines)])


def note_company(conn: sqlite3.Connection, company: str, last_bill: str = ""):
    conn.execute("INSERT INTO tally_companies (company, last_bill, updated_at) VALUES (?, ?, ?)"
                 " ON CONFLICT(company) DO UPDATE SET updated_at = excluded.updated_at,"
                 " last_bill = MAX(tally_companies.last_bill, excluded.last_bill)", (company or "", last_bill or "", _now()))


def current_company(conn: sqlite3.Connection) -> str:
    """The Tally company of this year: the one with the newest purchase bill (then the newest upload)."""
    names = tally_choice.approved(conn)  # only the companies chosen in Settings, once one is on
    only = f" WHERE company IN ({','.join('?' * len(names))})" if names else ""
    x = conn.execute(f"SELECT company FROM tally_companies{only} ORDER BY last_bill DESC, updated_at DESC LIMIT 1", names).fetchone()
    return x["company"] if x else names[0] if names else ""


def stock_map(conn: sqlite3.Connection) -> dict:
    """{item key: (closing qty, unit)} from the current Tally company ({} if Tally never sent stock)."""
    co = current_company(conn)
    rows = conn.execute("SELECT item_key, qty, unit FROM stock_levels WHERE company = ?", (co,)).fetchall()
    if not rows and not tally_choice.approved(conn):  # stock came without a company name
        rows = conn.execute("SELECT item_key, qty, unit FROM stock_levels WHERE company = ''").fetchall()
    return {r["item_key"]: (r["qty"], r["unit"]) for r in rows}


def save_stock_levels(conn: sqlite3.Connection, stock: list, key_fn, company: str = ""):
    """Closing stock from Tally: this company's full list replaces its old one."""
    if not stock:
        return 0
    now = _now()
    company = company or ""
    note_company(conn, company)
    conn.execute("DELETE FROM stock_levels WHERE company = ?", (company,))
    rows = {}
    for name, qty, unit in stock:
        k = key_fn(name)
        if k:
            rows[k] = (company, k, name, qty, unit, now)
    conn.executemany("INSERT INTO stock_levels (company, item_key, item, qty, unit, updated_at) VALUES (?, ?, ?, ?, ?, ?)", rows.values())
    return len(rows)


def save_dues(conn: sqlite3.Connection, dues: list, key_fn, company: str = ""):
    if not dues:
        return 0
    now = _now()
    company = company or ""
    note_company(conn, company)
    conn.execute("DELETE FROM supplier_dues WHERE company = ?", (company,))
    conn.executemany("INSERT OR REPLACE INTO supplier_dues (company, name_key, ledger, amount, updated_at) VALUES (?, ?, ?, ?, ?)",
                     [(company, key_fn(n), n, amt, now) for n, amt in dues if key_fn(n)])
    return len(dues)


def dues_map(conn: sqlite3.Connection) -> dict:
    co = current_company(conn)
    rows = conn.execute("SELECT * FROM supplier_dues WHERE company = ?", (co,)).fetchall()
    if not rows and not tally_choice.approved(conn):
        rows = conn.execute("SELECT * FROM supplier_dues WHERE company = ''").fetchall()
    return {r["name_key"]: dict(r) for r in rows}


def mark_in_tally(conn: sqlite3.Connection, items: list, key_fn):
    """Stock items seen in Tally (for "new medicines not in Tally yet")."""
    if not items:
        return
    keys = [(key_fn(n),) for n, _g in items if key_fn(n)]
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS _seen_items (k TEXT PRIMARY KEY)")
    conn.execute("DELETE FROM _seen_items")
    conn.executemany("INSERT OR IGNORE INTO _seen_items (k) VALUES (?)", keys)
    conn.execute("UPDATE medicines SET in_tally = 1 WHERE in_tally = 0 AND sbkey(name) IN (SELECT k FROM _seen_items)")
    conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('tally_items_seen_at', ?)", (_now(),))


# ---------- Expiry ----------
def expiry_list(conn: sqlite3.Connection, months: int, find_supplier) -> dict:
    """Batches expiring within `months` that are probably still on the shelf. Batches from Tally bills that have
    already expired are left out (owner's rule: old bills are kept for rates, their old expiry means nothing);
    a batch typed in by hand stays until it is marked done.
    With Tally's closing stock: the stock is taken to be from the newest bills (first in, first out)."""
    today = entry_times.shop_now().date().strftime("%Y-%m-%d")
    limit = (entry_times.shop_now().date() + timedelta(days=31 * months)).strftime("%Y-%m-%d")
    done = {r["key"]: r["action"] for r in conn.execute("SELECT key, action FROM expiry_done")}
    stock = stock_map(conn)
    have_stock = bool(stock)
    out = []
    ours, names_ = tally_choice.only_ours(conn)
    near_keys = {r["item_key"] for r in conn.execute(
        f"SELECT DISTINCT item_key FROM purchase_lines WHERE expiry >= ? AND expiry <= ?{ours}", (today, limit, *names_))}
    for k in near_keys:
        left = stock.get(k, (0, ""))[0] if have_stock else None
        if have_stock and left <= 0:
            continue
        lines = conn.execute(f"SELECT * FROM purchase_lines WHERE item_key = ?{ours} ORDER BY date DESC, bill_key DESC, line", (k, *names_)).fetchall()
        for ln in lines:
            if have_stock:
                if left <= 0:
                    break
                take = min(left, ln["qty"] or 0)
                left -= take
            else:
                take = None
                if ln["date"] and ln["date"] < (entry_times.shop_now().date() - timedelta(days=540)).strftime("%Y-%m-%d"):
                    continue  # bought long ago: probably sold
            if not ln["expiry"] or not today <= ln["expiry"] <= limit:
                continue
            key = f"bill:{ln['bill_key']}:{ln['line']}"
            if key in done:
                continue
            out.append({"key": key, "item": ln["item"], "batch": ln["batch"], "expiry": ln["expiry"],
                        "qty": take, "bought_qty": ln["qty"], "unit": ln["unit"], "rate": ln["rate"],
                        "party": ln["party"], "bought_on": ln["date"], "source": "tally"})
    for r in conn.execute("SELECT * FROM expiry_items WHERE expiry <= ?", (limit,)):
        key = f"own:{r['id']}"
        if key in done:
            continue
        out.append({"key": key, "id": r["id"], "item": r["medicine_name"], "batch": r["batch"], "expiry": r["expiry"],
                    "qty": r["qty"], "bought_qty": None, "unit": "", "rate": 0, "party": r["supplier_name"],
                    "bought_on": "", "source": "own"})
    names = {}
    for x in out:
        p = x["party"]
        if p not in names:
            sid = find_supplier(conn, p) if p else None
            names[p] = conn.execute("SELECT name FROM suppliers WHERE id = ?", (sid,)).fetchone()["name"] if sid else p
        x["supplier"] = names[p]
        x["expired"] = x["expiry"] < _today()
    out.sort(key=lambda x: (x["expiry"], x["item"]))
    return {"items": out, "have_stock": have_stock, "have_batches": conn.execute(
        f"SELECT 1 FROM purchase_lines WHERE expiry != ''{ours} LIMIT 1", names_).fetchone() is not None}


# ---------- Two-way Tally: what is sent ----------
def items_xml(names: List[str], unit: str = "") -> str:
    """Tally import: create these stock items."""
    items = "".join(
        f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><STOCKITEM NAME="{escape(n)}" ACTION="Create">'
        f'<NAME.LIST><NAME>{escape(n)}</NAME></NAME.LIST>'
        + (f"<BASEUNITS>{escape(unit)}</BASEUNITS>" if unit else "")
        + "</STOCKITEM></TALLYMESSAGE>" for n in names)
    return ("<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><IMPORTDATA>"
            "<REQUESTDESC><REPORTNAME>All Masters</REPORTNAME></REQUESTDESC>"
            f"<REQUESTDATA>{items}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>")


_QTY_NUM = re.compile(r"\d+(?:\.\d+)?")


def order_qty_number(text: str) -> float:
    """ "10 strips" -> 10, "2x10" -> 2, "" -> 1 (one of the item's unit)."""
    m = _QTY_NUM.search(text or "")
    return float(m.group(0)) if m else 1.0


def order_xml(party: str, lines: List[dict], when: date, number: str, voucher_type: str = "Purchase Order") -> str:
    """Tally import: a Purchase Order voucher for one supplier (no rates: the bill brings them)."""
    d = when.strftime("%Y%m%d")
    inv = "".join(
        "<ALLINVENTORYENTRIES.LIST>"
        f"<STOCKITEMNAME>{escape(ln['item'])}</STOCKITEMNAME><ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>"
        f"<ACTUALQTY> {ln['qty']:g}</ACTUALQTY><BILLEDQTY> {ln['qty']:g}</BILLEDQTY>"
        f"<BATCHALLOCATIONS.LIST><ORDERNO>{escape(number)}</ORDERNO><ORDERDUEDATE P=\"{when:%d-%b-%Y}\">{when:%d-%b-%Y}</ORDERDUEDATE>"
        f"<ACTUALQTY> {ln['qty']:g}</ACTUALQTY><BILLEDQTY> {ln['qty']:g}</BILLEDQTY></BATCHALLOCATIONS.LIST>"
        "</ALLINVENTORYENTRIES.LIST>" for ln in lines)
    vch = (f'<TALLYMESSAGE xmlns:UDF="TallyUDF"><VOUCHER VCHTYPE="{escape(voucher_type)}" ACTION="Create" OBJVIEW="Invoice Voucher View">'
           f"<DATE>{d}</DATE><VOUCHERTYPENAME>{escape(voucher_type)}</VOUCHERTYPENAME><VOUCHERNUMBER>{escape(number)}</VOUCHERNUMBER>"
           f"<PARTYLEDGERNAME>{escape(party)}</PARTYLEDGERNAME><PERSISTEDVIEW>Invoice Voucher View</PERSISTEDVIEW>"
           f"<ISINVOICE>Yes</ISINVOICE><NARRATION>From Stockbook</NARRATION>"
           f"<LEDGERENTRIES.LIST><LEDGERNAME>{escape(party)}</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><ISPARTYLEDGER>Yes</ISPARTYLEDGER></LEDGERENTRIES.LIST>"
           f"{inv}</VOUCHER></TALLYMESSAGE>")
    return ("<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><IMPORTDATA>"
            "<REQUESTDESC><REPORTNAME>Vouchers</REPORTNAME></REQUESTDESC>"
            f"<REQUESTDATA>{vch}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>")


def tally_answer(text: str) -> dict:
    """Tally's answer to an import: {"ok", "created", "altered", "errors", "message"}."""
    def num(tag):
        m = re.search(rf"<{tag}>\s*(\d+)\s*</{tag}>", text or "", re.I)
        return int(m.group(1)) if m else 0
    errs = re.findall(r"<LINEERROR>(.*?)</LINEERROR>", text or "", re.I | re.S)
    created, altered, errors = num("CREATED"), num("ALTERED"), num("ERRORS")
    msg = "; ".join(e.strip() for e in errs)[:500]
    ok = not errs and errors == 0 and (created + altered + num("COMBINED") + num("IGNORED")) > 0
    return {"ok": ok, "created": created, "altered": altered, "errors": errors or len(errs), "message": msg}


# ---------- The web part ----------
class CustomerOrderIn(BaseModel):
    customer: str
    phone: str = ""
    medicine_id: Optional[str] = None
    medicine_name: str
    quantity: str = ""
    note: str = ""
    advance: str = ""
    note_on_board: bool = True
    category: str = ""


class CustomerOrderPatch(BaseModel):
    status: Optional[str] = None
    customer: Optional[str] = None
    phone: Optional[str] = None
    medicine_name: Optional[str] = None
    quantity: Optional[str] = None
    note: Optional[str] = None
    advance: Optional[str] = None
    told: Optional[bool] = None


class RefillIn(BaseModel):
    customer: str
    phone: str = ""
    medicines: str = ""
    every_days: int = 30
    next_due: Optional[str] = None
    note: str = ""


class RefillPatch(BaseModel):
    customer: Optional[str] = None
    phone: Optional[str] = None
    medicines: Optional[str] = None
    every_days: Optional[int] = None
    next_due: Optional[str] = None
    note: Optional[str] = None
    active: Optional[bool] = None


class ExpiryIn(BaseModel):
    medicine_name: str
    batch: str = ""
    expiry: str
    qty: str = ""
    supplier_name: str = ""


class ExpiryDoneIn(BaseModel):
    keys: List[str]
    action: str = "returned"   # returned / sold / ignore / undo


class SaltIn(BaseModel):
    medicine_id: str
    salt: str = ""
    h1: Optional[bool] = None


class SaltPasteIn(BaseModel):
    text: str


class H1In(BaseModel):
    date: Optional[str] = None
    patient: str
    address: str = ""
    doctor: str = ""
    medicine_name: str
    quantity: str = ""
    batch: str = ""
    bill_no: str = ""


class CreditIn(BaseModel):
    ids: List[str]
    received: bool = True
    amount: str = ""
    note: str = ""


class TallyOrderIn(BaseModel):
    supplier_id: str
    log_ids: List[str] = []


class TallyItemsIn(BaseModel):
    medicine_ids: List[str] = []
    unit: str = ""


class TallyJobResult(BaseModel):
    id: int
    answer: str = ""
    error: str = ""


def make_router(d) -> APIRouter:
    """d: what the main server shares (database, users, activity log, helpers)."""
    r = APIRouter()
    get_db, user_dep, admin_dep = d["get_db"], d["get_current_user"], d["require_admin"]
    log, new_id, key = d["log_activity"], d["new_id"], d["search_key"]
    quick_undo = d.get("quick_undo", lambda aid, user: None)

    def _row(x):
        return dict(x) if x is not None else None

    # ----- Lost sales -----
    @r.get("/reports/lost-sales")
    def lost_sales(days: int = 30, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Most asked-for items that weren't in stock (each noted item = one time a customer asked)."""
        days = max(1, min(days, 730))
        since = (entry_times.shop_now().date() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        rows = conn.execute(
            "SELECT COALESCE(l.medicine_id, 'n:' || sbkey(l.medicine_name)) AS k, MAX(l.medicine_name) AS name,"
            " COUNT(*) AS times, COUNT(DISTINCT l.date) AS days, MAX(l.date) AS last, MIN(l.date) AS first,"
            " SUM(CASE WHEN l.ordered_supplier_id IS NOT NULL THEN 1 ELSE 0 END) AS ordered,"
            " MAX(l.medicine_id) AS medicine_id, COUNT(DISTINCT l.added_by_id) AS people"
            " FROM logs l WHERE l.date >= ? GROUP BY k ORDER BY times DESC, last DESC LIMIT 500", (since,)).fetchall()
        stock = stock_map(conn)
        out = []
        for x in rows:
            med = conn.execute("SELECT m.company, m.salt, s.name AS supplier FROM medicines m LEFT JOIN suppliers s ON s.id = m.default_supplier_id"
                               " WHERE m.id = ?", (x["medicine_id"],)).fetchone() if x["medicine_id"] else None
            st = stock.get(key(x["name"]))
            out.append({"name": x["name"], "medicine_id": x["medicine_id"], "times": x["times"], "days": x["days"],
                        "first": x["first"], "last": x["last"], "ordered": x["ordered"], "people": x["people"],
                        "company": med["company"] if med else "", "supplier": med["supplier"] if med else "",
                        "stock": st[0] if st else None, "unit": st[1] if st else ""})
        total = conn.execute("SELECT COUNT(*) FROM logs WHERE date >= ?", (since,)).fetchone()[0]
        return {"days": days, "since": since, "total": total, "items": out}

    # ----- Customer orders -----
    ORDER_LABELS = {"status": "Status", "customer": "Customer", "phone": "Phone", "medicine_name": "Medicine", "quantity": "Quantity",
                    "note": "Note", "advance": "Advance"}

    def _order_money(o) -> tuple:
        """The fields about money. With an advance taken also how many were ordered, and that the order was closed."""
        if not (o["advance"] or "").strip():
            return ("advance",)
        return ("advance", "quantity") + (("status",) if o["status"] in ("given", "cancelled") else ())

    def _order(conn, oid):
        o = _row(conn.execute("SELECT * FROM customer_orders WHERE id = ?", (oid,)).fetchone())
        if not o:
            raise HTTPException(status_code=404, detail="Not found")
        return o

    @r.get("/customer-orders")
    def list_orders(show: str = "open", user: dict = Depends(user_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        if show == "open":
            q = "SELECT * FROM customer_orders WHERE status IN ('waiting', 'arrived') ORDER BY status = 'arrived' DESC, created_at DESC"
        else:
            q = "SELECT * FROM customer_orders WHERE status IN ('given', 'cancelled') ORDER BY COALESCE(done_at, created_at) DESC LIMIT 300"
        return [dict(x) for x in conn.execute(q)]

    @r.post("/customer-orders")
    def add_order(p: CustomerOrderIn, user: dict = Depends(user_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        if not p.customer.strip() or not p.medicine_name.strip():
            raise HTTPException(status_code=400, detail="Customer name and medicine are needed")
        oid = new_id()
        log_id = None
        if p.note_on_board:
            log_id = d["note_on_board"](conn, user, p.medicine_id, p.medicine_name.strip(), p.quantity.strip(), p.category)
        conn.execute("INSERT INTO customer_orders (id, customer, phone, medicine_id, medicine_name, quantity, note, advance, log_id,"
                     " created_at, added_by_name) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (oid, p.customer.strip(), clean_phone(p.phone), p.medicine_id, p.medicine_name.strip(), p.quantity.strip(),
                      p.note.strip(), p.advance.strip(), log_id, _now(), user["name"]))
        log(conn, user, "Customer order", f"{p.medicine_name.strip()} for {p.customer.strip()}")
        return _order(conn, oid)

    @r.patch("/customer-orders/{oid}")
    def change_order(oid: str, p: CustomerOrderPatch, user: dict = Depends(user_dep), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        o = _order(conn, oid)
        sets = {}
        for f in ("customer", "medicine_name", "quantity", "note", "advance"):
            v = getattr(p, f)
            if v is not None:
                sets[f] = v.strip()
        if p.phone is not None:
            sets["phone"] = clean_phone(p.phone)
        if p.status is not None:
            sets["status"] = p.status
        sets = conflicts.combine(conn, log, user, saw, f"{o['medicine_name']} for {o['customer']}", o, sets, ORDER_LABELS,
                                 money=_order_money(o), rec=f"order:{oid}")
        if p.told:
            sets["told_at"] = _now()
        if p.status is not None:
            if p.status not in ("waiting", "arrived", "given", "cancelled"):
                raise HTTPException(status_code=400, detail="Unknown status")
        if "status" in sets:  # not when someone else's newer status stays
            if p.status == "arrived" and not o["arrived_at"]:
                sets["arrived_at"] = _now()
            if p.status in ("given", "cancelled"):
                sets["done_at"] = _now()
            if p.status == "waiting":
                sets.update({"arrived_at": None, "done_at": None, "told_at": None})
        if sets:
            conn.execute(f"UPDATE customer_orders SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?", (*sets.values(), oid))
            if "status" in sets:
                log(conn, user, f"Customer order {p.status}", f"{o['medicine_name']} for {o['customer']}")
        return _order(conn, oid)

    @r.delete("/customer-orders/{oid}")
    def delete_order(oid: str, user: dict = Depends(user_dep), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        o = _order(conn, oid)
        conflicts.still_same(conn, log, user, saw, f"{o['medicine_name']} for {o['customer']}", o, ORDER_LABELS,
                             money=_order_money(o), rec=f"order:{oid}", need_seen=("advance",))
        conn.execute("DELETE FROM customer_orders WHERE id = ?", (oid,))
        aid = log(conn, user, "Deleted customer order", f"{o['medicine_name']} for {o['customer']}")
        return {"ok": True, "quick_undo": quick_undo(aid, user)}

    # ----- Refill reminders -----
    def _refill(conn, rid):
        x = _row(conn.execute("SELECT * FROM refills WHERE id = ?", (rid,)).fetchone())
        if not x:
            raise HTTPException(status_code=404, detail="Not found")
        return x

    def _date_ok(s: Optional[str]) -> Optional[str]:
        if not s:
            return None
        try:
            return datetime.strptime(s[:10], "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Date must look like 2026-12-31")

    @r.get("/refills")
    def list_refills(user: dict = Depends(user_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        return [dict(x) for x in conn.execute("SELECT * FROM refills ORDER BY active DESC, next_due, customer")]

    @r.post("/refills")
    def add_refill(p: RefillIn, user: dict = Depends(user_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        if not p.customer.strip():
            raise HTTPException(status_code=400, detail="Customer name is needed")
        every = max(1, min(p.every_days, 365))
        due = _date_ok(p.next_due) or (entry_times.shop_now().date() + timedelta(days=every)).strftime("%Y-%m-%d")
        rid = new_id()
        conn.execute("INSERT INTO refills (id, customer, phone, medicines, every_days, next_due, note, created_at, added_by_name)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (rid, p.customer.strip(), clean_phone(p.phone), p.medicines.strip(), every, due, p.note.strip(), _now(), user["name"]))
        log(conn, user, "Refill reminder added", p.customer.strip())
        return _refill(conn, rid)

    @r.patch("/refills/{rid}")
    def change_refill(rid: str, p: RefillPatch, user: dict = Depends(user_dep), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        x = _refill(conn, rid)
        sets = {}
        for f in ("customer", "medicines", "note"):
            v = getattr(p, f)
            if v is not None:
                sets[f] = v.strip()
        if p.phone is not None:
            sets["phone"] = clean_phone(p.phone)
        if p.every_days is not None:
            sets["every_days"] = max(1, min(p.every_days, 365))
        if p.next_due is not None:
            sets["next_due"] = _date_ok(p.next_due)
        if p.active is not None:
            sets["active"] = 1 if p.active else 0
        sets = conflicts.combine(conn, log, user, saw, f"Reminder for {x['customer']}", x, sets, {
            "customer": "Customer", "phone": "Phone", "medicines": "Medicines", "note": "Note", "every_days": "Every how many days",
            "next_due": "Next due", "active": "Active"})
        if sets:
            conn.execute(f"UPDATE refills SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?", (*sets.values(), rid))
        return _refill(conn, rid)

    @r.post("/refills/{rid}/reminded")
    def refill_reminded(rid: str, user: dict = Depends(user_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        _refill(conn, rid)
        conn.execute("UPDATE refills SET reminded_at = ? WHERE id = ?", (_now(), rid))
        return _refill(conn, rid)

    @r.post("/refills/{rid}/done")
    def refill_done(rid: str, user: dict = Depends(user_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """The customer took the medicines: the next reminder is due after `every_days` from today."""
        x = _refill(conn, rid)
        nxt = (entry_times.shop_now().date() + timedelta(days=x["every_days"])).strftime("%Y-%m-%d")
        conn.execute("UPDATE refills SET last_done = ?, next_due = ?, reminded_at = NULL WHERE id = ?", (_today(), nxt, rid))
        log(conn, user, "Refill given", x["customer"])
        return _refill(conn, rid)

    @r.delete("/refills/{rid}")
    def delete_refill(rid: str, user: dict = Depends(user_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        x = _refill(conn, rid)
        conn.execute("DELETE FROM refills WHERE id = ?", (rid,))
        aid = log(conn, user, "Deleted refill reminder", x["customer"])
        return {"ok": True, "quick_undo": quick_undo(aid, user)}

    # ----- Expiry -----
    @r.get("/expiry")
    def get_expiry(months: int = 3, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        res = expiry_list(conn, max(0, min(months, 24)), d["find_supplier"])
        st = conn.execute("SELECT MAX(updated_at) FROM stock_levels WHERE company = ?", (current_company(conn),)).fetchone()[0]
        return {**res, "months": months, "stock_updated": st or ""}

    @r.post("/expiry")
    def add_expiry(p: ExpiryIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        from tally_import import tally_expiry
        exp = tally_expiry(p.expiry)
        if not p.medicine_name.strip() or not exp:
            raise HTTPException(status_code=400, detail="Medicine and expiry (e.g. 03/2027) are needed")
        eid = new_id()
        conn.execute("INSERT INTO expiry_items (id, medicine_name, batch, expiry, qty, supplier_name, created_at, added_by_name)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (eid, p.medicine_name.strip(), p.batch.strip(), exp, p.qty.strip(), p.supplier_name.strip(), _now(), admin["name"]))
        log(conn, admin, "Expiry batch added", f"{p.medicine_name.strip()} {exp}")
        return {"id": eid, "expiry": exp}

    @r.post("/expiry/done")
    def expiry_done(p: ExpiryDoneIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        if p.action == "undo":
            conn.executemany("DELETE FROM expiry_done WHERE key = ?", [(k,) for k in p.keys])
        else:
            if p.action not in ("returned", "sold", "ignore"):
                raise HTTPException(status_code=400, detail="Unknown action")
            conn.executemany("INSERT OR REPLACE INTO expiry_done (key, action, at, by_name) VALUES (?, ?, ?, ?)",
                             [(k, p.action, _now(), admin["name"]) for k in p.keys])
        return {"ok": True, "count": len(p.keys)}

    # ----- Substitutes (same salt) -----
    @r.get("/substitutes")
    def substitutes(medicine_id: Optional[str] = None, name: str = "", user: dict = Depends(user_dep),
                    conn: sqlite3.Connection = Depends(get_db, scope="function")):
        m = None
        if medicine_id:
            m = conn.execute("SELECT id, name, salt FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
        if not m and name.strip():
            m = conn.execute("SELECT id, name, salt FROM medicines WHERE sbkey(name) = ? LIMIT 1", (key(name),)).fetchone()
        if not m or not (m["salt"] or "").strip():
            return {"salt": "", "items": []}
        sk = salt_key(m["salt"])
        stock = {k: v[0] for k, v in stock_map(conn).items()}
        items = []
        for x in conn.execute("SELECT id, name, company, salt FROM medicines WHERE salt != '' AND id != ?", (m["id"],)):
            if salt_key(x["salt"]) == sk:
                items.append({"id": x["id"], "name": x["name"], "company": x["company"], "stock": stock.get(key(x["name"]))})
        items.sort(key=lambda x: (-(x["stock"] or 0), d["natural_key"](x["name"])))
        return {"salt": m["salt"], "items": items[:50]}

    @r.put("/medicines-salt")
    def set_salt(p: SaltIn, admin: dict = Depends(admin_dep), saw: dict = Depends(conflicts.seen), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        m = conn.execute("SELECT name, salt, h1 FROM medicines WHERE id = ?", (p.medicine_id,)).fetchone()
        if not m:
            raise HTTPException(status_code=404, detail="Medicine not found")
        new = {"salt": " ".join(p.salt.split()), **({} if p.h1 is None else {"h1": 1 if p.h1 else 0})}
        new = conflicts.combine(conn, log, admin, saw, m["name"], dict(m), new, {"salt": "Salt", "h1": "Schedule H1"})
        if "salt" in new:
            conn.execute("UPDATE medicines SET salt = ? WHERE id = ?", (new["salt"], p.medicine_id))
        if "h1" in new:
            conn.execute("UPDATE medicines SET h1 = ? WHERE id = ?", (new["h1"], p.medicine_id))
        if new:
            log(conn, admin, "Changed salt", f"{m['name']}: {new.get('salt', m['salt'])}")
        return {"ok": True}

    @r.post("/medicines-salt/paste")
    def paste_salts(p: SaltPasteIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Lines of "MEDICINE NAME <tab or => or ;> SALT" (e.g. copied from Excel). Adding "H1" at the end marks Schedule H1."""
        done, missing = 0, []
        for line in p.text.splitlines():
            parts = [x.strip() for x in re.split(r"\t|=>|;|\|", line) if x.strip()]
            if len(parts) < 2:
                continue
            name, salt = parts[0], parts[1]
            h1 = any(x.upper().replace(" ", "") in ("H1", "SCHEDULEH1") for x in parts[2:])
            m = conn.execute("SELECT id FROM medicines WHERE sbkey(name) = ? LIMIT 1", (key(name),)).fetchone()
            if not m:
                missing.append(name)
                continue
            conn.execute("UPDATE medicines SET salt = ?" + (", h1 = 1" if h1 else "") + " WHERE id = ?", (" ".join(salt.split()), m["id"]))
            done += 1
        log(conn, admin, "Pasted salts", f"{done} medicines")
        return {"updated": done, "not_found": missing[:50], "not_found_count": len(missing)}

    # ----- Schedule H1 register -----
    @r.get("/h1")
    def list_h1(month: str = "", user: dict = Depends(user_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        month = month or entry_times.shop_now().strftime("%Y-%m")
        rows = conn.execute("SELECT * FROM h1_register WHERE substr(date, 1, 7) = ? ORDER BY date, created_at", (month,)).fetchall()
        return {"month": month, "items": [dict(x) for x in rows]}

    @r.get("/h1/medicines")
    def h1_medicines(user: dict = Depends(user_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        return [x["name"] for x in conn.execute("SELECT name FROM medicines WHERE h1 = 1 ORDER BY name")]

    @r.post("/h1")
    def add_h1(p: H1In, user: dict = Depends(user_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        if not p.patient.strip() or not p.medicine_name.strip():
            raise HTTPException(status_code=400, detail="Patient name and medicine are needed")
        hid = new_id()
        day = _date_ok(p.date) or _today()
        conn.execute("INSERT INTO h1_register (id, date, patient, address, doctor, medicine_name, quantity, batch, bill_no, created_at, added_by_name)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (hid, day, p.patient.strip(), p.address.strip(), p.doctor.strip(), p.medicine_name.strip(), p.quantity.strip(),
                      p.batch.strip(), p.bill_no.strip(), _now(), user["name"]))
        conn.execute("UPDATE medicines SET h1 = 1 WHERE sbkey(name) = ? AND h1 = 0", (key(p.medicine_name),))
        log(conn, user, "H1 register entry", f"{p.medicine_name.strip()} for {p.patient.strip()}")
        return dict(conn.execute("SELECT * FROM h1_register WHERE id = ?", (hid,)).fetchone())

    @r.delete("/h1/{hid}")
    def delete_h1(hid: str, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        x = conn.execute("SELECT medicine_name, patient FROM h1_register WHERE id = ?", (hid,)).fetchone()
        if not x:
            raise HTTPException(status_code=404, detail="Not found")
        conn.execute("DELETE FROM h1_register WHERE id = ?", (hid,))
        aid = log(conn, admin, "Deleted H1 register entry", f"{x['medicine_name']} for {x['patient']}")
        return {"ok": True, "quick_undo": quick_undo(aid, admin)}

    # ----- Supplier dues and credit notes -----
    @r.get("/reports/suppliers")
    def supplier_money(admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Per supplier: what Tally says we owe, and returned items whose credit note hasn't come."""
        dues = dues_map(conn)
        sups = {x["id"]: x["name"] for x in conn.execute("SELECT id, name FROM suppliers")}
        out = {}
        for sid, name in sups.items():
            due = dues.pop(key(name), None)
            out[sid] = {"supplier_id": sid, "name": name, "due": due["amount"] if due else None, "credit_pending": [], "credit_value": 0.0, "not_counted": 0}
        for x in dues.values():  # ledgers in Tally without a supplier here
            sid = d["find_supplier"](conn, x["ledger"])
            if sid and sid in out and out[sid]["due"] is None:
                out[sid]["due"] = x["amount"]
        for x in conn.execute("SELECT id, supplier_id, medicine_name, quantity, mrp, returned_at FROM returns"
                              " WHERE status = 'returned' AND credit_status != 'received' AND supplier_id IS NOT NULL"
                              " AND returned_at >= ?", ((entry_times.shop_now().date() - timedelta(days=365)).isoformat(),)):
            if x["supplier_id"] in out:
                o = out[x["supplier_id"]]
                p = money.line_paise(x["mrp"], x["quantity"])  # None: no MRP, or a text that can't be read for sure
                o["credit_pending"].append({**dict(x), "value": None if p is None else money.rupees(p)})
                o["credit_value"] = money.rupees(money.paise(o["credit_value"]) + (p or 0))
                o["not_counted"] += p is None
        rows = [o for o in out.values() if o["due"] or o["credit_pending"]]
        rows.sort(key=lambda o: (-abs(o["due"] or 0), d["natural_key"](o["name"])))
        updated = conn.execute("SELECT MAX(updated_at) FROM supplier_dues WHERE company = ?", (current_company(conn),)).fetchone()[0]
        # Tally's plus and minus are not checked yet (the Tally audit): the app must not call the dues a sure total
        return {"suppliers": rows, "dues_updated": updated or "", "dues_checked": False}

    @r.post("/returns-credit")
    def credit_note(p: CreditIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        if p.received:
            other = conn.execute("SELECT medicine_name, credit_amount FROM returns WHERE credit_status = 'received' AND credit_amount != ? "
                                 f"AND id IN ({','.join('?' * len(p.ids))})", (p.amount.strip(), *p.ids)).fetchone()
            if other:
                raise HTTPException(status_code=409, detail=f"{other['medicine_name']} is already marked received (₹{other['credit_amount'] or '0'}). "
                                                            "Nothing was changed. Mark it not received first.")
            conn.executemany("UPDATE returns SET credit_status = 'received', credit_amount = ?, credit_note = ?, credit_at = ? WHERE id = ?",
                             [(p.amount.strip(), p.note.strip(), _now(), i) for i in p.ids])
        else:
            conn.executemany("UPDATE returns SET credit_status = '', credit_amount = '', credit_note = '', credit_at = NULL WHERE id = ?",
                             [(i,) for i in p.ids])
        log(conn, admin, "Credit note received" if p.received else "Credit note not received",
            f"{len(p.ids)} items" + (f", ₹{p.amount.strip()}" if p.amount.strip() else ""))
        return {"ok": True}

    # ----- Two-way Tally -----
    def _job(conn, kind, title, xml, user, ref=""):
        conn.execute("INSERT INTO tally_jobs (kind, title, xml, created_at, created_by, ref) VALUES (?, ?, ?, ?, ?, ?)",
                     (kind, title, xml, _now(), user["name"], ref))
        jid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        d["wake_agent"](conn)
        return jid

    @r.get("/tally/jobs")
    def list_jobs(admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        rows = conn.execute("SELECT id, kind, title, status, created_at, created_by, sent_at, done_at, result FROM tally_jobs"
                            " ORDER BY id DESC LIMIT 50").fetchall()
        seen = conn.execute("SELECT value FROM settings WHERE key = 'tally_items_seen_at'").fetchone()
        new_meds = conn.execute("SELECT COUNT(*) FROM medicines WHERE in_tally = 0").fetchone()[0] if seen else None
        ver = conn.execute("SELECT value FROM settings WHERE key = 'tally_agent_version'").fetchone()
        return {"jobs": [dict(x) for x in rows], "new_medicines": new_meds, "agent_version": ver["value"] if ver else None,  # None: the Tally computer never checked in since
                "script_version": d.get("script_version", lambda: "")()}

    @r.get("/tally/new-medicines")
    def new_medicines(admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Medicines in Stockbook that Tally doesn't have yet (known after one sync with stock items)."""
        if not conn.execute("SELECT 1 FROM settings WHERE key = 'tally_items_seen_at'").fetchone():
            return {"known": False, "items": []}
        rows = conn.execute("SELECT id, name, company FROM medicines WHERE in_tally = 0 ORDER BY name LIMIT 1000").fetchall()
        return {"known": True, "items": [dict(x) for x in rows]}

    @r.post("/tally/send-medicines")
    def send_medicines(p: TallyItemsIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        if not p.medicine_ids:
            raise HTTPException(status_code=400, detail="Choose the medicines to send")
        names = [x["name"] for i in p.medicine_ids[:500]
                 for x in [conn.execute("SELECT name FROM medicines WHERE id = ?", (i,)).fetchone()] if x]
        if not names:
            raise HTTPException(status_code=404, detail="Medicines not found")
        jid = _job(conn, "items", f"{len(names)} new medicine{'s' if len(names) > 1 else ''}: {', '.join(names[:3])}"
                   + ("…" if len(names) > 3 else ""), items_xml(names, p.unit.strip()), admin, json.dumps(p.medicine_ids[:500]))
        log(conn, admin, "Sent medicines to Tally", f"{len(names)} medicines")
        return {"job": jid}

    @r.post("/tally/send-order")
    def send_order(p: TallyOrderIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Today's list for one supplier -> a Purchase Order in Tally."""
        sup = conn.execute("SELECT name FROM suppliers WHERE id = ?", (p.supplier_id,)).fetchone()
        if not sup:
            raise HTTPException(status_code=404, detail="Supplier not found")
        lines = []
        for lid in p.log_ids[:300]:
            x = conn.execute("SELECT medicine_name, quantity, order_qty FROM logs WHERE id = ?", (lid,)).fetchone()
            if x:
                lines.append({"item": x["medicine_name"], "qty": order_qty_number(x["order_qty"] or x["quantity"] or "")})
        if not lines:
            raise HTTPException(status_code=400, detail="No items to send")
        number = f"SB-{entry_times.shop_now():%y%m%d-%H%M%S}"
        jid = _job(conn, "order", f"Purchase order {number} — {sup['name']} ({len(lines)} items)",
                   order_xml(sup["name"], lines, entry_times.shop_now().date(), number), admin)
        log(conn, admin, "Sent order to Tally", f"{sup['name']}: {len(lines)} items")
        return {"job": jid, "number": number}

    @r.post("/tally/jobs/{jid}/retry")
    def retry_job(jid: int, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        conn.execute("UPDATE tally_jobs SET status = 'waiting', result = '', sent_at = NULL, done_at = NULL WHERE id = ?", (jid,))
        d["wake_agent"](conn)
        return {"ok": True}

    @r.delete("/tally/jobs/{jid}")
    def cancel_job(jid: int, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        conn.execute("DELETE FROM tally_jobs WHERE id = ? AND status != 'sent'", (jid,))
        return {"ok": True}

    # For the Tally computer (upload key): take the waiting jobs, then report Tally's answer
    @r.get("/tally/agent-jobs")
    def agent_jobs(request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
        d["check_agent_key"](conn, request)
        stale = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
        conn.execute("UPDATE tally_jobs SET status = 'waiting' WHERE status = 'sent' AND sent_at < ?", (stale,))  # computer went off
        rows = conn.execute("SELECT id, kind, xml FROM tally_jobs WHERE status = 'waiting' ORDER BY id LIMIT 10").fetchall()
        if rows:
            conn.executemany("UPDATE tally_jobs SET status = 'sent', sent_at = ? WHERE id = ?", [(_now(), x["id"]) for x in rows])
        return {"jobs": [dict(x) for x in rows]}

    @r.post("/tally/agent-jobs/result")
    def agent_job_result(p: TallyJobResult, request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
        d["check_agent_key"](conn, request)
        job = conn.execute("SELECT kind, ref FROM tally_jobs WHERE id = ?", (p.id,)).fetchone()
        if not job:
            return {"ok": False}
        if p.error == "TALLY_CLOSED":  # Tally wasn't open: try again next time
            conn.execute("UPDATE tally_jobs SET status = 'waiting', sent_at = NULL, result = ? WHERE id = ?",
                         ("Tally is not open on the shop computer — will send when it is", p.id))
            return {"ok": True, "status": "waiting"}
        if p.error:
            res = {"ok": False, "message": p.error[:500]}
        else:
            res = tally_answer(p.answer)
        status = "done" if res["ok"] else "failed"
        text = (f"Tally: {res.get('created', 0)} made, {res.get('altered', 0)} changed" if res["ok"]
                else (res.get("message") or "Tally didn't take it (no error text)"))
        conn.execute("UPDATE tally_jobs SET status = ?, done_at = ?, result = ? WHERE id = ?", (status, _now(), text, p.id))
        if res["ok"] and job["kind"] == "items" and job["ref"]:
            try:
                ids = json.loads(job["ref"])
                conn.executemany("UPDATE medicines SET in_tally = 1 WHERE id = ?", [(i,) for i in ids])
            except ValueError:
                pass
        return {"ok": True, "status": status}

    return r
