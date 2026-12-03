"""Read purchase bills exported from Tally Prime (XML) and work out which
stock items were bought from which party (supplier).

How the user exports (Tally Prime):
  Display More Reports > Account Books > Purchase Register > pick the period
  > Alt+E (Export) > File Format: XML (Data Interchange) > Send.
A Day Book export works too; only purchase vouchers are used.

Tally XML quirks handled here:
  * files are often UTF-16 (with BOM) or UTF-8, sometimes without BOM
  * tags with undeclared prefixes such as <UDF:FOO.LIST> (invalid XML namespaces)
  * control-character references like &#4; that XML 1.0 forbids
"""
import io
import re
import codecs
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Iterator, List, Optional

_PREFIX_TAG = re.compile(rb"<(/?)([A-Za-z_][\w.-]*):")
_CHAR_REF = re.compile(rb"&#(x[0-9a-fA-F]+|[0-9]+);")
# A bare "&" (e.g. "KESHO RAM & SONS" written without escaping) would break the parser
_BARE_AMP = re.compile(rb"&(?!#[0-9]+;|#x[0-9a-fA-F]+;|[A-Za-z][A-Za-z0-9]*;)")
_BAD_RAW = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _drop_bad_ref(m: "re.Match") -> bytes:
    ref = m.group(1)
    code = int(ref[1:], 16) if ref[:1] in (b"x", b"X") else int(ref)
    # XML 1.0 forbids control characters other than tab, newline and carriage return
    return b"" if code < 32 and code not in (9, 10, 13) else m.group(0)


@dataclass
class PurchaseBill:
    key: str
    date: str  # YYYY-MM-DD or ""
    party: str
    items: List[str] = field(default_factory=list)
    alter_id: int = 0  # Tally's change counter for the voucher (grows with every new/edited voucher)


def _to_utf8(raw: bytes) -> bytes:
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        text = raw.decode("utf-16")
    elif raw.startswith(b"\xef\xbb\xbf"):
        text = raw[3:].decode("utf-8", errors="replace")
    elif len(raw) > 1 and raw[1:2] == b"\x00":  # UTF-16 LE without BOM
        text = raw.decode("utf-16-le", errors="replace")
    elif raw[:1] == b"\x00":  # UTF-16 BE without BOM
        text = raw.decode("utf-16-be", errors="replace")
    else:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
    # The XML declaration may claim UTF-16; we hand bytes to the parser as UTF-8.
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text, count=1)
    return text.encode("utf-8")


def _clean(raw: bytes) -> bytes:
    data = _to_utf8(raw)
    data = _PREFIX_TAG.sub(rb"<\1\2_", data)
    data = _BARE_AMP.sub(b"&amp;", data)
    data = _CHAR_REF.sub(_drop_bad_ref, data)
    data = _BAD_RAW.sub(b"", data)
    return data


def clean_med_name(name: Optional[str]) -> str:
    """Medicine names are kept without "#" (Tally lists often mark items like "##DOLO 650").
    Every name coming in (Tally, Excel, typed) goes through this, so they always match."""
    return " ".join((name or "").replace("#", "").split())


class TooLarge(ValueError):
    pass


def iter_clean_chunks(stream, chunk_size: int = 1 << 20, limit: int = 0) -> Iterator[bytes]:
    """Like _clean(), but a piece at a time, so a 200 MB Tally answer never sits in memory whole
    (the server may have only 1 GB). limit > 0: stop with TooLarge after that many bytes read."""
    head = stream.read(4)
    total = len(head)
    if head.startswith(b"\xff\xfe") or head.startswith(b"\xfe\xff"):
        enc = "utf-16"
    elif head.startswith(b"\xef\xbb\xbf"):
        enc = "utf-8-sig"
    elif len(head) > 1 and head[1:2] == b"\x00":
        enc = "utf-16-le"
    elif head[:1] == b"\x00":
        enc = "utf-16-be"
    else:
        enc = "utf-8"
    errors = "strict" if enc == "utf-8" else "replace"
    dec = codecs.getincrementaldecoder(enc)(errors=errors)
    pending, first, data = "", True, head
    while True:
        if limit and total > limit:
            raise TooLarge("too large")
        last = not data
        try:
            text = dec.decode(data, final=last)
        except UnicodeDecodeError:  # not UTF-8 after all: old Windows text
            dec = codecs.getincrementaldecoder("cp1252")(errors="replace")
            text = dec.decode(data, final=last)
        text = pending + text
        if first and (len(text) > 200 or last):
            text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text, count=1)
            first = False
        if first:
            pending = text
        else:
            # Cut just after a ">": none of the fixes below can span it
            cut = len(text) if last else text.rfind(">") + 1
            ready, pending = text[:cut], text[cut:]
            if ready:
                b = ready.encode("utf-8")
                b = _PREFIX_TAG.sub(rb"<\1\2_", b)
                b = _BARE_AMP.sub(b"&amp;", b)
                b = _CHAR_REF.sub(_drop_bad_ref, b)
                yield _BAD_RAW.sub(b"", b)
        if last:
            if pending:
                yield pending.encode("utf-8")
            return
        data = stream.read(chunk_size)
        total += len(data)


def iter_elements(stream, tags, limit: int = 0) -> Iterator[ET.Element]:
    """Yield finished elements with these tags from a (possibly huge) Tally XML stream.
    The caller must not keep them: they are cleared right after."""
    parser = ET.XMLPullParser(events=("end",))
    for piece in iter_clean_chunks(stream, limit=limit):
        parser.feed(piece)
        for _event, el in parser.read_events():
            if el.tag in tags:
                yield el
                el.clear()
    parser.close()
    for _event, el in parser.read_events():
        if el.tag in tags:
            yield el
            el.clear()


def _bill_from(el: ET.Element) -> Optional["PurchaseBill"]:
    if not _is_purchase(el):
        return None
    party = _party(el)
    items = []
    for si in el.iter("STOCKITEMNAME"):
        name = clean_med_name(_text(si))
        if name and name not in items:
            items.append(name)
    if not (party and items):
        return None
    guid = _text(el.find("GUID")) or el.get("REMOTEID") or ""
    date = _date(el)
    number = _text(el.find("VOUCHERNUMBER"))
    alter = _text(el.find("ALTERID"))
    return PurchaseBill(key=guid or f"{date}|{number}|{party}", date=date, party=party, items=items,
                        alter_id=int(alter) if alter.isdigit() else 0)


def parse_tally_stream(stream, limit: int = 0):
    """One pass over a Tally export: (purchase bills, [(stock item, group)])."""
    bills, items = [], []
    for el in iter_elements(stream, {"VOUCHER", "STOCKITEM"}, limit=limit):
        if el.tag == "VOUCHER":
            b = _bill_from(el)
            if b:
                bills.append(b)
        else:
            name = clean_med_name(el.get("NAME") or _text(el.find("NAME")))
            if name:
                items.append((name, _text(el.find("PARENT"))))
    return bills, items


def _text(el: Optional[ET.Element]) -> str:
    return (el.text or "").strip() if el is not None else ""


def _is_purchase(v: ET.Element) -> bool:
    vtype = (v.get("VCHTYPE") or _text(v.find("VOUCHERTYPENAME"))).lower()
    if "purchase" not in vtype:
        return False
    if "order" in vtype or "return" in vtype:
        return False
    for flag in ("ISCANCELLED", "ISOPTIONAL", "ISDELETED"):
        if _text(v.find(flag)).lower() == "yes":
            return False
    return True


def _party(v: ET.Element) -> str:
    for tag in ("PARTYLEDGERNAME", "PARTYNAME", "BASICBUYERNAME"):
        name = _text(v.find(tag))
        if name:
            return name
    for le in list(v.iter("LEDGERENTRIES.LIST")) + list(v.iter("ALLLEDGERENTRIES.LIST")):
        if _text(le.find("ISPARTYLEDGER")).lower() == "yes":
            name = _text(le.find("LEDGERNAME"))
            if name:
                return name
    return ""


def _date(v: ET.Element) -> str:
    d = _text(v.find("DATE"))
    if len(d) == 8 and d.isdigit():
        return f"{d[:4]}-{d[4:6]}-{d[6:]}"
    return ""


def parse_purchase_bills(raw: bytes) -> Iterator[PurchaseBill]:
    """Yield one PurchaseBill per purchase voucher in a Tally XML export."""
    for el in iter_elements(io.BytesIO(raw), {"VOUCHER"}):
        b = _bill_from(el)
        if b:
            yield b
