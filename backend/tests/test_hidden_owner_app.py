"""Pharmacies must not learn that Stockbook Master (the server owner's own app) exists: not from the app's
files, the login answer, refused requests or the Activity list. Master itself keeps working at /master."""
import re
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_multishop import H as bearer, new_shop, setup  # noqa: E402


def H(login):
    return bearer(login["token"])


WORD = re.compile(r"master", re.I)
STATIC = Path(__file__).resolve().parents[1] / "static"


def test_shop_never_hears_of_master(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json())
        r = c.post("/api/master/setup", json={"username": "boss", "password": "boss-pass-1"}, headers=a)
        assert r.status_code == 200, r.text
        M = {"X-Master-Token": r.json()["token"]}
        c.cookies.clear()
        with server.open_db() as conn:
            server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
        shop = new_shop(c, sent)
        b = H(shop)
        c.cookies.clear()
        uid = c.get("/api/auth/me", headers=b).json()["id"]
        sid = shop["shop"]["id"]

        # Master helps the shop: its Activity says "Stockbook"
        assert c.post(f"/api/master/shops/{sid}/users/{uid}/password", json={"password": "new-pw-1234", "must_change": False},
                      headers=M).status_code == 200
        assert c.put(f"/api/owner/shops/{sid}", json={"action": "extend", "days": 5}, headers=M).status_code == 200
        c.cookies.clear()
        b = H(c.post("/api/auth/login", json={"username": shop["username"], "password": "new-pw-1234"}).json())
        c.cookies.clear()

        # Rows written by older versions are shown without the name too
        old = "INSERT INTO activity (at, user_name, action, details) VALUES (?, 'Stockbook Master', ?, ?)"
        for s in (sid, server.shops.MAIN):
            with server.shops.use(s), server.open_db() as conn:
                conn.execute(old, ("2026-12-20T10:00:00+00:00", "Changed password", "Ravi (Stockbook Master)"))
                conn.execute(old, ("2026-12-20T10:00:01+00:00", "Set up Stockbook Master", "Login: x"))
        for who in (a, b):
            acts = c.get("/api/activity?limit=500", headers=who)
            assert acts.status_code == 200 and "by Stockbook" in acts.text and not WORD.search(acts.text), acts.text
            assert c.get("/api/activity?q=master", headers=who).json() == []
            for path in ("/api/auth/me", "/api/system/version", "/api/app-features", "/api/settings", "/api/owner/shops",
                         "/api/system/storage", "/api/health", f"/api/users/{uid}/history", "/api/devices"):
                r = c.get(path, headers=who)
                assert not WORD.search(r.text), (path, r.text[:300])
        assert "Shop changed" not in c.get("/api/activity?limit=500", headers=a).text  # only in Master's own record
        done = str(c.get("/api/master/activity", headers=M).json())
        assert "Changed a shop" in done and "Set up Stockbook Master" in done


def test_app_files_and_pages(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        # Every address of the shop app, and anything unknown, is the shop app
        for path in ("/", "/login", "/admin/settings", "/docs", "/openapi.json", "/redoc", "/masters", "/master-manifest.json"):
            r = c.get(path)
            assert r.status_code == 200 and "Pharmacy Shortbook" in r.text and not WORD.search(r.text), path
        for path in ("/service-worker.js", "/manifest.json", "/asset-manifest.json"):
            assert not WORD.search(c.get(path).text), path
        # Everything the shop app's own list of files names (its scripts and styles)
        listed = set(re.findall(r'"/(static/[^"]+\.(?:js|css))"', c.get("/asset-manifest.json").text))
        assert len(listed) > 20
        for f in listed:
            text = (STATIC / f).read_text(encoding="utf-8")
            assert not re.search(r"stockbook\s?-?master|sb master|x-master|master_token|/master", text, re.I), f
        assert not list(STATIC.rglob("*.map"))
        # Master: its own page, icon and install file
        for path in ("/master", "/master/", "/master/anything"):
            r = c.get(path)
            assert r.status_code == 200 and "<title>Stockbook Master</title>" in r.text, path
        assert c.get("/master/manifest.json").json()["start_url"] == "/master"
        assert c.get("/master/icons/icon-192.png").headers["content-type"] == "image/png"
        assert "Stockbook Master" in c.get("/master/../master").text
        page = (STATIC / "master/index.html").read_text(encoding="utf-8")
        # Each app is told its own build number: with the other's it would refresh again and again
        for text, headers in ((c.get("/").text, {}), (page, {"X-Master-Token": "none"})):
            assert f"main.{c.get('/api/health', headers=headers).json()['build']}.js" in text
        for f in re.findall(r'(?:src|href)="/(static/[^"]+)"', page):
            assert (STATIC / f).is_file(), f
