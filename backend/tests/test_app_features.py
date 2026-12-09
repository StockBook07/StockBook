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


def test_features_page_pdf_and_contact(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        # Open without a login: it is meant for other pharmacists
        d = c.get("/api/app-features").json()
        assert d["count"] >= 20 and d["contact"] == "" and d["site"].endswith("/features")
        pdf = c.get("/api/app-features/pdf")
        assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf" and pdf.content[:4] == b"%PDF"

        # Only the admin sets the contact printed at the bottom
        assert c.put("/api/app-features/contact", json={"contact": "X"}, headers=e).status_code == 403
        r = c.put("/api/app-features/contact", json={"contact": "  Ravi   Medical · 98765 43210 "}, headers=a).json()
        assert r["contact"] == "Ravi Medical · 98765 43210"
        assert c.get("/api/app-features").json()["contact"] == "Ravi Medical · 98765 43210"
        assert c.get("/api/app-features/pdf").content[:4] == b"%PDF"


def test_shop_reviews(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        assert c.get("/api/app-features").json()["reviews"] == []
        body = {"reviews": [{"name": " Ravi ", "shop": "Ravi Medical", "city": "Agra", "text": "  No more lost slips.  "},
                            {"name": "Empty", "text": "   "}]}
        assert c.put("/api/app-features/reviews", json=body, headers=e).status_code == 403
        r = c.put("/api/app-features/reviews", json=body, headers=a).json()["reviews"]
        assert r == [{"name": "Ravi", "shop": "Ravi Medical", "city": "Agra", "text": "No more lost slips."}]
        assert c.get("/api/app-features").json()["reviews"] == r
        pdf = c.get("/api/app-features/pdf").content
        assert pdf[:4] == b"%PDF"
