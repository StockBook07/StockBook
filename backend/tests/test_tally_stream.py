"""Big Tally answers are read a piece at a time (the server may have only 1 GB of memory)."""
import gzip
import io
import resource
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tally_import as ti  # noqa: E402

TRICKY = ('<?xml version="1.0" encoding="UTF-16"?><ENVELOPE><BODY><DATA><COLLECTION>'
          '<UDF:STUFF>x</UDF:STUFF>'
          '<VOUCHER VCHTYPE="Purchase"><DATE>20250102</DATE><GUID>g1</GUID><ALTERID>77</ALTERID>'
          '<PARTYLEDGERNAME>KESHO RAM & SONS&#4;</PARTYLEDGERNAME>'
          '<ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>DOLO &amp; 650 ₹</STOCKITEMNAME></ALLINVENTORYENTRIES.LIST></VOUCHER>'
          '<VOUCHER VCHTYPE="Sales"><DATE>20250103</DATE><PARTYLEDGERNAME>Cash</PARTYLEDGERNAME>'
          '<ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>X</STOCKITEMNAME></ALLINVENTORYENTRIES.LIST></VOUCHER>'
          '<STOCKITEM NAME="NEW &amp; SYRUP"><PARENT>Syrups</PARENT></STOCKITEM>'
          '</COLLECTION></DATA></BODY></ENVELOPE>')


def test_same_result_in_tiny_pieces_and_all_encodings():
    for raw in (TRICKY.encode("utf-16"), TRICKY.encode("utf-16-le"), TRICKY.encode("utf-8"),
                b"\xef\xbb\xbf" + TRICKY.encode("utf-8")):
        whole = b"".join(ti.iter_clean_chunks(io.BytesIO(raw)))
        for size in (1, 3, 7, 64):
            assert b"".join(ti.iter_clean_chunks(io.BytesIO(raw), chunk_size=size)) == whole
        assert whole == ti._clean(raw)
        bills, items = ti.parse_tally_stream(io.BytesIO(raw))
        assert len(bills) == 1 and bills[0].party == "KESHO RAM & SONS" and bills[0].alter_id == 77
        assert bills[0].items == ["DOLO & 650 ₹"] and items == [("NEW & SYRUP", "Syrups")]


def test_limit():
    try:
        ti.parse_tally_stream(io.BytesIO(TRICKY.encode("utf-8")), limit=100)
        assert False
    except ti.TooLarge:
        pass


def test_big_answer_uses_little_memory():
    # ~120 MB of UTF-16 XML (all vouchers, like Tally ignoring the period), gzip-compressed
    sale = ('<VOUCHER VCHTYPE="Sales"><DATE>20240101</DATE><PARTYLEDGERNAME>Cash</PARTYLEDGERNAME>'
            + "<ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>PARACETAMOL 500</STOCKITEMNAME><RATE>1.00/Nos</RATE></ALLINVENTORYENTRIES.LIST>" * 6
            + "</VOUCHER>")
    buy = ('<VOUCHER VCHTYPE="Purchase"><DATE>20240102</DATE><GUID>b{}</GUID><PARTYLEDGERNAME>AGENCY</PARTYLEDGERNAME>'
           '<ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>ITEM {}</STOCKITEMNAME></ALLINVENTORYENTRIES.LIST></VOUCHER>')
    gz = io.BytesIO()
    with gzip.GzipFile(fileobj=gz, mode="wb", compresslevel=1) as g:
        g.write("<ENVELOPE><COLLECTION>".encode("utf-16"))
        block = (sale * 50).encode("utf-16-le")
        for i in range(int(120e6 / len(block))):
            g.write(block)
            g.write(buy.format(i, i).encode("utf-16-le"))
        g.write("</COLLECTION></ENVELOPE>".encode("utf-16-le"))
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    gz.seek(0)
    bills, _ = ti.parse_tally_stream(gzip.GzipFile(fileobj=gz))
    grew_mb = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before) / 1024
    assert len(bills) > 100
    assert grew_mb < 60, grew_mb
