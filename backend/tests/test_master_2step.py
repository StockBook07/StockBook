"""Stockbook Master: 2-step login with an authenticator app, recovery codes, expiring and endable logins,
logged-in devices and login history; no way around the code."""
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_multishop import setup as ms_setup  # noqa: E402

PW = "pw1234xx"


def H(token):
    return {"Authorization": "Bearer " + token}


def M(token):
    return {"X-Master-Token": token}


def start(tmp_path, monkeypatch):
    server, sent = ms_setup(tmp_path, monkeypatch)
    c = TestClient(server.app)
    c.__enter__()
    a = H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])
    with server.open_db() as conn:
        server._put_settings(conn, {"smtp_host": "smtp.example.com", "alert_email": "owner@example.com"})
    tok = c.post("/api/master/setup", json={"username": "boss", "password": PW}, headers=a).json()["token"]
    c.cookies.clear()
    return server, sent, c, tok


def now_code(server, secret, later=0):
    return server.master_auth.code_at(secret, int((time.time() + later) // 30))


def turn_on(server, c, tok):
    r = c.post("/api/master/2step/start", headers=M(tok), json={"password": PW})
    assert r.status_code == 200 and r.json()["uri"].startswith("otpauth://totp/")
    secret = r.json()["secret"]
    r = c.post("/api/master/2step/confirm", headers=M(tok), json={"code": now_code(server, secret)})
    assert r.status_code == 200, r.text
    return secret, r.json()["recovery_codes"]


def test_two_step_login(tmp_path, monkeypatch):
    server, sent, c, tok = start(tmp_path, monkeypatch)
    # Off by default: password alone logs in (the owner is never locked out by this release)
    assert c.get("/api/master/security", headers=M(tok)).json()["two_step"]["on"] is False
    # Set-up needs the password; a wrong code doesn't turn it on
    assert c.post("/api/master/2step/start", headers=M(tok), json={"password": "wrong-pass"}).status_code == 400
    r = c.post("/api/master/2step/start", headers=M(tok), json={"password": PW}).json()
    assert c.post("/api/master/2step/confirm", headers=M(tok), json={"code": "000000"}).status_code == 400
    assert c.get("/api/master/security", headers=M(tok)).json()["two_step"]["on"] is False
    assert c.post("/api/master/login", json={"username": "boss", "password": PW}).json().get("token")
    secret = r["secret"]
    r = c.post("/api/master/2step/confirm", headers=M(tok), json={"code": now_code(server, secret)})
    codes = r.json()["recovery_codes"]
    assert len(codes) == 10 and len(set(codes)) == 10
    # Stored locked / hashed, never readable
    db = sqlite3.connect(tmp_path / "accounts.db")
    blob = " ".join(str(x) for row in db.execute("SELECT * FROM master_2step") for x in row)
    blob += " ".join(str(x) for row in db.execute("SELECT * FROM master_recovery_codes") for x in row)
    assert secret not in blob and not any(code in blob for code in codes)
    assert "secret" not in c.get("/api/master/security", headers=M(tok)).text.lower().replace("two_step", "")

    # Password now gives only a ticket, not a login
    r = c.post("/api/master/login", json={"username": "boss", "password": PW}).json()
    assert r["two_step"] and "token" not in r
    ticket = r["ticket"]
    # The ticket opens nothing by itself (Master or shop)
    assert c.get("/api/master/me", headers=M(ticket)).status_code == 401
    assert c.get("/api/logs", headers=H(ticket)).status_code == 401
    assert c.post("/api/master/login/code", json={"ticket": ticket, "code": "123456"}).status_code == 401
    code = now_code(server, secret, 30)  # the next step's code (the set-up used this step's)
    r = c.post("/api/master/login/code", json={"ticket": ticket, "code": code})
    assert r.status_code == 200, r.text
    tok2 = r.json()["token"]
    assert c.get("/api/master/me", headers=M(tok2)).status_code == 200
    # The same code can't be used twice
    t2 = c.post("/api/master/login", json={"username": "boss", "password": PW}).json()["ticket"]
    assert c.post("/api/master/login/code", json={"ticket": t2, "code": code}).status_code == 401
    # A recovery code works once
    r = c.post("/api/master/login/code", json={"ticket": t2, "code": codes[0].upper()})
    assert r.status_code == 200
    t3 = c.post("/api/master/login", json={"username": "boss", "password": PW}).json()["ticket"]
    assert c.post("/api/master/login/code", json={"ticket": t3, "code": codes[0]}).status_code == 401
    st = c.get("/api/master/security", headers=M(tok2)).json()
    assert st["two_step"]["recovery_codes_left"] == 9
    assert any("recovery" in x["note"] for x in st["logins"]) and any(not x["ok"] for x in st["logins"])
    # A forgotten password (email code) never skips the 2-step code
    c.post("/api/master/forgot/start")
    import re
    email_code = re.search(r"(\d{6})", sent[-1][1]).group(1)
    r = c.post("/api/master/forgot/verify", json={"code": email_code, "password": "newpass99"}).json()
    assert r.get("two_step") and "token" not in r
    # ... and it logged Master out everywhere
    assert c.get("/api/master/me", headers=M(tok2)).status_code == 401


def test_guessing_is_stopped(tmp_path, monkeypatch):
    server, _, c, tok = start(tmp_path, monkeypatch)
    secret, _ = turn_on(server, c, tok)
    ticket = c.post("/api/master/login", json={"username": "boss", "password": PW}).json()["ticket"]
    for i in range(8):
        assert c.post("/api/master/login/code", json={"ticket": ticket, "code": f"{i:06d}"}).status_code in (401,)
    # Even the right code waits now
    assert c.post("/api/master/login/code", json={"ticket": ticket, "code": now_code(server, secret, 30)}).status_code == 429


def test_turning_off_and_new_codes_need_password_and_code(tmp_path, monkeypatch):
    server, _, c, tok = start(tmp_path, monkeypatch)
    secret, codes = turn_on(server, c, tok)
    assert c.post("/api/master/2step/off", headers=M(tok), json={"password": PW}).status_code == 401
    assert c.post("/api/master/2step/off", headers=M(tok), json={"password": "nope-nope", "code": codes[1]}).status_code == 400
    r = c.post("/api/master/2step/recovery-codes", headers=M(tok), json={"password": PW, "code": codes[1]})
    new = r.json()["recovery_codes"]
    assert set(new).isdisjoint(codes)
    t = c.post("/api/master/login", json={"username": "boss", "password": PW}).json()["ticket"]
    assert c.post("/api/master/login/code", json={"ticket": t, "code": codes[2]}).status_code == 401  # old ones dead
    assert c.post("/api/master/2step/off", headers=M(tok), json={"password": PW, "code": new[0]}).json()["on"] is False
    assert c.post("/api/master/login", json={"username": "boss", "password": PW}).json().get("token")
    log = c.get("/api/master/activity", headers=M(tok)).text
    assert "Turned on 2-step" in log and "Turned off 2-step" in log and secret not in log


def test_lost_phone_server_command(tmp_path, monkeypatch):
    server, _, c, tok = start(tmp_path, monkeypatch)
    turn_on(server, c, tok)
    import importlib
    import manage
    importlib.reload(manage)
    manage.server = server
    assert manage.main(["master-2step-off"]) == 0
    assert c.get("/api/master/me", headers=M(tok)).status_code == 401
    new = c.post("/api/master/login", json={"username": "boss", "password": PW}).json().get("token")
    assert new
    # It is written in Master's record, and 2-step is off until turned on again
    st = c.get("/api/master/security", headers=M(new)).json()
    assert st["two_step"]["on"] is False
    assert any(x["who"] == "server (SSH)" and "Turned off 2-step" in x["action"] for x in st["steps"])


def test_master_logins_expire_and_can_be_ended(tmp_path, monkeypatch):
    server, _, c, tok = start(tmp_path, monkeypatch)
    other = c.post("/api/master/login", json={"username": "boss", "password": PW},
                   headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/120 Mobile"}).json()["token"]
    devs = c.get("/api/master/security", headers=M(tok)).json()["devices"]
    assert len(devs) == 2 and sum(d["this"] for d in devs) == 1
    # End one device
    sid = [d["id"] for d in devs if not d["this"]][0]
    assert c.post(f"/api/master/devices/{sid}/logout", headers=M(tok)).status_code == 200
    assert c.get("/api/master/me", headers=M(other)).status_code == 401
    # ... and the server-settings screens say "log in again" too (the app then shows the login screen)
    assert c.get("/api/owner/shops", headers=M(other)).json()["detail"] == "Please log in to Stockbook Master"
    # Log out others / this one
    other = c.post("/api/master/login", json={"username": "boss", "password": PW}).json()["token"]
    c.post("/api/master/devices/logout-others", headers=M(tok))
    assert c.get("/api/master/me", headers=M(other)).status_code == 401
    assert c.get("/api/master/me", headers=M(tok)).status_code == 200
    # 20 minutes without use: still in. 31 minutes: over
    s = server.devices
    me_sid = [d["id"] for d in c.get("/api/master/security", headers=M(tok)).json()["devices"]][0]
    def ago(**kw):
        return (datetime.now(timezone.utc) - timedelta(**kw)).isoformat()
    with server.shops.accounts() as conn:
        conn.execute("UPDATE sessions SET last_seen = ? WHERE id = ?", (ago(minutes=20), me_sid))
    s._cache.clear()
    assert c.get("/api/master/me", headers=M(tok)).status_code == 200
    with server.shops.accounts() as conn:
        conn.execute("UPDATE sessions SET last_seen = ? WHERE id = ?", (ago(minutes=31), me_sid))
    s._cache.clear()
    assert c.get("/api/master/me", headers=M(tok)).status_code == 401
    # 23 hours old and used: still in. 25 hours old: over, even if used just now
    t = c.post("/api/master/login", json={"username": "boss", "password": PW}).json()["token"]
    with server.shops.accounts() as conn:
        conn.execute("UPDATE sessions SET created_at = ? WHERE ended_at IS NULL", (ago(hours=23),))
    s._cache.clear()
    assert c.get("/api/master/me", headers=M(t)).status_code == 200
    with server.shops.accounts() as conn:
        conn.execute("UPDATE sessions SET created_at = ? WHERE ended_at IS NULL", (ago(hours=25),))
    s._cache.clear()
    assert c.get("/api/master/me", headers=M(t)).status_code == 401
    # The key itself also runs out after 24 hours
    import jwt as _jwt
    exp = _jwt.decode(t, options={"verify_signature": False})["exp"]
    assert exp - time.time() <= 24 * 3600 + 5
    # Old keys from before (no session in them) no longer work: log in again
    import jwt
    legacy = jwt.encode({"sub": "1", "type": "master", "tv": 0, "exp": time.time() + 3600}, server.JWT_SECRET, algorithm="HS256")
    assert c.get("/api/master/me", headers=M(legacy)).status_code == 401
    # Logout
    t = c.post("/api/master/login", json={"username": "boss", "password": PW}).json()["token"]
    c.post("/api/master/logout", headers=M(t))
    assert c.get("/api/master/me", headers=M(t)).status_code == 401


def test_changing_password_keeps_this_device(tmp_path, monkeypatch):
    server, _, c, tok = start(tmp_path, monkeypatch)
    other = c.post("/api/master/login", json={"username": "boss", "password": PW}).json()["token"]
    r = c.put("/api/master/password", headers=M(tok), json={"old_password": PW, "new_password": "brandnew77"})
    new = r.json()["token"]
    assert c.get("/api/master/me", headers=M(new)).status_code == 200
    assert c.get("/api/master/me", headers=M(other)).status_code == 401
    assert r.headers.get("cache-control") == "no-store"


def test_shop_login_unused_for_long_logs_in_again(tmp_path, monkeypatch):
    server, _, c, tok = start(tmp_path, monkeypatch)
    t = c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]
    c.cookies.clear()
    assert c.get("/api/logs", headers=H(t)).status_code == 200
    with server.shops.accounts() as conn:
        conn.execute("UPDATE sessions SET last_seen = '2000-01-01T00:00:00+00:00' WHERE shop_id = 1")
    server.devices._cache.clear()
    assert c.get("/api/logs", headers=H(t)).status_code == 401


def test_big_steps_need_a_code_when_2step_is_on(tmp_path, monkeypatch):
    """Deleting a shop: the password alone is not enough once 2-step is on."""
    from test_multishop import new_shop
    server, sent, c, tok = start(tmp_path, monkeypatch)
    secret, codes = turn_on(server, c, tok)
    sid2 = new_shop(c, sent)["shop"]["id"]
    c.cookies.clear()
    body = {"password": PW, "name": "Sharma Medical"}
    assert c.post(f"/api/master/shops/{sid2}/delete", headers=M(tok), json=body).status_code == 401
    assert c.post(f"/api/master/shops/{sid2}/delete", headers=M(tok), json={**body, "code": "000000"}).status_code == 401
    assert c.post(f"/api/master/shops/{sid2}/delete", headers=M(tok), json={**body, "password": "wrong-pass", "code": codes[0]}).status_code == 400
    assert c.post(f"/api/master/shops/{sid2}/delete", headers=M(tok), json={**body, "code": codes[0]}).status_code == 200
    # A recovery code works once only
    assert c.post(f"/api/master/shops/{sid2}/delete-forever", headers=M(tok), json={"password": PW, "code": codes[0]}).status_code == 401
    assert c.post(f"/api/master/shops/{sid2}/delete-forever", headers=M(tok), json={"password": PW, "code": codes[2]}).status_code == 200


def test_turning_on_2step_logs_out_password_only_devices(tmp_path, monkeypatch):
    """A login made earlier with the password alone can't skip the code once 2-step is on."""
    server, _, c, tok = start(tmp_path, monkeypatch)
    old = c.post("/api/master/login", json={"username": "boss", "password": PW}).json()["token"]
    assert c.get("/api/master/me", headers=M(old)).status_code == 200
    turn_on(server, c, tok)
    assert c.get("/api/master/me", headers=M(old)).status_code == 401
    assert c.get("/api/owner/shops", headers=M(old)).status_code == 401
    assert c.get("/api/master/me", headers=M(tok)).status_code == 200  # the device that turned it on stays
    steps = c.get("/api/master/security", headers=M(tok)).json()["steps"]
    assert steps[0]["action"] == "Turned on 2-step login"


def test_recovery_codes_are_hashed_and_replaced(tmp_path, monkeypatch):
    server, _, c, tok = start(tmp_path, monkeypatch)
    secret, codes = turn_on(server, c, tok)
    with server.shops.accounts() as conn:
        stored = [r["code_hash"] for r in conn.execute("SELECT code_hash FROM master_recovery_codes")]
        sealed = conn.execute("SELECT secret FROM master_2step").fetchone()["secret"]
    assert len(stored) == 10 and not set(codes) & set(stored) and all(h.startswith("$2") for h in stored)
    assert secret not in (sealed or "")
    # New codes: the old ones stop working
    new = c.post("/api/master/2step/recovery-codes", headers=M(tok),
                 json={"password": PW, "code": now_code(server, secret, 30)}).json()["recovery_codes"]
    t = c.post("/api/master/login", json={"username": "boss", "password": PW}).json()["ticket"]
    assert c.post("/api/master/login/code", json={"ticket": t, "code": codes[5]}).status_code == 401
    assert c.post("/api/master/login/code", json={"ticket": t, "code": new[0]}).status_code == 200
