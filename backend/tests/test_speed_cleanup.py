from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


def test_suggest_sees_renames_and_deletes_at_once(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        mid = c.post("/api/medicines", json={"name": "PARACETAMOL 500", "company": "CIPLA"}, headers=a).json()["id"]
        c.post("/api/medicines", json={"name": "PARACIP 650"}, headers=a)
        names = lambda q, h=e: [m["name"] for m in c.get("/api/medicines/suggest", params={"q": q}, headers=h).json()]
        assert names("para") == ["PARACIP 650", "PARACETAMOL 500"]   # shorter name first
        assert names("cipla") == ["PARACETAMOL 500"]                  # found by company
        assert names("para 500") == ["PARACETAMOL 500"]               # every word must match
        # a rename with the same length is seen straight away
        assert c.put(f"/api/medicines/{mid}", json={"name": "PARACETEMOL 500", "company": "CIPLA"}, headers=a).status_code == 200
        assert names("paracetem") == ["PARACETEMOL 500"]
        c.delete(f"/api/medicines/{mid}", headers=a)
        assert "PARACETEMOL 500" not in names("para")
        # employees never get supplier info
        assert all("default_supplier_id" not in m for m in c.get("/api/medicines/suggest", params={"q": "para"}, headers=e).json())


def test_activity_is_kept_for_90_days(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        old = (datetime.now(timezone.utc) - timedelta(days=91)).isoformat()
        recent = (datetime.now(timezone.utc) - timedelta(days=80)).isoformat()
        with server.open_db() as conn:
            conn.execute("INSERT INTO activity (at, user_name, action) VALUES (?, 'Ravi', 'old one')", (old,))
            conn.execute("INSERT INTO activity (at, user_name, action) VALUES (?, 'Ravi', 'recent one')", (recent,))
        server._activity_pruned_at = 0.0
        c.post("/api/medicines", json={"name": "ANY MED"}, headers=a)  # logs an activity, which tidies up
        acts = [x["action"] for x in c.get("/api/activity", params={"limit": 500}, headers=a).json()]
        assert "recent one" in acts and "old one" not in acts
