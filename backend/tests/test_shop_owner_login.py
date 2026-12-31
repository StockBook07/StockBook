"""The shop owner's own login (name, number, shop name, email, username, password), employees' logins (number,
username, password), one box for each thing, and help for a forgotten username."""
import re
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_multishop import H, code_of, new_shop, setup  # noqa: E402

OWNER = {"name": "Raj Garg", "mobile": "98111 22333", "shop_name": "Garg Medicos", "email": "Raj@Example.com",
         "username": "raj.garg", "current_password": "pw1234", "new_password": "fresh123"}


def login(c, name, password):
    c.cookies.clear()
    return c.post("/api/auth/login", json={"username": name, "password": password})


def mail_on(server, alert="alerts@example.com"):
    with server.open_db() as conn:
        server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": alert})


def test_owner_details_replace_the_old_login(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(login(c, "papa", "pw1234").json()["token"])
        other = H(login(c, "papa", "pw1234").json()["token"])  # another phone
        c.cookies.clear()
        mail_on(server)
        c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "Nil", "category": "ethical"}, headers=a)
        logs, me = c.get("/api/logs", headers=a).json(), c.get("/api/auth/me", headers=a).json()
        settings = c.get("/api/settings", headers=a).json()

        for key, bad in (("name", "9811122333"), ("name", "raj@x.com"), ("mobile", "raj"), ("mobile", "raj@x.com"), ("email", "9811122333"),
                         ("email", "raj"), ("username", "9811122333"), ("username", "raj@x.com"), ("username", "Admin"),
                         ("username", "a b c"), ("shop_name", "a@b.com"), ("shop_name", "9811122333"), ("new_password", "123")):
            assert c.post("/api/shop-owner", json={**OWNER, key: bad}, headers=a).status_code == 400, (key, bad)
        assert c.post("/api/shop-owner", json={**OWNER, "current_password": "nope"}, headers=a).status_code == 403
        assert not sent

        r = c.post("/api/shop-owner", json=OWNER, headers=a)
        assert r.json() == {"saved": False, "to": "raj@example.com"} and sent[-1][0] == "raj@example.com"
        assert login(c, "papa", "pw1234").status_code == 200  # nothing changes before the code
        c.cookies.clear()
        bad = "000000" if code_of(sent) != "000000" else "111111"
        assert c.post("/api/shop-owner/verify", json={"email": "raj@example.com", "code": bad}, headers=a).status_code == 400
        r = c.post("/api/shop-owner/verify", json={"email": "raj@example.com", "code": code_of(sent)}, headers=a)
        assert r.status_code == 200 and r.json()["saved"], r.text
        new = H(r.json()["token"])
        c.cookies.clear()

        assert c.get("/api/logs", headers=new).json() == logs and c.get("/api/settings", headers=new).json() == settings
        now = c.get("/api/auth/me", headers=new).json()
        assert now["id"] == me["id"] and now["username"] == "raj.garg" and now["name"] == "Raj Garg"
        assert c.get("/api/logs", headers=other).status_code == 401  # other phones log in again
        for name in ("raj.garg", "RAJ.GARG", "+91 98111 22333", "raj@example.com"):
            assert login(c, name, "fresh123").json()["id"] == me["id"], name
        assert login(c, "papa", "pw1234").status_code == 401 and login(c, "papa", "fresh123").status_code == 401
        c.cookies.clear()
        shop = server.shops.get(1, fresh=True)
        assert (shop["name"], shop["owner_name"], shop["mobile"], shop["email"]) == ("Garg Medicos", "Raj Garg", "9811122333", "raj@example.com")

        # The same email: saved at once, the password stays when the box is empty
        r = c.post("/api/shop-owner", json={**OWNER, "username": "rajg", "current_password": "fresh123", "new_password": ""}, headers=new)
        assert r.json()["saved"] and "token" not in r.json() and len(sent) == 1
        assert login(c, "rajg", "fresh123").status_code == 200 and login(c, "raj.garg", "fresh123").status_code == 401
    server._start_shops()  # a restart brings nothing old back
    assert server.shops.find_login("papa") is None


def test_employee_boxes_and_other_shops(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(login(c, "papa", "pw1234").json()["token"])
        c.cookies.clear()
        mail_on(server)
        emp = {"mobile": "98765 00001", "username": "Ravi", "password": "ravi123"}
        for key, bad in (("mobile", "ravi"), ("mobile", "r@x.com"), ("mobile", ""), ("username", "9876500001"), ("username", "r@x.com"),
                         ("username", ""), ("password", "123")):
            assert c.post("/api/users", json={**emp, key: bad}, headers=a).status_code == 400, (key, bad)
        assert c.post("/api/users", json={**emp, "role": "admin"}, headers=a).status_code == 400
        r = c.post("/api/users", json=emp, headers=a)
        assert r.status_code == 200 and r.json()["name"] == "ravi" and r.json()["mobile"] == "9876500001"
        row = next(u for u in c.get("/api/users", headers=a).json() if u["username"] == "ravi")
        assert row["mobile"] == "9876500001" and row["email"] == ""
        for name in ("ravi", "9876500001"):
            assert login(c, name, "ravi123").status_code == 200
        c.cookies.clear()
        assert c.post("/api/users", json={**emp, "username": "ravi2"}, headers=a).status_code == 400  # number taken
        assert c.post("/api/users", json={**emp, "mobile": "9876500002"}, headers=a).status_code == 400  # username taken

        # Another shop: can't take these names, and an employee can't open the owner's details
        s = H(new_shop(c, sent)["token"])
        c.cookies.clear()
        assert c.post("/api/users", json=emp, headers=s).status_code == 400
        mine = {**OWNER, "current_password": "secret1", "email": "sharma@example.com"}
        assert c.post("/api/shop-owner", json={**mine, "username": "ravi"}, headers=s).status_code == 400
        assert c.post("/api/shop-owner", json={**mine, "mobile": "9876500001"}, headers=s).status_code == 400
        e = H(login(c, "ravi", "ravi123").json()["token"])
        c.cookies.clear()
        assert c.get("/api/shop-owner", headers=e).status_code in (401, 403)
        # A deleted login frees its number and username
        assert c.delete(f"/api/users/{row['id']}", headers=a).status_code == 200
        assert login(c, "9876500001", "ravi123").status_code == 401
        c.cookies.clear()
        assert c.post("/api/users", json=emp, headers=a).status_code == 200


def test_taken_while_waiting_for_the_code_saves_nothing(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(login(c, "papa", "pw1234").json()["token"])
        c.cookies.clear()
        mail_on(server)
        c.post("/api/shop-owner", json=OWNER, headers=a)
        server.shops.add_login("raj.garg", 7, "someone")
        r = c.post("/api/shop-owner/verify", json={"email": "raj@example.com", "code": code_of(sent)}, headers=a)
        assert r.status_code == 400
        assert login(c, "papa", "pw1234").json()["name"] != "Raj Garg"


def test_sign_up_with_a_username_and_help_by_email(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        mail_on(server, "owner@example.com")
        new = {"shop_name": "Zed Medical", "owner_name": "Zoya Z", "mobile": "9000000009", "email": "zed@example.com",
               "username": "zoya", "password": "secret1"}
        for key, bad in (("owner_name", "9000000009"), ("username", "zed@example.com"), ("mobile", "zoya"), ("email", "zoya")):
            assert c.post("/api/auth/signup/start", json={**new, key: bad}).status_code == 400, key
        assert c.post("/api/auth/signup/start", json=new).status_code == 200
        r = c.post("/api/auth/signup/verify", json={"email": "zed@example.com", "code": code_of(sent)})
        assert r.status_code == 200 and r.json()["username"] == "zoya"
        for name in ("zoya", "9000000009", "zed@example.com"):
            assert login(c, name, "secret1").status_code == 200
        assert c.post("/api/auth/signup/start", json={**new, "mobile": "9000000008", "email": "q@example.com"}).status_code == 400
        for again in ({"username": "zoya2", "mobile": "9000000008"}, {"username": "zoya2", "email": "q@example.com"}):  # same email, then same number
            r = c.post("/api/auth/signup/start", json={**new, **again})
            assert r.status_code == 409 and "already has" in r.json()["detail"]

        assert c.post("/api/auth/forgot/start", json={"login": "zed@example.com"}).status_code == 200
        to, _, body = sent[-1]
        assert to == "zed@example.com" and re.search(r"username is:\s+zoya\s", body)
        r = c.post("/api/auth/forgot/verify", json={"login": "zed@example.com", "code": code_of(sent), "password": "again12"})
        assert r.status_code == 200 and login(c, "zoya", "again12").status_code == 200

        # The owner's shop before it has saved an email: its alert email finds the login
        assert c.post("/api/auth/forgot/start", json={"login": "owner@example.com"}).status_code == 200
        assert sent[-1][0] == "owner@example.com" and "papa" in sent[-1][2]
        assert c.post("/api/auth/forgot/start", json={"login": "nobody@example.com"}).status_code == 404
