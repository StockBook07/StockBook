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


@pytest.fixture(autouse=True)
def _india(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Kolkata")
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
    assert t.time_check == ("ok" if abs(off) <= entry_times.SLACK else "corrected")


def test_midnight():
    assert entry_times.work_out(NOW, at(27, 23, 59), at(28, 8, 5)).noted_day == "2026-12-27"
    assert entry_times.work_out(NOW, at(28, 0, 1), at(28, 8, 5)).noted_day == "2026-12-28"


def test_clock_put_right_before_sending():
    wrong = timedelta(days=-2000)
    t = entry_times.work_out(NOW, at(27, 23, 50, wrong), at(28, 8, 5), at(27, 21, 0), at(27, 21, 0, wrong))
    assert (t.noted_day, t.time_check) == ("2026-12-27", "corrected")
    # Never talked to the server with that clock: it can't be known, so it isn't guessed
    t = entry_times.work_out(NOW, at(27, 23, 50, wrong), at(28, 8, 5))
    assert (t.noted_day, t.time_check, t.noted_at) == ("2026-12-28", "unknown", NOW.isoformat())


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
                "noted_at": y.isoformat(), "sent_at": now.isoformat()}
        made = c.post("/api/logs", json=body, headers=ravi).json()
        assert made["date"] == made["noted_day"] == yday and made["time_check"] == "ok"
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
