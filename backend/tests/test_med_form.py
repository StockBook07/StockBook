"""The form (TAB, SYRUP...) apart from the medicine's name: the rules, every way a medicine comes in, the move and the way back."""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import data_check  # noqa: E402
import med_form  # noqa: E402
from test_categories_photos_sync import logins, make_app  # noqa: E402
from test_pharmacy import bill, envelope, stock  # noqa: E402


def test_the_rules():
    for name, title, form, pack, sure in json.loads((HERE / "med_form_cases.json").read_text(encoding="utf-8")):
        assert tuple(med_form.split(name)) == (title, form, pack, sure), name
    assert [med_form.one_form(x) for x in ("tab", "Tablets", " syp. ", "cream", "gummies", "")] == ["TAB", "TAB", "SYRUP", "CREAM", "GUMMIES", ""]


def test_the_phones_have_the_same_word_list():
    assert (HERE.parent / "med_forms.json").read_bytes() == (HERE.parents[1] / "frontend/src/lib/medForms.json").read_bytes()


@pytest.fixture
def s(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        c.a, c.e = logins(c)[:2]
        c.server = server
        c.meds = lambda q=None: {m["name"]: m for m in c.get("/api/medicines", params={"q": q} if q else {}, headers=c.a).json()}
        yield c


def unsplit(s, *names):
    """Medicines from before this version: nobody has split them."""
    for n in names:
        s.post("/api/medicines", json={"name": n}, headers=s.a)
    with s.server.open_db() as conn:
        conn.execute("UPDATE medicines SET title = NULL, form = NULL, pack = ''")


def tally(s, *items, guid="g1"):
    body = bill(guid, "20261220", guid, "RAM", [(n, "B1", "31-Dec-2028", 1, 1, 10) for n in items])
    r = s.post("/api/medicines/import/tally", files={"file": ("x.xml", envelope(body))}, headers=s.a)
    assert r.status_code == 200, r.text


def test_every_way_in_splits(s):
    tally(s, "ROSUVAS-10MG (10TAB)")
    s.post("/api/medicines/import/paste", json={"text": "ASCORIL LS SYP 100ML,Glenmark,RAM", "delimiter": ","}, headers=s.a)
    s.post("/api/medicines", json={"name": "Betnovate cream"}, headers=s.a)
    r = s.post("/api/logs", json={"medicine_name": "Asthalin inhaler", "quantity": "1", "category": "ethical"}, headers=s.e)
    ram = s.get("/api/suppliers", headers=s.a).json()[0]["id"]  # a noted name joins the list once it has a supplier
    assert s.put(f"/api/logs/{r.json()['id']}/assign", json={"supplier_id": ram, "remember": True}, headers=s.a).status_code == 200
    s.post("/api/medicines/challan", json={"items": [{"name": "PAN 40 TAB", "company": "", "pack": "", "mrp": ""}]}, headers=s.a)
    got = {(m["title"], m["form"], m["pack"] or "") for m in s.meds().values()}
    assert {("ROSUVAS-10MG", "TAB", "10"), ("ASCORIL LS", "SYRUP", "100ML"), ("Betnovate", "CREAM", ""), ("Asthalin", "INHALER", ""), ("PAN 40", "TAB", "")} <= got


def test_tally_knows_its_medicine_after_the_split(s):
    unsplit(s, "ROSUVAS-10MG (10TAB)")
    assert s.post("/api/medicines/forms/move", json={}, headers=s.a).json() == {"moved": 1}
    tally(s, "ROSUVAS-10MG (10TAB)")
    (name, m), = s.meds().items()
    assert (name, m["title"], m["form"], m["pack"]) == ("ROSUVAS-10MG (10TAB)", "ROSUVAS-10MG", "TAB", "10")


def test_preview_changes_nothing_then_move_and_back(s):
    unsplit(s, "ROSUVAS-10MG (10TAB)", "ASCORIL SYP", "CALPOL 500", "TAB CREAM ODD", "PAN 40 TAB")
    before = s.meds()
    p = s.get("/api/medicines/forms/preview", headers=s.a).json()
    assert (p["sure"], p["unsure"], p["none"], p["moved"]) == (3, 1, 1, 0) and dict(p["forms"]) == {"TAB": 2, "SYRUP": 1}
    assert s.meds() == before
    assert s.get("/api/medicines/forms/preview", headers=s.e).status_code == 403
    assert s.post("/api/medicines/forms/move", json={}, headers=s.e).status_code == 403

    r = s.post("/api/medicines/forms/move", json={"skip": [before["PAN 40 TAB"]["id"]]}, headers=s.a)
    assert r.json() == {"moved": 2}
    now = s.meds()
    assert set(now) == set(before)  # the full names stay
    assert now["PAN 40 TAB"]["title"] is None and now["TAB CREAM ODD"]["title"] is None
    assert (now["ASCORIL SYP"]["title"], now["ASCORIL SYP"]["form"]) == ("ASCORIL", "SYRUP")
    with s.server.open_db() as conn:
        assert not data_check.report(conn)["broken"]
    # Put right by hand, then everything back: that one stays as the admin made it
    s.put(f"/api/medicines/{now['ASCORIL SYP']['id']}/form", json={"title": "Ascoril", "form": "susp"}, headers=s.a)
    s.post("/api/medicines/forms/back", headers=s.a)
    back = s.meds()
    assert back["ROSUVAS-10MG (10TAB)"]["title"] is None and not back["ROSUVAS-10MG (10TAB)"]["pack"]
    assert back["ASCORIL SYP"]["title"] == "Ascoril"


def test_no_backup_no_move(s, monkeypatch):
    unsplit(s, "PAN 40 TAB")
    monkeypatch.setattr(s.server, "_backup_shop", lambda: {"error": "full"})
    assert s.post("/api/medicines/forms/move", json={}, headers=s.a).status_code == 500
    assert s.meds()["PAN 40 TAB"]["title"] is None


def test_boxes_in_the_database(s):
    m = s.post("/api/medicines", json={"name": "Dolo 650 TAB", "title": "Dolo 650", "form": "tablet", "pack": "15"}, headers=s.a).json()
    other = s.post("/api/medicines", json={"name": "Dolo 650 SYRUP", "title": "Dolo 650", "form": "syrup"}, headers=s.a).json()
    assert m["id"] != other["id"]  # the same name in another form is another medicine
    # The form corrected: the full name, Tally's, stays
    url = f"/api/medicines/{m['id']}"
    r = s.put(url, json={"name": m["name"], "title": "Dolo 650", "form": "cap", "pack": "15"}, headers=s.a).json()
    assert (r["name"], r["title"], r["form"]) == (m["name"], "Dolo 650", "CAP")
    # An older app on a phone sends only the full name: the boxes stay
    r = s.put(url, json={"name": m["name"], "company": "Micro"}, headers=s.a).json()
    assert (r["title"], r["form"], r["company"]) == ("Dolo 650", "CAP", "Micro")
    r = s.put(url, json={"name": "Dolo 500 TAB", "title": "Dolo 500", "form": "TAB"}, headers=s.a).json()
    assert (r["name"], r["title"], r["form"]) == ("Dolo 500 TAB", "Dolo 500", "TAB")
    # Deleted and brought back with its form
    t = s.delete(url, headers=s.a).json()["undo_token"]
    s.post("/api/medicines/undo-delete", json={"undo_token": t}, headers=s.a)
    assert s.meds()["Dolo 500 TAB"]["form"] == "TAB"


def test_search_and_noting_by_name_and_form(s):
    for n in ("ROSUVAS-10MG (10CAP)", "ROSUVAS-10MG (10TAB)"):
        s.post("/api/medicines", json={"name": n}, headers=s.a)
    ask = lambda q: [m["form"] for m in s.get("/api/medicines/suggest", params={"q": q}, headers=s.e).json()]  # noqa: E731
    assert ask("rosuvas tab") == ["TAB", "CAP"] and ask("rosuvas cap") == ["CAP", "TAB"] and len(ask("rosuvas")) == 2
    log = s.post("/api/logs", json={"medicine_name": "Rosuvas 10mg TAB", "quantity": "1", "category": "ethical"}, headers=s.e).json()
    assert log["medicine_name"] == "ROSUVAS-10MG (10TAB)" and len(s.meds()) == 2
    names = s.get("/api/medicines/names", headers=s.a).json()
    assert {i[1]: i[4] for i in names["items"]} == {"ROSUVAS-10MG (10CAP)": 1, "ROSUVAS-10MG (10TAB)": 1}
    s.put(f"/api/medicines/{log['medicine_id']}/form", json={"title": "Rosuvas 10", "form": "TAB"}, headers=s.a)
    fresh = s.get("/api/medicines/names", params={"v": names["v"]}, headers=s.a).json()  # the phones get the change
    assert ["Rosuvas 10", "TAB", "10"] in [i[4] for i in fresh["items"]]


def test_a_database_without_the_step_still_works(s):
    unsplit(s, "PAN 40 TAB")
    with s.server.open_db() as conn:
        for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND sql LIKE '%medicines%'").fetchall():
            conn.execute(f"DROP TRIGGER {t}")
        conn.execute("ALTER TABLE medicines DROP COLUMN title")
        conn.execute("ALTER TABLE medicines DROP COLUMN form")
    s.server.med_form._READY.clear()  # a running server never loses a column; this one starts without it
    assert s.post("/api/medicines", json={"name": "Dolo TAB", "title": "Dolo", "form": "TAB"}, headers=s.a).status_code == 200
    assert set(s.meds("tab")) == {"PAN 40 TAB", "Dolo TAB"}
    assert s.get("/api/medicines/suggest", params={"q": "pan tab"}, headers=s.a).json()[0]["name"] == "PAN 40 TAB"
    assert len(s.get("/api/medicines/names", headers=s.e).json()["items"]) == 2
    assert s.get("/api/medicines/forms/preview", headers=s.a).status_code == 503
