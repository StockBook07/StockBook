"""A report on the health of the data (Prompt 4, Batch 4.3b): versions, damage, and records that point to something
that isn't there any more. It only reads (the files are opened read-only) and prints numbers, never names, phone
numbers or other content, so the result can be shared.

Nothing here repairs or deletes: what to do with a broken link is decided by a person first. SQLite's own foreign keys
stay off until every shop's report is clean, because switching them on would refuse ordinary work on old records."""
import money
import sqlite3
from pathlib import Path
from typing import List, NamedTuple, Optional

import migrations


class Link(NamedTuple):
    table: str
    column: str
    to: str
    to_column: str = "id"
    keeps_name: bool = False  # the record carries the name itself, so it stays readable: normal after a delete


SHOP_LINKS = (
    Link("medicines", "default_supplier_id", "suppliers"),
    Link("medicine_suppliers", "medicine_id", "medicines"),
    Link("medicine_suppliers", "supplier_id", "suppliers"),
    Link("medicine_mrps", "medicine_id", "medicines"),
    Link("form_moved", "medicine_id", "medicines"),
    Link("supplier_aliases", "supplier_id", "suppliers"),
    Link("logs", "supplier_id", "suppliers"),
    Link("logs", "ordered_supplier_id", "suppliers"),
    Link("logs", "medicine_id", "medicines", keeps_name=True),
    Link("logs", "added_by_id", "users", keeps_name=True),
    Link("log_suppliers", "log_id", "logs"),
    Link("log_suppliers", "supplier_id", "suppliers"),
    Link("log_offers", "log_id", "logs"),
    Link("log_offers", "supplier_id", "suppliers"),
    Link("desk_suppliers", "supplier_id", "suppliers"),
    Link("supplier_links", "supplier_id", "suppliers"),
    Link("supplier_rates", "supplier_id", "suppliers"),
    Link("supplier_rates", "medicine_id", "medicines", keeps_name=True),
    Link("barcodes", "medicine_id", "medicines", keeps_name=True),
    Link("returns", "supplier_id", "suppliers", keeps_name=True),
    Link("returns", "medicine_id", "medicines", keeps_name=True),
    Link("returns", "added_by_id", "users", keeps_name=True),
    Link("return_pool", "supplier_id", "suppliers", keeps_name=True),
    Link("return_pool", "medicine_id", "medicines", keeps_name=True),
    Link("customer_orders", "medicine_id", "medicines", keeps_name=True),
    Link("customer_orders", "log_id", "logs", keeps_name=True),
    Link("credit_entries", "customer_id", "credit_customers"),
    Link("undo_rows", "activity_id", "activity"),
)
ACCOUNT_LINKS = (Link("logins", "shop_id", "shops"),)


def open_read_only(path) -> sqlite3.Connection:
    conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
    conn.execute("PRAGMA query_only = ON")
    return conn


def _tables(conn) -> List[str]:
    return [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def _one(conn, sql, args=()):
    return conn.execute(sql, args).fetchone()[0]


def report(conn: sqlite3.Connection, links=SHOP_LINKS, photos: Optional[Path] = None) -> dict:
    """{"version", "steps", "damage", "counts", "broken", "deleted_since", "no_id", "photos_missing"}. Reads only."""
    out = {"version": _one(conn, "PRAGMA user_version"), "steps": migrations.applied(conn), "damage": migrations.damage(conn),
           "counts": {}, "broken": {}, "deleted_since": {}, "no_id": {}, "photos_missing": 0}
    if out["damage"]:
        return out  # numbers read from a damaged file would mislead
    tables = _tables(conn)
    cols = {t: migrations.columns(conn, t) for t in tables}
    for t in tables:
        out["counts"][t] = _one(conn, f'SELECT COUNT(*) FROM "{t}"')
        if "id" in cols[t]:
            n = _one(conn, f'SELECT COUNT(*) FROM "{t}" WHERE id IS NULL OR id = \'\'')
            if n:
                out["no_id"][t] = n
    for k in links:
        if k.column not in cols.get(k.table, ()) or k.to_column not in cols.get(k.to, ()):
            continue  # an older database without it
        n = _one(conn, f'SELECT COUNT(*) FROM "{k.table}" a WHERE a.{k.column} IS NOT NULL AND a.{k.column} != \'\' '
                       f'AND NOT EXISTS (SELECT 1 FROM "{k.to}" b WHERE b.{k.to_column} = a.{k.column})')
        if n:
            out["deleted_since" if k.keeps_name else "broken"][f"{k.table}.{k.column} -> {k.to}"] = n
    out["money"] = money_check(conn)
    if photos is not None and "photo" in cols.get("logs", ()):
        out["photos_missing"] = sum(not (photos / Path(r[0]).name).is_file()
                                    for r in conn.execute("SELECT photo FROM logs WHERE photo IS NOT NULL AND photo != ''"))
    return out


def money_check(conn: sqlite3.Connection) -> dict:
    """Old sums (fractions) next to the new ones (whole paise). Reads only; what differs is counted, never changed."""
    tables, out = set(_tables(conn)), {}
    if "credit_entries" in tables:
        old, whole, odd, customers = {}, {}, 0, 0
        for cid, kind, amount in conn.execute("SELECT customer_id, kind, amount FROM credit_entries"):
            sign, a = (1 if kind == "gave" else -1), amount if isinstance(amount, (int, float)) else 0
            odd += money.dec(a) * 100 % 1 != 0 or a is not amount
            old[cid], whole[cid] = old.get(cid, 0.0) + sign * a, whole.get(cid, 0) + sign * money.paise(a)
        customers = sum(money.paise(round(old[c], 2)) != whole[c] for c in old)
        out["credit book"] = {"amounts": _one(conn, "SELECT COUNT(*) FROM credit_entries"), "not in whole paise": odd, "balances that differ": customers,
                              "total differs by paise": abs(sum(whole.values()) - money.paise(round(sum(old.values()), 2)))}
    if "returns" in tables:
        r = {"items": 0, "no MRP": 0, "MRP unclear": 0, "quantity unclear": 0, "quantity with a fraction (was counted without it)": 0}
        for mrp, qty in conn.execute("SELECT mrp, quantity FROM returns"):
            count = money.typed_count(qty)
            r["items"] += 1
            r["no MRP"] += not (mrp or "").strip()
            r["MRP unclear"] += bool((mrp or "").strip()) and not money.typed_price(mrp)
            r["quantity unclear"] += count is None
            r["quantity with a fraction (was counted without it)"] += count is not None and count % 1 != 0
        out["returns"] = r
    if "purchase_lines" in tables:
        out["purchase lines"] = {"lines": _one(conn, "SELECT COUNT(*) FROM purchase_lines"),
                                 "amount not in whole paise": sum(money.dec(r[0]) * 100 % 1 != 0 for r in conn.execute("SELECT amount FROM purchase_lines WHERE amount IS NOT NULL"))}
    if "supplier_dues" in tables:  # plus and minus aren't checked against Tally yet: no total is called right here
        out["supplier dues from Tally (signs not verified)"] = {
            n: _one(conn, f"SELECT COUNT(*) FROM supplier_dues WHERE amount {op} 0") for n, op in (("above 0", ">"), ("below 0", "<"), ("zero", "="))}
    return out


def lines(title: str, r: dict) -> List[str]:
    steps = ", ".join(f"{v} {n}" for v, n in r["steps"].items()) or "no history yet"
    out = [f"== {title}", f"   version {r['version']} (steps: {steps})", f"   damage check: {r['damage'] or 'ok'}"]
    if r["damage"]:
        return out + ["   Damaged: change nothing, see docs/DATABASE_UPDATE_RECOVERY.md"]
    out.append("   records: " + ", ".join(f"{t} {n}" for t, n in r["counts"].items() if n))
    out.append("   broken links: " + ("; ".join(f"{k}: {n}" for k, n in r["broken"].items()) or "none"))
    if r["deleted_since"]:
        out.append("   points to something deleted since, name kept (normal): " + "; ".join(f"{k}: {n}" for k, n in r["deleted_since"].items()))
    if r["no_id"]:
        out.append("   records without an id: " + "; ".join(f"{k}: {n}" for k, n in r["no_id"].items()))
    for what, n in r.get("money", {}).items():
        out.append(f"   money, {what}: " + ", ".join(f"{k} {v}" for k, v in n.items()))
    if r["photos_missing"]:
        out.append(f"   entries whose photo file is missing: {r['photos_missing']}")
    return out


def _is_clean(r: dict) -> bool:
    return not (r["damage"] or r["broken"] or r["no_id"] or r["photos_missing"])


def main(data_dir: Path, file: Optional[str] = None) -> int:
    """0 = clean, 4 = something to look at, 2 = a file could not be read."""
    if file:
        todo = [(Path(file).name, Path(file), None)]
    else:
        todo = [("Shops and logins (accounts.db)", data_dir / "accounts.db", None), ("Shop 1", data_dir / "stockbook.db", data_dir / "photos")]
        with_folder = sorted((p for p in (data_dir / "shops").glob("*/stockbook.db")), key=lambda p: (len(p.parent.name), p.parent.name))
        todo += [(f"Shop {p.parent.name}", p, p.parent / "photos") for p in with_folder]
    code = 0
    for title, path, photos in todo:
        try:
            conn = open_read_only(path)
            try:
                accounts = "logins" in _tables(conn)
                r = report(conn, ACCOUNT_LINKS if accounts else SHOP_LINKS, photos)
            finally:
                conn.close()
        except sqlite3.Error as e:
            print(f"== {title}\n   could not be read: {e}")
            code = 2
            continue
        print("\n".join(lines(title, r)))
        if not _is_clean(r):
            code = code or 4
    print("Nothing was changed.")
    return code
