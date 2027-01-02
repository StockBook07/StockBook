"""Batch 4.5: exact money and the shop's day."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import conflicts  # noqa: E402
import credit  # noqa: E402
import data_check  # noqa: E402
import entry_times  # noqa: E402
import money  # noqa: E402
import rates  # noqa: E402
from test_multishop import H, setup  # noqa: E402


@pytest.fixture
def shop(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        yield c, H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]), server


def test_rounding():
    assert [money.round_to(x) for x in (1.005, 2.675, -1.005, 0.125, None, "nan", float("inf"))] == [1.01, 2.68, -1.01, 0.13, 0, 0, 0]
    assert [money.paise(x) for x in (0.29, 1.15, 19.99, 1000000)] == [29, 115, 1999, 100000000]
    assert credit.money(1234567.5) == "12,34,567.50" and credit.money(-0.29) == "-0.29"


def test_rates_keep_their_decimals():
    assert rates.effective_rate(33.335, "10+1") == 30.30 and rates.effective_rate(2.675, "") == 2.68
    b = rates.bill_cost([{"qty": 11, "free_qty": 1, "rate": 12.3456, "amount": 123.456, "bill_discount": 2.5}])
    assert b == {"rate": 12.35, "scheme": "10+1", "discount": 2.5, "effective": 10.94}


def test_credit_book_adds_up_to_the_paisa(shop):
    c, a, server = shop
    cid = c.post("/api/credit/customers", json={"name": "Sita", "amount": 0.1}, headers=a).json()["id"]
    for _ in range(40):
        c.post("/api/credit/entries", json={"customer_id": cid, "kind": "gave", "amount": 0.1}, headers=a)
    c.post("/api/credit/entries", json={"customer_id": cid, "kind": "got", "amount": 4.1}, headers=a)
    got = c.get("/api/credit", headers=a).json()
    assert got["total_due"] == 0 and got["owing"] == 0 and got["customers"][0]["balance"] == 0
    with server.open_db() as conn:
        assert data_check.money_check(conn)["credit book"] == {"amounts": 42, "not in whole paise": 0, "balances that differ": 0, "total differs by paise": 0}
        conn.execute("UPDATE credit_entries SET amount = 10.004 WHERE kind = 'got'")
        assert data_check.money_check(conn)["credit book"]["not in whole paise"] == 1
        assert conn.execute("SELECT amount FROM credit_entries WHERE kind = 'got'").fetchone()[0] == 10.004  # told, not changed


def test_prices_typed(shop):
    _, _, server = shop
    assert [server._clean_mrp(x) for x in ("₹1,250.5", "1.005", ".5", "1,5", "12/15", "nan", "1e5", "", ".")] == ["1250.50", "1.01", "0.50", "1,5", "12/15", "nan", "1e5", "", "."]


@pytest.mark.parametrize("utc, day", [("2026-12-31T18:29:59", "2026-12-31"), ("2026-12-31T18:30:00", "2027-01-01")])
def test_the_shops_day_changes_at_midnight_in_india(shop, monkeypatch, utc, day):
    c, a, _ = shop
    now = datetime.fromisoformat(utc).replace(tzinfo=timezone.utc)
    monkeypatch.setattr(entry_times, "utc_now", lambda: now)
    got = c.post("/api/credit/customers", json={"name": f"At {utc}", "amount": 5}, headers=a).json()
    assert got["history"][0]["date"] == day


def test_a_phone_with_a_wrong_clock(shop, monkeypatch):
    c, a, _ = shop
    monkeypatch.setattr(entry_times, "utc_now", lambda: datetime(2026, 12, 31, 18, 40, tzinfo=timezone.utc))  # 00:10 on 1 January in India
    cid = c.post("/api/credit/customers", json={"name": "Clock"}, headers=a).json()["id"]
    for sent, kept in (("2031-05-01", "2027-01-01"), ("2026-12-31", "2026-12-31"), (None, "2027-01-01")):
        c.post("/api/credit/entries", json={"customer_id": cid, "kind": "gave", "amount": 1, "date": sent}, headers=a)
        assert kept in [h["date"] for h in c.get(f"/api/credit/customers/{cid}", headers=a).json()["history"]]
        assert "2031-05-01" not in [h["date"] for h in c.get(f"/api/credit/customers/{cid}", headers=a).json()["history"]]


@pytest.mark.parametrize("utc, last_ok, due", [("2026-12-31T18:31:00", "2026-12-31T18:29:00", True), ("2026-12-31T18:31:00", "2026-12-31T18:30:30", False),
                                               ("2026-12-31T18:29:00", "2026-12-31T06:31:00", False)])
def test_gmail_backup_at_midnight_in_india(shop, utc, last_ok, due):
    _, _, server = shop
    now = datetime.fromisoformat(utc).replace(tzinfo=timezone.utc).astimezone(entry_times.SHOP_ZONE)
    assert server._gbackup_due({"gbackup_on": "1", "gbackup_last_ok": last_ok + "+00:00", "gbackup_last_try": ""}, now) is due


TYPED = json.loads((Path(__file__).parent / "typed_numbers.json").read_text(encoding="utf-8"))  # the app's own test reads it too


def test_typed_numbers_mean_the_same_here_and_in_the_app():
    wrong = [(t, n) for read, kind in ((money.typed_price, "price"), (money.typed_count, "count")) for t, n in TYPED[kind]
             if read(t) != (None if n is None else money.Decimal(n))]
    assert wrong == [] and [x for x in TYPED["line"] if money.line_paise(x[0], x[1]) != x[2]] == []


def test_credit_waiting_says_what_it_could_not_count(shop):
    c, a, server = shop
    sup = c.post("/api/suppliers", json={"name": "Kishoram"}, headers=a).json()["id"]
    for name, qty, mrp in (("Good", ".5", "33.33"), ("Dot", "2", "."), ("None", "2", ""), ("Plus", "10+1", "20")):
        assert c.post("/api/returns", json={"supplier_id": sup, "supplier_name": "Kishoram", "medicine_name": name, "quantity": qty, "mrp": mrp}, headers=a).status_code == 200
    with server.open_db() as conn:
        conn.execute("UPDATE returns SET status = 'returned', returned_at = ?", (entry_times.utc_now().isoformat(),))
        check = data_check.money_check(conn)["returns"]
    rep = c.get("/api/reports/suppliers", headers=a).json()
    row = rep["suppliers"][0]
    assert row["credit_value"] == 16.67 and row["not_counted"] == 3 and rep["dues_checked"] is False
    assert {x["medicine_name"]: (x["mrp"], x["value"]) for x in row["credit_pending"]} == {
        "Good": ("33.33", 16.67), "Dot": (".", None), "None": ("", None), "Plus": ("20.00", None)}  # the dot stays as it was typed
    assert (check["items"], check["no MRP"], check["MRP unclear"], check["quantity unclear"]) == (4, 1, 1, 1)


@pytest.mark.parametrize("noted, server_then, phone_then, sent, day, words", [
    # written 23:50 on 31 December without internet, sent 00:10 in India: it belongs to the 31st
    ("2026-12-31T18:20:00Z", "2026-12-31T18:00:00Z", "2026-12-31T18:00:00Z", "2026-12-31T18:40:00Z", "2026-12-31", "(dated 2026-12-31)"),
    # the same on a phone that is a year ahead: its clock is corrected, and what it said is noted
    ("2027-12-31T18:20:00Z", "2026-12-31T18:00:00Z", "2027-12-31T18:00:00Z", "2027-12-31T18:40:00Z", "2026-12-31", "(dated 2026-12-31)"),
    # written at 00:05 in India, sent at once: today, nothing to say
    ("2026-12-31T18:35:00Z", "2026-12-31T18:00:00Z", "2026-12-31T18:00:00Z", "2026-12-31T18:40:00Z", "2027-01-01", ""),
    # the clock was changed after the last contact: the best guess, and the log says it is one
    ("2026-12-20T10:00:00Z", "2026-12-31T18:00:00Z", "2026-12-31T18:00:00Z", None, "2027-01-01", "(dated 2027-01-01, the phone said 2026-12-20, the phone's clock could not be checked)"),
    # no earlier contact to compare with, and it comes out as today: the log still says it isn't certain
    ("2026-12-31T18:35:00Z", None, None, "2026-12-31T18:40:00Z", "2027-01-01", "(dated 2027-01-01, the phone's clock could not be checked)"),
    # the phone sent a time that can't be read
    ("yesterday", None, None, "2026-12-31T18:40:00Z", "2027-01-01", "(dated 2027-01-01, the phone said 2026-12-31, the phone's clock could not be checked)"),
    # only a day, no time: another day than today can't be checked
    (None, None, None, None, "2026-12-31", "(dated 2026-12-31, the phone's clock could not be checked)"),
])
def test_money_written_without_internet_keeps_its_day(shop, monkeypatch, noted, server_then, phone_then, sent, day, words):
    c, a, server = shop
    monkeypatch.setattr(entry_times, "utc_now", lambda: datetime(2026, 12, 31, 18, 40, tzinfo=timezone.utc))
    cid = c.post("/api/credit/customers", json={"name": "Late"}, headers=a).json()["id"]
    said = {"2026-12-31T18:35:00Z": "2027-01-01"}.get(noted, noted[:10] if "12-20" in (noted or "") else "2026-12-31")
    got = c.post("/api/credit/entries", json={"customer_id": cid, "kind": "gave", "amount": 7, "date": said, "noted_at": noted, "seen_server": server_then,
                                              "seen_phone": phone_then}, headers={**a, **({"X-Stockbook-Sent": sent} if sent else {})})
    assert got.status_code == 200 and got.json()["history"][0]["date"] == day
    with server.open_db() as conn:
        detail = conn.execute("SELECT details FROM activity WHERE action = 'Credit book: gave on credit'").fetchone()[0]
    assert detail == "₹7 — Late" + (f" {words}" if words else "")


def test_challan_prices_follow_the_same_rule():
    import challan
    assert [challan._plain(x) for x in ("₹1,250.50", ".5", "20.", "1,5", "12/15", ".", "")] == ["1250.50", "0.5", "20", "", "", "", ""]


def test_unclear_old_returns_are_only_told_about(shop):
    c, a, server = shop
    sup = c.post("/api/suppliers", json={"name": "Kishoram"}, headers=a).json()["id"]
    for name, qty in (("Dot", "2"), ("Slash", "1"), ("None", "2"), ("Plus", "10+1")):
        assert c.post("/api/returns", json={"supplier_id": sup, "supplier_name": "Kishoram", "medicine_name": name, "quantity": qty}, headers=a).status_code == 200
    def everything():
        with server.open_db() as conn:
            return [tuple(r) for r in conn.execute("SELECT * FROM returns ORDER BY id")]

    with server.open_db() as conn:  # as an older app had left them
        for name, mrp in (("Dot", "."), ("Slash", "12/15"), ("Plus", "20")):
            conn.execute("UPDATE returns SET mrp = ?, status = 'returned', returned_at = ? WHERE medicine_name = ?", (mrp, entry_times.utc_now().isoformat(), name))
        rid = conn.execute("SELECT id FROM returns WHERE medicine_name = 'Slash'").fetchone()[0]
        conn.execute("UPDATE returns SET status = 'pending', returned_at = NULL WHERE id = ?", (rid,))  # a returned one can't be edited
    before = everything()
    for page in ("/api/returns", "/api/reports/suppliers", "/api/credit"):
        assert c.get(page, headers=a).status_code == 200
    with server.open_db() as conn:
        data_check.money_check(conn)
    server.init_db()  # as when the app starts again
    assert everything() == before
    assert c.put(f"/api/returns/{rid}", json={"quantity": "3"}, headers={**a, conflicts.HEADER: json.dumps({"quantity": "1", "mrp": "12/15"})}).status_code == 200  # another field is changed: the MRP stays
    with server.open_db() as conn:
        assert tuple(conn.execute("SELECT quantity, mrp FROM returns WHERE id = ?", (rid,)).fetchone()) == ("3", "12/15")
