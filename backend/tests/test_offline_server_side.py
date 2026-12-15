"""The server, not the phone, decides who made an offline entry and which shop it goes to.
A repeated send (same client_id) never makes a second copy, and never returns another person's entry."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_multishop import setup, new_shop, H  # noqa: E402
from test_categories_photos_sync import logins  # noqa: E402


def _logs(c, h):
    return c.get("/api/logs", headers=h).json()


def test_offline_entries_are_owned_by_the_login_that_sends_them(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, ravi, mohan = logins(c)
        ids = {u["username"]: u["id"] for u in c.get("/api/users", headers=a).json()}
        body = {"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical", "client_id": "phone-1"}

        first = c.post("/api/logs", json=body, headers=ravi).json()
        again = c.post("/api/logs", json=body, headers=ravi).json()  # answer was lost, phone sends again
        assert again["id"] == first["id"]
        assert sum(1 for l in _logs(c, a) if l["medicine_name"] == "Dolo 650") == 1

        # Same client_id from another person: a new entry of their own, never Ravi's entry back
        other = c.post("/api/logs", json=body, headers=mohan).json()
        assert other["id"] != first["id"]
        rows = {l["id"]: l for l in _logs(c, a)}
        assert rows[first["id"]]["added_by_id"] == ids["ravi"]
        assert rows[other["id"]]["added_by_id"] == ids["mohan"]

        # Whatever the phone claims about the maker is ignored
        forged = dict(body, client_id="phone-2", added_by_id=ids["mohan"], added_by_name="Mohan", shop=2, shop_id=2)
        made = c.post("/api/logs", json=forged, headers=ravi).json()
        assert {l["id"]: l for l in _logs(c, a)}[made["id"]]["added_by_id"] == ids["ravi"]

        # Another shop on the same server: same client_id goes into that shop only
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        s = H(new_shop(c, sent)["token"])
        theirs = c.post("/api/logs", json=body, headers=s).json()
        assert [l["medicine_name"] for l in _logs(c, s)] == ["Dolo 650"]
        assert theirs["id"] not in {l["id"] for l in _logs(c, a)}
        assert len([l for l in _logs(c, a) if l["medicine_name"] == "Dolo 650"]) == 3  # shop 1 unchanged

        # No login (ended session): refused, so the phone keeps the entry for later
        c.cookies.clear()
        assert c.post("/api/logs", json=dict(body, client_id="phone-3")).status_code == 401
