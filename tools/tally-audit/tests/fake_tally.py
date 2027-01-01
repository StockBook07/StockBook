"""A made-up Tally Prime for the tests: answers the audit's requests the way Tally does, with made-up data.
Everything that is sent to it is kept in `asked`, so a test can check that nothing but reading was asked."""
import re
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from xml.sax.saxutils import escape, quoteattr

G1, G2 = "aaaaaaaa-1111-2222-3333-444444444444", "bbbbbbbb-1111-2222-3333-444444444444"
CO1, CO2 = "GARG & SONS (2026-27)", "GARG & SONS (2025-26)"


def line(item, actual, billed, rate, amount, discount="", batches=()):
    return dict(item=item, actual=actual, billed=billed, rate=rate, amount=amount, discount=discount, batches=batches)


def bill(n, date, party, lines, alter, co=G1, type="Purchase", cancelled="No", ledgers=(), kind="buy"):
    return dict(guid="%s-%08x" % (co, n), date=date, party=party, lines=lines, alter=alter, type=type, cancelled=cancelled, ledgers=ledgers, kind=kind, no="B%d" % n)


class Fake:
    def __init__(self):
        self.asked, self.refuse, self.ignore_dates, self.both, self.after_heads = [], [], False, False, []
        self.ignore_alter = False
        self.companies = [dict(name=CO1, guid=G1, books="20260401"), dict(name=CO2, guid=G2, books="20250401")]
        self.items = {CO1: [], CO2: []}
        self.bills = {CO1: [], CO2: []}
        self.batches = {}

    # ---------- XML ----------
    def item_xml(self, i, all_fields):
        x = "<STOCKITEM NAME=%s RESERVEDNAME=\"\"><GUID>%s</GUID><PARENT>%s</PARENT><CATEGORY>&#4; Not Applicable</CATEGORY><BASEUNITS>%s</BASEUNITS>" % (
            quoteattr(i["name"]), i["guid"], escape(i.get("group", "")), i.get("unit", "Strip"))
        x += "<CLOSINGBALANCE> %s</CLOSINGBALANCE>" % i["closing"]
        if i.get("mrp"):
            x += "<MRPDETAILS.LIST><FROMDATE>20260401</FROMDATE><MRPRATEDETAILS.LIST><STATENAME>&#4; Any</STATENAME><MRPRATE>%s</MRPRATE></MRPRATEDETAILS.LIST></MRPDETAILS.LIST>" % i["mrp"]
        if all_fields:
            x += '<UDF:PACKING.LIST DESC="`PACKING`"><UDF:PACKING>SECRETVALUE 10S</UDF:PACKING></UDF:PACKING.LIST>'
        return x + "</STOCKITEM>"

    def bill_xml(self, b, lines, ledgers):
        x = '<VOUCHER REMOTEID="%s" VCHTYPE=%s><DATE>%s</DATE><GUID>%s</GUID><ALTERID> %d</ALTERID><VOUCHERTYPENAME>%s</VOUCHERTYPENAME><ISCANCELLED>%s</ISCANCELLED><ISOPTIONAL>No</ISOPTIONAL>' % (
            b["guid"], quoteattr(b["type"]), b["date"], b["guid"], b["alter"], escape(b["type"]), b["cancelled"])
        if not lines:
            return x + "</VOUCHER>"
        x += "<VOUCHERNUMBER>%s</VOUCHERNUMBER><PARTYLEDGERNAME>%s</PARTYLEDGERNAME>" % (b["no"], escape(b["party"]))
        for tag in ("ALLINVENTORYENTRIES.LIST", "INVENTORYENTRIES.LIST")[:2 if self.both else 1]:
            for l in b["lines"]:
                x += "<%s><STOCKITEMNAME>%s</STOCKITEMNAME><RATE>%s</RATE><DISCOUNT>%s</DISCOUNT><AMOUNT>-%s</AMOUNT><ACTUALQTY> %s</ACTUALQTY><BILLEDQTY> %s</BILLEDQTY>" % (
                    tag, escape(l["item"]), l["rate"], l["discount"], l["amount"], l["actual"], l["billed"])
                for n, exp, a, q, amt in l["batches"]:
                    x += "<BATCHALLOCATIONS.LIST><BATCHNAME>%s</BATCHNAME><EXPIRYPERIOD>%s</EXPIRYPERIOD><AMOUNT>-%s</AMOUNT><ACTUALQTY> %s</ACTUALQTY><BILLEDQTY> %s</BILLEDQTY></BATCHALLOCATIONS.LIST>" % (n, exp, amt, a, q)
                x += "</%s>" % tag
        if ledgers:
            for n, amt in b["ledgers"]:
                x += "<LEDGERENTRIES.LIST><LEDGERNAME>%s</LEDGERNAME><AMOUNT>%s</AMOUNT><BANKALLOCATIONS.LIST><BANKNAME>PRIVATEBANK 998877</BANKNAME></BANKALLOCATIONS.LIST></LEDGERENTRIES.LIST>" % (escape(n), amt)
        return x + "</VOUCHER>"

    def answer(self, q):
        self.asked.append(q)
        name = re.search(r"<ID>StockbookAudit(\w+)</ID>", q)
        fetch = (re.search(r"<FETCH>(.*?)</FETCH>", q) or [0, ""])[1]
        co = unescape((re.search(r"<SVCURRENTCOMPANY>(.*?)</SVCURRENTCOMPANY>", q) or [0, CO1])[1])
        if not name or any(w in fetch.split(",") for w in self.refuse) or name[1] in self.refuse:
            return "<RESPONSE><LINEERROR>Could not find description</LINEERROR></RESPONSE>"
        n, body = name[1], ""
        a, b = (re.search(r"<SVFROMDATE>(\d+)", q) or [0, "0"])[1], (re.search(r"<SVTODATE>(\d+)", q) or [0, "99999999"])[1]
        above = int((re.search(r"\$AlterID &gt; (\d+)", q) or [0, "0"])[1])
        if n == "Companies":
            body = "".join("<COMPANY NAME=%s><GUID>%s</GUID><STARTINGFROM>%s</STARTINGFROM><BOOKSFROM>%s</BOOKSFROM><ALTVCHID> 300</ALTVCHID></COMPANY>" % (quoteattr(c["name"]), c["guid"], c["books"], c["books"]) for c in self.companies)
        elif n == "VoucherTypes":
            body = "".join("<VOUCHERTYPE NAME=%s><PARENT>%s</PARENT></VOUCHERTYPE>" % v for v in (('"Purchase"', "Purchase"), ('"GST Inward"', "Purchase"), ('"Debit Note"', "Debit Note")))
        elif n in ("Items", "StockToday"):
            body = "".join(self.item_xml(i, False) for i in self.items[co])
        elif n == "Fields":
            g = unescape(re.search(r"\$GUID = &quot;(.*?)&quot;", q)[1])
            body = "".join(self.item_xml(i, True) for i in self.items[co] if i["guid"] == g)
        elif n == "Batches":
            it = unescape(re.search(r"<CHILDOF>&quot;(.*?)&quot;</CHILDOF>", q)[1])
            body = "".join("<BATCH NAME=%s><CLOSINGBALANCE> %s</CLOSINGBALANCE><EXPIRYPERIOD>%s</EXPIRYPERIOD></BATCH>" % (quoteattr(x), c, e) for x, c, e in self.batches.get(it, []))
        elif n in ("ItemHeads", "NewItems", "ItemStock"):
            rows = [(k, i) for k, i in enumerate(self.items[co], 1) if self.ignore_alter or k > above]
            body = "".join(self.item_xml(i, False).replace("<PARENT>", "<ALTERID> %d</ALTERID><PARENT>" % k, 1) for k, i in rows)
        elif n in ("PurchaseHeads", "PurchaseLines", "PurchaseReturns", "NewLines"):
            kind = "return" if "IsDebitNote" in q else "buy"
            for v in self.bills[co]:
                if v["kind"] == kind and (self.ignore_dates or a <= v["date"] <= b) and (self.ignore_alter or v["alter"] > above):
                    body += self.bill_xml(v, n != "PurchaseHeads", "LedgerEntries" in fetch.split(","))
        if n == "PurchaseHeads" and self.after_heads:
            self.after_heads.pop(0)()          # somebody works in Tally just after this answer
        return "<ENVELOPE><BODY><DESC><CMPINFO><COMPANY>0</COMPANY><STOCKITEM>0</STOCKITEM><VOUCHER>0</VOUCHER></CMPINFO></DESC><DATA><COLLECTION>" + body + "</COLLECTION></DATA></BODY></ENVELOPE>"


def serve(fake, encoding="utf-8", port=0):
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            q = self.rfile.read(int(self.headers["Content-Length"])).decode()
            data = fake.answer(q).encode(encoding)
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass
    s = ThreadingHTTPServer(("127.0.0.1", port), H)
    import threading
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def shop():
    """The made-up shop used by the tests: one example of every kind of difference."""
    f = Fake()
    it = lambda n, name, closing, **k: dict(name=name, guid="%s-i%04d" % (G1, n), closing=closing, **k)
    f.items[CO1] = [it(1, "FREEMOL TAB", "11 Strip", mrp="150.00/Strip"), it(2, "HALFMOL TAB", "20 Strip"), it(3, "DISCOMOL CAP", "5 Strip"),
                    it(4, "XYZ 2.5", "5 Strip"), it(5, "XYZ 25", "90 Strip"), it(6, "NEWNAME & CO SYRUP", "3 Btl"), it(7, "BATCHMOL", "12 Strip"),
                    it(8, "NEGMOL", "-4 Strip"), it(9, "ONLYTALLY GEL", "1 Tube"), it(10, "BOXMOL", "10 Box 5 Strip")]
    f.items[CO2] = [dict(name="OLDYEAR TAB", guid=G2 + "-i0001", closing="0 Strip")]
    f.batches = {"BATCHMOL": [("OLD1", "10 Strip", "31-Jan-2027"), ("NEW1", "2 Strip", "31-Dec-2028")]}
    gst = lambda total, tax, disc=0: [("ALPHA AGENCY", total), ("Input CGST 6%", -tax / 2), ("Input SGST 6%", -tax / 2)] + ([("Cash Discount", disc)] if disc else [])
    f.bills[CO1] = [
        bill(1, "20261102", "ALPHA AGENCY", [line("FREEMOL TAB", "11 Strip", "10 Strip", "100.00/Strip", "1000.00")], 101, ledgers=gst(1120, 120)),
        bill(2, "20261103", "ALPHA AGENCY", [line("HALFMOL TAB", "20 Strip", "10 Strip", "100.00/Strip", "1000.00")], 102, ledgers=gst(1120, 120)),
        bill(3, "20261104", "BETA AGENCY", [line("HALFMOL TAB", "10 Strip", "10 Strip", "60.00/Strip", "600.00")], 103),
        bill(4, "20261105", "ALPHA AGENCY", [line("DISCOMOL CAP", "10 Strip", "10 Strip", "100.00/Strip", "800.00", "20")], 104, ledgers=gst(846, 96, 50)),
        bill(5, "20261106", "ALPHA AGENCY", [line("XYZ 2.5", "10 Strip", "10 Strip", "20.00/Strip", "200.00")], 105),
        bill(6, "20261107", "BETA AGENCY", [line("XYZ 25", "10 Strip", "10 Strip", "200.00/Strip", "2000.00")], 106),
        bill(7, "20261108", "ALPHA AGENCY", [line("NEWNAME & CO SYRUP", "5 Btl", "5 Btl", "50.00/Btl", "250.00")], 107),
        bill(8, "20261109", "ALPHA AGENCY", [line("FREEMOL TAB", "10 Strip", "10 Strip", "100.00/Strip", "1000.00")], 250, cancelled="Yes"),
        bill(10, "20261111", "ALPHA AGENCY", [line("BATCHMOL", "10 Strip", "10 Strip", "10.00/Strip", "100.00", batches=[("OLD1", "31-Jan-2027", "10 Strip", "10 Strip", "100.00")])], 109),
        bill(11, "20261201", "ALPHA AGENCY", [line("BATCHMOL", "10 Strip", "10 Strip", "10.00/Strip", "100.00", batches=[("NEW1", "31-Dec-2028", "10 Strip", "10 Strip", "100.00")])], 110),
        bill(12, "20261220", "BETA AGENCY", [line("FREEMOL TAB", "5 Strip", "5 Strip", "95.00/Strip", "475.00")], 300),
        bill(13, "20261112", "BETA AGENCY", [line("FREEMOL TAB", "5 Strip", "5 Strip", "95.00/Strip", "475.00")], 111, type="GST Inward"),
        bill(14, "20261113", "BETA AGENCY", [line("NEGMOL", "5 Strip", "5 Strip", "9.00/Strip", "45.00")], 112),
        bill(15, "20261114", "RIGHT PARTY", [line("NEGMOL", "7 Strip", "7 Strip", "9.00/Strip", "63.00")], 260),
        bill(16, "20261115", "ALPHA AGENCY", [line("BOXMOL", "2 Box", "2 Box", "10.00/Strip", "200.00")], 113),
        bill(40, "20261120", "SECRETCUSTOMER NAME", [line("NEGMOL", "1 Strip", "1 Strip", "9.00/Strip", "9.00")], 114, type="Debit Note", kind="return"),
    ]
    f.bills[CO2] = [bill(1, "20251010", "ALPHA AGENCY", [line("OLDYEAR TAB", "10 Strip", "10 Strip", "10.00/Strip", "100.00")], 50, co=G2)]
    return f
