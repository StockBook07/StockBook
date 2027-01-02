"""Rate & scheme memory: what each supplier last charged for a medicine, and which one is cheapest.

- From Tally purchase bills (purchase_lines): the newest bill line from each party.
- Typed in by hand by the admin (supplier_rates), e.g. a rate a supplier quoted on the phone.
- A scheme like "10+1" (buy 10, get 1 free) lowers the real price of one piece: 10 x rate / 11.
Only admins see rates (they are purchase prices).
"""
import entry_times
import money
import pharmacy
import re
import sqlite3
import tally_choice
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

SCHEMA = """
CREATE TABLE IF NOT EXISTS supplier_rates (
    id TEXT PRIMARY KEY,
    medicine_id TEXT,
    medicine_name TEXT NOT NULL,
    item_key TEXT NOT NULL,
    supplier_id TEXT NOT NULL,
    rate REAL NOT NULL,
    scheme TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    by_name TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_srates_key ON supplier_rates(item_key);
CREATE INDEX IF NOT EXISTS idx_srates_med ON supplier_rates(medicine_id);
"""

KEEP_DAYS = 730  # rates older than two years are not shown
_SCHEME = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*\+\s*(\d+(?:\.\d+)?)\s*$")


def migrate(conn: sqlite3.Connection):
    conn.executescript(SCHEMA)


def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:g}"


def parse_scheme(text: str):
    """ "10+1" -> (10, 1); anything else -> None."""
    m = _SCHEME.match(text or "")
    if not m:
        return None
    buy, free = float(m.group(1)), float(m.group(2))
    return (buy, free) if buy > 0 else None


def effective_rate(rate: float, scheme: str) -> float:
    """The real price of one piece once the free pieces are counted."""
    s = parse_scheme(scheme)
    if not s or not rate:
        return money.round_to(rate)
    buy, free = s
    return money.round_to(money.dec(rate) * money.dec(buy) / (money.dec(buy) + money.dec(free)))


def bill_cost(lines) -> Optional[dict]:
    """What one medicine really cost in one Tally bill, from all its lines there (batches, and free pieces
    written on a line of their own): {rate, scheme, discount, effective}, or None when nothing was paid.

    Tally's quantity already holds the free pieces: 10+1 is qty 11, free 1. GST is left out.
    The line's amount is used when it fits the rate (then a discount on the line shows in it); an amount that
    doesn't fit is about another unit (a box and its strips), so the rate is used."""
    got = paid = full = cost = money.ZERO
    for ln in lines:
        qty, rate, amount = money.dec(ln["qty"]), money.dec(ln["rate"]), money.dec(ln["amount"])
        if qty <= 0 or (rate <= 0 < amount):  # no quantity, or an amount without a rate: nothing to go by
            continue
        got += qty
        billed = max(money.ZERO, qty - money.dec(ln["free_qty"])) if rate > 0 else money.ZERO
        if not billed:
            continue  # free pieces
        by_rate = rate * billed
        net = amount if money.dec("0.5") < amount / by_rate <= money.dec("1.005") else by_rate
        off = money.dec(ln["bill_discount"])  # this bill's discount, in percent
        paid, full = paid + billed, full + by_rate
        cost += net * (1 - off / 100) if 0 < off < 50 else net
    if not full:
        return None
    less = money.round_to(100 * (1 - cost / full))
    free = money.round_to(got - paid, 3)
    return {"rate": money.round_to(full / paid), "scheme": f"{_num(money.round_to(paid, 3))}+{_num(free)}" if got - paid > money.dec("0.0005") else "",
            "discount": less if less >= 0.1 else 0, "effective": money.round_to(cost / got)}


def rates_for(conn: sqlite3.Connection, keys: List[str], med_ids: List[str], find_supplier) -> Dict[str, List[dict]]:
    """item_key -> newest rate from each supplier, cheapest first.
    Each: {supplier_id, supplier, rate, scheme, discount (percent), effective, date, source ('tally' / 'hand'), id}."""
    keys = [k for k in dict.fromkeys(keys) if k]
    if not keys:
        return {}
    since = (entry_times.shop_now().date() - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM suppliers")}
    party_cache: Dict[str, Optional[str]] = {}
    best: Dict[str, Dict[str, dict]] = {}

    def offer(k, sid, entry):
        cur = best.setdefault(k, {}).get(sid)
        if cur is None or (entry["date"], entry["source"] == "hand") > (cur["date"], cur["source"] == "hand"):
            best[k][sid] = entry

    for start in range(0, len(keys), 400):
        chunk = keys[start:start + 400]
        marks = ",".join("?" * len(chunk))
        # All lines of one medicine in one bill belong together (same name and unit)
        bills: Dict[tuple, list] = {}
        off = "bill_discount" if pharmacy.keeps_bill_discount(conn) else "0 AS bill_discount"
        ours, names_ = tally_choice.only_ours(conn)
        for ln in conn.execute(
                f"SELECT bill_key, item_key, item, unit, party, date, qty, free_qty, rate, amount, {off} FROM purchase_lines "
                f"WHERE item_key IN ({marks}) AND date >= ?{ours} ORDER BY date, bill_key, line", (*chunk, since, *names_)):
            bills.setdefault((ln["bill_key"], ln["item_key"], ln["item"], ln["unit"]), []).append(ln)
        for lines in bills.values():
            ln, cost = lines[0], bill_cost(lines)
            if not cost:
                continue
            party = ln["party"] or ""
            if party not in party_cache:
                party_cache[party] = find_supplier(conn, party) if party else None
            sid = party_cache[party]
            if not sid or sid not in names:
                continue
            offer(ln["item_key"], sid, {"supplier_id": sid, "supplier": names[sid], **cost,
                                        "date": ln["date"], "source": "tally", "id": None})
        for r in conn.execute(f"SELECT * FROM supplier_rates WHERE item_key IN ({marks}) AND date >= ?", (*chunk, since)):
            if r["supplier_id"] not in names:
                continue
            offer(r["item_key"], r["supplier_id"], {
                "supplier_id": r["supplier_id"], "supplier": names[r["supplier_id"]], "rate": money.round_to(r["rate"]),
                "scheme": r["scheme"], "discount": 0, "effective": effective_rate(r["rate"], r["scheme"]), "date": r["date"],
                "source": "hand", "id": r["id"], "note": r["note"]})
    return {k: sorted(v.values(), key=lambda e: (e["effective"], e["supplier"].lower())) for k, v in best.items()}


def best_for_logs(conn: sqlite3.Connection, logs: List[dict], key_fn, find_supplier) -> None:
    """Adds `rates` to each log: {best: cheapest entry, count: suppliers with a rate} (or nothing)."""
    keyed = {l["id"]: key_fn(l.get("medicine_name") or "") for l in logs}
    found = rates_for(conn, list(keyed.values()), [], find_supplier)
    for l in logs:
        rs = found.get(keyed[l["id"]])
        l["rates"] = {"best": rs[0], "count": len(rs)} if rs else None


class RateIn(BaseModel):
    medicine_id: Optional[str] = None
    medicine_name: str
    supplier_id: str
    rate: float
    scheme: str = ""
    note: str = ""
    date: Optional[str] = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_router(d) -> APIRouter:
    r = APIRouter()
    get_db, admin_dep, log, new_id, key = d["get_db"], d["require_admin"], d["log_activity"], d["new_id"], d["search_key"]

    def _list(conn, name: str, medicine_id: Optional[str]):
        if medicine_id and not name:
            m = conn.execute("SELECT name FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
            name = m["name"] if m else ""
        k = key(name)
        rs = rates_for(conn, [k], [], d["find_supplier"]).get(k, []) if k else []
        return {"name": name, "rates": rs, "best": rs[0] if rs else None}

    @r.get("/rates")
    def get_rates(name: str = "", medicine_id: Optional[str] = None, _: dict = Depends(admin_dep),
                  conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Every supplier's newest rate and scheme for one medicine, cheapest first."""
        return _list(conn, name, medicine_id)

    @r.post("/rates")
    def add_rate(p: RateIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        name = " ".join((p.medicine_name or "").split())
        if not key(name):
            raise HTTPException(status_code=400, detail="Which medicine?")
        sup = conn.execute("SELECT id, name FROM suppliers WHERE id = ?", (p.supplier_id,)).fetchone()
        if not sup:
            raise HTTPException(status_code=400, detail="Choose a supplier")
        if not (0 < p.rate <= 1_000_000):
            raise HTTPException(status_code=400, detail="Type the rate, e.g. 42.50")
        scheme = re.sub(r"\s+", "", p.scheme or "")[:20]
        if scheme and not parse_scheme(scheme):
            raise HTTPException(status_code=400, detail="Write the scheme like 10+1 (buy 10, get 1 free), or leave it empty")
        day = (p.date or "")[:10] or entry_times.shop_now().date().strftime("%Y-%m-%d")
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Date must look like 2026-12-31")
        k = key(name)
        # One typed rate per supplier and medicine: a new one replaces the old one
        conn.execute("DELETE FROM supplier_rates WHERE item_key = ? AND supplier_id = ?", (k, sup["id"]))
        conn.execute("INSERT INTO supplier_rates (id, medicine_id, medicine_name, item_key, supplier_id, rate, scheme, note, date,"
                     " created_at, by_name) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (new_id(), p.medicine_id, name, k, sup["id"], money.round_to(p.rate), scheme, (p.note or "").strip()[:100],
                      day, _now(), admin["name"]))
        log(conn, admin, "Saved a supplier rate", f"{name}: {sup['name']} ₹{money.round_to(p.rate):g}" + (f" ({scheme})" if scheme else ""))
        return _list(conn, name, p.medicine_id)

    @r.delete("/rates/{rid}")
    def delete_rate(rid: str, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        x = conn.execute("SELECT * FROM supplier_rates WHERE id = ?", (rid,)).fetchone()
        if not x:
            raise HTTPException(status_code=404, detail="Not found")
        conn.execute("DELETE FROM supplier_rates WHERE id = ?", (rid,))
        log(conn, admin, "Deleted a supplier rate", x["medicine_name"])
        return _list(conn, x["medicine_name"], x["medicine_id"])

    return r
