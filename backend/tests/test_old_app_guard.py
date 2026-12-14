"""Older app copies (cached on a phone before the offline fix) may not change the shortage list.

They are answered 401, the one refusal the older app keeps its unsent entries for; once the phone loads the
new app, the new app keeps those entries aside for the owner. Everything else keeps working."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402

DEVICE = {"X-Device-Id": "phone-1"}
NEW = {**DEVICE, "X-Stockbook-Sync": "2"}


def note(name, cid):
    return {"medicine_name": name, "quantity": "Nil", "category": "ethical", "client_id": cid}


def names(c, headers):
    return [x["medicine_name"] for x in c.get("/api/logs", headers=headers).json()]


def test_old_app_cannot_change_the_shortage_list(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        old = {**e, **DEVICE}            # older app: has a device id, no sync version
        new = {**e, **NEW}

        # New app: works
        r = c.post("/api/logs", json=note("NEW APP ITEM", "c-new"), headers=new)
        assert r.status_code == 200, r.text
        log_id = r.json()["id"]

        # Older app: every shortage-list change is refused with 401 and a clear message, nothing is saved
        refused = [
            ("post", "/api/logs", note("OLD APP ITEM", "c-old")),
            ("put", f"/api/logs/{log_id}", {"quantity": "5"}),
            ("put", f"/api/logs/{log_id}/urgent", {"urgent": True}),
            ("put", f"/api/logs/{log_id}/order", {"supplier_id": None}),
            ("post", "/api/logs/order-bulk", {"log_ids": [log_id], "supplier_id": "x", "ordered": True}),
            ("delete", f"/api/logs/{log_id}", None),
        ]
        for method, url, body in refused:
            kw = {"headers": old}
            if body is not None:
                kw["json"] = body
            r = c.request(method.upper(), url, **kw)
            assert r.status_code == 401, (method, url, r.status_code, r.text)
            assert "refresh the app" in r.json()["detail"] and r.json()["old_app"] is True
        # A version number below 2 or not a number counts as old
        for v in ("1", "abc", ""):
            assert c.post("/api/logs", json=note("X", f"c-{v}"), headers={**e, **DEVICE, "X-Stockbook-Sync": v}).status_code == 401
        got = names(c, new)
        assert "OLD APP ITEM" not in got and "NEW APP ITEM" in got
        detail = [x for x in c.get("/api/logs", headers=new).json() if x["id"] == log_id][0]
        assert not detail.get("urgent")

        # The older app can still read the list and log in (its reload to the new app is not blocked)
        assert c.get("/api/logs", headers=old).status_code == 200
        assert c.get("/api/auth/me", headers=old).status_code == 200
        assert c.get("/api/health").status_code == 200
        # The login is not ended by the refusal
        assert c.post("/api/logs", json=note("AFTER REFRESH", "c-after"), headers=new).status_code == 200

        # Requests without a device id (integrations, scripts, tests) are not affected
        assert c.post("/api/logs", json=note("NO DEVICE", "c-nodev"), headers=e).status_code == 200


def test_other_screens_still_work_from_the_older_app(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        old_admin = {**a, **DEVICE}
        # Not the shortage list: not refused
        r = c.post("/api/suppliers", json={"name": "Kesho Ram"}, headers=old_admin)
        assert r.status_code == 200, r.text
        assert c.get("/api/suppliers", headers=old_admin).status_code == 200
