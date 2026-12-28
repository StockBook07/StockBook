import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_features_list_is_complete():
    import app_features
    d = app_features.load()
    assert d["name"] and d["tagline"] and d["intro"] and len(d["highlights"]) == 3 and d["closing"]["title"]
    ids = [g["id"] for g in d["groups"]]
    assert len(ids) == len(set(ids))
    for g in d["groups"]:
        assert g["title"] and g["icon"] and g["items"]
        for it in g["items"]:
            assert it["title"].strip() and it["text"].strip() and len(it["text"]) <= 140, it
    assert d["count"] == sum(len(g["items"]) for g in d["groups"])


def master(c, a):
    assert c.post("/api/master/setup", json={"username": "boss", "password": "longpass1"}, headers=a).status_code == 200
    return {"X-Master-Token": c.post("/api/master/login", json={"username": "boss", "password": "longpass1"}).json()["token"]}


def test_features_page_pdf_and_contact(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        # Open without a login: it is meant for other pharmacists
        d = c.get("/api/app-features").json()
        assert d["count"] >= 20 and d["contact"] == "" and d["site"].endswith("/features")
        pdf = c.get("/api/app-features/pdf")
        assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf" and pdf.content[:4] == b"%PDF"

        # What the owner's shop had saved before stays, until it is changed in Master
        with server.open_db() as conn:
            server._put_settings(conn, {"brochure_contact": "Old 98765 00000"})
        assert c.get("/api/app-features").json()["contact"] == "Old 98765 00000"

        # No shop login can change it any more, only Master
        M = master(c, a)
        assert c.put("/api/app-features/contact", json={"contact": "X"}, headers=a).status_code in (404, 405)
        for h in (a, e, {}):
            assert c.put("/api/master/brochure/contact", json={"contact": "X"}, headers=h).status_code == 401
        r = c.put("/api/master/brochure/contact", json={"contact": "  Ravi   Medical · 98765 43210 "}, headers=M).json()
        assert r["contact"] == "Ravi Medical · 98765 43210"
        assert c.get("/api/app-features").json()["contact"] == "Ravi Medical · 98765 43210"
        # Another shop sees the owner's contact too, never one saved in its own data
        import shops
        sid = shops.create("Shop two", "B", "9876500002", "b@example.com")
        with shops.use(sid):
            server.init_db()
            with server.open_db() as conn:
                server._put_settings(conn, {"brochure_contact": "Someone else"})
            assert server._brochure_contact() == "Ravi Medical · 98765 43210"
        assert c.get("/api/app-features/pdf").content[:4] == b"%PDF"
        # Cleared on purpose: the old one must not come back
        c.put("/api/master/brochure/contact", json={"contact": ""}, headers=M)
        assert c.get("/api/app-features").json()["contact"] == ""


def test_shop_reviews(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        M = master(c, a)
        assert c.get("/api/app-features").json()["reviews"] == []
        body = {"reviews": [{"name": " Ravi ", "shop": "Ravi Medical", "city": "Agra", "text": "  No more lost slips.  "},
                            {"name": "Empty", "text": "   "}]}
        assert c.put("/api/app-features/reviews", json=body, headers=a).status_code in (404, 405)
        assert c.put("/api/master/brochure/reviews", json=body, headers=a).status_code == 401
        r = c.put("/api/master/brochure/reviews", json=body, headers=M).json()["reviews"]
        assert r == [{"name": "Ravi", "shop": "Ravi Medical", "city": "Agra", "text": "No more lost slips."}]
        assert c.get("/api/app-features").json()["reviews"] == r
        pdf = c.get("/api/app-features/pdf").content
        assert pdf[:4] == b"%PDF"


def test_feedback_reaches_only_master(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        M = master(c, a)
        url, good = "/api/app-features/feedback", {"shop": " Garg  Medicos ", "phone": "98765 43210", "text": " Very good.\nAdd dark mode "}
        c.cookies.clear()
        assert c.post(url, json=good).status_code == 401
        assert c.post(url, json=good, headers=e).status_code == 403
        for bad in ({"shop": " "}, {"phone": "12345"}, {"phone": "call me 9876543210"}, {"text": "  "}):
            assert c.post(url, json={**good, **bad}, headers=a).status_code == 400, bad
        assert c.get("/api/master/feedback/unread", headers=M).json() == {"unread": 0}
        assert c.post(url, json=good, headers=a).json() == {"ok": True}

        # Private: no shop login reads or deletes it, and it is not on the public page
        for h in (a, e, {}):
            assert c.get("/api/master/feedback", headers=h).status_code == 401
            assert c.delete("/api/master/feedback/1", headers=h).status_code == 401
        assert "dark mode" not in c.get("/api/app-features").text

        assert c.get("/api/master/feedback/unread", headers=M).json() == {"unread": 1}
        f = c.get("/api/master/feedback", headers=M).json()["items"][0]
        assert (f["shop"], f["phone"], f["text"], f["shop_id"]) == ("Garg Medicos", "98765 43210", "Very good.\nAdd dark mode", 1)
        assert f["account"] and f["sent_by"] and f["read_at"] is None
        c.post(url, json=good, headers=a)  # came in after the list was opened: stays unread
        assert c.post("/api/master/feedback/read", json={"up_to": f["id"]}, headers=M).json() == {"unread": 1}
        assert c.delete(f"/api/master/feedback/{f['id']}", headers=M).json() == {"ok": True}
        assert c.delete(f"/api/master/feedback/{f['id']}", headers=M).status_code == 404

        codes = [c.post(url, json=good, headers=a).status_code for _ in range(10)]
        assert codes[0] == 200 and codes[-1] == 429
