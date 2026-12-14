"""BUG-T1: Tally upload from shop 2, 3, ... (each shop's Tally computer uses its own upload key "N.xxxx").

The upload runs in a worker thread; it must stay bound to the shop named by the key, be checked against
that shop's own key, and save only into that shop. A key never opens another shop."""
import gzip
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_tally import tally_file, voucher  # noqa: E402
from test_multishop import setup, new_shop, H  # noqa: E402


def bills_in(server, shop_id):
    with server.shops.use(shop_id), server.open_db() as conn:
        return conn.execute("SELECT count(*) FROM tally_bills").fetchone()[0]


def medicine_names(server, shop_id):
    with server.shops.use(shop_id), server.open_db() as conn:
        return {r[0] for r in conn.execute("SELECT name FROM medicines")}


def two_shops(c, server, sent):
    own = c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()
    a = H(own["token"])
    with server.open_db() as conn:
        server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
    s = H(new_shop(c, sent)["token"])
    k1 = c.get("/api/keys", headers=a).json()["tally_push_key"]["key"]
    k2 = c.get("/api/keys", headers=s).json()["tally_push_key"]["key"]
    assert k2.startswith("2.") and not k1.startswith("2.")
    c.cookies.clear()  # the Tally computer sends only its key, no login cookie
    return a, s, k1, k2


def month(guid, item):
    return tally_file([voucher(guid, "Purchase", "20261105", guid.upper(), "KESHO RAM &amp; SONS", [item])])


def test_each_shop_uploads_into_its_own_data(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, s, k1, k2 = two_shops(c, server, sent)

        # Shop 2 with its own key: accepted (this was refused before the fix) and saved only in shop 2
        r = c.post("/api/tally/push", content=month("s2-bill", "SHOP TWO SYRUP"), headers={"X-Stockbook-Key": k2})
        assert r.status_code == 200, r.text
        assert r.json()["bills_new"] == 1
        assert "SHOP TWO SYRUP" in {n.upper() for n in medicine_names(server, 2)}
        assert "SHOP TWO SYRUP" not in {n.upper() for n in medicine_names(server, 1)}

        # Shop 1 with its own key: still works, saved only in shop 1
        r = c.post("/api/tally/push", content=month("s1-bill", "SHOP ONE TAB"), headers={"X-Stockbook-Key": k1})
        assert r.status_code == 200, r.text
        assert "SHOP ONE TAB" in {n.upper() for n in medicine_names(server, 1)}
        assert "SHOP ONE TAB" not in {n.upper() for n in medicine_names(server, 2)}
        assert bills_in(server, 1) == 1 and bills_in(server, 2) == 1

        # Compressed upload from shop 2 also works
        r = c.post("/api/tally/push", content=gzip.compress(month("s2-gz", "SHOP TWO GZ")),
                   headers={"X-Stockbook-Key": k2, "Content-Type": "application/gzip"})
        assert r.status_code == 200, r.text
        assert bills_in(server, 2) == 2 and bills_in(server, 1) == 1

        # The same upload again: the bill is counted once
        r = c.post("/api/tally/push", content=month("s2-bill", "SHOP TWO SYRUP"), headers={"X-Stockbook-Key": k2})
        assert r.status_code == 200 and r.json()["bills_new"] == 0
        assert bills_in(server, 2) == 2

        # Shop 2's status line shows the upload; shop 1's shows only its own
        with server.shops.use(2), server.open_db() as conn:
            st2 = conn.execute("SELECT value FROM settings WHERE key = 'tally_last_status'").fetchone()[0]
        assert "Upload from Tally computer" in st2


def test_a_key_never_opens_another_shop(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, s, k1, k2 = two_shops(c, server, sent)
        body = month("x-bill", "INTRUDER ITEM")
        secret2 = k2.split(".", 1)[1]

        refused = [
            None,                     # no key
            "",                       # empty key
            "nope",                   # made-up key -> shop 1, wrong
            "2.nope",                 # shop 2, wrong secret
            secret2,                  # shop 2's secret without its shop number -> checked as shop 1, wrong
            "1." + secret2,           # shop 2's secret sent to shop 1
            "3." + secret2,           # shop 2's secret sent to a shop that does not exist
            "1." + k1,                # shop 1's key with a shop number added
            "2." + k1,                # shop 1's key sent to shop 2
            "99999." + k1,            # shop that does not exist
            k2 + "x",                 # changed key
        ]
        for key in refused:
            headers = {} if key is None else {"X-Stockbook-Key": key}
            r = c.post("/api/tally/push", content=body, headers=headers)
            assert r.status_code == 401, (key, r.status_code, r.text)
            assert r.json()["detail"], key  # a message the Tally computer's log can show
        assert "INTRUDER ITEM" not in {n.upper() for n in medicine_names(server, 1)}
        assert "INTRUDER ITEM" not in {n.upper() for n in medicine_names(server, 2)}
        assert bills_in(server, 1) == 0 and bills_in(server, 2) == 0
        assert not (tmp_path / "shops" / "3").exists() and not (tmp_path / "shops" / "99999").exists()

        # A shop-2 login sent together with shop 1's key: refused, nothing saved in either shop
        r = c.post("/api/tally/push", content=body, headers={**s, "X-Stockbook-Key": k1})
        assert r.status_code == 401
        assert bills_in(server, 1) == 0 and bills_in(server, 2) == 0


def test_new_key_revokes_the_old_one_and_paused_shop_is_refused(tmp_path, monkeypatch):
    server, sent = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, s, k1, k2 = two_shops(c, server, sent)
        # Shop 2's admin makes a new key: the old one stops working, the new one works (in shop 2 only)
        new2 = c.post("/api/keys/tally_push_key/new", headers=s).json()["key"]
        assert new2.startswith("2.") and new2 != k2
        assert c.post("/api/tally/push", content=month("r1", "OLD KEY ITEM"), headers={"X-Stockbook-Key": k2}).status_code == 401
        r = c.post("/api/tally/push", content=month("r2", "NEW KEY ITEM"), headers={"X-Stockbook-Key": new2})
        assert r.status_code == 200, r.text
        assert bills_in(server, 2) == 1 and bills_in(server, 1) == 0
        # Shop 1's key is unchanged by shop 2's new key
        assert c.post("/api/tally/push", content=month("r3", "ONE ITEM"), headers={"X-Stockbook-Key": k1}).status_code == 200

        # A paused shop's Tally computer is refused with a clear message, and nothing is saved
        assert c.put("/api/owner/shops/2", json={"action": "pause"}, headers=a).json()["status"] == "paused"
        r = c.post("/api/tally/push", content=month("r4", "PAUSED ITEM"), headers={"X-Stockbook-Key": new2})
        assert r.status_code == 401 and "paused" in r.json()["detail"]
        assert c.put("/api/owner/shops/2", json={"action": "resume"}, headers=a).status_code == 200
        assert bills_in(server, 2) == 1

        # The other Tally computer requests of shop 2 (already working) still work with its key
        assert c.get("/api/tally/push-state", headers={"X-Stockbook-Key": new2}).status_code == 200
        assert c.get("/api/tally/push-state", headers={"X-Stockbook-Key": k2}).status_code == 401
