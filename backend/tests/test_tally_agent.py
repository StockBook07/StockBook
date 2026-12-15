"""'Sync now' from any phone: the Tally computer checks in, picks up the request, reports
progress and the result; each Tally company keeps its own change number (AlterID)."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def bill(guid, date, alter, party, item):
    return (f'<VOUCHER><DATE>{date}</DATE><GUID>{guid}</GUID><ALTERID>{alter}</ALTERID>'
            f'<VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME><PARTYLEDGERNAME>{party}</PARTYLEDGERNAME>'
            f'<VOUCHERNUMBER>{guid}</VOUCHERNUMBER><ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>{item}</STOCKITEMNAME>'
            f'</ALLINVENTORYENTRIES.LIST></VOUCHER>').encode()


def xml(*vouchers):
    return b"<ENVELOPE><BODY><DATA><COLLECTION>" + b"".join(vouchers) + b"</COLLECTION></DATA></BODY></ENVELOPE>"


def test_sync_now_through_tally_computer(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        key = c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]
        k = {"X-Stockbook-Key": key}

        st = c.get("/api/tally/settings", headers=a).json()
        assert st["tally_agent_seen"] == "" and st["tally_agent_running"] is False

        assert c.post("/api/tally/agent", json={"event": "check"}).status_code == 401
        assert c.post("/api/tally/agent", json={"event": "check"}, headers=k).json()["request"] is None
        assert c.get("/api/tally/settings", headers=a).json()["tally_agent_seen"]

        # Admin presses "Sync now" on the phone; employees can't
        assert c.post("/api/tally/request-sync", json={"mode": "new"}, headers=e).status_code == 403
        r = c.post("/api/tally/request-sync", json={"mode": "all"}, headers=a)
        assert r.status_code == 200 and r.json()["tally_agent_request"] == "all"

        # The Tally computer picks it up once
        assert c.post("/api/tally/agent", json={"event": "check"}, headers=k).json()["request"] == "all"
        assert c.post("/api/tally/agent", json={"event": "check"}, headers=k).json()["request"] is None
        c.post("/api/tally/agent", json={"event": "start", "text": "Reading all old bills"}, headers=k)
        c.post("/api/tally/agent", json={"event": "progress", "text": "Reading bills Apr 2019"}, headers=k)
        st = c.get("/api/tally/settings", headers=a).json()
        assert st["tally_agent_running"] is True and st["tally_agent_progress"] == "Reading bills Apr 2019"
        assert c.post("/api/tally/request-sync", json={"mode": "new"}, headers=a).status_code == 409

        # Older company, full read: change number saved only at the end, for that company
        old = {**k, "X-Stockbook-Company": "Shop%20(2019-20)", "X-Stockbook-No-Alter": "1"}
        r = c.post("/api/tally/push", content=xml(bill("o1", "20190601", 700, "OLD AGENCY", "RARE SYRUP")), headers=old)
        assert r.status_code == 200 and r.json()["bills_new"] == 1
        assert c.get("/api/tally/push-state?company=Shop (2019-20)", headers=k).json()["max_alter_id"] == 0
        c.post("/api/tally/agent", json={"event": "done", "text": "OK: 1 new bills", "alters": {"Shop (2019-20)": 700}}, headers=k)
        assert c.get("/api/tally/push-state?company=Shop (2019-20)", headers=k).json()["max_alter_id"] == 700
        st = c.get("/api/tally/settings", headers=a).json()
        assert st["tally_agent_running"] is False and st["tally_last_ok"] == "1" and st["tally_last_status"] == "OK: 1 new bills"

        # The medicine from the old company now has its supplier
        meds = c.get("/api/medicines", params={"q": "RARE SYRUP"}, headers=a).json()
        assert meds[0]["default_supplier_name"] == "OLD AGENCY"

        # Main company: the value saved before companies were told apart is used when it's the only one open
        c.post("/api/tally/push", content=xml(bill("m1", "20261101", 9000, "NEW AGENCY", "DOLO 650")), headers=k)
        assert c.get("/api/tally/push-state", headers=k).json()["max_alter_id"] == 9000
        assert c.get("/api/tally/push-state?company=Main&single=true", headers=k).json()["max_alter_id"] == 9000
        assert c.get("/api/tally/push-state?company=Main&single=false", headers=k).json()["max_alter_id"] == 0
        # ...and an old company's numbers never change the main one's
        assert c.get("/api/tally/push-state?company=Shop (2019-20)", headers=k).json()["max_alter_id"] == 700

        # A company finished in the middle of a run is remembered right away
        c.post("/api/tally/agent", json={"event": "progress", "text": "Read all bills", "alters": {"Shop (2020-21)": 1200}}, headers=k)
        assert c.get("/api/tally/push-state?company=Shop (2020-21)", headers=k).json()["max_alter_id"] == 1200

        # "Stop sync" from the phone: shown as stopped at once; the Tally computer is told at its next step
        c.post("/api/tally/agent", json={"event": "start", "text": "Reading all old bills"}, headers=k)
        assert c.post("/api/tally/stop-sync", headers=e).status_code == 403
        st = c.post("/api/tally/stop-sync", headers=a).json()
        assert st["tally_agent_running"] is False
        assert c.get("/api/tally/settings", headers=a).json()["tally_last_status"].startswith("Stopped by")
        assert c.post("/api/tally/agent", json={"event": "progress", "text": "Reading bills May 2020"}, headers=k).json().get("stop") is True
        assert c.get("/api/tally/settings", headers=a).json()["tally_agent_running"] is False
        # The next run starts fresh
        assert c.post("/api/tally/agent", json={"event": "check"}, headers=k).json()["request"] is None
        c.post("/api/tally/agent", json={"event": "start", "text": "Syncing"}, headers=k)
        assert "stop" not in c.post("/api/tally/agent", json={"event": "progress", "text": "x"}, headers=k).json()

        # A problem on the Tally computer is shown
        c.post("/api/tally/agent", json={"event": "error", "text": "Tally is not open"}, headers=k)
        st = c.get("/api/tally/settings", headers=a).json()
        assert st["tally_last_ok"] == "0" and st["tally_last_status"] == "Tally is not open"


def test_connect_to_tally_without_syncing(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = {"X-Stockbook-Key": c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]}
        assert c.post("/api/tally/connect", headers=e).status_code == 403
        r = c.post("/api/tally/connect", headers=a).json()
        assert r["queued"] and r["tally_agent_request"] == "connect" and r["tally_agent_running"] is False
        assert c.post("/api/tally/agent", json={"event": "check"}, headers=k).json()["request"] == "connect"
        c.post("/api/tally/agent", json={"event": "tally", "tally_open": True, "text": "Tally is open",
                                         "companies": ["NEW\\GARG", "OLD (from 1-Apr-17)"]}, headers=k)
        st = c.get("/api/tally/settings", headers=a).json()
        assert st["tally_agent_tally"]["open"] is True
        assert st["tally_agent_tally"]["companies"] == ["NEW\\GARG", "OLD (from 1-Apr-17)"]
        assert st["tally_agent_running"] is False and st["tally_last_run"] == ""  # nothing synced
        # Stop connecting: the request is taken back before the shop computer picks it up
        c.post("/api/tally/connect", headers=a)
        assert c.post("/api/tally/cancel-connect", headers=e).status_code == 403
        r = c.post("/api/tally/cancel-connect", headers=a).json()
        assert r["cancelled"] and r["tally_agent_request"] == ""
        assert c.post("/api/tally/agent", json={"event": "check"}, headers=k).json()["request"] is None
        # ...and it never cancels a real sync
        c.post("/api/tally/request-sync", json={"mode": "new"}, headers=a)
        assert c.post("/api/tally/cancel-connect", headers=a).json()["tally_agent_request"] == "new"
        assert c.post("/api/tally/agent", json={"event": "check"}, headers=k).json()["request"] == "new"
        # Can't "connect" in the middle of a sync
        c.post("/api/tally/request-sync", json={"mode": "all"}, headers=a)
        assert c.post("/api/tally/connect", headers=a).status_code == 409


def test_big_upload_saved_in_small_batches(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    monkeypatch.setattr(server, "GENTLE_PAUSE_SECONDS", 0)
    monkeypatch.setattr(server, "GENTLE_BATCH_BILLS", 7)
    rests = []
    real_rest = server._rest
    monkeypatch.setattr(server, "_rest", lambda conn: (rests.append(1), real_rest(conn)))
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        k = {"X-Stockbook-Key": c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]}
        data = xml(*[bill(f"g{i}", "20260101", 100 + i, f"AGENCY {i % 3}", f"ITEM {i}") for i in range(50)])
        r = c.post("/api/tally/push", content=data, headers=k).json()
        assert r["bills_new"] == 50 and r["new_medicines"] == 50
        assert len(rests) == 8  # 50 bills, 7 at a time
        assert c.post("/api/tally/push", content=data, headers=k).json()["bills_already_imported"] == 50


def test_company_without_bills_is_not_read_again(tmp_path, monkeypatch):
    """An old year's company that has no purchase bills isn't read in full every 12 hours."""
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        k = {"X-Stockbook-Key": c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]}
        old = "GARG MEDICOS - (from 1-Apr-17)"
        state = lambda co: c.get("/api/tally/push-state", params={"company": co}, headers=k).json()["max_alter_id"]  # noqa: E731
        assert state(old) == 0
        c.post("/api/tally/agent", json={"event": "done", "text": (
            "OK: 0 new items, 0 new bills - GARG MEDICOS; waiting to read all bills - " + old + " (tried in the last 12 hours)")}, headers=k)
        assert state(old) == 1 and state("GARG MEDICOS") == 0
        other = "OLD CO"
        c.post("/api/tally/agent", json={"event": "done", "text": (
            "OK: 0 new items, no purchase bills came from Tally - " + other + " - is the right company open?; 0 new bills - " + other + " (all bills read)")}, headers=k)
        assert state(other) == 1
        # A company that has real bills keeps its own number
        c.post("/api/tally/agent", json={"event": "done", "text": "OK", "alters": {"GARG MEDICOS": 500}}, headers=k)
        c.post("/api/tally/agent", json={"event": "done", "text": "waiting to read all bills - GARG MEDICOS (tried in the last 12 hours)"}, headers=k)
        assert state("GARG MEDICOS") == 500


def test_automatic_sync_switch(tmp_path, monkeypatch):
    """Automatic sync off: the shop computer only syncs when Sync now / Read all old bills is pressed."""
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = {"X-Stockbook-Key": c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]}
        ev = lambda kind, text="": c.post("/api/tally/agent", json={"event": kind, "text": text}, headers=k).json()  # noqa: E731
        assert c.get("/api/tally/settings", headers=a).json()["tally_agent_auto"] is True
        assert ev("check")["auto"] is True
        assert c.put("/api/tally/auto", json={"auto": False}, headers=e).status_code == 403
        assert c.put("/api/tally/auto", json={"auto": False}, headers=a).json()["tally_agent_auto"] is False

        # New script: told auto is off
        assert ev("check") == {"ok": True, "request": None, "auto": False, "jobs": 0, "script_version": "4"}
        # Old script doesn't know the switch: its automatic run is stopped at once and nothing is shown
        ev("start", "Syncing with Tally...")
        assert ev("progress", "Reading stock items").get("stop") is True
        ev("error", "Stopped. 0 new bills were saved before it stopped.")
        st = c.get("/api/tally/settings", headers=a).json()
        assert not st["tally_agent_running"] and "Stopped" not in (st.get("tally_last_status") or "")

        # Sync now still works
        c.post("/api/tally/request-sync", json={"mode": "new"}, headers=a)
        assert ev("check")["request"] == "new"
        ev("start", "Syncing with Tally...")
        assert not ev("progress", "Reading stock items").get("stop")
        ev("done", "OK: 1 new items")
        assert c.get("/api/tally/settings", headers=a).json()["tally_last_status"] == "OK: 1 new items"
        # The next automatic run is stopped again
        ev("check"); ev("start")
        assert ev("progress", "x").get("stop") is True
        ev("error", "Stopped.")
        c.put("/api/tally/auto", json={"auto": True}, headers=a)
        ev("check"); ev("start")
        assert not ev("progress", "x").get("stop")
