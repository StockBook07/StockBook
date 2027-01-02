"""Only the chosen Tally companies come in: counted first, saved after a yes, and never mixed with older bills."""
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins  # noqa: E402
from test_tally_rate_status import TODAY, entry, key_of, voucher  # noqa: E402

ONE, TWO = {"name": "ALPHA", "guid": "id-a"}, {"name": "ALPHA BETA", "guid": "id-b"}


def bill(guid, party="RAM", item="DOLO", rate=10, day=TODAY):
    return voucher(guid, party, entry(item, "1 Strip", "1 Strip", f"{rate}.00/Strip", rate), day=day)


def stock(*names):
    return "".join(f'<STOCKITEM NAME="{n}"><CLOSINGBALANCE> 7 Strip</CLOSINGBALANCE></STOCKITEM>' for n in names)


class Shop:
    def __init__(self, c, path):
        self.c, self.path = c, path
        self.a, self.e, _ = logins(c)
        self.k = key_of(c, self.a)

    def push(self, co, *parts, guid=None):
        head = dict(self.k)
        if co:
            head.update({"X-Stockbook-Company": co["name"], "X-Stockbook-Company-Id": co["guid"] if guid is None else guid})
        return self.c.post("/api/tally/push", content=("<ENVELOPE>" + "".join(parts) + "</ENVELOPE>").encode(), headers=head)

    def ev(self, event, **more):
        return self.c.post("/api/tally/agent", json={"event": event, "protocol": 6, **more}, headers=self.k).json()

    def act(self, co, action):
        return self.c.put("/api/tally/companies", json={"name": co["name"], "action": action}, headers=self.a)

    def company(self, co):
        return next(x for x in self.c.get("/api/tally/companies", headers=self.a).json()["companies"] if x["name"] == co["name"])

    def on(self, co):
        self.ev("check", open=[co])
        assert self.act(co, "choose").status_code == 200
        self.ev("done", counted=[co["name"]])
        assert self.act(co, "approve").status_code == 200

    def rate(self, name="DOLO"):
        return [(x["supplier"], x["rate"]) for x in self.c.get("/api/rates", params={"name": name}, headers=self.a).json()["rates"]]

    def q(self, sql, *v):
        db = sqlite3.connect(str(self.path / "stockbook.db"))
        try:
            return db.execute(sql, v).fetchall()
        finally:
            db.close()

    def health(self):
        return self.c.get("/api/tally/health", headers=self.a).json()["health"]


@pytest.fixture
def s(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        yield Shop(c, tmp_path)


SAVED = ("medicines", "suppliers", "tally_bills", "purchase_lines", "stock_levels", "medicine_suppliers", "tally_companies")


def saved(s):
    return {t: s.q(f"SELECT COUNT(*) FROM {t}")[0][0] for t in SAVED}


def test_a_shop_that_chose_nothing_works_as_before(s):
    assert s.push(None, bill("g1")).status_code == 200
    assert s.ev("check", open=[ONE])["request"] is None  # only listed: still no lock
    assert "companies" not in s.ev("check", open=[ONE])
    assert s.push(ONE, bill("g2", "SHYAM")).status_code == 200 and s.push(None, bill("g3")).status_code == 200
    assert sorted(s.rate()) == [("RAM", 10), ("SHYAM", 10)]


def test_first_it_only_counts(s):
    s.push(None, bill("g0", "RAM", "DOLO"))
    s.ev("check", open=[ONE, TWO])
    assert [x["state"] for x in s.c.get("/api/tally/companies", headers=s.a).json()["companies"]] == ["seen", "seen"]
    assert s.act(ONE, "approve").status_code == 409  # not counted yet
    s.act(ONE, "choose")
    before = saved(s)
    work = s.ev("check", open=[ONE, TWO])
    assert work["request"] == "new" and work["companies"] == [{**ONE, "mode": "count"}]
    for _ in range(2):  # the same part sent twice is counted once
        r = s.push(ONE, stock("DOLO", "CROCIN"), bill("g1", "RAM", "DOLO", day="20260401"), bill("g2", "NEW PARTY", "AZEE"))
        assert r.status_code == 200 and r.json()["counted_only"]
    assert saved(s) == before
    assert s.company(ONE)["count"] is None  # not finished
    assert s.act(ONE, "approve").status_code == 409
    s.ev("done", counted=["ALPHA"])
    n = s.company(ONE)["count"]
    assert (n["bills"], n["medicines"], n["medicines_new"], n["suppliers"], n["suppliers_new"]) == (2, 3, 2, 2, 1)
    assert n["first_bill"] == "2026-04-01" and n["last_bill"].replace("-", "") == TODAY
    assert saved(s) == before and s.q("SELECT COUNT(*) FROM settings WHERE key = 'tally_last_good' AND value != ''") == [(1,)]
    assert s.ev("check", open=[ONE])["companies"] == []  # counted: nothing to do until the yes


def test_after_the_yes_it_is_saved_once_and_old_bills_stay_apart(s):
    s.push(None, bill("old1", "OLD PARTY", "DOLO", 5), stock("DOLO"))
    s.on(ONE)
    assert s.ev("check", open=[ONE])["companies"] == [{**ONE, "mode": "on"}]
    assert s.rate() == []  # the old bill is not used any more, not even before the first new one
    for _ in range(3):
        assert s.push(ONE, bill("g1", "RAM", "DOLO", 9), stock("DOLO")).status_code == 200
    assert s.q("SELECT key, company FROM tally_bills ORDER BY key") == [("g1", "ALPHA"), ("old1", "")]
    assert s.q("SELECT bills FROM medicine_suppliers ms JOIN suppliers s ON s.id = ms.supplier_id WHERE s.name = 'RAM'") == [(1,)]
    assert s.rate() == [("RAM", 9)]
    got = s.c.get("/api/tally/companies", headers=s.a).json()
    assert got["old_bills"] == 1 and got["companies"][0]["bills"] == 1
    s.act(ONE, "off")
    assert s.rate() == [("RAM", 9)]  # what was saved stays
    assert s.push(ONE, bill("g5")).status_code == 409
    assert s.act(ONE, "choose").json()["companies"][0]["state"] == "on"  # approved before: no new count


@pytest.mark.parametrize("co, guid", [(TWO, None), (ONE, "another-id"), (ONE, ""), (None, None), ({"name": "", "guid": ""}, "id-a")])
def test_a_wrong_company_saves_nothing_and_says_so(s, co, guid):
    s.on(ONE)
    s.ev("check", open=[ONE, TWO])
    s.push(ONE, bill("g1"))
    s.ev("done", read=["ALPHA"])
    assert s.health()["ok"]
    before = saved(s)
    assert s.push(co, bill("g9", "WRONG", "WRONG MED"), stock("WRONG2"), guid=guid).status_code == 409
    assert saved(s) == before
    assert s.health()["code"] == "refused" and "Nothing was saved" in s.health()["text"]
    s.ev("done", read=["ALPHA"])
    assert s.health()["ok"]


def test_two_companies_side_by_side(s):
    s.on(ONE)
    s.on(TWO)
    s.push(ONE, bill("same", "RAM", "DOLO", 10))
    s.push(TWO, bill("same", "SHYAM", "DOLO", 8))  # a copied Tally company: another bill under the same ID
    s.push(TWO, bill("same", "SHYAM", "DOLO", 8))
    assert s.q("SELECT key, company FROM tally_bills ORDER BY key") == [("same", "ALPHA"), ("same@ALPHA BETA", "ALPHA BETA")]
    assert s.rate() == [("SHYAM", 8), ("RAM", 10)]
    s.ev("done", read=["ALPHA"], alters={"ALPHA": 50, "ALPHA BETA": 60, "OTHER": 70})
    assert "ALPHA BETA was not read" in s.health()["text"]
    state = lambda co: s.c.get("/api/tally/push-state", params={"company": co["name"], "guid": co["guid"]}, headers=s.k)  # noqa: E731
    assert state(ONE).json() == {"max_alter_id": 50} and state(TWO).json() == {"max_alter_id": 60}
    assert state({"name": "OTHER", "guid": "x"}).status_code == 409


def test_an_old_bill_of_the_chosen_company_is_recognised(s):
    s.push(None, bill("g1", "RAM", "DOLO", 9), bill("g2", "RAM", "DOLO", 9))
    s.on(ONE)
    s.push(ONE, bill("g1", "RAM", "DOLO", 9), bill("g2", "SOMEONE ELSE", "DOLO", 7))
    assert s.q("SELECT key, company FROM tally_bills ORDER BY key") == [("g1", "ALPHA"), ("g2", ""), ("g2@ALPHA", "ALPHA")]
    assert s.q("SELECT bills FROM medicine_suppliers ms JOIN suppliers s ON s.id = ms.supplier_id WHERE s.name = 'RAM'") == [(2,)]


def test_read_from_the_first_bill_after_the_yes(s):
    s.ev("done", alters={"ALPHA": 900}, text="OK: 0 new items, 0 new bills - ALPHA")
    s.on(ONE)
    get = lambda: s.c.get("/api/tally/push-state", params={"company": "ALPHA", "guid": "id-a", "single": True}, headers=s.k).json()["max_alter_id"]  # noqa: E731
    assert get() == 0
    s.push(ONE, bill("g1"))
    assert get() == 5


def test_an_older_connector_gets_no_work_and_disturbs_nothing(s):
    s.ev("check", open=[ONE])
    s.act(ONE, "choose")
    old = lambda e, **m: s.c.post("/api/tally/agent", json={"event": e, **m}, headers=s.k).json()  # noqa: E731
    was = s.q("SELECT key, value FROM settings ORDER BY key")
    for e in ("check", "start", "progress", "done", "error", "tally"):
        r = old(e, text="OK: 0 new items, 5 new bills - X", alters={"ALPHA": 5}, companies=["X"])
        assert r["request"] is None and r["auto"] is False and r["stop"] is True
    assert s.q("SELECT key, value FROM settings ORDER BY key") == was
    assert s.ev("check", open=[ONE])["request"] == "new"  # still there for the new one


def test_other_ways_in_are_shut_too(s):
    s.on(ONE)
    before = saved(s)
    assert s.c.post("/api/medicines/import/tally", headers=s.a, files={"file": ("x.xml", b"<ENVELOPE>" + bill("g9").encode() + b"</ENVELOPE>")}).status_code == 409
    assert s.c.post("/api/tally/sync", params={"wait": True}, headers=s.a).status_code == 409
    assert saved(s) == before


def test_only_admins_choose_and_only_what_was_seen(s):
    assert s.c.get("/api/tally/companies", headers=s.e).status_code == 403
    assert s.c.put("/api/tally/companies", json={"name": "ALPHA", "action": "choose"}, headers=s.e).status_code == 403
    assert s.act(ONE, "choose").status_code == 404
    s.ev("check", open=[ONE, {"name": "NO ID"}, "junk", {"name": "", "guid": "x"}])
    assert [x["name"] for x in s.c.get("/api/tally/companies", headers=s.a).json()["companies"]] == ["ALPHA"]
    assert s.act(ONE, "nonsense").status_code == 400


def test_a_backup_comes_first(s, monkeypatch):
    server = sys.modules["server"]
    s.ev("check", open=[ONE])
    s.act(ONE, "choose")
    s.ev("done", counted=["ALPHA"])
    made = []
    real = server._backup_shop
    monkeypatch.setattr(server, "_backup_shop", lambda: (_ for _ in ()).throw(OSError("disk full")))
    assert s.act(ONE, "approve").status_code == 503 and s.company(ONE)["state"] == "count"
    monkeypatch.setattr(server, "_backup_shop", lambda: made.append(real()))
    assert s.act(ONE, "approve").status_code == 200 and made and s.company(ONE)["state"] == "on"


def test_a_shop_whose_database_was_not_updated_keeps_working(s):
    db = sqlite3.connect(str(s.path / "stockbook.db"))
    db.execute("DROP TABLE tally_choice")
    db.commit()
    db.close()
    assert s.push(None, bill("g1")).status_code == 200 and s.rate() == [("RAM", 10)]
    assert s.ev("check", open=[ONE])["ok"] and s.c.get("/api/tally/companies", headers=s.a).json()["companies"] == []


def test_expiry_and_stock_leave_the_old_company_out(s):
    from datetime import date, timedelta
    soon = (date.today() + timedelta(days=20)).strftime("%d-%b-%Y")
    dated = lambda g, p: bill(g, p).replace("</BATCHNAME>", f"</BATCHNAME><EXPIRYPERIOD>{soon}</EXPIRYPERIOD>")  # noqa: E731
    s.push({"name": "OLD CO", "guid": ""}, dated("old", "OLD PARTY"), stock("DOLO"))
    parties = lambda: [x["party"] for x in s.c.get("/api/expiry", headers=s.a).json()["items"]]  # noqa: E731
    assert parties() == ["OLD PARTY"]
    s.on(ONE)
    assert parties() == [] and s.c.get("/api/expiry", headers=s.a).json()["have_stock"] is False
    s.push(ONE, dated("new", "RAM"), stock("DOLO"))
    assert parties() == ["RAM"]


def new_ones(s):
    return {x["party"]: x for x in s.c.get("/api/tally/new-suppliers", headers=s.a).json()}


def decide(s, **p):
    return s.c.post("/api/tally/new-suppliers", json=p, headers=s.a)


def test_new_suppliers_are_sorted_out_before_the_sync(s):
    for name in ("KIRAN MEDICINE TRADERS", "GUPTA PHARMA"):
        s.c.post("/api/suppliers", json={"name": name}, headers=s.a)
    ids = {x["name"]: x["id"] for x in s.c.get("/api/suppliers", headers=s.a).json()}
    s.ev("check", open=[ONE])
    s.act(ONE, "choose")
    s.push(ONE, bill("g1", "GUPTA PHARMA"), bill("g2", "KIRAN MEDICINES TRADERS"), bill("g3", "ZED LTD"), bill("g4", "GUPTA PHARMACY"), bill("g5", "YAK"))
    s.ev("done", counted=["ALPHA"])
    assert s.company(ONE)["count"]["suppliers"] == 5 and s.company(ONE)["count"]["suppliers_new"] == 4
    new = new_ones(s)
    assert {p: x["like"] for p, x in new.items()} == {"KIRAN MEDICINES TRADERS": ids["KIRAN MEDICINE TRADERS"],
                                                      "GUPTA PHARMACY": ids["GUPTA PHARMA"], "ZED LTD": "", "YAK": ""}
    assert s.c.get("/api/tally/new-suppliers", headers=s.e).status_code == 403
    assert s.c.post("/api/tally/new-suppliers", json={"action": "save", "party": "YAK", "name": "YAK"}, headers=s.e).status_code == 403
    assert decide(s, action="save", party="NOT LISTED", name="X").status_code == 404
    assert decide(s, action="save", party="ZED LTD", name="Gupta Pharma").status_code == 400
    assert decide(s, action="merge", party="ZED LTD", into_id=ids["GUPTA PHARMA"]).status_code == 200
    assert "ZED LTD" in {x["party"] for x in decide(s, action="undo", party="ZED LTD").json()}
    assert decide(s, action="merge", party="KIRAN MEDICINES TRADERS", into_id=ids["KIRAN MEDICINE TRADERS"]).status_code == 200
    assert decide(s, action="save", party="ZED LTD", name="Zed Limited").status_code == 200
    assert decide(s, action="save", party="ZED LTD", name="Zed Limited").status_code == 409
    assert set(new_ones(s)) == {"GUPTA PHARMACY", "YAK"} and s.company(ONE)["count"]["suppliers_new"] == 2

    s.act(ONE, "approve")
    s.push(ONE, bill("g2", "KIRAN MEDICINES TRADERS"), bill("g3", "ZED LTD", "AZEE"), bill("g4", "GUPTA PHARMACY"), bill("g5", "YAK"))
    have = {n for n, in s.q("SELECT name FROM suppliers")}
    assert have >= {"KIRAN MEDICINE TRADERS", "Zed Limited", "GUPTA PHARMACY", "YAK"} and not have & {"KIRAN MEDICINES TRADERS", "ZED LTD"}
    # the two that were not sorted out came in, and can still be renamed or merged
    new = new_ones(s)
    assert set(new) == {"GUPTA PHARMACY", "YAK"} and new["GUPTA PHARMACY"]["like"] == ids["GUPTA PHARMA"]
    assert decide(s, action="merge", id=new["GUPTA PHARMACY"]["id"], into_id=ids["GUPTA PHARMA"]).status_code == 200
    s.act(ONE, "off"), s.act(ONE, "choose")
    assert set(new_ones(s)) == {"YAK"}           # switching a company off and on forgets nothing
    assert decide(s, action="save", id=new["YAK"]["id"], name="YAK & CO").status_code == 200
    assert new_ones(s) == {}
    s.push(ONE, bill("g6", "YAK"), bill("g7", "GUPTA PHARMACY"))
    assert {n for n, in s.q("SELECT name FROM suppliers")} == (have | {"YAK & CO", "GUPTA PHARMA"}) - {"YAK", "GUPTA PHARMACY"}
    assert new_ones(s) == {}


def test_a_count_by_the_first_connector_is_done_again(s):
    s.ev("check", open=[ONE])
    s.act(ONE, "choose")
    db = sqlite3.connect(str(s.path / "stockbook.db"))
    db.executemany("INSERT INTO tally_counted VALUES ('ALPHA', ?, ?, ?)", [("supplier", "ram", "new"), ("mark", "alter", "900")])
    db.execute("UPDATE tally_choice SET counted_at = 'x'")
    db.commit()
    db.close()
    assert s.company(ONE)["count"] is None and s.act(ONE, "approve").status_code == 409
    assert [c["mode"] for c in s.ev("check", open=[ONE])["companies"]] == ["count"]
    assert s.c.get("/api/tally/push-state", params={"company": "ALPHA", "guid": "id-a"}, headers=s.k).json() == {"max_alter_id": 0}


def test_the_first_sync_goes_on_until_it_is_done_or_stopped(s):
    s.c.put("/api/tally/auto", json={"auto": False}, headers=s.a)
    s.on(ONE)
    assert s.ev("check")["request"] == "new" and s.ev("check")["request"] == "new"  # asked once, broken off
    s.ev("error", text="Tally closed")
    assert s.ev("check")["request"] == "new"
    s.ev("done", read=["ALPHA"])
    assert s.ev("check")["request"] is None
    s.c.post("/api/tally/request-sync", json={"mode": "new"}, headers=s.a)
    assert s.ev("check")["request"] == "new" and s.ev("check")["request"] is None


def test_a_deleted_new_supplier_stays_away_until_it_is_brought_back(s):
    s.ev("check", open=[ONE])
    s.act(ONE, "choose")
    s.push(ONE, bill("g1", "RAM"), bill("g2", "SHYAM"))
    s.ev("done", counted=["ALPHA"])
    assert decide(s, action="delete", party="SHYAM").status_code == 200
    assert [x["party"] for x in new_ones(s).values() if x.get("deleted")] == ["SHYAM"]
    assert s.company(ONE)["count"]["suppliers_new"] == 1
    s.act(ONE, "approve")
    both = (bill("g1", "RAM", "DOLO", 10), bill("g2", "SHYAM", "DOLO", 9))
    for _ in range(2):
        s.push(ONE, *both)
        assert s.q("SELECT name FROM suppliers") == [("RAM",)] and s.rate() == [("RAM", 10)]
    check = lambda: s.c.post("/api/tally/bill-list", json={"company": "ALPHA", "guid": "id-a", "bills": [["g1", 0], ["g2", 0]]}, headers=s.k).json()  # noqa: E731
    assert check()["missing"] == [] and s.rate() == [("RAM", 10)]     # not asked for again every night
    # brought back: its bills are missing now, so they are read again
    assert decide(s, action="undo", party="SHYAM").status_code == 200
    assert check()["missing"] == ["g2"]
    s.push(ONE, both[1])
    assert sorted(s.rate()) == [("RAM", 10), ("SHYAM", 9)]
    # deleted after the sync added it
    new = new_ones(s)
    assert not any(x.get("deleted") for x in new.values())
    assert decide(s, action="delete", party="SHYAM", id=new["SHYAM"]["id"]).status_code == 200
    s.push(ONE, *both)
    assert s.rate() == [("RAM", 10)] and s.q("SELECT name FROM suppliers") == [("RAM",)] and check()["missing"] == []
    # added by hand later: then it is wanted
    s.c.post("/api/suppliers", json={"name": "Shyam"}, headers=s.a)
    assert "SHYAM" not in new_ones(s)
    s.push(ONE, both[1])
    assert len(s.rate()) == 2
