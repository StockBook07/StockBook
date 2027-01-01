"""Every API route, checked from outside: no data without a login, staff can't use owner-only routes,
shop logins can't reach Stockbook Master, and one shop never sees another shop's records.
The route list is read from the app itself, so a new route is checked the day it is added."""
import re
import sys
from pathlib import Path

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_multishop import H, new_shop, setup  # noqa: E402

# Open on purpose: login and sign-up, forgotten password, app download and version files, the public
# feature list, the login page's daily quote, health, GitHub's "new version" nudge. Tally routes check
# the Tally key themselves; the supplier link checks its own token.
OPEN = {
    "/api/app-features", "/api/app-features/pdf", "/api/app/Stockbook.apk", "/api/app/StockbookMaster.apk",
    "/api/app/master-version.json", "/api/app/version.json", "/api/auth/forgot/start", "/api/auth/forgot/verify",
    "/api/auth/logout", "/api/auth/signup", "/api/auth/signup/start", "/api/auth/signup/verify", "/api/auth/login",
    "/api/daily", "/api/health", "/api/master/forgot/start", "/api/master/forgot/verify", "/api/master/login",
    "/api/master/login/code", "/api/master/phone/login", "/api/master/phone/login/start", "/api/master/setup", "/api/system/new-version",
}
KEYED = {"/api/tally/agent", "/api/tally/agent-script", "/api/tally/push", "/api/tally/push-state",
         "/api/tally/bill-list", "/api/tally/connector-script", "/api/tally/pair"}
SECRET = "ZQXSECRETMEDONE"


def routes(server):
    def walk(rs, pre=""):
        for r in rs:
            if isinstance(r, APIRoute):
                yield (r.path if r.path.startswith("/api") else "/api" + pre + r.path), r
            sub = getattr(r, "routes", None) or getattr(getattr(r, "router", None), "routes", None)
            if sub and sub is not rs:
                yield from walk(sub, pre + (getattr(r, "prefix", "") or ""))
    seen = set()
    for path, r in walk(server.api_router.routes):
        for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
            if (path, m) not in seen:
                seen.add((path, m))
                yield path, m, r


def deps(r):
    out = set()

    def go(d):
        for x in d.dependencies:
            if x.call:
                out.add(getattr(x.call, "__name__", ""))
            go(x)
    go(r.dependant)
    return out


def fill(path):
    return re.sub(r"\{[^}]+\}", "1", path)


def call(c, m, path, headers=None):
    return c.request(m, fill(path), headers=headers or {}, json={})


def test_every_route_needs_the_right_login(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        admin = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        r = c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "ravi-pass-1", "must_change": False},
                   headers=admin)
        assert r.status_code == 200, r.text
        staff = H(c.post("/api/auth/login", json={"username": "ravi", "password": "ravi-pass-1"}).json()["token"])
        c.cookies.clear()
        checked = {"no_login": 0, "staff": 0, "master_only": 0}
        problems = []
        for path, m, r in routes(server):
            if path in OPEN or path in KEYED:
                continue
            d = deps(r)
            got = call(c, m, path).status_code
            c.cookies.clear()
            checked["no_login"] += 1
            if got not in (401, 403):
                problems.append(f"no login: {m} {path} -> {got}")
            if "require_master" in d:
                got = call(c, m, path, admin).status_code
                checked["master_only"] += 1
                if got not in (401, 403):
                    problems.append(f"shop admin on Master route: {m} {path} -> {got}")
            if "require_admin" in d or "require_owner" in d or "require_master" in d:
                got = call(c, m, path, staff).status_code
                checked["staff"] += 1
                if got not in (401, 403):
                    problems.append(f"staff on owner route: {m} {path} -> {got}")
        assert not problems, "\n".join(problems)
        assert checked["no_login"] > 150 and checked["staff"] > 40 and checked["master_only"] > 10, checked


def test_a_shop_never_sees_another_shops_records(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        one = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com",
                                        "shop_name": SECRET + " SHOP"})
        # Shop 1's own records, all carrying the marker
        assert c.post("/api/logs", json={"medicine_name": SECRET + " TAB", "quantity": "3", "category": "ethical",
                                         "note": SECRET}, headers=one).status_code == 200
        c.post("/api/suppliers", json={"name": SECRET + " DISTRIBUTORS", "phone": "9000000099"}, headers=one)
        c.post("/api/users", json={"username": "secretstaff", "name": SECRET + " STAFF", "password": "abc-12345"},
               headers=one)
        two = H(new_shop(c, sent)["token"])
        c.cookies.clear()
        leaks, read = [], 0
        for path, m, r in routes(server):
            if m != "GET" or path in KEYED or "{" in path and "require_master" in deps(r):
                continue
            res = c.get(fill(path), headers=two)
            c.cookies.clear()
            read += 1
            body = res.content.decode("utf-8", "replace") if res.content else ""
            if SECRET in body:
                leaks.append(f"{path} ({res.status_code})")
            # also with shop 1's number pushed in from outside: still only shop 2 (or refused)
            res = c.get(fill(path), headers={**two, "X-Stockbook-Key": "1.forged"})
            c.cookies.clear()
            if SECRET in (res.content.decode("utf-8", "replace") if res.content else ""):
                leaks.append(f"{path} with a forged shop number ({res.status_code})")
        assert read > 60
        assert not leaks, "shop 2 saw shop 1's data on: " + ", ".join(leaks)
        # Shop 1 still sees its own (the marker is really there)
        assert SECRET in c.get("/api/logs", headers=one).text


def test_shop_logins_and_master_logins_do_not_mix(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        admin_tok = c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        mtok = c.post("/api/master/setup", json={"username": "boss", "password": "boss-pass-1"},
                      headers=H(admin_tok)).json()["token"]
        c.cookies.clear()
        # A shop login sent as a Master key, and a Master key sent as a shop login: both refused
        assert c.get("/api/master/me", headers={"X-Master-Token": admin_tok}).status_code == 401
        assert c.get("/api/logs", headers=H(mtok)).status_code == 401
        assert c.get("/api/owner/shops", headers=H(admin_tok)).status_code == 403
        assert c.get("/api/owner/shops", headers={"X-Master-Token": mtok}).status_code == 200


def test_staff_cannot_download_backups_or_see_supplier_names(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        admin = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
        assert c.post("/api/suppliers", json={"name": "ZQXSUPPLIERNAME AGENCIES", "phone": "9000000088"},
                      headers=admin).status_code == 200
        c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical"}, headers=admin)
        c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "ravi-pass-1", "must_change": False},
               headers=admin)
        staff = H(c.post("/api/auth/login", json={"username": "ravi", "password": "ravi-pass-1"}).json()["token"])
        c.cookies.clear()
        # Full backup: owner yes, staff no, no login no, a made-up backup key no
        assert c.get("/api/backup/download", headers=admin).status_code == 200
        c.cookies.clear()
        assert c.get("/api/backup/download", headers=staff).status_code == 403
        c.cookies.clear()
        assert c.get("/api/backup/download").status_code == 401
        assert c.get("/api/backup/download", headers={"X-Stockbook-Key": "1.made-up"}).status_code == 401
        # Photos: a path outside the photo folder is never served
        assert c.get("/api/system/photos/..%2F..%2Fjwt_secret.txt", headers=admin).status_code in (400, 404)
        c.cookies.clear()
        # Employees never see supplier names on any screen they can open
        seen = []
        for path, m, r in routes(server):
            if m != "GET" or path in KEYED or path in OPEN:
                continue
            res = c.get(fill(path), headers=staff)
            c.cookies.clear()
            if res.status_code == 200 and "ZQXSUPPLIERNAME" in res.text:
                seen.append(path)
        assert not seen, "staff saw a supplier name on: " + ", ".join(seen)
