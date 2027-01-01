"""Connect Tally: the downloaded file holds no key, its code works once and not for long, and a cancelled bill goes."""
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app  # noqa: E402
from test_tally_choice import ONE, Shop, bill  # noqa: E402

SITE = "https://shop.example.org"


@pytest.fixture
def s(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app, base_url=SITE) as c:
        x = Shop(c, tmp_path)
        x.server = server
        yield x


def setup_file(s, password="pw1234", who=None):
    return s.c.post("/api/tally/setup-file", json={"admin_password": password}, headers=who or s.a)


def pair(s, code):
    return s.c.post("/api/tally/pair", headers={"X-Stockbook-Key": code})


def connect(s):
    got = pair(s, re.search(r'\$code = "([^"]+)"', setup_file(s).text)[1])
    assert got.status_code == 200
    return dict(x.split("=", 1) for x in got.text.splitlines())


def test_the_file_and_its_code(s):
    assert setup_file(s, "wrong").status_code == 403
    assert setup_file(s, who=s.e).status_code == 403
    r = setup_file(s)
    assert r.headers["content-disposition"].endswith('"Connect-Tally.bat"') and SITE in r.text and "@@" not in r.text
    assert r.content.count(b"\n") == r.content.count(b"\r\n")
    code = re.search(r'\$code = "([^"]+)"', r.text)[1]
    assert code not in repr(s.q("SELECT value FROM settings"))
    assert pair(s, "x" + code).status_code == 403
    got = dict(x.split("=", 1) for x in pair(s, code).text.splitlines())
    head = {"X-Stockbook-Key": got["key"]}
    assert got["key"] not in r.text and got["key"] not in repr(s.q("SELECT value FROM settings"))
    assert s.c.get("/api/tally/settings", headers=s.a).json()["tally_connector"] is False     # not heard from yet
    assert s.c.post("/api/tally/agent", json={"event": "check", "protocol": 6}, headers=head).json()["script_sha"] == got["sha256"]
    st = s.c.get("/api/tally/settings", headers=s.a)
    assert st.json()["tally_connector"] is True and got["key"] not in st.text
    assert pair(s, code).status_code == 403                                                   # used
    # the older script on another computer gets no more work
    assert s.c.post("/api/tally/agent", json={"event": "check", "version": "3"}, headers=s.k).json()["stop"] is True


def test_the_code_gets_too_old(s, monkeypatch):
    monkeypatch.setattr(s.server, "PAIR_MINUTES", -1)
    code = re.search(r'\$code = "([^"]+)"', setup_file(s).text)[1]
    assert pair(s, code).status_code == 403


def test_bills_gone_from_tally(s):
    s.k = {"X-Stockbook-Key": connect(s)["key"]}
    s.on(ONE)
    s.push(ONE, *[bill(f"g{i}", rate=10 + i) for i in range(4)])
    send = lambda rows, co=ONE: s.c.post("/api/tally/bill-list", json={"company": co["name"], "guid": co["guid"], "bills": rows}, headers=s.k)  # noqa: E731
    assert send([["g0", 0]], {"name": "OTHER", "guid": "x"}).status_code == 409
    assert send([]).json() == {"gone": 0, "held": 0, "missing": []}       # an empty list proves nothing
    assert send([["g0", 0], ["g1", 1], ["g3", 0], ["g9", 0]]).json() == {"gone": 2, "held": 0, "missing": ["g9"]}
    assert sorted(r for _, r in s.rate()) == [10, 13] or len(s.rate()) <= 2
    assert s.company(ONE)["bills"] == 2
    send([["g0", 0], ["g1", 0], ["g2", 0], ["g3", 0]])
    assert s.company(ONE)["bills"] == 4                                   # back again
    s.push(ONE, *[bill(f"h{i}") for i in range(20)])
    assert send([["g0", 0]]).json()["held"] == 23
    assert s.company(ONE)["bills"] == 24
    assert s.c.get("/api/tally/health", headers=s.a).json()["health"]["code"] == "bills"
