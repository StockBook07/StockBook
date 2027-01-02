"""The real connector script, a real Stockbook server with made-up data, and a made-up Tally.
On Windows it runs with PowerShell 2.0 and 5.1 (PWSH, PWSH_ARGS); elsewhere with PowerShell 7 (PWSH), without the Windows key lock."""
import os
import re
import shlex
import socket
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx as requests
import pytest
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "tests"), str(Path(__file__).resolve().parent)]
from fake_tally import Company, Tally  # noqa: E402
from test_categories_photos_sync import logins, make_app  # noqa: E402

PWSH = os.environ.get("PWSH")
ARGS = shlex.split(os.environ.get("PWSH_ARGS", ""))
WINDOWS = os.name == "nt"
pytestmark = pytest.mark.skipif(not PWSH, reason="needs PowerShell (PWSH)")


class World:
    def __init__(self, tmp, monkeypatch, **more):
        self.dir = tmp / "connector"
        self.data = tmp / "data"
        self.data.mkdir()
        app = make_app(self.data, monkeypatch).app
        self.ctx = TestClient(app)
        self.c = self.ctx.__enter__()
        self.a, _, _ = logins(self.c)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.web = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, lifespan="off", log_level="warning"))
        threading.Thread(target=self.web.run, daemon=True).start()
        while not self.web.started:
            time.sleep(0.05)
        self.url = f"http://127.0.0.1:{self.port}"
        self.one = Company("ALPHA & SONS", "id-a")
        self.one.items = ["DOLO 650", "ONLY & IN TALLY"]
        for n in range(1, 13):
            self.one.bill(n, item=f"MED {n}", date=f"202611{n:02d}")
        self.one.bill(50, party="SECRETCUSTOMER", kind="sale")
        self.two = Company("BETA", "id-b")
        self.two.bill(1, item="OTHERMED")
        self.tally = Tally(self.one, self.two, **more)
        self.sent = []

    def close(self):
        self.web.should_exit = True
        self.tally.close()
        self.ctx.__exit__(None, None, None)

    def file(self, password="pw1234"):
        return requests.post(self.url + "/api/tally/setup-file", json={"admin_password": password}, headers=self.a)

    def run(self, *args, **env):
        file = self.dir / "stockbook-connector.ps1"
        cmd = [PWSH, *ARGS, "-NoProfile", "-ExecutionPolicy", "Bypass"]
        if WINDOWS:
            cmd += ["-File", str(file), *args]
        else:                       # no Windows key lock here: the two functions are replaced, the rest is the real script
            call = "Setup" if "-Install" in args else "Main"
            sets = f"$Server = '{self.url}'; $TallyPort = {self.tally.port}; $NoTask = $true;" if call == "Setup" else ""
            cmd += ["-Command", f". '{file}'; function Lock-Text($s) {{ $s }}; function Unlock-Text($s) {{ $s }}; {sets} {call}"]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL, env={**os.environ, **env})
        assert p.returncode == 0, p.stdout + p.stderr
        return p.stdout

    def install(self):
        """What Connect-Tally.bat does, without the .bat (that has its own test)."""
        code = re.search(r'\$code = "([^"]+)"', self.file().text)[1]
        got = dict(x.split("=", 1) for x in requests.post(self.url + "/api/tally/pair", headers={"X-Stockbook-Key": code}).text.splitlines())
        self.dir.mkdir(exist_ok=True)
        r = requests.get(self.url + "/api/tally/connector-script", headers={"X-Stockbook-Key": got["key"]})
        (self.dir / "stockbook-connector.ps1").write_bytes(r.content)
        self.key = got["key"]
        return self.run("-Install", "-Server", self.url, "-TallyPort", str(self.tally.port), "-NoTask", SB_KEY=got["key"])

    def act(self, co, action):
        r = self.c.put("/api/tally/companies", json={"name": co.name, "action": action}, headers=self.a)
        assert r.status_code == 200, r.text

    def auto(self, on):
        self.c.put("/api/tally/auto", json={"auto": on}, headers=self.a)

    def sync(self, mode="new"):
        assert self.c.post("/api/tally/request-sync", json={"mode": mode}, headers=self.a).status_code == 200
        self.run()
        return self.c.get("/api/tally/settings", headers=self.a).json()

    def company(self, co):
        return next(x for x in self.c.get("/api/tally/companies", headers=self.a).json()["companies"] if x["name"] == co.name)

    def start(self, co):
        self.act(co, "choose")
        self.run()
        self.act(co, "approve")
        self.run()

    def q(self, sql, *v):
        db = sqlite3.connect(str(self.data / "stockbook.db"))
        try:
            return db.execute(sql, v).fetchall()
        finally:
            db.close()

    def log(self):
        f = self.dir / "log.txt"
        return f.read_text(encoding="utf-8") if f.exists() else ""

    def later(self, minutes=40):
        """As if the last automatic sync was longer ago."""
        f = self.dir / "state.txt"
        t = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 60 * minutes))
        f.write_text(re.sub(r"(?m)^last=.*$", "last=" + t, f.read_text(encoding="utf-8")), encoding="utf-8")


@pytest.fixture
def w(tmp_path, monkeypatch):
    x = World(tmp_path, monkeypatch)
    yield x
    x.close()


def test_setup_lists_the_companies_and_reads_nothing_else(w):
    assert w.file("wrong").status_code == 403
    out = w.install()
    assert "Connected to Stockbook" in out and "ALPHA & SONS, BETA" in out
    assert w.tally.names() == ["Companies"]
    assert [x["state"] for x in w.c.get("/api/tally/companies", headers=w.a).json()["companies"]] == ["seen", "seen"]
    saved = (w.dir / "settings.txt").read_text()
    assert not WINDOWS or w.key not in saved     # the key is locked
    w.auto(True)
    w.run()                                      # nothing chosen: Tally is left alone
    assert w.tally.names() == [] and w.q("SELECT COUNT(*) FROM tally_bills") == [(0,)]


def test_count_first_then_save_then_only_what_is_new(w):
    w.install()
    w.auto(False)
    w.act(w.one, "choose")
    w.run()
    c = w.company(w.one)["count"]
    assert (c["bills"], c["first_bill"], c["last_bill"], c["suppliers"]) == (12, "2026-11-01", "2026-11-12", 1), w.log()
    assert w.q("SELECT COUNT(*) FROM tally_bills") == [(0,)] and w.q("SELECT COUNT(*) FROM medicines WHERE name LIKE 'MED %'") == [(0,)]
    w.act(w.one, "approve")
    w.run()
    assert w.q("SELECT COUNT(*), MIN(company) FROM tally_bills") == [(12, "ALPHA & SONS")], w.log()
    assert w.q("SELECT COUNT(*) FROM purchase_lines") == [(12,)]
    assert w.q("SELECT COUNT(*) FROM medicines WHERE name = 'ONLY & IN TALLY'") == [(1,)]
    asked = "".join(w.tally.asked)
    assert "BETA</SVCURRENTCOMPANY>" not in asked and "Import" not in asked
    w.tally.names()

    # automatic sync off: nobody asked, so Tally is not asked anything
    w.later()
    w.run()
    assert w.tally.names() == []
    # on, and nothing changed: only the small question
    w.auto(True)
    w.run()
    assert w.tally.names() == ["Companies"], w.log()
    w.run()                                      # not due again yet
    assert w.tally.names() == []
    # one new bill and one edited bill: only those two are read
    w.one.bill(13, item="MED 13", party="NEW PARTY", discount=5)
    w.one.bill(2, item="MED 2", rate=20)
    w.later()
    w.run()
    assert w.tally.names() == ["Companies", "Heads", "Bills"], w.log()
    assert w.q("SELECT COUNT(*) FROM tally_bills") == [(13,)]
    assert w.q("SELECT rate FROM purchase_lines WHERE item = 'MED 2'") == [(20.0,)]
    assert w.q("SELECT bill_discount FROM purchase_lines WHERE item = 'MED 13'") == [(5.0,)]
    st = w.c.get("/api/tally/settings", headers=w.a).json()
    assert st["tally_last_ok"] == "1" and st["tally_health"]["ok"], st
    everything = repr(w.q("SELECT * FROM purchase_lines")) + repr(w.q("SELECT * FROM suppliers"))
    assert "SECRET" not in everything


@pytest.mark.parametrize("dates, tries", [("typed", 1), ("numbers", 2), ("plain", 3)])
def test_bills_since_the_first_day_of_the_books(w, dates, tries):
    """Not only the year that is open on Tally's screen, however this Tally wants the days written."""
    w.one.books, w.tally.dates = "20170401", dates
    w.one.bill(60, item="OLDMED", date="20170510")
    w.one.bill(61, item="OLDMED", date="20210510")
    w.install()
    w.auto(False)
    w.act(w.one, "choose")
    w.tally.names()
    w.run()
    c = w.company(w.one)["count"]
    assert (c["bills"], c["first_bill"]) == (14, "2017-05-10"), w.log()
    assert w.tally.names().count("Heads") == tries + 1
    w.act(w.one, "approve")
    w.run()
    assert w.q("SELECT COUNT(*) FROM tally_bills") == [(14,)], w.log()
    assert w.tally.names().count("Heads") == 2          # found once, remembered


def spans(w, name):
    """(first day, last day) of each such question."""
    return [w.tally.days(q) for q in w.tally.asked if f"StockbookRead{name}<" in q]


def test_tally_looks_through_few_days_at_a_time(w):
    w.one.books = "20170401"
    for n in range(60, 72):
        w.one.bill(n, item=f"OLD {n}", date=f"{2017 + n % 6}0510")
    w.install()
    w.start(w.one)
    assert w.q("SELECT COUNT(*) FROM tally_bills") == [(24,)], w.log()
    assert all(int(b) - int(a) < 300 and a[:4] == b[:4] for a, b in spans(w, "Bills")), spans(w, "Bills")

    # automatic: only the last months are looked through ...
    w.auto(True)
    w.sync()
    w.tally.names()
    w.one.bill(60, item="OLD CHANGED", date="20170510")
    w.one.bill(80, item="NEWEST")
    w.later()
    w.run()
    assert [a >= "20250101" for a, _ in spans(w, "Heads")] == [True], w.log()
    assert w.q("SELECT COUNT(*) FROM purchase_lines WHERE item = 'NEWEST'") == [(1,)]
    assert w.q("SELECT COUNT(*) FROM purchase_lines WHERE item = 'OLD CHANGED'") == [(0,)]
    # ... and the change in an old bill comes with the next look at all years
    w.sync()
    assert w.q("SELECT COUNT(*) FROM purchase_lines WHERE item = 'OLD CHANGED'") == [(1,)], w.log()


def test_a_bill_whose_day_changed_meanwhile_still_comes(w):
    w.install()
    w.act(w.one, "choose")
    real = w.tally.answer

    def moves(q):
        if "StockbookReadBills" in q:
            w.one.bills[3]["date"] = "20260415"
        return real(q)
    w.tally.answer = moves
    w.run()
    assert w.company(w.one)["count"]["bills"] == 12, w.log()


def test_a_first_sync_that_broke_off_goes_on_by_itself(w):
    w.install()
    w.auto(False)
    w.act(w.one, "choose")
    w.run()
    w.act(w.one, "approve")
    real = w.tally.answer
    w.tally.answer = lambda q: "<ENVELOPE><broken" if "StockbookReadBills" in q else real(q)
    w.run()
    w.tally.answer = real
    assert w.q("SELECT COUNT(*) FROM tally_bills") == [(0,)]
    w.run()                                      # nobody pressed anything
    assert w.q("SELECT COUNT(*) FROM tally_bills") == [(12,)], w.log()
    w.tally.names()
    w.run()
    assert w.tally.names() == []


def test_cancelled_and_deleted_bills_go_and_lost_ones_come(w):
    w.install()
    w.start(w.one)
    w.one.bills[3]["cancelled"] = "Yes"
    del w.one.bills[5]
    db = sqlite3.connect(str(w.data / "stockbook.db"))    # one that never arrived
    db.execute("DELETE FROM tally_bills WHERE key LIKE '%00000007'")
    db.commit()
    db.close()
    w.sync()
    assert sorted(k[-1] for k, in w.q("SELECT key FROM tally_bills WHERE gone_at != ''")) == ["3", "5"], w.log()
    assert w.q("SELECT COUNT(*) FROM tally_bills WHERE key LIKE '%00000007'") == [(1,)]
    assert w.company(w.one)["bills"] == 10
    # most of the list is missing: nothing goes, and the app says so
    for n in (1, 2, 4, 6, 7, 8):
        del w.one.bills[n]
    for n in range(20, 24):
        w.one.bill(n, date="20261101")
    w.one.bill(24, date="20261112")
    assert w.sync()["tally_health"]["code"] == "bills", w.log()
    assert w.q("SELECT COUNT(*) FROM tally_bills WHERE gone_at != ''") == [(2,)]


def test_a_broken_off_read_goes_on(w):
    w.install()
    w.act(w.one, "choose")
    w.run()
    w.act(w.one, "approve")
    real, n = w.tally.answer, []

    def breaks(q):
        if "StockbookReadBills" in q:
            n.append(1)
            if len(n) == 2:
                return "<ENVELOPE><broken"
        return real(q)
    w.tally.answer = breaks
    w.run()
    assert w.q("SELECT COUNT(*) FROM tally_bills") == [(5,)], w.log()
    assert w.c.get("/api/tally/settings", headers=w.a).json()["tally_last_ok"] == "0"
    w.tally.answer = real
    w.tally.names()
    w.sync()
    assert w.q("SELECT COUNT(*) FROM tally_bills") == [(12,)], w.log()
    assert not any("$AlterID &gt; 0<" in q for q in w.tally.asked if "ReadBills" in q)


def test_closed_tally_wrong_company_and_ignored_limit(w):
    w.install()
    w.start(w.one)
    # another Tally company with the same name: nothing is read from it
    w.one.guid = "id-copy"
    w.tally.names()
    st = w.sync()
    assert w.tally.names() == ["Companies"] and "was not read" in st["tally_last_status"]
    w.one.guid = "id-a"
    # a Tally that ignores the upper limit sends more: still each bill once
    w.tally.ignore_below = True
    for n in range(30, 42):
        w.one.bill(n, item=f"MED {n}")
    w.sync()
    assert w.q("SELECT COUNT(*) FROM tally_bills") == [(24,)], w.log()
    w.tally.close()
    assert "Tally is not open" in w.sync()["tally_last_status"]
    w.tally = Tally(w.one)


def test_utf16_answers(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch, encoding="utf-16-le")
    try:
        w.install()
        w.start(w.one)
        assert w.q("SELECT COUNT(*) FROM tally_bills") == [(12,)], w.log()
    finally:
        w.close()


def test_a_new_setup_file_replaces_the_old_connection(w):
    w.install()
    old = w.key
    w.install()
    head = lambda k: {"X-Stockbook-Key": k}  # noqa: E731
    assert requests.get(w.url + "/api/tally/connector-script", headers=head(old)).status_code == 401
    assert requests.get(w.url + "/api/tally/connector-script", headers=head(w.key)).status_code == 200
    assert requests.post(w.url + "/api/tally/pair", headers=head("nonsense")).status_code == 403
    assert w.c.delete("/api/tally/connector", headers=w.a).json()["tally_connector"] is False
    assert requests.get(w.url + "/api/tally/connector-script", headers=head(w.key)).status_code == 401


@pytest.mark.parametrize("bad", [
    "'<ENVELOPE><HEADER><TALLYREQUEST>Import</TALLYREQUEST></HEADER></ENVELOPE>'",
    "(New-Request 'Bills' 'Voucher' 'Date').Replace('IsPurchase', 'IsSales')",
    "(New-Request 'Bills' 'Voucher' 'Date').Replace('<FILTER>StockbookKind</FILTER>', '')",
    "(New-Request 'X' 'Ledger' 'Name')",
    "(New-Request 'Items' 'StockItem' 'Name').Replace('</BODY>', '<DATA><TALLYMESSAGE/></DATA></BODY>')",
    "(New-Request 'Items' 'StockItem' 'Name').Replace('Export', 'Execute')",
    "(New-Request 'Bills' 'Voucher' 'Date' 5).Replace('$AlterID &gt; 5', '$$Anything')",
])
def test_the_lock_lets_only_reading_through(w, bad):
    w.install()
    w.tally.names()
    p = subprocess.run([PWSH, *ARGS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                        f". '{w.dir / 'stockbook-connector.ps1'}'; $script:Cfg = @{{port = {w.tally.port}}}; try {{ $null = Ask-Tally ({bad}) }} catch {{ $_.Exception.Message }}"],
                       capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    assert "BLOCKED" in p.stdout, p.stdout + p.stderr
    assert w.tally.asked == []


@pytest.mark.skipif(not WINDOWS, reason="Windows only")
def test_a_new_version_comes_only_when_it_starts(w, monkeypatch):
    import server
    w.install()
    file = w.dir / "stockbook-connector.ps1"
    first = file.read_bytes()
    real = server._agent_script

    def offer(data, version):
        monkeypatch.setattr(server, "_agent_script", lambda which=server.AGENT_FILE: (data, version) if which == server.CONNECTOR_FILE else real(which))
    offer(first.replace(b'$ConnectorVersion = "4"', b'$ConnectorVersion = "9"') + b"\nfunction {", "9")
    w.run()
    assert file.read_bytes() == first and "did not start" in w.log()
    good = first.replace(b'$ConnectorVersion = "4"', b'$ConnectorVersion = "9"')
    offer(good, "9")
    w.run()
    assert file.read_bytes() == good, w.log()
    w.run()


@pytest.mark.skipif(not WINDOWS, reason="Windows only")
def test_the_downloaded_file_itself(w, tmp_path):
    bat = tmp_path / "my downloads" / "Connect-Tally (1).bat"
    bat.parent.mkdir()
    bat.write_bytes(w.file().content)
    env = {**os.environ, "SB_DIR": str(w.dir), "SB_PORT": str(w.tally.port), "SB_NO_PAUSE": "1"}
    p = subprocess.run(["cmd", "/c", str(bat)], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL, env=env)
    assert "DONE. Now choose your company" in p.stdout, p.stdout + p.stderr
    p = subprocess.run(["cmd", "/c", str(bat)], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL, env=env)
    assert "used before" in p.stdout, p.stdout + p.stderr


@pytest.mark.skipif(not WINDOWS, reason="Windows only")
@pytest.mark.parametrize("ver", ["5.1.2600", "6.0.6002"])
def test_a_too_old_windows_is_told_so(w, tmp_path, ver):
    bat = tmp_path / "Connect-Tally.bat"
    bat.write_bytes(w.file().content)
    env = {**os.environ, "SB_DIR": str(tmp_path / "none"), "SB_VER": ver, "SB_NO_PAUSE": "1"}
    p = subprocess.run(["cmd", "/c", str(bat)], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, env=env)
    assert "too old" in p.stdout and "7, 8, 10 or 11" in p.stdout, p.stdout + p.stderr
    assert not (tmp_path / "none").exists()


@pytest.mark.skipif(not WINDOWS, reason="Windows only")
def test_no_safe_connection_is_told_so(w, tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1)).sign(key, hashes.SHA256()))
    pem = tmp_path / "made-up.pem"
    pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                    + cert.public_bytes(serialization.Encoding.PEM))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(pem)
    web = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    web.socket = ctx.wrap_socket(web.socket, server_side=True)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    try:
        bat = tmp_path / "Connect-Tally.bat"
        bat.write_bytes(re.sub(rb'server = "[^"]+"', b'server = "https://127.0.0.1:%d"' % web.server_port, w.file().content))
        env = {**os.environ, "SB_DIR": str(tmp_path / "none"), "SB_NO_PAUSE": "1"}
        p = subprocess.run(["cmd", "/c", str(bat)], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, env=env)
        assert "safe connection" in p.stdout, p.stdout + p.stderr
    finally:
        web.shutdown()


@pytest.mark.skipif(not WINDOWS, reason="Windows only")
def test_the_scheduled_task(w):
    w.install()
    ps = f". '{w.dir / 'stockbook-connector.ps1'}'; $TaskName = 'Stockbook connector test'; Make-Task; schtasks /Query /XML /TN $TaskName; schtasks /Delete /F /TN $TaskName"
    p = subprocess.run([PWSH, *ARGS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    assert "PT2M" in p.stdout and "<DisallowStartIfOnBatteries>false" in p.stdout, p.stdout + p.stderr


def test_the_first_version_gets_no_work_before_its_update(w):
    w.install()
    w.act(w.one, "choose")
    ask = lambda v: requests.post(w.url + "/api/tally/agent", json={"event": "check", "protocol": 6, "version": v}, headers={"X-Stockbook-Key": w.key}).json()  # noqa: E731
    first = ask("1")
    assert first["companies"] == [] and first["request"] is None and first["script_version"] == "4"
    assert ask("2")["request"] == "new"          # what was asked for waits for the new version


def test_a_count_goes_on_soon_after_tally_was_busy(w):
    w.install()
    w.auto(False)
    w.act(w.one, "choose")
    f = w.dir / "stockbook-connector.ps1"
    good = f.read_bytes()
    f.write_bytes(good.replace(b"$SlowSeconds = 3.0", b"$SlowSeconds = -1.0"))
    w.run()
    assert w.company(w.one)["count"] is None and "TALLY_SLOW" in w.log()
    last = re.search(r"(?m)^last=(.*?)\r?$", (w.dir / "state.txt").read_text(encoding="utf-8"))[1]
    assert 20 * 60 < time.time() - time.mktime(time.strptime(last, "%Y-%m-%d %H:%M:%S")) < 27 * 60
    f.write_bytes(good)
    w.later(31)
    w.run()
    assert w.company(w.one)["count"]["bills"] == 12, w.log()


class Relay:
    """Passes connections on to the server; those whose number is in `lost` are cut without an answer."""
    def __init__(self, port):
        self.to, self.n, self.lost = port, 0, lambda n: False
        self.s = socket.create_server(("127.0.0.1", 0))
        self.port = self.s.getsockname()[1]
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                a, _ = self.s.accept()
            except OSError:
                return
            self.n += 1
            if self.lost(self.n):
                a.recv(100)
                a.close()
                continue
            b = socket.create_connection(("127.0.0.1", self.to))
            for x, y in ((a, b), (b, a)):
                threading.Thread(target=self.copy, args=(x, y), daemon=True).start()

    def copy(self, x, y):
        try:
            while got := x.recv(65536):
                y.sendall(got)
        except OSError:
            pass
        finally:
            for z in (x, y):
                try:
                    z.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass


def test_a_lost_connection_is_tried_again(w):
    relay = Relay(w.port)
    w.url = f"http://127.0.0.1:{relay.port}"
    w.install()
    w.auto(False)
    w.act(w.one, "choose")
    relay.n, relay.lost = 0, lambda n: n in (1, 4, 5)        # one and two cuts after each other
    w.run()
    assert w.company(w.one)["count"]["bills"] == 12, w.log()
    assert "trying again" in w.log()              # not always 3: Windows itself repeats some calls, unseen

    # gone for longer: said in plain words, and the count goes on 5 minutes later
    w.act(w.one, "off")
    w.act(w.one, "choose")
    w.later()
    relay.n, relay.lost = 0, lambda n: n >= 3 and "(line" not in w.log()       # until the connector gives up
    w.run()
    assert w.company(w.one)["count"] is None, w.log()
    assert w.log().count("trying again") >= 3
    assert "connection of the shop computer was lost" in w.c.get("/api/tally/settings", headers=w.a).text
    w.later(31)
    w.run()
    assert w.company(w.one)["count"]["bills"] == 12, w.log()
    relay.s.close()
