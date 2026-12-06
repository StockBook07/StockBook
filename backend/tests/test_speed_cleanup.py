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
        assert names("para") == ["PARACETAMOL 500", "PARACIP 650"]   # A to Z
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


def test_lists_are_number_wise_a_to_z(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    assert sorted(["DOLO 1000", "dolo 250", "Dolo 650", "10 STRIP", "AB"], key=server.natural_key) == \
        ["10 STRIP", "AB", "dolo 250", "Dolo 650", "DOLO 1000"]
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        for n in ["Ved Prakash and Sons", "SACHDEVA PHARMA", "2 BROTHERS", "10 STAR PHARMA", "S.P. Medicose", "UPPAL AGENCIES"]:
            c.post("/api/suppliers", json={"name": n}, headers=a)
        assert [s["name"] for s in c.get("/api/suppliers", headers=a).json()] == \
            ["2 BROTHERS", "10 STAR PHARMA", "S.P. Medicose", "SACHDEVA PHARMA", "UPPAL AGENCIES", "Ved Prakash and Sons"]
        for n in ["DOLO 1000", "DOLO 250", "DOLO 650", "ADOLO 5"]:
            c.post("/api/medicines", json={"name": n}, headers=a)
        names = [m["name"] for m in c.get("/api/medicines/suggest", params={"q": "dolo"}, headers=e).json()]
        assert names == ["DOLO 250", "DOLO 650", "DOLO 1000", "ADOLO 5"]  # starting with it first, each group A to Z


def test_every_suggestion_is_sent(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        with server.open_db() as conn:
            conn.executemany("INSERT INTO medicines (id, name, company) VALUES (?, ?, ?)",
                             [(f"m{i}", f"FLOMIST {i}", f"COMPANY {i}") for i in range(60)])
        names = [m["name"] for m in c.get("/api/medicines/suggest", params={"q": "flomist"}, headers=e).json()]
        assert len(names) == 60 and names[:3] == ["FLOMIST 0", "FLOMIST 1", "FLOMIST 2"] and names[-1] == "FLOMIST 59"
        assert len(c.get("/api/companies", headers=e).json()) >= 60  # every company, not only a few
