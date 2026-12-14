"""Brochure contact and reviews belong to Stockbook Master; shops send reviews, ideas and problems to Master."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_multishop import H, new_shop, setup  # noqa: E402


def test_feedback_and_brochure_in_master(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        own = c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()
        a = H(own["token"])
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        shop = new_shop(c, sent)
        s = H(shop["token"])
        assert c.post("/api/master/setup", json={"username": "boss", "password": "pw1234xx"}, headers=a).status_code == 200
        M = {"X-Master-Token": c.post("/api/master/login", json={"username": "boss", "password": "pw1234xx"}).json()["token"]}

        # Once Master is set up, no shop (not even the owner's) changes the contact or the reviews
        for h in (a, s):
            assert c.put("/api/app-features/contact", json={"contact": "X"}, headers=h).status_code == 403
            assert c.put("/api/app-features/reviews", json={"reviews": []}, headers=h).status_code == 403
        assert c.put("/api/app-features/contact", json={"contact": " Yatin  · 98000 00000 "}, headers=M).json()["contact"] == "Yatin · 98000 00000"
        # Every shop sees the same contact (it is the owner's, for help and the brochure)
        assert c.get("/api/app-features", headers=s).json()["contact"] == "Yatin · 98000 00000"
        assert c.get("/api/app-features").json()["contact"] == "Yatin · 98000 00000"

        # A shop sends a review (allowed on the page) and a problem
        assert c.post("/api/feedback", json={"kind": "review", "text": "  "}, headers=s).status_code == 400
        assert c.post("/api/feedback", json={"kind": "review", "text": "No more lost slips.", "name": "Raj",
                                             "city": "Agra", "public": True}, headers=s).status_code == 200
        assert c.post("/api/feedback", json={"kind": "problem", "text": "PDF is slow", "public": True}, headers=s).status_code == 200
        c.cookies.clear()  # no login at all
        assert c.post("/api/feedback", json={"text": "hi there"}).status_code == 401
        assert c.get("/api/master/feedback", headers=s).status_code == 401

        box = c.get("/api/master/feedback", headers=M).json()
        assert box["new"] == 2
        rev = next(i for i in box["items"] if i["kind"] == "review")
        prob = next(i for i in box["items"] if i["kind"] == "problem")
        assert rev["shop_name"] == "Sharma Medical" and rev["public"] is True and prob["public"] is False

        # A problem can't go on the page; the allowed review can
        assert c.post(f"/api/master/feedback/{prob['id']}/show", headers=M).status_code == 400
        r = c.post(f"/api/master/feedback/{rev['id']}/show", headers=M).json()
        assert r["reviews"] == [{"name": "Raj", "shop": "Sharma Medical", "city": "Agra", "text": "No more lost slips."}]
        assert c.get("/api/app-features", headers=a).json()["reviews"] == r["reviews"]
        assert c.get("/api/app-features/pdf").content[:4] == b"%PDF"

        assert c.put(f"/api/master/feedback/{prob['id']}", json={"status": "done"}, headers=M).json()["new"] == 0
        assert c.put(f"/api/master/feedback/{prob['id']}", json={"status": "bad"}, headers=M).status_code == 404
        assert c.delete(f"/api/master/feedback/{prob['id']}", headers=M).status_code == 200
        assert len(c.get("/api/master/feedback", headers=M).json()["items"]) == 1

        # Master edits the reviews on the page
        body = {"reviews": [{"name": "Raj", "shop": "Sharma Medical", "city": "Agra", "text": "Saves an hour a day."}]}
        assert c.put("/api/app-features/reviews", json=body, headers=M).json()["reviews"][0]["text"] == "Saves an hour a day."

        # Not too many from one shop in a day
        for _ in range(9):  # one sent earlier is still kept
            c.post("/api/feedback", json={"kind": "idea", "text": "One more idea"}, headers=s)
        assert c.post("/api/feedback", json={"kind": "idea", "text": "One more idea"}, headers=s).status_code == 429


def test_feedback_is_private_by_default_and_safe_on_the_page(tmp_path, monkeypatch):
    """Part D checks: private unless allowed, only Master publishes, markup can't break the page or PDF,
    and every Master action on feedback is recorded."""
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        s = H(new_shop(c, sent)["token"])
        assert c.post("/api/master/setup", json={"username": "boss", "password": "pw1234xx"}, headers=a).status_code == 200
        M = {"X-Master-Token": c.post("/api/master/login", json={"username": "boss", "password": "pw1234xx"}).json()["token"]}

        # Not ticked = private: Master can read it but can't put it on the page
        assert c.post("/api/feedback", json={"kind": "review", "text": "Quiet praise"}, headers=s).status_code == 200
        quiet = c.get("/api/master/feedback", headers=M).json()["items"][0]
        assert quiet["public"] is False
        assert c.post(f"/api/master/feedback/{quiet['id']}/show", headers=M).status_code == 400

        # Shops can't publish or mark anything (only Master can)
        assert c.post(f"/api/master/feedback/{quiet['id']}/show", headers=s).status_code == 401
        assert c.put(f"/api/master/feedback/{quiet['id']}", json={"status": "shown"}, headers=a).status_code == 401
        assert c.delete(f"/api/master/feedback/{quiet['id']}", headers=s).status_code == 401

        # Markup in a review is kept as plain text: the PDF still builds and the page gets the text as data
        evil = '<b>Great</b> <img src=x onerror=alert(1)> & <font size="99">big</font>'
        assert c.post("/api/feedback", json={"kind": "review", "text": evil, "name": "<i>R</i>", "public": True},
                      headers=s).status_code == 200
        fid = next(i["id"] for i in c.get("/api/master/feedback", headers=M).json()["items"] if i["public"])
        r = c.post(f"/api/master/feedback/{fid}/show", headers=M)
        assert r.status_code == 200 and r.json()["reviews"][0]["text"] == " ".join(evil.split())
        pdf = c.get("/api/app-features/pdf")
        assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
        assert c.get("/api/app-features").headers["content-type"].startswith("application/json")

        acts = [i["action"] for i in c.get("/api/master/activity", headers=M).json()["items"]]
        assert "Put a shop's review on the features page" in acts
        assert c.get("/api/master/activity", headers=s).status_code == 401
