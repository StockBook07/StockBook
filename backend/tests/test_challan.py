import sqlite3

from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


def test_only_the_admin(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        for path, body in (("look", {"names": ["DOLO"]}), ("", {"items": [{"name": "DOLO"}]})):
            url = "/api/medicines/challan" + (f"/{path}" if path else "")
            assert c.post(url, json=body, headers=e).status_code == 403
            assert c.post(url, json=body, headers={"Authorization": ""}, cookies={}).status_code in (401, 403)


def test_look_changes_nothing_and_finds_the_same_medicine(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        sid = c.post("/api/suppliers", json={"name": "Sample Medicos"}, headers=a).json()["id"]
        c.post("/api/medicines", json={"name": "HYPONAT O 15 TAB", "company": "Sanofi India", "mrp": "800"}, headers=a)
        c.post("/api/medicines", json={"name": "INDITEL 40"}, headers=a)
        r = c.post("/api/medicines/challan/look", headers=a, json={
            "supplier": "SAMPLE MEDICOS", "names": ["HYPONAT-O 15 TAB", "HYPONAT 15 TAB", "INDITEL 40 TAB", "FELICITA-OD CAP"],
            "companies": ["SSANOFI", "GLEN"]}).json()
        assert r["supplier_id"] == sid and r["companies"] == ["Sanofi India", "GLEN"]
        same, near, twin, new = r["items"]
        assert same["match"]["mrp"] == "800.00" and not same["near"]
        assert near["match"] is None and not near["twin"] and near["near"][0]["name"] == "HYPONAT O 15 TAB"  # the O was not read
        assert twin["twin"] and twin["near"][0]["name"] == "INDITEL 40"
        assert new == {"match": None, "near": [], "twin": False}
        assert len(c.get("/api/medicines", headers=a).json()) == 2


def test_save_adds_new_keeps_old_and_can_be_undone(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        old = c.post("/api/medicines", json={"name": "SACUTAN 50", "company": "Glenmark", "mrp": "210", "pack": "10"}, headers=a).json()
        r = c.post("/api/medicines/challan", headers=a, json={"supplier_name": "TEST MEDICINE TRADERS", "items": [
            {"medicine_id": old["id"], "name": "SACUTAN 50", "company": "X", "pack": "14", "mrp": "225.70"},
            {"name": "HYPONAT O 15 TAB", "company": "Sun", "pack": "10", "mrp": "848.39"},
            {"name": "hyponat-o 15 tab", "mrp": "848.39"}]}).json()
        assert (r["added"], r["mrp_changed"], r["already"]) == (1, 1, 2)
        got = {x["name"]: x for x in c.get("/api/medicines", headers=a).json()}
        assert len(got) == 2
        s, h = got["SACUTAN 50"], got["HYPONAT O 15 TAB"]
        assert (s["company"], s["pack"], s["mrp"], s["mrp_count"]) == ("Glenmark", "10", "225.70", 2)
        assert (h["company"], h["pack"], h["mrp"], h["default_supplier_name"]) == ("Sun", "10", "848.39", "TEST MEDICINE TRADERS")
        assert s["default_supplier_name"] == "TEST MEDICINE TRADERS"
        assert c.post(f"/api/undo/quick/{r['quick_undo']}", headers=a).status_code == 200
        left = c.get("/api/medicines", headers=a).json()
        assert [(x["name"], x["mrp"], x["default_supplier_name"]) for x in left] == [("SACUTAN 50", "210.00", None)]


def test_all_or_nothing(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        for bad in ({"name": ""}, {"name": "B", "mrp": "12a"}, {"medicine_id": "gone", "name": "C"}):
            r = c.post("/api/medicines/challan", headers=a, json={"supplier_name": "NEW ONE", "items": [{"name": "A 10", "mrp": "5.00"}, bad]})
            assert r.status_code in (400, 409)
        assert c.post("/api/medicines/challan", headers=a, json={"items": []}).status_code == 400
        assert c.get("/api/medicines", headers=a).json() == []
        assert "NEW ONE" not in [s["name"] for s in c.get("/api/suppliers", headers=a).json()]


def test_a_known_suppliers_own_default_stays(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        s1, s2 = (c.post("/api/suppliers", json={"name": n}, headers=a).json()["id"] for n in ("Alpha", "Beta"))
        old = c.post("/api/medicines", json={"name": "PAN 40", "default_supplier_id": s1}, headers=a).json()
        c.post("/api/medicines/challan", headers=a, json={"supplier_id": s2, "items": [{"medicine_id": old["id"], "name": "PAN 40"}]})
        now = c.get("/api/medicines", headers=a).json()[0]
        assert now["default_supplier_name"] == "Alpha" and now["other_suppliers"] == ["Beta"]


def test_the_supplier_comes_from_the_shops_own_list(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        ids = {n: c.post("/api/suppliers", json={"name": n}, headers=a).json()["id"] for n in ("Kiran Medical Agency", "Ved Pharma", "Medical Store")}
        look = lambda name, *more: c.post("/api/medicines/challan/look", headers=a, json={"supplier": name, "other_names": list(more)}).json()
        kiran = ids["Kiran Medical Agency"]
        assert look("KIRAN MEDICAL AGENCY")["supplier_id"] == kiran
        r = look("BEST PRICES", "KIRAN MEDICAL AGENCY")  # another line was printed bigger
        assert (r["supplier_id"], r["supplier_read"]) == (kiran, "KIRAN MEDICAL AGENCY")
        for name in ("KIRAM MEDICAL AGENCY", "KIRAN MEDICOS", "KIRAN MEDICAL AGENCY AMBALA"):  # nearly: asked, not chosen
            r = look(name)
            assert r["supplier_id"] is None and [s["id"] for s in r["supplier_near"]] == [kiran], name
        r = look("AMBALA MEDICAL AGENCY")  # only the common words are the same
        assert r["supplier_id"] is None and r["supplier_near"] == []
        # The admin says it is Kiran: no second supplier, and the printed name is known the next time
        body = {"supplier_id": kiran, "printed_name": "KIRAN MEDICOS", "items": [{"name": "PAN 40"}]}
        undo = c.post("/api/medicines/challan", headers=a, json=body).json()["quick_undo"]
        assert len(c.get("/api/suppliers", headers=a).json()) == 3
        assert c.get("/api/medicines", headers=a).json()[0]["default_supplier_name"] == "Kiran Medical Agency"
        assert look("KIRAN MEDICOS")["supplier_id"] == kiran
        assert c.post(f"/api/undo/quick/{undo}", headers=a).status_code == 200
        assert look("KIRAN MEDICOS")["supplier_id"] is None  # a wrong tap is forgotten with Undo


def test_replace_and_default_supplier(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        s1, s2 = (c.post("/api/suppliers", json={"name": n}, headers=a).json()["id"] for n in ("Alpha", "Beta"))
        new = lambda **k: c.post("/api/medicines", json=k, headers=a).json()["id"]
        vaso = new(name="VASOGLOR 90 TAB", company="Glen", mrp="250", pack="14", default_supplier_id=s1)
        pan = new(name="PAN 40", default_supplier_id=s1)
        jalra = new(name="JALRA TRIO", default_supplier_id=s1)
        near = c.post("/api/medicines/challan/look", headers=a, json={"names": ["VASOGLOR 90"]}).json()["items"][0]["near"][0]
        assert (near["id"], near["default_supplier_name"]) == (vaso, "Alpha")
        url, lst = "/api/medicines/challan", lambda: {x["name"]: x for x in c.get("/api/medicines", headers=a).json()}
        before = lst()
        r = c.post(url, headers=a, json={"supplier_id": s2, "items": [
            {"medicine_id": vaso, "name": "VASOGLOR 90", "pack": "10", "mrp": "264.84", "replace": True},
            {"medicine_id": pan, "name": "PAN 40", "make_default": True},
            {"medicine_id": jalra, "name": "JALRA TRIO"}]}).json()
        assert (r["added"], r["replaced"], r["defaults"]) == (0, 1, 2)
        now = lst()
        assert set(now) == {"VASOGLOR 90", "PAN 40", "JALRA TRIO"}
        v = now["VASOGLOR 90"]
        assert (v["id"], v["company"], v["pack"], v["mrp"], v["mrp_count"]) == (vaso, "Glen", "10", "264.84", 2)
        assert [(x["default_supplier_name"], x["other_suppliers"]) for x in (v, now["PAN 40"], now["JALRA TRIO"])] == [
            ("Beta", ["Alpha"]), ("Beta", ["Alpha"]), ("Alpha", ["Beta"])]
        with server.open_db() as conn:
            assert server._is_deleted_name(conn, "VASOGLOR 90 TAB")  # Tally won't bring the old one back
        assert c.post(f"/api/undo/quick/{r['quick_undo']}", headers=a).status_code == 200
        assert lst() == before
        with server.open_db() as conn:
            assert not server._is_deleted_name(conn, "VASOGLOR 90 TAB")
        # Never two medicines with one name, nor two lines for one medicine; nothing is changed then
        both = [{"medicine_id": vaso, "name": n, "replace": True} for n in ("VASO A", "VASO B")]
        assert c.post(url, headers=a, json={"items": both}).status_code == 400
        assert c.post(url, headers=a, json={"items": [{"medicine_id": vaso, "name": "PAN-40", "replace": True}]}).status_code == 409
        assert lst() == before


def test_company_cut_short_on_the_paper(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        with sqlite3.connect(tmp_path / "stockbook.db") as conn:
            rows = [("Sun Pharma", 60), ("SUN PHARMA", 5), ("Sun Phytochem", 3), ("Tasmed", 6), ("Taskmate Labs", 5), ("Glenmark", 9),
                    ("Dr Reddys", 8), ("Glaxo Smith Kline", 7), ("Novartis", 4), ("SUN PH", 2)]
            n = 0
            for company, count in rows:
                for _ in range(count):
                    n += 1
                    conn.execute("INSERT INTO medicines (id, name, company) VALUES (?, ?, ?)", (f"x{n}", f"Q{chr(97 + n % 26)}{chr(97 + n // 26)}zo {n}", company))
            conn.execute("INSERT INTO medicines (id, name, company) VALUES ('lev', 'LEVIPIL 500', 'Sun Pharma')")
            conn.execute("INSERT INTO medicines (id, name, company) VALUES ('mag', 'MAGNIRAX PLUS', 'Tasmed')")
            conn.commit()

        def look(printed, name="NEWONE 10"):
            r = c.post("/api/medicines/challan/look", headers=a, json={"names": [name], "companies": [printed]}).json()
            return r["companies"][0], r["company_options"][0]
        assert look("SUN PH")[0] == "Sun Pharma"      # also where "SUN PH" itself was saved from an earlier challan
        assert look("UNPH")[0] == "Sun Pharma"        # the first letter was not read
        assert look("GLEN") == ("Glenmark", [])
        assert look("DR REDD")[0] == "Dr Reddys"
        assert look("SNOVARTI")[0] == "Novartis"
        assert look("TAS") == ("TAS", ["Tasmed", "Taskmate Labs"])          # two fit: asked, not guessed
        assert look("TAS", "MAGNIRAX FORTE")[0] == "Tasmed"                 # it makes the other Magnirax
        assert look("TA") == ("TA", ["Tasmed", "Taskmate Labs"]) and look("TA", "MAGNIRAX FORTE")[0] == "Tasmed"  # also two letters
        assert look("GSK") == ("GSK", ["Glaxo Smith Kline"])
        assert look("", "LEVIPIL 750MG") == ("", ["Sun Pharma"])            # not printed: only suggested
        assert look("ZYDUS") == ("ZYDUS", []) and look("") == ("", [])

        # The admin's choice is known next time, unless the lines of one challan disagree
        def save(*items):
            assert c.post("/api/medicines/challan", headers=a, json={"items": [
                {"name": n, "company": co, "printed_company": p} for n, co, p in items]}).status_code == 200
        save(("AAAB 1", "Taskmate Labs", "TAS"), ("AAAC 2", "Glaxo Smith Kline", "GSK"), ("AAAD 3", "Tasmed", "GSK"))
        assert look("TAS") == ("Taskmate Labs", [])
        assert look("TAS", "MAGNIRAX FORTE")[0] == "Tasmed"  # who makes this very medicine comes first
        assert look("GSK")[0] == "GSK"
        save(("AAAF 5", "GL", "GL"))
        assert look("GL")[0] == "GL" and "Glenmark" in look("GL")[1]  # "Leave as GL" is asked again next time
        assert look("GLENMARK") == ("Glenmark", [])
        save(("AAAE 4", "Tasmed", "TAS"))
        assert look("TAS") == ("Tasmed", [])
