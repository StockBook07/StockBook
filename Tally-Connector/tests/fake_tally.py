"""A made-up Tally Prime: answers the connector's questions the way Tally does, with made-up data.
Everything sent to it is kept in `asked`, so a test can check that nothing but reading was asked."""
import re
import threading
import time
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from xml.sax.saxutils import escape, quoteattr


class Company:
    def __init__(self, name, guid, books="20260401"):
        self.name, self.guid, self.items, self.bills, self.changes, self.books = name, guid, [], {}, 0, books

    def bill(self, n, party="ALPHA AGENCY", item="DOLO 650", rate=10, date="20261105", kind="buy", discount=0, **more):
        """Makes or edits bill n; each time Tally gives it a new change number."""
        self.changes += 1
        self.bills[n] = dict(guid=f"{self.guid}-{n:08x}", alter=self.changes, party=party, item=item, rate=rate, date=date,
                             kind=kind, discount=discount, cancelled="No", type="GST Inward") | more


class Tally:
    def __init__(self, *companies, encoding="utf-8"):
        self.companies, self.asked, self.slow, self.ignore_below, self.encoding = list(companies), [], 0, False, encoding
        self.period, self.dates = ("20260401", "20270331"), "typed"   # open on its screen; how it wants days written
        fake = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                q = self.rfile.read(int(self.headers["Content-Length"])).decode()
                data = fake.answer(q).encode(fake.encoding)
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self):
        self.http.shutdown()
        self.http.server_close()

    def names(self):
        """What was asked since the last time, in short."""
        out = [re.search(r"<ID>StockbookRead(\w+)</ID>", q)[1] for q in self.asked]
        self.asked.clear()
        return out

    def answer(self, q):
        self.asked.append(q)
        name = re.search(r"<ID>StockbookRead(\w+)</ID>", q)[1]
        wanted = unescape((re.search(r"<SVCURRENTCOMPANY>(.*?)</SVCURRENTCOMPANY>", q) or [0, ""])[1])
        if name == "Companies":
            body = "".join(f"<COMPANY NAME={quoteattr(c.name)}><GUID>{c.guid}</GUID><BOOKSFROM>{c.books}</BOOKSFROM><ALTVCHID> {c.changes}</ALTVCHID></COMPANY>"
                           for c in self.companies)
            return self.wrap(body)
        co = next((c for c in self.companies if c.name == wanted), None)
        if not co:
            return "<RESPONSE><LINEERROR>Could not set 'SVCurrentCompany'</LINEERROR></RESPONSE>"
        if name == "Items":
            return self.wrap("".join(f"<STOCKITEM NAME={quoteattr(i)} RESERVEDNAME=\"\"><PARENT>&#4; Primary</PARENT><CLOSINGBALANCE> 7 Strip</CLOSINGBALANCE></STOCKITEM>" for i in co.items))
        time.sleep(self.slow)
        above = int((re.search(r"\$AlterID &gt; (\d+)", q) or [0, 0])[1])
        below = 0 if self.ignore_below else int((re.search(r"\$AlterID &lt; (\d+)", q) or [0, 0])[1])
        rows = [b for b in co.bills.values() if b["kind"] == "buy" and b["alter"] > above and (not below or b["alter"] < below)]
        first, last = self.days(q)
        return self.wrap("".join(self.bill_xml(b, name == "Bills") for b in rows if first <= b["date"] <= last))

    def days(self, q):
        """The days asked for; written in a way this Tally doesn't know, it silently takes the period on its screen."""
        out = []
        for tag in ("SVFROMDATE", "SVTODATE"):
            m = re.search(rf'<{tag}( TYPE="Date")?>([^<]*)</{tag}>', q)
            how = "%Y%m%d" if m[2].isdigit() else "%d-%b-%Y"
            style = {(True, "%d-%b-%Y"): "typed", (True, "%Y%m%d"): "numbers", (False, "%d-%b-%Y"): "plain"}.get((bool(m[1]), how))
            if style != self.dates:
                return self.period
            out.append(time.strftime("%Y%m%d", time.strptime(m[2], how)))
        return out

    @staticmethod
    def wrap(body):
        return ("<ENVELOPE><BODY><DESC><CMPINFO><COMPANY>0</COMPANY><STOCKITEM>0</STOCKITEM><VOUCHER>0</VOUCHER></CMPINFO></DESC>"
                f"<DATA><COLLECTION>{body}</COLLECTION></DATA></BODY></ENVELOPE>")

    @staticmethod
    def bill_xml(b, full):
        x = (f'<VOUCHER REMOTEID="{b["guid"]}" VCHTYPE="{b["type"]}"><DATE>{b["date"]}</DATE><GUID>{b["guid"]}</GUID><ALTERID> {b["alter"]}</ALTERID>'
             f'<ISCANCELLED>{b["cancelled"]}</ISCANCELLED><ISOPTIONAL>No</ISOPTIONAL>')
        if full:
            amount = b["rate"] * 10
            x += f'<VOUCHERTYPENAME>{b["type"]}</VOUCHERTYPENAME><VOUCHERNUMBER>N</VOUCHERNUMBER><PARTYLEDGERNAME>{escape(b["party"])}</PARTYLEDGERNAME>'
            for tag in ("ALLINVENTORYENTRIES.LIST", "INVENTORYENTRIES.LIST"):   # the same line under both names
                x += (f'<{tag}><STOCKITEMNAME>{escape(b["item"])}</STOCKITEMNAME><RATE>{b["rate"]}.00/Strip</RATE><AMOUNT>-{amount}.00</AMOUNT>'
                      f'<ACTUALQTY> 10 Strip</ACTUALQTY><BILLEDQTY> 10 Strip</BILLEDQTY><UDF:NOTE DESC="`x`">SECRETNOTE</UDF:NOTE><BATCHALLOCATIONS.LIST><BATCHNAME>B1</BATCHNAME>'
                      f'<EXPIRYPERIOD>31-Dec-2028</EXPIRYPERIOD><AMOUNT>-{amount}.00</AMOUNT><ACTUALQTY> 10 Strip</ACTUALQTY><BILLEDQTY> 10 Strip</BILLEDQTY></BATCHALLOCATIONS.LIST></{tag}>')
            x += (f'<LEDGERENTRIES.LIST><LEDGERNAME>{escape(b["party"])}</LEDGERNAME><AMOUNT>{amount}</AMOUNT><BANKALLOCATIONS.LIST><BANKNAME>SECRETBANK</BANKNAME></BANKALLOCATIONS.LIST></LEDGERENTRIES.LIST>'
                  f'<LEDGERENTRIES.LIST><LEDGERNAME>Cash Discount</LEDGERNAME><AMOUNT>{b["discount"]}</AMOUNT></LEDGERENTRIES.LIST>')
        return x + "</VOUCHER>"
