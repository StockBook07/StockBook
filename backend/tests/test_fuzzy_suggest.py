import random
import string
import time

from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


def test_osa_counts_typing_mistakes():
    from server import _osa
    assert _osa("rajinder", "rajinder") == 0
    assert _osa("rajineer", "rajinder") == 1   # wrong letter
    assert _osa("rajnider", "rajinder") == 1   # two letters swapped
    assert _osa("rajider", "rajinder") == 1    # missing letter


def test_suggest_finds_names_with_spelling_mistakes(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        for n in ["PARACETAMOL 500 TAB", "HERPERAX OINT 10 GM", "AUGMENTIN 625 DUO", "PANTOCID DSR", "DOLO 650"]:
            c.post("/api/medicines", json={"name": n}, headers=a)
        names = lambda q: [m["name"] for m in c.get("/api/medicines/suggest", params={"q": q}, headers=e).json()]
        assert names("paracetmol")[0] == "PARACETAMOL 500 TAB"      # missing letter
        assert names("herprax")[0] == "HERPERAX OINT 10 GM"          # missing letter
        assert names("agumentin")[0] == "AUGMENTIN 625 DUO"          # swapped letters
        assert names("pantocdi dsr")[0] == "PANTOCID DSR"            # two words, one with a mistake
        assert names("dolo 65o")[0] == "DOLO 650"
        assert names("augme")[0] == "AUGMENTIN 625 DUO"              # normal search still first
        assert "PANTOCID DSR" not in names("xyzq")                   # nothing close: nothing added
        # a medicine added later is found with a mistake too
        c.post("/api/medicines", json={"name": "BETADINE OINTMENT"}, headers=a)
        assert names("betadien")[0] == "BETADINE OINTMENT"


def test_fuzzy_is_quick_on_a_big_list(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    rnd = random.Random(1)
    with TestClient(server.app):
        pass  # creates the tables
    with server.open_db() as conn:
        conn.executemany("INSERT INTO medicines (id, name) VALUES (?, ?)", [
            (f"m{i}", " ".join("".join(rnd.choice(string.ascii_uppercase) for _ in range(rnd.randint(4, 10))) for _ in range(rnd.randint(1, 3))))
            for i in range(20000)])
        conn.execute("INSERT INTO medicines (id, name) VALUES ('x', 'RAJINDERMOL 40 TAB')")
    with server.open_db() as conn:
        server.fuzzy_medicine_ids(conn, "warm")  # builds the word list once
        t0 = time.time()
        for q in ["rajineermol", "rajnidermol 40", "qwertyu", "abcdefgh"]:
            found = server.fuzzy_medicine_ids(conn, q)
        took = (time.time() - t0) / 4
        assert "x" in server.fuzzy_medicine_ids(conn, "rajineermol")
    assert took < 0.5, took
