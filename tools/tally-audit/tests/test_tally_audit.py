"""Tests of the read-only audit tools, with a made-up Tally and a made-up StockBook database (no real data).
Run: python -m pytest tools/tally-audit/tests   (PWSH=path of PowerShell; on Windows it uses 5.1)"""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import date, datetime
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1]
BACKEND = TOOL.parents[1] / "backend"
sys.path[:0] = [str(TOOL), str(TOOL / "tests"), str(BACKEND)]
import compare  # noqa: E402
import fake_tally as ft  # noqa: E402
import server_audit  # noqa: E402

PS = os.environ.get("PWSH") or shutil.which("powershell") or shutil.which("pwsh")
PS_ARGS = os.environ.get("PWSH_ARGS", "").split()  # "-Version 2" = the old PowerShell of Windows 7
KEY = "SUPERSECRETKEY1234567890abcdef"
need_ps = pytest.mark.skipif(not PS, reason="no PowerShell here")


def ps(*args):
    return subprocess.run([PS, *PS_ARGS, "-NoProfile", "-ExecutionPolicy", "Bypass", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding="utf-8", errors="replace", timeout=100)


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    """A StockBook database made by the app's own code, the way the old uploads would have made it."""
    d = tmp_path_factory.mktemp("sb")
    os.environ.update(STOCKBOOK_DB=str(d / "stockbook.db"), JWT_SECRET="x" * 40)
    import pharmacy, rates, server, tally_import  # noqa: E401
    f = d / "audit.db"
    c = sqlite3.connect(f)
    c.row_factory = sqlite3.Row
    c.executescript(server.SCHEMA)
    for t, cols in (("medicines", ("pack", "mrp")), ("activity", ("undone_at",))):
        for x in cols:
            c.execute("ALTER TABLE %s ADD COLUMN %s TEXT NOT NULL DEFAULT ''" % (t, x))
    c.execute("ALTER TABLE medicines ADD COLUMN default_manual INTEGER NOT NULL DEFAULT 0")
    for x in ("phone", "deals_in"):
        c.execute("ALTER TABLE suppliers ADD COLUMN %s TEXT NOT NULL DEFAULT ''" % x)
    c.create_function("sbkey", 1, server.search_key)
    pharmacy.migrate(c)
    rates.migrate(c)
    shop = ft.shop()
    old = {8: dict(cancelled="No", alter=108), 7: dict(rename="OLDNAME & CO SYRUP"), 15: dict(party="WRONG PARTY", alter=120)}
    for co in (ft.CO1, ft.CO2):
        xml = ""
        for b in shop.bills[co]:
            n = int(b["guid"][-8:], 16)
            if b["kind"] == "return" or n in (12, 14):      # made later / lost
                continue
            b = dict(b, **{k: v for k, v in old.get(n, {}).items() if k != "rename"})
            if co == ft.CO1 and "rename" in old.get(n, {}):
                b["lines"] = [dict(b["lines"][0], item=old[n]["rename"])]
            xml += shop.bill_xml(b, True, False)
        if co == ft.CO1:                                    # deleted in Tally since
            xml += shop.bill_xml(ft.bill(9, "20261110", "ALPHA AGENCY", [ft.line("FREEMOL TAB", "3 Strip", "3 Strip", "100.00/Strip", "300.00")], 108), True, False)
        bills = list(tally_import.parse_purchase_bills(("<ENVELOPE>" + xml + "</ENVELOPE>").encode()))
        server._add_stock_items(c, [(i["name"], "") for i in shop.items[co] if "ONLYTALLY" not in i["name"]])
        server._record_tally_bills(c, bills, server._new_tally_result(), set())
        pharmacy.note_company(c, co, max(b.date for b in bills))
        c.execute("INSERT INTO settings VALUES (?, ?)", ("tally_push_alter_id:" + co, "200"))
    c.executemany("INSERT INTO settings VALUES (?, ?)", [
        ("tally_push_key", KEY), ("smtp_password", KEY), ("tally_last_run", "2026-12-13T09:51:32+00:00"), ("tally_last_ok", "1"),
        ("tally_last_status", "OK: 0 new items, 1 new bills - " + ft.CO1), ("tally_agent_seen", "2026-12-27T17:07:00+00:00"),
        ("tally_agent_version", "3"), ("tally_agent_auto", "0")])
    c.execute("INSERT INTO activity (at, user_name, action) VALUES ('2026-12-13T10:00:00+00:00', 'PRIVATEUSER', 'Automatic Tally sync: off')")
    c.execute("INSERT INTO users VALUES ('u', 'PRIVATEUSER', 'n', 'admin', 'HASHHASH', '')")
    c.commit()
    c.close()
    return f


def read_server(db):
    return subprocess.run([sys.executable, "-I", "-B", str(TOOL / "server_read.py"), str(db)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


# ---------- Step 1: the server ----------
def test_server_part_reads_everything_and_changes_nothing(db):
    before = db.read_bytes()
    r = read_server(db)
    recs, problem = server_audit.check(r.stdout)
    assert problem == "" and r.returncode == 0, r.stderr
    assert db.read_bytes() == before
    end = [x for x in recs if x["k"] == "end"][0]
    assert end["changes"] == 0 and end["counts"]["line"] > 10 and end["counts"]["medicine"] > 5
    for private in (KEY, "PRIVATEUSER", "HASHHASH", "smtp"):
        assert private not in r.stdout


def test_server_database_cannot_be_written(db):
    ns = {"__name__": "x"}
    src = (TOOL / "server_read.py").read_text().rsplit("\nmain()", 1)[0]
    exec(compile(src, "server_read", "exec"), ns)
    c = ns["connect"](str(db))
    for sql in ("INSERT INTO settings VALUES ('a', 'b')", "UPDATE medicines SET name = 'x'", "DELETE FROM tally_bills", "DROP TABLE logs",
                "CREATE TABLE x (a)", "PRAGMA query_only = OFF", "PRAGMA journal_mode = DELETE", "ATTACH '/tmp/x.db' AS y", "VACUUM"):
        with pytest.raises(sqlite3.DatabaseError):
            c.execute(sql)


def test_a_cut_off_answer_is_refused(db):
    text = read_server(db).stdout
    assert server_audit.check(text[: len(text) // 2])[1]
    lines = text.splitlines()
    lines.pop(next(i for i, l in enumerate(lines) if '"k":"line"' in l))
    assert "did not arrive" in server_audit.check("\n".join(lines))[1]


def test_command_fits_windows():
    assert len(server_audit.remote()) < 28000  # Windows allows 32,767 letters in one command


# ---------- The same reading rules as the app ----------
def test_same_rules_as_the_app(db):
    import rates, server, tally_import  # noqa: E401
    for t in ("10 Strip", " 1,250.50/Box", "", "-4 Nos", "2 Box = 20 Strip", "10 Box 5 Strip", "abc"):
        assert compare.number(t) == tally_import.tally_number(t) and compare.unit_of(t) == tally_import.tally_unit(t)
    for t in ("1-Mar-2027", "Mar-2027", "31/03/27", "20270331", "", "x", "13-13-13", "Feb-28"):
        assert compare.expiry_of(t) == tally_import.tally_expiry(t)
    for t in ("ARIP-MT 2 (TAB)", "XYZ 2.5", "##DOLO 650"):
        assert compare.app_key(t) == server.search_key(t) and compare.clean_name(t) == tally_import.clean_med_name(t)
    for a, b in (("Ved Prakash & Sons (NEW)", "Ved Prakash and Sons"), ("NGEE PHARMA", "N Gee Pharma"), ("A", "B")):
        assert compare.names_match(a, b) == server._supplier_name_matches(a, b)


def test_strengths_stay_apart():
    k = compare.tidy_safe_key
    assert k("XYZ 2.5") != k("XYZ 25") and k("A 5/25") != k("A 52/5") and k("A .5") == k("A 0.5")
    assert k("DOLO 650-15") == k("DOLO 650 15") and k("N. GEE 5.") == k("N GEE 5")


# ---------- Step 2: Tally ----------
def run_tally(tmp_path, fake, encoding="utf-8", connector=None, extra=()):
    s = ft.serve(fake, encoding)
    out = tmp_path / "results"
    args = ["-File", str(TOOL / "tally-audit.ps1"), "-Port", str(s.server_address[1]), "-OutDir", str(out), "-PauseSeconds", "0", "-NoWait", *extra]
    if connector:
        args += ["-ConnectorDir", str(connector)]
    r = ps(*args)
    s.shutdown()
    files = list(out.glob("PRIVATE-tally-data-*.jsonl"))
    return r, (compare.load(files[0]) if files else None), files and files[0].read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def connector(tmp_path_factory):
    d = tmp_path_factory.mktemp("conn")
    (d / "upload-to-stockbook.ps1").write_text('$x = @{ version = "3" }\r\n')
    (d / "upload-settings.txt").write_text("server=https://shop.example.org\nkey=%s\nyears=10\n" % KEY)
    (d / "last-sync-time.txt").write_text("2026-12-13 15:20:00\n")
    (d / "upload-log.txt").write_text("2026-12-13 14:50  OK: 0 new items, 0 new bills - %s\n2026-12-13 15:21  OK: 0 new items, 1 new bills - %s\n" % (ft.CO1, ft.CO1))
    return d


@need_ps
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_tally_part(tmp_path, connector, encoding):
    fake = ft.shop()
    before = {f.name: f.read_bytes() for f in connector.iterdir()}
    r, d, raw = run_tally(tmp_path, fake, encoding, connector)
    assert r.returncode == 0, r.stdout
    assert all(s["ok"] for s in d["section"]), r.stdout
    assert len(d["tally_company"]) == 2 and len(d["item"]) == 11 and len(d["bill"]) == 16 and len(d["return"]) == 1
    assert [c["complete"] for c in d["bills_check"]] == [True, True]
    assert d["item"][5]["name"] == "NEWNAME & CO SYRUP"
    b = [x for x in d["bill"] if x["no"] == "B1" and x["co"] == 1][0]
    assert b["charges"] == {"party": 1120, "tax": -120} and b["lines"][0]["actual"] == "11 Strip"
    assert "UDF_PACKING.LIST" in d["fields"][0]["names"]
    assert [x for x in d["batches"] if x["item"] == "BATCHMOL"][0]["rows"][0]["batch"] == "OLD1"
    c = d["connector"][0]
    assert c["version"] == "3" and c["key_saved_as_plain_text"] is True and c["server_https"] is True
    # Nothing private that is not needed is in the file, and the connector was not touched
    for x in (KEY, "PRIVATEBANK", "SECRETCUSTOMER", "SECRETVALUE", "shop.example.org"):
        assert x not in raw and x not in r.stdout
    assert {f.name: f.read_bytes() for f in connector.iterdir()} == before
    for q in fake.asked:
        assert q.count("<TALLYREQUEST>Export</TALLYREQUEST>") == 1 and "Day Book" not in q and "IsSales" not in q
        assert not re.search(r"import|tallymessage|requestdata|action=|<TYPE>Ledger", q, re.I)


@need_ps
def test_tally_part_with_an_older_or_difficult_tally(tmp_path):
    fake = ft.shop()
    fake.refuse = ["MRPDetails", "IsDeleted", "LedgerEntries", "Batches", "*", "AltVchId"]
    fake.ignore_dates = True
    r, d, _ = run_tally(tmp_path, fake)
    assert r.returncode == 0, r.stdout
    assert {s["name"] for s in d["section"] if not s["ok"]} == {"batch stock (sample)", "field names"}
    assert len(d["bill"]) == 16 and d["bills_check"][0]["complete"] is True and d["bill"][0]["charges"] == {}


@need_ps
@pytest.mark.parametrize("slow", ["8", "0"])
def test_work_in_tally_meanwhile_does_not_spoil_it(tmp_path, slow):
    """New, changed and deleted bills while reading: the end result is Tally as it is at the end."""
    fake = ft.shop()
    b = fake.bills[ft.CO1]

    def work():
        b[0].update(alter=900, lines=[ft.line("FREEMOL TAB", "3 Strip", "3 Strip", "100.00/Strip", "300.00")])
        del b[1]
        b.append(ft.bill(50, "20261221", "BETA AGENCY", [ft.line("NEGMOL", "2 Strip", "2 Strip", "9.00/Strip", "18.00")], 901))
    fake.after_heads = [work]
    r, d, _ = run_tally(tmp_path, fake, extra=("-SlowSeconds", slow))
    assert r.returncode == 0, r.stdout
    got = {x["no"]: x for x in d["bill"] if x["co"] == 1}
    assert d["bills_check"][0]["complete"] is True and d["bills_check"][0]["changed_during"] == (2 if slow == "8" else 0)  # with 0 all bills are first read after the change
    assert "B2" not in got and "B50" in got and got["B1"]["lines"][0]["actual"] == "3 Strip" and len(d["bill"]) == len(d["head"]) == 16
    # part 1 asks for one day first, never for more than a month, and nothing heavy comes before part 2
    names = [re.search(r"<ID>StockbookAudit(\w+)", q)[1] for q in fake.asked]
    part1 = fake.asked[:names.index("VoucherTypes")]
    spans = [[datetime.strptime(x, "%Y%m%d") for x in re.findall(r"<SV(?:FROM|TO)DATE>(\d+)", q)] for q in part1[1:]]
    assert set(names[1:len(part1)]) == {"PurchaseLines"} and spans[0][0] == spans[0][1]
    assert max((b - a).days for a, b in spans) <= 30
    assert (len(part1) == 3) == (slow == "0")
    assert ("left for the second part" in r.stdout) == (slow == "0")


@need_ps
def test_part_two_needs_the_word_go(tmp_path):
    """The same wait with typed answers played back (PowerShell 2.0 can't take them from a pipe, only from its window)."""
    fake = ft.shop()
    s = ft.serve(fake)
    t = tmp_path / "t.ps1"
    t.write_text("""$global:said = New-Object System.Collections.ArrayList
function Read-Host($q) { $null = $global:said.Add($script:Requests); return @('', 'no', ' GO ')[$global:said.Count - 1] }
. '%s' -Port %d -OutDir '%s' -PauseSeconds 0
$code = [int](@(Main)[-1])
Write-Output ("asked {0} code {1} at-wait {2} in-all {3}" -f $global:said.Count, $code, (($global:said | Sort-Object -Unique) -join "/"), $script:Requests)
""" % (TOOL / "tally-audit.ps1", s.server_address[1], tmp_path))
    r = ps("-File", str(t))
    s.shutdown()
    m = re.search(r"asked 3 code 0 at-wait (\d+) in-all (\d+)", r.stdout)   # one number: nothing was asked of Tally while it waited
    assert m and int(m[2]) > int(m[1]), r.stdout


@pytest.mark.skipif(not PS or PS_ARGS[-1:] == ["2.0"], reason="PowerShell 2.0 can't read typed answers from a pipe")
def test_part_two_waits_for_the_owner(tmp_path):
    fake = ft.shop()
    s = ft.serve(fake)
    p = subprocess.Popen([PS, *PS_ARGS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(TOOL / "tally-audit.ps1"), "-Port", str(s.server_address[1]),
                          "-OutDir", str(tmp_path), "-PauseSeconds", "0"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    alarm = threading.Timer(60, p.kill)
    alarm.start()
    seen = ""
    while "PART 1 IS DONE" not in seen:
        line = p.stdout.readline()
        assert line, seen
        seen += line
    asked = len(fake.asked)
    p.stdin.write("\nno\n")
    p.stdin.flush()
    time.sleep(2)
    assert len(fake.asked) == asked and not list(tmp_path.glob("*.jsonl"))
    out, _ = p.communicate("go\n", timeout=60)
    alarm.cancel()
    s.shutdown()
    assert p.returncode == 0 and "DONE" in out and len(list(tmp_path.glob("*.jsonl"))) == 1


@need_ps
def test_tally_closed(tmp_path):
    r = ps("-File", str(TOOL / "tally-audit.ps1"), "-Port", "9", "-OutDir", str(tmp_path), "-PauseSeconds", "0")
    assert r.returncode == 2 and "Open Tally Prime" in r.stdout


@need_ps
def test_the_read_only_lock_refuses_everything_else(tmp_path):
    good = ("<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>StockbookAuditX</ID></HEADER>"
            "<BODY><DESC><TDL><TDLMESSAGE><COLLECTION NAME=\"StockbookAuditX\"><TYPE>%s</TYPE><FETCH>Name</FETCH>%s</COLLECTION>%s</TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>")
    sales = good % ("Voucher", "<FILTER>StockbookAuditKind</FILTER>", '<SYSTEM TYPE="Formulae" NAME="StockbookAuditKind">$$IsSales:$VoucherTypeName</SYSTEM>')
    bad = [
        good.replace("Export", "Import") % ("StockItem", "", ""), good % ("Ledger", "", ""), good % ("Voucher", "", ""), sales,
        good % ("StockItem", "", "") + "<ENVELOPE><HEADER><TALLYREQUEST>Import</TALLYREQUEST></HEADER></ENVELOPE>",
        (good % ("StockItem", "", "")).replace("<DESC>", '<DESC><DATA><TALLYMESSAGE><STOCKITEM NAME="A" ACTION="Create"/></TALLYMESSAGE></DATA>'),
        (good % ("StockItem", "", "")).replace("<TYPE>Collection</TYPE>", "<TYPE>Data</TYPE><ID>Day Book</ID>"),
        (good % ("StockItem", "", "")).replace("<BODY>", "<BODY><!-- x -->"), "",
    ]
    for i, q in enumerate(bad):
        (tmp_path / ("bad%d.txt" % i)).write_text(q)
    (tmp_path / "good.txt").write_text(good % ("StockItem", "", ""))
    t = tmp_path / "t.ps1"
    t.write_text("""$tool = '%s'; $dir = '%s'
. $tool
$n = 0
foreach ($f in (Get-ChildItem $dir -Filter "bad*.txt")) { $q = [System.IO.File]::ReadAllText($f.FullName); try { Assert-ReadOnly $q; Write-Output "LET THROUGH: $q" } catch { if ($_.Exception.Message -like 'BLOCKED*') { $n++ } } }
Assert-ReadOnly ([System.IO.File]::ReadAllText("$dir/good.txt"))
Write-Output "blocked $n"
""" % (TOOL / "tally-audit.ps1", tmp_path))
    r = ps("-File", str(t))
    assert "LET THROUGH" not in r.stdout and "blocked %d" % len(bad) in r.stdout, r.stdout


def test_tally_part_has_no_other_address():
    text = (TOOL / "tally-audit.ps1").read_text(encoding="ascii")  # plain letters only: 5.1 reads other files wrongly
    assert re.findall(r"https?://[\w.$]+", text) == ["http://127.0.0.1"]
    for word in ("WebClient", "Invoke-WebRequest", "Invoke-RestMethod", "Set-ScheduledTask", "Register-ScheduledTask", "Remove-Item", "Set-Content", "UploadString"):
        assert word not in text


def test_tally_part_has_nothing_the_old_powershell_lacks():
    code = "\n".join(l.split("#")[0] for l in (TOOL / "tally-audit.ps1").read_text(encoding="ascii").splitlines())
    for word in ("[ordered]", "ConvertTo-Json", "ConvertFrom-Json", "Get-FileHash", "ScheduledTask", "CopyTo", "DtdProcessing", "pscustomobject", " -Raw", "IsNullOrWhiteSpace"):
        assert word not in code, word


@need_ps
def test_own_json_writer(tmp_path):
    t = tmp_path / "t.ps1"
    t.write_text(""". '%s'
$a = @{ s = 'a"b\\c' + [char]9 + [char]233; n = $null; e = @(); one = @('x'); t = $true; f = $false; i = 5; d = 1.25; neg = -0.5; deep = @(, @('p', 'q')); h = @{ z = 1 } }
[System.IO.File]::WriteAllText('%s', (To-Json $a))
""" % (TOOL / "tally-audit.ps1", tmp_path / "o.json"))
    r = ps("-File", str(t))
    assert json.loads((tmp_path / "o.json").read_text(encoding="utf-8")) == {
        "s": 'a"b\\c\t\xe9', "n": None, "e": [], "one": ["x"], "t": True, "f": False, "i": 5, "d": 1.25, "neg": -0.5, "deep": [["p", "q"]], "h": {"z": 1}}, r.stdout


# ---------- The quick test before a new connector ----------
def run_quick(tmp_path, fake, *extra):
    s = ft.serve(fake)
    out = tmp_path / "quick"
    r = ps("-File", str(TOOL / "tally-quick-test.ps1"), "-TallyPort", str(s.server_address[1]), "-ResultDir", str(out), "-NoAsk", *extra)
    s.shutdown()
    files = list(out.glob("SAFE-quick-test-*.txt"))
    return r, files[0].read_text(encoding="utf-8") if files else ""


def one_company():
    f = ft.shop()
    f.companies = f.companies[:1]
    return f


@need_ps
def test_quick_test_measures_and_tells_nothing_private(tmp_path):
    f = one_company()
    r, text = run_quick(tmp_path, f, "-Address", "https://127.0.0.1:9/api/health")
    assert r.returncode == 0, r.stdout
    assert "Only the new bills, quickly : YES" in text and "change number given: yes" in text, text
    assert re.search(r"A\. .* s, 5 came", text) and re.search(r"B\. .* s, 5 came", text) and re.search(r"C\. .* s, 0 came", text), text
    assert re.search(r"D\. .* s, 5 came", text) and re.search(r"Newest medicines : .* s, 5 came", text) and re.search(r"with stock .* s, 10 came", text), text
    assert "Secure connection to Stockbook : NO" in text and "works" not in text, text
    for secret in ("GARG", "AGENCY", "FREEMOL", "100.00", "127.0.0.1", "aaaaaaaa"):
        assert secret not in text, secret
    assert f.asked and all("<TALLYREQUEST>Export</TALLYREQUEST>" in q for q in f.asked)
    assert all("$$IsPurchase" in q for q in f.asked if "<TYPE>Voucher</TYPE>" in q)


@need_ps
def test_quick_test_says_when_tally_ignores_the_change_number(tmp_path):
    f = one_company()
    f.ignore_alter = f.ignore_dates = True
    r, text = run_quick(tmp_path, f)
    assert r.returncode == 0 and "quickly : NO, Tally did not keep to the change number" in text, r.stdout


@need_ps
def test_quick_test_with_two_companies_or_tally_closed(tmp_path):
    f = ft.shop()
    r, text = run_quick(tmp_path, f)
    assert "keep only MEDICOS open" in text and len(f.asked) == 1, r.stdout
    r = ps("-File", str(TOOL / "tally-quick-test.ps1"), "-TallyPort", "9", "-ResultDir", str(tmp_path / "x"), "-NoAsk")
    assert r.returncode == 1 and "Open Tally Prime with MEDICOS" in r.stdout, r.stdout


@need_ps
def test_quick_test_needs_the_word_go(tmp_path):
    f = one_company()
    s = ft.serve(f)
    t = tmp_path / "t.ps1"
    t.write_text("""$global:said = 0
function Read-Host($q) { $global:said++; if ($global:said -eq %s) { return ' GO ' }; return 'no' }
. '%s' -TallyPort %d -ResultDir '%s'
$code = [int](@(Quick-Main)[-1])
Write-Output ("asked {0} code {1} requests {2}" -f $global:said, $code, $script:Requests)
""" % ("%s", TOOL / "tally-quick-test.ps1", s.server_address[1], tmp_path / "x"))
    body = t.read_text()
    t.write_text(body % 99)
    r = ps("-File", str(t))
    assert "asked 20 code 3 requests 0" in r.stdout and not f.asked, r.stdout
    t.write_text(body % 3)
    r = ps("-File", str(t))
    s.shutdown()
    assert "asked 3 code 0" in r.stdout and f.asked, r.stdout


@pytest.mark.skipif(not PS or not os.environ.get("TRY_HTTPS"), reason="needs the internet (GitHub Actions)")
def test_secure_connection_is_recognised(tmp_path):
    r, text = run_quick(tmp_path, one_company(), "-Address", os.environ["TRY_HTTPS"])
    print(text)
    assert "PowerShell, TLS 1.2 : works" in text and "Windows, TLS 1.2 : works" in text and "Connection to Stockbook : YES".lower() in text.lower(), r.stdout


def test_quick_test_is_plain_and_fits_the_old_powershell():
    text = (TOOL / "tally-quick-test.ps1").read_text(encoding="ascii")
    assert re.findall(r"https?://[\w.$]+", text) == []  # the repository is public: the address is only in server-address.txt
    for word in ("[ordered]", "ConvertTo-Json", "ConvertFrom-Json", "CopyTo", "pscustomobject", " -Raw", "IsNullOrWhiteSpace", "Invoke-WebRequest",
                 "Invoke-RestMethod", "CertificateValidationCallback", "-Method POST", "Remove-Item", "Import</"):
        assert word not in text, word
    assert not (TOOL / "server-address.txt").exists()


# ---------- Step 3: comparing ----------
@pytest.fixture(scope="module")
def result(db, connector, tmp_path_factory):
    if not PS:
        pytest.skip("no PowerShell here")
    d = tmp_path_factory.mktemp("cmp")
    r, _, _ = run_tally(d, ft.shop(), connector=connector)
    assert r.returncode == 0, r.stdout
    (d / "results" / "PRIVATE-stockbook-data-2026-12-28-2200.jsonl").write_text(read_server(db).stdout)
    assert compare.main(d / "results") == 0
    safe = next((d / "results").glob("SAFE-*.txt")).read_text(encoding="utf-8")
    rows = next((d / "results").glob("PRIVATE-details-*.csv")).read_text(encoding="utf-8-sig")
    return safe, rows


def count(safe, code):
    m = re.search(r"\[([A-Z, ]+)\] %s: (\d+)" % re.escape(code), safe)
    return (m[1], int(m[2])) if m else None


def test_every_planted_difference_is_found(result):
    safe, rows = result
    print(safe)
    want = {
        "med-not-in-stockbook": ("CONFIRMED", 1), "med-mixed-up": ("CONFIRMED", 1), "bill-cancelled-but-kept": ("CONFIRMED", 1),
        "bill-missing": ("CONFIRMED", 1), "bill-left-out-by-rule": ("CONFIRMED", 1), "bill-waiting": ("CONFIRMED", 1),
        "bill-changed-later": ("CONFIRMED", 1), "bill-gone-from-tally": ("SUSPECTED", 1), "bill-company-not-read": ("UNCHECKED", 0),
        "item-renamed": ("CONFIRMED", 1), "item-renamed-split": ("CONFIRMED", 1), "cheapest-wrong": ("CONFIRMED", 1),
        "stock-empty": ("CONFIRMED", 1), "expiry-guess-wrong": ("CONFIRMED", 1), "return-not-used": ("CONFIRMED", 1),
        "line-differs: qty": ("CHECKED, NONE", 0), "line-differs: party": ("CHECKED, NONE", 0), "line-saved-twice": ("CHECKED, NONE", 0),
    }
    assert {k: count(safe, k) for k in want} == want
    # 10+1, 10+10, 20% discount, rate per strip on a bill in boxes
    assert count(safe, "cost-wrong") == ("CONFIRMED", 4)
    assert "90.9091" in rows and "50.0" in rows and "80.0" in rows and "rate is for another unit" in rows
    assert "[CONFIRMED] ROOT CAUSE: automatic sync is OFF" in safe


def test_the_safe_report_is_safe(result):
    safe, rows = result
    for x in ("GARG", "AGENCY", "FREEMOL", "XYZ", "PRIVATEUSER", KEY, "shop.example.org", "aaaaaaaa-1111", "90.9091"):
        assert x not in safe, x
    assert "FREEMOL TAB" in rows


def test_an_incomplete_list_is_no_evidence_of_deletion(db, tmp_path):
    if not PS:
        pytest.skip("no PowerShell here")
    r, d, _ = run_tally(tmp_path, ft.shop())
    sb = compare.defaultdict(list)
    for l in read_server(db).stdout.splitlines():
        x = json.loads(l)
        sb[x["k"]].append(x)
    d["bills_check"][0]["complete"] = False
    safe = compare.Audit(sb, d, date(2026, 12, 28)).run().safe_text()
    assert count(safe, "bill-gone-from-tally") == ("CHECKED, NONE", 0) and count(safe, "bill-company-not-read") == ("UNCHECKED", 1)


def test_a_period_tally_did_not_list_is_no_evidence_of_deletion(db, tmp_path):
    """Tally may list only the period on its screen and still look complete."""
    if not PS:
        pytest.skip("no PowerShell here")
    _, d, _ = run_tally(tmp_path, ft.shop())
    sb = compare.defaultdict(list)
    for l in read_server(db).stdout.splitlines():
        x = json.loads(l)
        sb[x["k"]].append(x)
    day = {l["bill_key"]: l["date"] for l in sb["line"]}
    gone = [g for g in day if g not in {h["guid"] for h in d["head"]} and g.startswith(ft.G1)]
    assert len(gone) == 1
    for k in ("head", "bill"):
        d[k] = [h for h in d[k] if compare.iso(h["date"]) > day[gone[0]]]
    safe = compare.Audit(sb, d, date(2026, 12, 28)).run().safe_text()
    assert count(safe, "bill-gone-from-tally") == ("CHECKED, NONE", 0) and count(safe, "bill-outside-the-dates-read")[1] >= 1


def test_the_same_bills_under_other_ids_are_paired(db, tmp_path):
    """A company copied or rebuilt in Tally: every bill has another ID, the contents are the same. And the sync is off."""
    if not PS:
        pytest.skip("no PowerShell here")
    _, d, _ = run_tally(tmp_path, ft.shop())
    sb = compare.defaultdict(list)
    for l in read_server(db).stdout.splitlines():
        x = json.loads(l)
        sb[x["k"]].append(x)
    for k in ("head", "bill"):
        for h in d[k]:
            h["guid"] = h["guid"][:37] + "%08x" % (int(h["guid"][37:], 16) + 5000)
    a = compare.Audit(sb, d, date(2026, 12, 28)).run()
    safe = a.safe_text()
    print(safe)
    paired = count(safe, "bill-id-changed")
    assert paired[0] == "CONFIRMED" and paired[1] >= 8 and "the same ID in this Tally 0" in safe
    assert count(safe, "line-differs: qty") == ("CHECKED, NONE", 0)
    assert "[CONFIRMED] ROOT CAUSE: automatic sync is OFF" in safe   # the connector's folder was not found here
    for x in ("GARG", "AGENCY", "FREEMOL"):
        assert x not in safe


def test_a_shop_of_real_size_takes_seconds():
    """20,000 items, 16,000 medicines, 800 bills with 15 lines each."""
    sb, ta = compare.defaultdict(list), compare.defaultdict(list)
    sb["meta"], ta["meta"] = [{"now": "2026-12-31T10:00:00+00:00"}], [{"started": "2027-01-01T10:00:00+05:30"}]
    ta["end"] = [{"ended": "2027-01-01T10:30:00+05:30"}]
    ta["tally_company"] = [dict(co=1, name="BIG SHOP", books="20260401")]
    ta["bills_check"] = [dict(co=1, listed=800, read=800, complete=True)]
    ta["item"] = [dict(co=1, name="MED %d TAB" % i, guid="g%d" % i, closing="5 Strip") for i in range(20000)]
    sb["medicine"] = [dict(id=i, name="MED %d TAB" % (i + 8000), in_tally=1) for i in range(16000)]
    for n in range(800):
        g, day = "%s-%08x" % (ft.G1, n), "202605%02d" % (n % 28 + 1)
        names = ["MED %d TAB" % ((n * 15 + j) % 20000) for j in range(15)]
        ta["head"].append(dict(co=1, guid=g, date=day, type="Purchase", alter=str(n), cancelled="No", optional="No"))
        ta["bill"].append(dict(ta["head"][-1], no="B%d" % n, party="ALPHA", both=False, charges={}, lines=[
            dict(item=x, actual="5 Strip", billed="5 Strip", rate="10/Strip", discount="", amount="-50", mrp="", batches=[]) for x in names]))
        key = "%s-%08x" % (ft.G1, n + 5000)
        sb["bill"].append(dict(key=key, imported_at="2026-12-13"))
        sb["line"] += [dict(bill_key=key, line=j, date=compare.iso(day), party="ALPHA", item=x, item_key=compare.app_key(x), batch="", expiry="", qty=5, free_qty=0, unit="Strip", rate=10, amount=50)
                       for j, x in enumerate(names)]
    t = time.time()
    safe = compare.Audit(sb, ta, date(2027, 1, 1)).run().safe_text()
    assert time.time() - t < 30
    assert count(safe, "bill-id-changed") == ("CONFIRMED", 800)


def test_excel_does_not_run_a_name():
    assert compare.cell("=1+1") == "'=1+1" and compare.cell("-4") == "-4" and compare.cell("@x") == "'@x"
