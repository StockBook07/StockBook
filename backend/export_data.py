"""The shop's data in open files: one .zip with a .csv for every kind of record, manifest.json (what every
column is, how the files belong together, counts and checksums) and README.txt. See docs/DATA_EXPORT.md.

Only what is listed in FILES goes out. LEFT_OUT says why the rest stays; a test fails when a new table or column
is in neither. tools/check_export.py checks a finished export without Stockbook."""
import csv
import hashlib
import io
import json
import re
import sqlite3
import tempfile
import zipfile

SCHEMA_VERSION = "1.0"  # 1.x: something was added; 2.0: something was removed or means something else
PHONE_HIDDEN = "[phone hidden]"

ID, TEXT, PRIVATE, NUMBER, MONEY, PRICE, DAY, MOMENT, YES_NO = (
    "id", "text", "private", "number", "money", "price_as_typed", "day", "moment_utc", "yes_no")
KINDS = {
    ID: "Identifier. Never changes and is never used again for another record of this shop.",
    TEXT: "Text as it was typed.",
    PRIVATE: "A customer's or patient's phone number or address. Empty unless the export was made with them.",
    NUMBER: "A number with a decimal point, no thousands separators.",
    MONEY: "Indian rupees (INR), a number with a decimal point, no thousands separators.",
    PRICE: "A price in Indian rupees exactly as it was typed (text; may be empty or not a number).",
    DAY: "A day in India: YYYY-MM-DD. Empty when not known.",
    MOMENT: "A moment: ISO 8601 in UTC, e.g. 2027-01-02T09:30:00+00:00.",
    YES_NO: "1 = yes, 0 = no.",
}

MED, SUP, WHO = "The medicine", "The supplier", "Name of the person who wrote it down"
# file -> (table, what it is, {column: (kind, what it is, file it points to or None)})
FILES = {
    "medicines": ("medicines", "Medicine database", {
        "id": (ID, "The medicine's identifier", None), "name": (TEXT, "Full name, as Tally has it", None), "title": (TEXT, "Name without the form (empty: not split yet)", None),
        "form": (TEXT, "Form: TAB, SYRUP...", None), "company": (TEXT, "Company", None),
        "default_supplier_id": (ID, "Usual supplier", "suppliers"),
        "default_manual": (YES_NO, "The usual supplier was chosen by hand", None),
        "pack": (TEXT, "Packing", None), "mrp": (PRICE, "MRP", None), "salt": (TEXT, "Salt", None),
        "h1": (YES_NO, "Schedule H1 medicine", None), "in_tally": (YES_NO, "Found in Tally", None)}),
    "medicine_suppliers": ("medicine_suppliers", "Which suppliers a medicine comes from", {
        "medicine_id": (ID, MED, "medicines"), "supplier_id": (ID, SUP, "suppliers"),
        "bills": (NUMBER, "Purchase bills seen", None), "last_date": (DAY, "Day of the last one", None)}),
    "medicine_mrps": ("medicine_mrps", "MRPs a medicine had", {
        "id": (ID, "Identifier", None), "medicine_id": (ID, MED, "medicines"), "mrp": (PRICE, "MRP", None),
        "set_at": (MOMENT, "When it was set", None), "by_name": (TEXT, WHO, None), "source": (TEXT, "Where it came from", None)}),
    "barcodes": ("barcodes", "Barcodes", {
        "code": (ID, "The barcode", None), "medicine_id": (ID, MED, "medicines"), "medicine_name": (TEXT, "Its name then", None),
        "created_at": (MOMENT, "When it was saved", None)}),
    "suppliers": ("suppliers", "Suppliers (firms)", {
        "id": (ID, "The supplier's identifier", None), "name": (TEXT, "Name", None), "phone": (TEXT, "The firm's phone number", None),
        "deals_in": (TEXT, "Board sections it deals in, with commas", None)}),
    "supplier_aliases": ("supplier_aliases", "Other spellings of a supplier's name", {
        "name_key": (ID, "The other spelling (letters and digits only)", None), "supplier_id": (ID, SUP, "suppliers")}),
    "supplier_rates": ("supplier_rates", "Rates and schemes noted by hand", {
        "id": (ID, "Identifier", None), "medicine_id": (ID, MED, "medicines"), "medicine_name": (TEXT, "Its name then", None),
        "item_key": (TEXT, "Name as letters and digits only", None), "supplier_id": (ID, SUP, "suppliers"),
        "rate": (MONEY, "Rate for one pack", None), "scheme": (TEXT, "Scheme, e.g. 10+1", None), "note": (TEXT, "Note", None),
        "date": (DAY, "Day of the rate", None), "created_at": (MOMENT, "When it was saved", None), "by_name": (TEXT, WHO, None)}),
    "supplier_dues": ("supplier_dues", "Balances read from Tally. NOT verified: which sign is a due and which an advance is not settled", {
        "company": (ID, "Tally company", None), "name_key": (ID, "Ledger name as letters and digits only", None),
        "ledger": (TEXT, "Ledger name in Tally", None), "amount": (MONEY, "Balance exactly as Tally gave it (not verified)", None),
        "updated_at": (MOMENT, "When it was read", None)}),
    "items": ("logs", "Items noted on the daily board", {
        "id": (ID, "The entry's identifier", None), "medicine_id": (ID, MED, "medicines"), "medicine_name": (TEXT, "Its name then", None),
        "company": (TEXT, "Company", None), "quantity": (TEXT, "Quantity left", None), "order_qty": (TEXT, "Quantity to order", None),
        "supplier_id": (ID, "Supplier of an old entry (new ones: item_suppliers)", "suppliers"),
        "date": (DAY, "Day of the board it is on", None), "created_at": (MOMENT, "When it was noted", None),
        "added_by_id": (ID, "Who noted it", "staff"), "added_by_name": (TEXT, WHO, None),
        "status": (TEXT, "assigned = has a supplier, unassigned = not yet", None), "ordered_supplier_id": (ID, "Ordered from", "suppliers"),
        "ordered_at": (MOMENT, "When it was ordered", None), "ordered_by_name": (TEXT, "Who ordered it", None),
        "category": (TEXT, "Board section", None), "urgent": (YES_NO, "Marked urgent", None),
        "photo": (TEXT, "Name of its photo (photos are in the full backup, not here)", None),
        "noted_day": (DAY, "Day it was really noted (entries made offline)", None),
        "time_check": (TEXT, "How sure the time of an offline entry is", None)}),
    "item_suppliers": ("log_suppliers", "Suppliers an item was sent to on the board", {
        "log_id": (ID, "The item", "items"), "supplier_id": (ID, SUP, "suppliers"), "position": (NUMBER, "Order, 0 = first", None)}),
    "item_offers": ("log_offers", "Suppliers who said they have an item", {
        "log_id": (ID, "The item", "items"), "supplier_id": (ID, SUP, "suppliers"), "created_at": (MOMENT, "When", None)}),
    "returns": ("returns", "Items returned to suppliers", {
        "id": (ID, "Identifier", None), "list_id": (ID, "Items of one return list share this", None),
        "supplier_id": (ID, SUP, "suppliers"), "supplier_name": (TEXT, "Its name then", None),
        "medicine_id": (ID, MED, "medicines"), "medicine_name": (TEXT, "Its name then", None), "company": (TEXT, "Company", None),
        "quantity": (TEXT, "Quantity as typed", None), "mrp": (PRICE, "MRP of one pack", None), "status": (TEXT, "pending or returned", None),
        "created_at": (MOMENT, "When it was noted", None), "added_by_id": (ID, "Who noted it", "staff"), "added_by_name": (TEXT, WHO, None),
        "returned_at": (MOMENT, "When it went back", None), "credit_status": (TEXT, "Credit note: waiting or received", None),
        "credit_amount": (PRICE, "Credit note amount", None), "credit_note": (TEXT, "Credit note number or remark", None),
        "credit_at": (MOMENT, "When the credit note was noted", None)}),
    "return_pool": ("return_pool", "Items kept aside for a later return list", {
        "id": (ID, "Identifier", None), "medicine_id": (ID, MED, "medicines"), "medicine_name": (TEXT, "Its name then", None),
        "company": (TEXT, "Company", None), "quantity": (TEXT, "Quantity as typed", None), "mrp": (PRICE, "MRP of one pack", None),
        "supplier_id": (ID, SUP, "suppliers"), "supplier_name": (TEXT, "Its name then", None),
        "created_at": (MOMENT, "When it was noted", None), "added_by_id": (ID, "Who noted it", "staff"), "added_by_name": (TEXT, WHO, None)}),
    "expiry_items": ("expiry_items", "Expiry dates noted by hand", {
        "id": (ID, "Identifier", None), "medicine_name": (TEXT, "Medicine", None), "batch": (TEXT, "Batch", None),
        "expiry": (DAY, "Expires on", None), "qty": (TEXT, "Quantity as typed", None), "supplier_name": (TEXT, "Supplier", None),
        "created_at": (MOMENT, "When it was noted", None), "added_by_name": (TEXT, WHO, None)}),
    "expiry_done": ("expiry_done", "What was done with items near expiry", {
        "key": (ID, "The batch it is about", None), "action": (TEXT, "What was done", None), "at": (MOMENT, "When", None),
        "by_name": (TEXT, WHO, None)}),
    "credit_customers": ("credit_customers", "Credit book: customers", {
        "id": (ID, "The customer's identifier", None), "name": (TEXT, "Name", None), "phone": (PRIVATE, "Phone number", None),
        "note": (TEXT, "Note", None), "created_at": (MOMENT, "When it was saved", None), "added_by_name": (TEXT, WHO, None),
        "reminded_at": (MOMENT, "Last reminder", None)}),
    "credit_entries": ("credit_entries", "Credit book: amounts given on credit and payments", {
        "id": (ID, "Identifier", None), "customer_id": (ID, "The customer", "credit_customers"),
        "kind": (TEXT, "gave = goods on credit (adds to what the customer owes), got = payment received (takes away)", None),
        "amount": (MONEY, "Amount, always above 0", None), "note": (TEXT, "Note", None), "date": (DAY, "Day of the entry", None),
        "created_at": (MOMENT, "When it was written", None), "by_id": (ID, "Who wrote it", "staff"), "by_name": (TEXT, WHO, None)}),
    "customer_orders": ("customer_orders", "Customer orders", {
        "id": (ID, "Identifier", None), "customer": (TEXT, "Customer's name", None), "phone": (PRIVATE, "Phone number", None),
        "medicine_id": (ID, MED, "medicines"), "medicine_name": (TEXT, "Its name then", None), "quantity": (TEXT, "Quantity as typed", None),
        "note": (TEXT, "Note", None), "advance": (PRICE, "Advance paid", None), "status": (TEXT, "Where the order stands", None),
        "log_id": (ID, "Its item on the board", "items"), "created_at": (MOMENT, "When it was written", None),
        "added_by_name": (TEXT, WHO, None), "arrived_at": (MOMENT, "When it arrived", None),
        "told_at": (MOMENT, "When the customer was told", None), "done_at": (MOMENT, "When it was closed", None)}),
    "refills": ("refills", "Monthly medicines of customers", {
        "id": (ID, "Identifier", None), "customer": (TEXT, "Customer's name", None), "phone": (PRIVATE, "Phone number", None),
        "medicines": (TEXT, "Medicines", None), "every_days": (NUMBER, "Every so many days", None), "next_due": (DAY, "Next time", None),
        "note": (TEXT, "Note", None), "active": (YES_NO, "Still going on", None), "created_at": (MOMENT, "When it was written", None),
        "added_by_name": (TEXT, WHO, None), "reminded_at": (MOMENT, "Last reminder", None), "last_done": (DAY, "Last time", None)}),
    "h1_register": ("h1_register", "Schedule H1 register (patients' names and medicines: keep this file safe)", {
        "id": (ID, "Identifier", None), "date": (DAY, "Day of the sale", None), "patient": (TEXT, "Patient's name", None),
        "address": (PRIVATE, "Patient's address", None), "doctor": (TEXT, "Doctor", None), "medicine_name": (TEXT, "Medicine", None),
        "quantity": (TEXT, "Quantity as typed", None), "batch": (TEXT, "Batch", None), "bill_no": (TEXT, "Bill number", None),
        "created_at": (MOMENT, "When it was written", None), "added_by_name": (TEXT, WHO, None)}),
    "purchase_bills": ("tally_bills", "Purchase bills read from Tally", {
        "key": (ID, "The bill's identifier in Tally", None), "company": (TEXT, "Tally company", None),
        "imported_at": (MOMENT, "When it was read", None), "gone_at": (TEXT, "When it was no longer in Tally; 'skip' if its supplier was deleted here", None)}),
    "purchase_lines": ("purchase_lines", "Lines of purchase bills read from Tally", {
        "bill_key": (ID, "The bill", "purchase_bills"), "line": (ID, "Line of the bill, 0 = first", None), "date": (DAY, "Day of the bill", None),
        "party": (TEXT, "Supplier's name in Tally", None), "item": (TEXT, "Item name in Tally", None),
        "item_key": (TEXT, "Item name as letters and digits only", None), "batch": (TEXT, "Batch", None), "expiry": (DAY, "Expires on", None),
        "qty": (NUMBER, "Quantity", None), "free_qty": (NUMBER, "Free quantity", None), "unit": (TEXT, "Unit", None),
        "rate": (MONEY, "Rate in the bill", None), "amount": (MONEY, "Amount of the line", None),
        "bill_discount": (MONEY, "Discount on the whole bill, if known", None)}),
    "stock_levels": ("stock_levels", "Stock read from Tally", {
        "company": (ID, "Tally company", None), "item_key": (ID, "Item name as letters and digits only", None),
        "item": (TEXT, "Item name in Tally", None), "qty": (NUMBER, "Quantity", None), "unit": (TEXT, "Unit", None),
        "updated_at": (MOMENT, "When it was read", None)}),
    "staff": ("users", "People with a login (no usernames, no passwords)", {
        "id": (ID, "The person's identifier", None), "name": (TEXT, "Name", None), "role": (TEXT, "admin, employee or desk", None),
        "created_at": (MOMENT, "When the login was made", None)}),
}

SECRET, INSIDE, COPY = "secret: opens something", "the app's own bookkeeping, no shop record", "in the full backup only"
# table (all of it) or table.column -> why it is not in the export
LEFT_OUT = {
    "users.username": "secret: used to log in (often a phone number)", "users.password_hash": SECRET, "users.token_version": INSIDE,
    "users.must_change": INSIDE, "users.temp_until": INSIDE, "users.blocked_at": INSIDE, "users.password_set_at": INSIDE,
    "settings": "holds keys and passwords of connected services", "return_links": SECRET, "supplier_links": SECRET, "return_qr_lists": INSIDE,
    "logs.client_id": INSIDE, "logs.noted_at": INSIDE, "logs.noted_at_phone": INSIDE, "logs.sent_at_phone": INSIDE,
    "activity": "free text about people and logins; " + COPY, "deleted_logs": "deleted records; " + COPY, "deleted_medicines": "deleted records; " + COPY,
    "form_moved": INSIDE,
    "undo_rows": INSIDE, "done_changes": INSIDE, "money_conflicts": INSIDE, "desk_suppliers": INSIDE, "med_version": INSIDE,
    "schema_migrations": INSIDE, "sqlite_sequence": INSIDE, "hq_shops": INSIDE, "tally_choice": INSIDE, "tally_companies": INSIDE,
    "tally_counted": INSIDE, "tally_jobs": "messages to Tally; " + COPY,
}

# An Indian mobile number inside a name or a note: "Ramesh 98765 43210", "+91-9876543210", "09876543210"
_PHONE = re.compile(r"(?<!\d)(?:(?:\+|00)?91[\s-]?|0)?[6-9]\d(?:[\s-]?\d){8}(?!\d)")
_CUSTOMER_TEXT = {"credit_customers": ("name", "note"), "credit_entries": ("note",), "customer_orders": ("customer", "note"),
                  "refills": ("customer", "note"), "h1_register": ("patient", "doctor")}
_DANGER = ("=", "+", "-", "@", "\t", "\r", "\n", "'", "＝", "＋", "－", "＠")


def safe_text(value: str) -> str:
    """Excel runs a cell that starts with = + - @ as a formula, also after spaces. Such text gets a ' in front (and
    so does text that starts with ' itself), so taking one leading ' away always gives the original back."""
    return "'" + value if value.lstrip(" \u00a0").startswith(_DANGER) else value


def _cell(value, kind: str, hide_phones: bool) -> str:
    if value is None:
        return ""
    if kind in (NUMBER, MONEY, YES_NO) and isinstance(value, (int, float)):
        return str(int(value)) if value == int(value) else repr(value)
    text = str(value)
    return safe_text(_PHONE.sub(PHONE_HIDDEN, text) if hide_phones else text)


def _columns(conn: sqlite3.Connection, table: str) -> set:
    return {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}


def _keys(table: str, columns: dict, conn: sqlite3.Connection) -> list:
    return [r[1] for r in sorted(conn.execute(f'PRAGMA table_info("{table}")'), key=lambda r: r[5]) if r[5] and r[1] in columns]


class _Counted(io.RawIOBase):
    """Passes what is written on to the zip and works out its checksum on the way."""
    def __init__(self, out):
        self.out, self.sha, self.size = out, hashlib.sha256(), 0

    def writable(self):
        return True

    def write(self, b):
        self.sha.update(b)
        self.size += len(b)
        self.out.write(b)
        return len(b)


def make(conn: sqlite3.Connection, shop: dict, made_at: str, app_build: str, customer_phones: bool = False):
    """The export as an open temporary file. conn must be a connection of its own: everything is read in one
    go, so entries written meanwhile are either in all files or in none."""
    out = tempfile.SpooledTemporaryFile(max_size=5_000_000)
    files = []
    conn.execute("BEGIN")
    try:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, (table, about, columns) in FILES.items():
                there = _columns(conn, table)
                cols = [c for c in columns if c in there]
                keys = _keys(table, columns, conn)
                hide = {c for c in _CUSTOMER_TEXT.get(name, ())} if not customer_phones else set()
                picked = ["''" if columns[c][0] == PRIVATE and not customer_phones else f'"{c}"' for c in cols]
                rows = 0
                with z.open(f"{name}.csv", "w") as raw:
                    counted = _Counted(raw)
                    text = io.TextIOWrapper(io.BufferedWriter(counted, 1 << 16), encoding="utf-8", newline="")
                    text.write("\ufeff")  # so Excel reads ₹ and Hindi letters right
                    w = csv.writer(text, lineterminator="\r\n")
                    w.writerow(cols)
                    if there:
                        order = ", ".join(f'"{k}"' for k in keys) or "rowid"
                        kinds = [(columns[c][0], c in hide) for c in cols]
                        for r in conn.execute(f'SELECT {", ".join(picked)} FROM "{table}" ORDER BY {order}'):
                            w.writerow([_cell(v, k, h) for v, (k, h) in zip(r, kinds)])
                            rows += 1
                    text.flush()
                    text.detach()
                links = []
                for c in cols:
                    to = columns[c][2]
                    if to:
                        other = FILES[to][0]
                        lost = conn.execute(f'SELECT count(*) FROM "{table}" t WHERE coalesce(t."{c}", \'\') != \'\' AND NOT EXISTS '
                                            f'(SELECT 1 FROM "{other}" o WHERE o."{_keys(other, FILES[to][2], conn)[0]}" = t."{c}")').fetchone()[0]
                        links.append({"column": c, "points_to": f"{to}.csv", "its_column": _keys(other, FILES[to][2], conn)[0],
                                      "rows_whose_record_was_deleted": lost})
                files.append({"file": f"{name}.csv", "about": about, "records": rows, "bytes": counted.size,
                              "sha256": counted.sha.hexdigest(), "identified_by": keys, "relationships": links,
                              "columns": [{"name": c, "kind": columns[c][0], "about": columns[c][1]} for c in cols]})
            manifest = {
                "format": "Stockbook data export", "schema_version": SCHEMA_VERSION, "made_at": made_at, "app_build": app_build, "shop": shop,
                "customer_phone_numbers_and_addresses": "included" if customer_phones else "left out",
                "currency": "INR", "time_zone_of_days": "Asia/Kolkata", "text_encoding": "UTF-8 with BOM",
                "csv": "RFC 4180: comma, double quotes, CRLF, first line = column names",
                "formula_protection": "Text that starts with = + - @ ' tab or a line break (also after spaces) has one ' put in front. "
                                      "Take away one leading ' to get the original.",
                "column_kinds": KINDS, "records": sum(f["records"] for f in files), "files": files}
            readme = _readme(manifest)
            manifest["readme_sha256"] = hashlib.sha256(readme).hexdigest()
            body = json.dumps(manifest, ensure_ascii=False, indent=1).encode()
            z.writestr("README.txt", readme)
            z.writestr("manifest.json", body)
            z.writestr("manifest.sha256", f"{hashlib.sha256(body).hexdigest()}  manifest.json\n")
    except BaseException:
        out.close()
        raise
    finally:
        conn.rollback()
    out.seek(0)
    return out, manifest


def _readme(m: dict) -> bytes:
    lines = ["Stockbook: your shop's data", "", f"Shop: {m['shop'].get('name') or ''}", f"Made: {m['made_at']} (UTC)",
             f"Customers' phone numbers and addresses: {m['customer_phone_numbers_and_addresses']}", "",
             "Every .csv file opens in Excel, LibreOffice or Google Sheets. To keep long numbers and dates as they are,",
             "import the columns as text. Keep these files safe: they hold your shop's records.", "",
             "manifest.json explains every column, how the files belong together, how many records each file has and a checksum of each.",
             "Not in here: passwords, logins, keys, links, photos, the activity history and deleted records.",
             "The full backup in Settings has everything and is the one to use for restoring Stockbook.", "", "Files:"]
    lines += [f"  {f['file']:<24}{f['records']:>8}  {f['about']}" for f in m["files"]]
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")
