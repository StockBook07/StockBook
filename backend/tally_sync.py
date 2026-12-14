"""Talk to Tally Prime directly over its built-in XML server, so new stock items
and purchase bills reach Stockbook without exporting files by hand.

In Tally Prime turn the server on once:
  F1 (Help) > Settings > Connectivity > Client/Server configuration
  TallyPrime acts as: Both (or Server), Port: 9000
Tally must be open (with the company loaded) while syncing.
"""
import io
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from typing import Iterator, List, Optional, Tuple
from xml.sax.saxutils import escape

from tally_import import PurchaseBill, _clean, _text, parse_purchase_bills

TIMEOUT = 90


class TallyError(Exception):
    """Tally could not be reached or answered with an error (message is user-friendly)."""


def _static_vars(company: Optional[str], extra: str = "") -> str:
    comp = f"<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>" if company else ""
    return f"<STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>{comp}{extra}</STATICVARIABLES>"


# Besides name, group and closing stock: what gives the packing (units, description), the MRP and
# the company (stock category) of each item.
ITEM_FIELDS = "Name,GUID,Parent,Category,ClosingBalance,BaseUnits,AdditionalUnits,Conversion,Denominator,Description,MRPDetails"
BASIC_ITEM_FIELDS = "Name,Parent,ClosingBalance"


def stock_items_request(company: Optional[str] = None, fields: str = ITEM_FIELDS) -> str:
    return (
        "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST>"
        "<TYPE>Collection</TYPE><ID>StockbookStockItems</ID></HEADER><BODY><DESC>"
        f"{_static_vars(company)}"
        "<TDL><TDLMESSAGE><COLLECTION NAME=\"StockbookStockItems\" ISMODIFY=\"No\">"
        f"<TYPE>StockItem</TYPE><FETCH>{fields}</FETCH>"
        "</COLLECTION></TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
    )


def daybook_request(start: date, end: date, company: Optional[str] = None) -> str:
    dates = f"<SVFROMDATE>{start:%Y%m%d}</SVFROMDATE><SVTODATE>{end:%Y%m%d}</SVTODATE>"
    return (
        "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST>"
        "<TYPE>Data</TYPE><ID>Day Book</ID></HEADER><BODY><DESC>"
        f"{_static_vars(company, dates)}"
        "</DESC></BODY></ENVELOPE>"
    )


def _post(url: str, body: str) -> bytes:
    req = urllib.request.Request(url, data=body.encode("utf-8"), method="POST",
                                 headers={"Content-Type": "text/xml; charset=utf-8"})
    # Tally runs on this computer or the shop network: never send it through a web proxy
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=TIMEOUT) as resp:
            return resp.read()
    except OSError as e:
        raise TallyError(
            f"Could not connect to Tally at {url}. Make sure Tally Prime is open and its "
            f"XML server is on (F1 > Settings > Connectivity, port 9000). ({e})"
        )


def _check_error(raw: bytes):
    data = _clean(raw)
    head = data[:4000].upper()
    if b"<LINEERROR>" in head:
        msg = data[data.upper().find(b"<LINEERROR>") + 11:]
        msg = msg[:msg.upper().find(b"</LINEERROR>")].decode("utf-8", "replace").strip()
        raise TallyError(f"Tally said: {msg}")


def parse_stock_items(raw: bytes) -> List[Tuple[str, str]]:
    """[(item name, stock group)] from a stock item collection export."""
    from tally_import import parse_tally_stream
    return parse_tally_stream(io.BytesIO(raw))[1]


def fetch_stock_items(url: str, company: Optional[str] = None) -> List[Tuple[str, str]]:
    raw = _post(url, stock_items_request(company))
    _check_error(raw)
    return parse_stock_items(raw)


def fetch_items_and_stock(url: str, company: Optional[str] = None):
    """([(item, group)], [(item, closing qty, unit)], [(item, group, {pack, mrp, company, category})]) in one
    request. An older Tally that refuses one of the extra fields is asked again for the basic ones."""
    from tally_import import parse_tally_stream
    raw = _post(url, stock_items_request(company))
    try:
        _check_error(raw)
    except TallyError:
        raw = _post(url, stock_items_request(company, BASIC_ITEM_FIELDS))
        _check_error(raw)
    extra = {}
    items = parse_tally_stream(io.BytesIO(raw), extra=extra)[1]
    return items, extra.get("stock", []), extra.get("details", [])


def creditors_request(company: Optional[str] = None) -> str:
    return (
        "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST>"
        "<TYPE>Collection</TYPE><ID>StockbookCreditors</ID></HEADER><BODY><DESC>"
        f"{_static_vars(company)}"
        "<TDL><TDLMESSAGE><COLLECTION NAME=\"StockbookCreditors\" ISMODIFY=\"No\">"
        "<TYPE>Ledger</TYPE><CHILDOF>$$GroupSundryCreditors</CHILDOF><BELONGSTO>Yes</BELONGSTO>"
        "<FETCH>Name,Parent,ClosingBalance</FETCH>"
        "</COLLECTION></TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
    )


def fetch_creditors(url: str, company: Optional[str] = None) -> list:
    """[(supplier ledger, closing balance)]."""
    from tally_import import parse_tally_stream
    raw = _post(url, creditors_request(company))
    _check_error(raw)
    extra = {}
    parse_tally_stream(io.BytesIO(raw), extra=extra)
    return extra.get("dues", [])


def month_ranges(start: date, end: date) -> Iterator[Tuple[date, date]]:
    """Split a period into calendar-month pieces (big Day Book requests can be slow)."""
    cur = start
    while cur <= end:
        nxt = (cur.replace(day=1) + timedelta(days=32)).replace(day=1)
        yield cur, min(end, nxt - timedelta(days=1))
        cur = nxt


def fetch_purchase_bills(url: str, start: date, end: date, company: Optional[str] = None) -> List[PurchaseBill]:
    bills = []
    for a, b in month_ranges(start, end):
        raw = _post(url, daybook_request(a, b, company))
        _check_error(raw)
        bills.extend(parse_purchase_bills(raw))
    return bills
