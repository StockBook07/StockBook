"""Reading item lists exported from other shop software (Marg, Busy, Excel, CSV).

Marg and Busy reports (Item master, Purchase register, Supplier-wise item list...) are usually saved
as Excel (.xlsx or old .xls), CSV, or an "Excel" file that is really a web page (HTML table). They
start with a few title rows (shop name, report name, dates) before the column titles, so the row
with the titles is searched for in the first rows of every sheet.
"""
import csv
import io
import re
from datetime import date, datetime
from html.parser import HTMLParser
from typing import List, Optional, Tuple

HEADER_SEARCH_ROWS = 30

# Extra column titles used by Marg / Busy (letters and digits only, small letters)
NAME_HEADERS = {"itemdescription", "itemdetails", "productdescription", "drugname", "description", "itemnamepack",
                "productnamepack", "medicinename", "nameofitem", "nameofproduct"}
COMPANY_HEADERS = {"mfgname", "mfgr", "manufacturername", "make", "mkt", "marketedby", "mfgco", "companyname", "comp",
                   "mfgcompany", "mfrname"}
SUPPLIER_HEADERS = {"purchasedfrom", "partyac", "accountname", "ledgername", "lastsupplier", "supplierparty",
                    "distributorname", "partyname", "suppliername", "suppname", "supplier"}
RATE_HEADERS = {"rate", "purrate", "purchaserate", "prate", "netrate", "costrate", "rateperunit", "purchaseprice", "cost"}
QTY_HEADERS = {"qty", "quantity", "purqty", "billqty", "billedqty", "purchaseqty"}
FREE_HEADERS = {"free", "freeqty", "fqty", "scheme", "schemeqty", "bonus", "deal"}
DATE_HEADERS = {"date", "billdate", "invoicedate", "purdate", "vchdate", "voucherdate", "purchasedate", "docdate"}


def norm(h) -> str:
    return "".join(ch for ch in str(h if h is not None else "").lower() if ch.isalnum())


class _Tables(HTMLParser):
    """Rows of every <table> in an HTML page."""
    def __init__(self):
        super().__init__()
        self.tables, self.row, self.cell, self.in_cell = [], None, [], False

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.in_cell, self.cell = True, []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.in_cell = False
        elif tag == "tr" and self.row is not None:
            if not self.tables:
                self.tables.append([])
            self.tables[-1].append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.in_cell:
            self.cell.append(data)


def read_sheets(data: bytes, filename: str = "") -> List[List[list]]:
    """Every sheet (or table) in the file as rows of cells. Raises ValueError if it can't be read."""
    head = data[:8]
    if head.startswith(b"PK"):
        from openpyxl import load_workbook
        try:
            wb = load_workbook(filename=io.BytesIO(data), data_only=True, read_only=True)
        except Exception:
            raise ValueError("Could not open this Excel file. Please save it again as .xlsx and try once more.")
        return [[list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets]
    if head.startswith(b"\xd0\xcf\x11\xe0"):  # old Excel (.xls)
        try:
            import xlrd
        except ImportError:
            raise ValueError("Old Excel (.xls) files can be read after the next app update. For now, open it in Excel and save as .xlsx.")
        try:
            book = xlrd.open_workbook(file_contents=data)
        except Exception:
            raise ValueError("Could not open this .xls file. Open it in Excel and save as .xlsx, then try again.")
        sheets = []
        for sh in book.sheets():
            rows = []
            for i in range(sh.nrows):
                row = []
                for c in sh.row(i):
                    v = c.value
                    if c.ctype == 3:  # a date
                        try:
                            v = xlrd.xldate.xldate_as_datetime(v, book.datemode)
                        except Exception:
                            pass
                    row.append(v)
                rows.append(row)
            sheets.append(rows)
        return sheets
    text = None
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = data.decode(enc)
            if "\x00" not in text:
                break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError("Could not read this file. Save it as Excel (.xlsx) or CSV and try again.")
    if re.search(r"<\s*table", text[:200000], re.I):  # an "Excel" file that is really a web page
        p = _Tables()
        p.feed(text)
        return [t for t in p.tables if t]
    sample = text[:5000]
    delim = "\t" if sample.count("\t") > sample.count(",") else ("|" if sample.count("|") > sample.count(",") else ",")
    return [list(csv.reader(io.StringIO(text), delimiter=delim))]


def find_header(rows: List[list], header_map) -> Optional[Tuple[int, dict]]:
    """(row index, columns) of the first row in the top rows that has a medicine name column."""
    for i, r in enumerate(rows[:HEADER_SEARCH_ROWS]):
        cols = header_map(list(r or []))
        if cols:
            return i, cols
    return None


def _num(v) -> Optional[float]:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v).replace(",", ""))
    return float(m.group(0)) if m else None


def _date(v) -> str:
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, date):
        return v.strftime("%Y-%m-%d")
    s = str(v or "").strip()
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d-%b-%Y", "%d-%b-%y", "%d/%m/%y", "%d-%m-%y", "%d %b %Y"):
        try:
            return datetime.strptime(s[:11].strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def rate_columns(headers: list) -> dict:
    found = {}
    for i, h in enumerate(headers):
        n = norm(h)
        for key, names in (("rate", RATE_HEADERS), ("qty", QTY_HEADERS), ("free", FREE_HEADERS), ("date", DATE_HEADERS)):
            if n in names and key not in found:
                found[key] = i
    return found


def rate_rows(headers: list, data_rows, cols: dict) -> List[dict]:
    """Purchase register lines with a rate: [{name, supplier, rate, scheme, date}] (supplier repeats down)."""
    rc = rate_columns(headers)
    if "rate" not in rc or "supplier" not in cols:
        return []
    out, last_sup, last_date = [], "", ""

    def get(r, i):
        return r[i] if i is not None and i < len(r) else None

    for r in data_rows:
        r = list(r or [])
        name = " ".join(str(get(r, cols["name"]) or "").split())
        sup = " ".join(str(get(r, cols["supplier"]) or "").split()) or last_sup
        last_sup = sup
        d = _date(get(r, rc.get("date"))) or last_date
        last_date = d
        rate = _num(get(r, rc["rate"]))
        if not name or not sup or not rate or rate <= 0:
            continue
        qty, free = _num(get(r, rc.get("qty"))), _num(get(r, rc.get("free")))
        scheme = ""
        if free and free > 0 and qty and qty > 0:
            q = int(qty) if float(qty).is_integer() else qty
            f = int(free) if float(free).is_integer() else free
            scheme = f"{q}+{f}"
        out.append({"name": name, "supplier": sup, "rate": round(rate, 2), "scheme": scheme, "date": d})
    return out
