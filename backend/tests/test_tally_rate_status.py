"""The real cost of a medicine from Tally bills, and a sync status that never shows an old OK as a fresh one."""
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins  # noqa: E402

TODAY = date.today().strftime("%Y%m%d")


def entry(item, actual, billed, rate, amount, batch="B1"):
    """Purchases are debits: Tally writes their amounts with a minus."""
    return (f"<ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>{item}</STOCKITEMNAME><RATE>{rate}</RATE><AMOUNT>-{amount}</AMOUNT>"
            f"<ACTUALQTY> {actual}</ACTUALQTY><BILLEDQTY> {billed}</BILLEDQTY><BATCHALLOCATIONS.LIST><BATCHNAME>{batch}</BATCHNAME>"
            f"<AMOUNT>-{amount}</AMOUNT><ACTUALQTY> {actual}</ACTUALQTY><BILLEDQTY> {billed}</BILLEDQTY></BATCHALLOCATIONS.LIST>"
            "</ALLINVENTORYENTRIES.LIST>")


def ledger(name, amount, party="No"):
    return f"<LEDGERENTRIES.LIST><LEDGERNAME>{name}</LEDGERNAME><ISPARTYLEDGER>{party}</ISPARTYLEDGER><AMOUNT>{amount}</AMOUNT></LEDGERENTRIES.LIST>"


def voucher(guid, party, *parts, day=TODAY):
    return (f'<VOUCHER VCHTYPE="Purchase"><DATE>{day}</DATE><GUID>{guid}</GUID><ALTERID>5</ALTERID>'
            f"<PARTYLEDGERNAME>{party}</PARTYLEDGERNAME>{''.join(parts)}</VOUCHER>")


def xml(*vouchers):
    return ("<ENVELOPE>" + "".join(vouchers) + "</ENVELOPE>").encode()


def key_of(c, a):
    return {"X-Stockbook-Key": c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]}


@pytest.mark.parametrize("parts, expected", [
    ([entry("DOLO", "11 Strip", "10 Strip", "100.00/Strip", 1000)], (100, "10+1", 0, 90.91)),
    ([entry("DOLO", "20 Strip", "10 Strip", "100.00/Strip", 1000)], (100, "10+10", 0, 50)),
    ([entry("DOLO", "10 Strip", "10 Strip", "100.00/Strip", 1000)], (100, "", 0, 100)),
    ([entry("DOLO", "10 Strip", "10 Strip", "100.00/Strip", 800)], (100, "", 20, 80)),  # discount on the line
    # the free pieces on a line of their own
    ([entry("DOLO", "10 Strip", "10 Strip", "100.00/Strip", 1000), entry("DOLO", "1 Strip", "0 Strip", "", 0)], (100, "10+1", 0, 90.91)),
    ([entry("DOLO", "10 Strip", "10 Strip", "100.00/Strip", 1000), entry("DOLO", "1 Strip", "1 Strip", "", 0)], (100, "10+1", 0, 90.91)),
    # two batches, the free ones only in the second
    ([entry("DOLO", "5 Strip", "5 Strip", "100.00/Strip", 500), entry("DOLO", "6 Strip", "5 Strip", "100.00/Strip", 500, "B2")], (100, "10+1", 0, 90.91)),
    # the rate is for a strip, the quantity in boxes: the rate stays the rate of a strip
    ([entry("DOLO", "2 Box", "2 Box", "10.00/Strip", 200)], (10, "", 0, 10)),
    ([entry("DOLO", "100 Strip", "100 Strip", "1000.00/Box", 10000)], (1000, "", 0, 1000)),
    # 5% off the whole bill; GST, rounding and the supplier's own line are not a discount
    ([entry("DOLO", "11 Strip", "10 Strip", "100.00/Strip", 1000), entry("OTHER", "1 Strip", "1 Strip", "1000.00/Strip", 1000),
      ledger("RAMESH DISCOUNT HOUSE", 1995, "Yes"), ledger("CASH DISCOUNT", 100), ledger("INPUT CGST", -95), ledger("Round Off", 0.2)],
     (100, "10+1", 5, 86.36)),
    # a charge (not a discount) under a discount-like name has the items' sign: left alone
    ([entry("DOLO", "10 Strip", "10 Strip", "100.00/Strip", 1000), ledger("Discount reversed", -50)], (100, "", 0, 100)),
])
def test_cost_of_a_tally_bill(tmp_path, monkeypatch, parts, expected):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.post("/api/tally/push", content=xml(voucher("g1", "RAMESH DISCOUNT HOUSE", *parts)), headers=key_of(c, a))
        b = c.get("/api/rates", params={"name": "DOLO"}, headers=a).json()["best"]
        assert (b["rate"], b["scheme"], b["discount"], b["effective"]) == expected


def test_cheapest_supplier_counts_free_pieces_once(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.post("/api/tally/push", headers=key_of(c, a), content=xml(
            voucher("g1", "REAL FIFTY", entry("DOLO", "20 Strip", "10 Strip", "100.00/Strip", 1000)),
            voucher("g2", "FLAT SIXTY", entry("DOLO", "10 Strip", "10 Strip", "60.00/Strip", 600))))
        r = c.get("/api/rates", params={"name": "DOLO"}, headers=a).json()
        assert [(x["supplier"], x["effective"]) for x in r["rates"]] == [("REAL FIFTY", 50), ("FLAT SIXTY", 60)]


def test_a_shop_whose_database_was_not_updated_keeps_working(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        k = key_of(c, a)
        db = sqlite3.connect(str(tmp_path / "stockbook.db"))
        db.execute("ALTER TABLE purchase_lines DROP COLUMN bill_discount")
        db.commit()
        db.close()
        r = c.post("/api/tally/push", content=xml(voucher("g1", "RAM", entry("DOLO", "11 Strip", "10 Strip", "100.00/Strip", 1000))), headers=k)
        assert r.status_code == 200
        assert c.get("/api/rates", params={"name": "DOLO"}, headers=a).json()["best"]["effective"] == 90.91


class Shop:
    def __init__(self, server, c, path):
        self.server, self.c, self.path = server, c, path
        self.a, self.e, _ = logins(c)
        self.k = key_of(c, self.a)

    def ev(self, kind, text=""):
        return self.c.post("/api/tally/agent", json={"event": kind, "text": text}, headers=self.k).json()

    def push(self, company="", guid="g1", day=TODAY):
        head = {**self.k, **({"X-Stockbook-Company": company} if company else {})}
        body = xml(voucher(guid, "RAM", entry("DOLO", "1 Strip", "1 Strip", "10.00/Strip", 10), day=day))
        assert self.c.post("/api/tally/push", content=body, headers=head).status_code == 200

    def put(self, **values):
        db = sqlite3.connect(str(self.path / "stockbook.db"))
        for key, v in values.items():
            db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, v))
        db.commit()
        db.close()

    def st(self):
        return self.c.get("/api/tally/settings", headers=self.a).json()

    def health(self):
        h = self.c.get("/api/tally/health", headers=self.a).json()["health"]
        assert h == self.st()["tally_health"]
        return h


@pytest.fixture
def shop(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        yield Shop(server, c, tmp_path)


def ago(**kw):
    return (datetime.now(timezone.utc) - timedelta(**kw)).isoformat()


def test_never_connected_says_nothing(shop):
    assert shop.health() is None
    ever = lambda: shop.c.get("/api/tally/health", headers=shop.a).json()["set_up"]  # noqa: E731
    assert ever() is False  # the home screen then shows where to connect it
    assert shop.c.get("/api/tally/health", headers=shop.e).status_code == 403
    shop.put(tally_agent_seen=ago(days=40))
    assert ever() is True


def test_good_sync_then_automatic_sync_off_for_weeks(shop):
    """The switch is off and the computer still checks in: an old OK must not look like a fresh one."""
    shop.ev("check"); shop.ev("start"); shop.push(); shop.ev("done", "OK: 1 new items, 1 new bills")
    assert shop.health()["ok"] is True
    shop.c.put("/api/tally/auto", json={"auto": False}, headers=shop.a)
    assert shop.health()["ok"] is True  # synced today: nothing to warn about yet
    old = ago(days=18)
    shop.put(tally_last_run=old, tally_last_good="")  # a database from before this version has no tally_last_good
    shop.ev("check")
    h = shop.health()
    assert (h["ok"], h["code"], h["last_good"]) == (False, "off", old)


def test_old_sync_with_automatic_sync_on(shop):
    shop.ev("check"); shop.ev("start"); shop.ev("done", "OK: 1 new items, 1 new bills")
    shop.put(tally_last_run=ago(hours=23), tally_last_good=ago(hours=23))
    assert shop.health()["ok"] is True
    shop.put(tally_last_run=ago(hours=25), tally_last_good=ago(hours=25))
    assert shop.health()["code"] == "old"  # the computer checks in, but Tally is closed
    shop.put(tally_agent_seen=ago(hours=30))
    assert shop.health()["code"] == "away"


def test_half_an_upload_is_not_a_sync(shop):
    shop.ev("check"); shop.ev("start"); shop.push()
    assert shop.st()["tally_last_run"] == "" and shop.health() is None  # still running
    shop.put(tally_agent_step=ago(minutes=50))  # the computer was switched off in the middle...
    shop.ev("check")                            # ...and is on again
    assert shop.st()["tally_agent_running"] is False
    assert shop.health()["code"] == "stopped" and shop.health()["last_good"] is None
    assert shop.c.post("/api/tally/request-sync", json={"mode": "new"}, headers=shop.a).status_code == 200


def test_failed_sync_keeps_the_time_of_the_last_good_one(shop):
    shop.ev("check"); shop.ev("start"); shop.ev("done", "OK: 1 new items, 1 new bills")
    good = shop.health()["last_good"]
    shop.ev("check"); shop.ev("start"); shop.ev("error", "Tally is not open on the shop computer.")
    h = shop.health()
    assert h["code"] == "failed" and "Tally is not open" in h["text"] and h["last_good"] == good


def test_skipped_company_is_not_ok(shop):
    shop.push(company="SHOP CO")
    shop.ev("check"); shop.ev("start")
    shop.ev("done", "OK: 0 new items, ")  # the only company was skipped
    assert shop.st()["tally_last_ok"] == "0" and "No company was read" in shop.health()["text"]
    shop.ev("check"); shop.ev("start")
    shop.ev("done", "OK: 0 new items, 0 new bills - OLD YEAR")
    assert shop.st()["tally_last_ok"] == "0" and "SHOP CO was not read" in shop.health()["text"]
    shop.ev("check"); shop.ev("start")
    shop.ev("done", "OK: 0 new items, 0 new bills - OLD YEAR; 0 new bills - SHOP CO")
    assert shop.st()["tally_last_ok"] == "1" and shop.health()["ok"] is True


def test_upload_without_check_in_still_counts(shop):
    """Older scripts and hand uploads never say start or done."""
    shop.push()
    assert shop.health()["ok"] is True and "Upload from Tally computer" in shop.st()["tally_last_status"]
