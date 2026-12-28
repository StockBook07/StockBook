"""Entries that arrive later than they were written (Batch 4.2)."""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

import entry_times
from fastapi.testclient import TestClient

from test_offline_server_side import _logs, logins, setup

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 28, 8, 5, tzinfo=IST).astimezone(timezone.utc)


@pytest.fixture(autouse=True, params=["Asia/Kolkata", "UTC", "America/Los_Angeles"])
def _server_zone(monkeypatch, request):
    """The shop's day is India's, wherever the server's own clock is set to."""
    monkeypatch.setenv("TZ", request.param)
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def at(day, h, m, off=timedelta(0)):
    return (datetime(2026, 12, day, h, m, tzinfo=IST) + off).astimezone(timezone.utc).isoformat()


@pytest.mark.parametrize("off", [timedelta(0), timedelta(hours=-9), timedelta(days=400), timedelta(days=-3000), timedelta(seconds=90)])
def test_last_nights_entry_keeps_its_own_day(off):
    """Written 11:50 PM, sent 8:05 AM, also when the phone's clock is wrong."""
    t = entry_times.work_out(NOW, at(27, 23, 50, off), at(28, 8, 5, off), at(27, 21, 0), at(27, 21, 0, off))
    assert t.noted_day == "2026-12-27"
    assert abs(entry_times.parse(t.noted_at) - entry_times.parse(at(27, 23, 50))) <= timedelta(minutes=2)
    assert t.noted_at_phone == at(27, 23, 50, off)
    assert t.time_check == ("verified" if abs(off) <= entry_times.SLACK else "corrected")
    assert t.sent_at_phone == at(28, 8, 5, off)


def test_midnight():
    assert entry_times.work_out(NOW, at(27, 23, 59), at(28, 8, 5)).noted_day == "2026-12-27"
    assert entry_times.work_out(NOW, at(28, 0, 1), at(28, 8, 5)).noted_day == "2026-12-28"


def test_clock_put_right_before_sending():
    wrong = timedelta(days=-2000)
    t = entry_times.work_out(NOW, at(27, 23, 50, wrong), at(28, 8, 5), at(27, 21, 0), at(27, 21, 0, wrong))
    assert (t.noted_day, t.time_check) == ("2026-12-27", "corrected")
    # Never talked to the server with that clock: it can't be known, so it isn't guessed
    t = entry_times.work_out(NOW, at(27, 23, 50, wrong), at(28, 8, 5))
    assert (t.noted_day, t.time_check, t.noted_at) == ("2026-12-28", "uncertain", NOW.isoformat())


def test_only_a_clock_seen_right_before_and_after_is_verified():
    # Never compared with the server before writing: right when sending, but it could have been put right in between
    t = entry_times.work_out(NOW, at(27, 23, 50), at(28, 8, 5))
    assert (t.noted_day, t.time_check) == ("2026-12-27", "uncertain")
    # Nothing known about the clock when it was sent
    t = entry_times.work_out(NOW, at(27, 23, 50), None, at(27, 21, 0), at(27, 21, 0))
    assert (t.noted_day, t.time_check) == ("2026-12-27", "uncertain")
    # The clock was changed somewhere in between, and both readings are possible
    t = entry_times.work_out(NOW, at(28, 1, 0), at(28, 8, 5), at(27, 21, 0), at(27, 23, 0))
    assert (t.noted_day, t.time_check) == ("2026-12-27", "uncertain")
    # An app that sends no time at all: simply when it arrived
    t = entry_times.work_out(NOW)
    assert (t.noted_at, t.time_check, t.noted_at_phone, t.sent_at_phone) == (NOW.isoformat(), "arrival", None, None)


def test_what_the_phone_said_is_kept_word_for_word():
    t = entry_times.work_out(NOW, "2026-12-27T23:50:00+05:30", "2020-01-01T00:00:00.000Z", "x", "y")
    assert (t.noted_at_phone, t.sent_at_phone) == ("2026-12-27T23:50:00+05:30", "2020-01-01T00:00:00.000Z")


@pytest.mark.parametrize("bad", ["yesterday", "", "9999-12-31T23:59:59+00:00", "0001-01-01T00:00:00+14:00", "2026-12-27T23:50:00", "x" * 5000])
def test_rubbish_never_breaks_an_entry(bad):
    t = entry_times.work_out(NOW, bad, bad, bad, bad)
    assert t.noted_day == "2026-12-28" and entry_times.parse(t.noted_at) <= NOW


def test_never_later_than_its_arrival():
    t = entry_times.work_out(NOW, at(28, 8, 6))
    assert entry_times.parse(t.noted_at) == NOW


def _yesterday():
    return (datetime.now(IST) - timedelta(days=1)).replace(hour=23, minute=50, second=0, microsecond=0)


def test_board_history_and_original_time(tmp_path, monkeypatch):
    server, _sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, ravi, _m = logins(c)
        y, today = _yesterday(), datetime.now(IST).strftime("%Y-%m-%d")
        yday = y.strftime("%Y-%m-%d")
        with server.open_db() as conn:
            server._put_settings(conn, {"carry_forward": "0"})
        now = datetime.now(timezone.utc)
        body = {"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical", "client_id": "late-1",
                "noted_at": y.isoformat(), "sent_at": now.isoformat(),
                "seen_server": (y - timedelta(hours=1)).isoformat(), "seen_phone": (y - timedelta(hours=1)).isoformat()}
        made = c.post("/api/logs", json=body, headers=ravi).json()
        assert made["date"] == made["noted_day"] == yday and made["time_check"] == "verified"
        assert made["created_at"] >= now.isoformat()  # when the server got it
        assert [l["id"] for l in c.get(f"/api/logs?date={yday}", headers=a).json()] == [made["id"]]
        # With "move to the next day" on it goes on to today's board, and still knows its own day
        with server.open_db() as conn:
            server._put_settings(conn, {"carry_forward": "1", "carry_forward_since": "2026-01-01"})
        [l] = _logs(c, a)
        assert (l["date"], l["noted_day"], l["noted_at"]) == (today, yday, made["noted_at"])
        # An app that sends no times: as before
        plain = c.post("/api/logs", json={"medicine_name": "Crocin", "quantity": "1", "category": "ethical"}, headers=ravi).json()
        assert plain["date"] == plain["noted_day"] == today and plain["noted_at_phone"] is None
        assert plain["time_check"] == "arrival"


def test_deleted_entry_does_not_come_back(tmp_path, monkeypatch):
    server, _sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, ravi, mohan = logins(c)
        body = {"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical", "client_id": "p-1"}
        first = c.post("/api/logs", json=body, headers=ravi).json()  # the answer was lost
        assert c.delete(f"/api/logs/{first['id']}", headers=a).status_code == 200
        again = c.post("/api/logs", json=body, headers=ravi)
        assert again.status_code == 200 and again.json()["already_deleted"] and again.json()["id"] == first["id"]
        assert "supplier_id" not in again.json()
        assert _logs(c, a) == []
        # Somebody else using the same id gets their own entry, and learns nothing about the deleted one
        other = c.post("/api/logs", json=body, headers=mohan).json()
        assert other["id"] != first["id"] and "already_deleted" not in other
        assert c.post(f"/api/trash/{first['id']}/restore", headers=a).status_code == 200
        assert len(_logs(c, a)) == 2


def test_same_entry_many_times_at_once(tmp_path, monkeypatch):
    server, _sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, ravi, _m = logins(c)
        body = {"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical", "client_id": "p-1"}
        with ThreadPoolExecutor(8) as pool:
            codes = [r.status_code for r in pool.map(lambda _: c.post("/api/logs", json=body, headers=ravi), range(16))]
        assert set(codes) <= {200, 503} and 200 in codes
        assert c.post("/api/logs", json=body, headers=ravi).status_code == 200
        assert len(_logs(c, a)) == 1


def test_every_part_of_the_server_uses_the_shops_day(monkeypatch):
    """11:50 PM and 0:10 AM in India, on a server set to another zone."""
    import pharmacy
    import server
    for moment, day in ((datetime(2026, 12, 27, 23, 50, tzinfo=IST), "2026-12-27"), (datetime(2026, 12, 28, 0, 10, tzinfo=IST), "2026-12-28")):
        monkeypatch.setattr(entry_times, "utc_now", lambda: moment.astimezone(timezone.utc))
        assert server.today_str() == pharmacy._today() == entry_times.shop_now().strftime("%Y-%m-%d") == day


def test_an_entry_sent_for_another_login_is_not_taken(tmp_path, monkeypatch):
    """The phone says whose entry it is; if the login changed on the way, nothing is saved under the wrong name."""
    server, _sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, ravi, mohan = logins(c)
        ids = {u["username"]: u["id"] for u in c.get("/api/users", headers=a).json()}
        body = {"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical", "client_id": "s-1"}
        wrong = c.post("/api/logs", json=body, headers={**mohan, "X-Stockbook-For": f"1:{ids['ravi']}"})
        assert wrong.status_code == 401 and _logs(c, a) == []  # 401: the phone keeps the entry for its maker
        other_shop = c.post("/api/logs", json=body, headers={**ravi, "X-Stockbook-For": f"2:{ids['ravi']}"})
        assert other_shop.status_code == 401 and _logs(c, a) == []
        assert c.post("/api/logs", json=body, headers={**ravi, "X-Stockbook-For": f"1:{ids['ravi']}"}).status_code == 200
