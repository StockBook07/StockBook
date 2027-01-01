"""Stockbook Master's phone app opened with the phone's fingerprint or face: one full login first, each answer
works once and for one thing only, and logging out / removing / a new password ends it."""
import base64
import sys
import time
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_master_2step import PW, now_code, start, turn_on  # noqa: E402

SHA = "b" * 40


class Phone:
    """Stands in for the phone's secure key."""

    def __init__(self, name="phone-aaaa-1111"):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.name, self.id, self.tok = name, None, None
        self.pub = base64.b64encode(self.key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()

    def h(self):
        return {"X-Device-Id": self.name, **({"X-Master-Token": self.tok} if self.tok else {})}

    def sign(self, challenge):
        return {"challenge": challenge, "signature": base64.b64encode(
            self.key.sign(challenge.encode(), ec.ECDSA(hashes.SHA256()))).decode()}

    def full_login(self, c, server=None, secret=None, later=0):
        self.tok = None
        r = c.post("/api/master/login", json={"username": "boss", "password": PW}, headers=self.h()).json()
        if secret:
            r = c.post("/api/master/login/code", json={"ticket": r["ticket"], "code": now_code(server, secret, later)}, headers=self.h()).json()
        self.tok = r["token"]
        return r

    def turn_on(self, c, **how):
        r = c.post("/api/master/phone/start", json=how, headers=self.h())
        if r.status_code != 200:
            return r
        r = c.post("/api/master/phone/finish", json={**self.sign(r.json()["challenge"]), "public_key": self.pub}, headers=self.h())
        self.id = r.json().get("phone_id")
        return r

    def ask(self, c):
        return c.post("/api/master/phone/login/start", json={"phone_id": self.id}, headers={"X-Device-Id": self.name})

    def login(self, c):
        q = self.ask(c)
        if q.status_code != 200:
            return q
        r = c.post("/api/master/phone/login", json=self.sign(q.json()["challenge"]), headers={"X-Device-Id": self.name})
        if r.status_code == 200:
            self.tok = r.json()["token"]
        return r


def ready(c, name="phone-aaaa-1111"):
    p = Phone(name)
    assert p.turn_on(c, ticket=p.full_login(c)["phone_ticket"]).status_code == 200
    return p


def test_opens_after_one_full_login(tmp_path, monkeypatch):
    server, sent, c, tok = start(tmp_path, monkeypatch)
    secret, _ = turn_on(server, c, tok)
    p = Phone()
    # The password alone (no 2-step code yet) gives nothing to turn it on with
    half = c.post("/api/master/login", json={"username": "boss", "password": PW}).json()
    assert "token" not in half and "phone_ticket" not in half
    full = p.full_login(c, server, secret, later=30)
    assert p.turn_on(c, ticket="junk").status_code == 400
    assert p.turn_on(c, password=PW, code="000000").status_code == 401
    assert p.turn_on(c, ticket=full["phone_ticket"]).status_code == 200
    # Opens with neither password nor code, and is a normal login afterwards
    r = p.login(c)
    assert r.status_code == 200 and "phone_ticket" not in r.json()
    assert c.get("/api/master/me", headers=p.h()).status_code == 200
    s = c.get("/api/master/security", headers=p.h()).json()
    assert [x["this"] for x in s["phones"]] == [True] and "public_key" not in str(s["phones"])
    assert s["logins"][0]["note"] == "phone fingerprint or face"
    # A fingerprint login can't add another phone by itself, nor with an older login's ticket
    q = Phone("phone-bbbb-2222"); q.tok = p.tok
    assert q.turn_on(c).status_code == 400
    assert q.turn_on(c, ticket=full["phone_ticket"]).status_code == 400


def test_answers_work_once_and_only_from_that_phone(tmp_path, monkeypatch):
    server, sent, c, tok = start(tmp_path, monkeypatch)
    p = ready(c)
    good = p.sign(p.ask(c).json()["challenge"])
    assert c.post("/api/master/phone/login", json=good).status_code == 200
    assert c.post("/api/master/phone/login", json=good).status_code == 400  # again
    thief = Phone(); thief.id = p.id
    assert thief.login(c).status_code == 400
    assert c.post("/api/master/phone/login", json={"challenge": "x", "signature": "!"}).status_code == 400
    # Too late
    old = p.ask(c).json()["challenge"]
    answer = p.sign(old)
    real = time.time
    import jwt as j
    late = j.decode(old, options={"verify_signature": False}); late["exp"] = int(real()) - 5
    stale = j.encode(late, server.JWT_SECRET, algorithm=server.JWT_ALGORITHM)
    assert c.post("/api/master/phone/login", json=p.sign(stale)).status_code == 400
    # A question for one thing is no answer for another
    ch = c.post("/api/master/phone/approve/start", json={"phone_id": p.id, "commit": SHA}, headers=p.h()).json()["challenge"]
    assert c.post("/api/master/phone/login", json=p.sign(ch)).status_code == 400
    assert c.post("/api/master/phone/login", json=answer).status_code == 200
    # Guessing is stopped like wrong passwords
    codes = [thief.login(c).status_code for _ in range(server.LOGIN_MAX_PER_USER + 1)]
    assert codes[-1] == 429


def test_what_ends_it(tmp_path, monkeypatch):
    server, sent, c, tok = start(tmp_path, monkeypatch)
    laptop = {"X-Master-Token": tok}
    # Logged out by hand on the phone, also when the last login there was with the password
    p = ready(c)
    c.post("/api/master/logout", headers=p.h())
    assert p.login(c).status_code == 403
    p = ready(c); p.full_login(c)
    c.post("/api/master/logout", headers=p.h())
    assert p.login(c).status_code == 403
    # Removed, or logged out, from the laptop
    p = ready(c)
    assert c.post(f"/api/master/phone/{p.id}/remove", headers=laptop).status_code == 200
    assert p.login(c).status_code == 403
    p = ready(c)
    sid = [d["id"] for d in c.get("/api/master/security", headers=p.h()).json()["devices"] if d["this"]][0]
    c.post(f"/api/master/devices/{sid}/logout", headers=laptop)
    assert p.login(c).status_code == 403
    # "Log out all others" keeps this phone, ends the other
    p, q = ready(c), ready(c, "phone-bbbb-2222")
    c.post("/api/master/devices/logout-others", headers=p.h())
    assert p.login(c).status_code == 200 and q.login(c).status_code == 403
    # A new password ends every other phone; the phone it was changed on goes on
    q = ready(c, "phone-bbbb-2222")
    r = c.put("/api/master/password", json={"old_password": PW, "new_password": "another-pw-9"}, headers=p.h())
    assert r.status_code == 200
    p.tok = r.json()["token"]
    assert p.login(c).status_code == 200 and q.login(c).status_code == 403
    # Emergency
    c.post("/api/master/logout-everywhere", headers=p.h())
    assert p.login(c).status_code == 403


def test_approving_an_update(tmp_path, monkeypatch):
    server, sent, c, tok = start(tmp_path, monkeypatch)
    p = ready(c)
    put = lambda who, **b: c.put("/api/master/release-pin", json=b, headers=who.h())
    ask = lambda sha: p.sign(c.post("/api/master/phone/approve/start", json={"phone_id": p.id, "commit": sha}, headers=p.h()).json()["challenge"])
    assert put(p, commit=SHA).status_code == 400  # neither password nor fingerprint
    assert put(p, commit="c" * 40, phone=ask(SHA)).status_code == 400  # another version than the one touched for
    assert put(p, commit=SHA, phone=p.sign(p.ask(c).json()["challenge"])).status_code == 400  # an "open" answer
    yes = ask(SHA)
    laptop = Phone("laptop-cccc-33"); laptop.tok = tok
    assert put(laptop, commit=SHA, phone=ask(SHA)).status_code == 400  # another login
    assert put(p, commit=SHA, phone=yes).status_code == 200
    assert put(p, commit=SHA, phone=yes).status_code == 400  # once
    # Turning controlled release off still needs the password
    assert put(p, commit="", phone=ask("")).status_code == 400
    assert put(p, commit=SHA, password=PW).status_code == 200
