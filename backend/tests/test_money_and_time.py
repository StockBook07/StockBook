"""Batch 4.5: exact money and the shop's day."""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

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
    assert money.line_paise("₹1,250.50", "2.5 strips") == 312625 and money.line_paise("10", "") == 1000 and money.line_paise("", "3") == 0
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
    assert [server._clean_mrp(x) for x in ("₹1,250.5", "1.005", "nan", "1e5", "", "as per bill")] == ["1250.50", "1.01", "nan", "1e5", "", "as per bill"]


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
