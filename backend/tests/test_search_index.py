"""The list kept in memory for searching: always fresh, made once, small, and never another shop's."""
import json
import random
import threading
import time

from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins

ADMIN = {"role": "admin"}
SYL = "ra pa do lo ce tri zo mox cef ib pro met for min gli ator va sta azi thro cin am ox dex pan".split()


def _name(rnd):
    return ("".join(rnd.choices(SYL, k=rnd.randint(2, 4))).upper() + f"-{rnd.choice([5, 10, 250, 500, 650])} "
            + rnd.choice(["(TAB)", "CAP", "SYP", "INJ"]))


def _fill(server, n, seed=1):
    rnd = random.Random(seed)
    with server.open_db() as conn:
        conn.executemany("INSERT INTO medicines (id, name, company) VALUES (?, ?, ?)",
                         [(f"m{i}", f"{_name(rnd)} {i}", rnd.choice(["CIPLA LTD", "SUN PHARMA", "", "Zydus-Cadila"])) for i in range(n)])


def _ask(server, q):
    with server.open_db() as conn:
        return [r["id"] for r in server.suggest_medicines(q=q, returns=False, user=ADMIN, conn=conn)]


def _plain_answer(server, q):
    """The same search written the slow, simple way straight from the database (exact part only)."""
    words, whole = server.search_words(q), server.search_key(q)
    out = []
    with server.open_db() as conn:
        for r in conn.execute("SELECT id, name, company FROM medicines"):
            nk, ck = server.search_key(r["name"]), server.search_key(r["company"] or "")
            if all(w in nk for w in words) or all(w in ck for w in words):
                out.append((not nk.startswith(whole), whole not in nk, server.natural_key(r["name"]), r["id"]))
    return [x[3] for x in sorted(out)[:server.SUGGEST_LIMIT]]


def _words_as_sets(words):
    return {k: {a: sorted(b) for a, b in words[k].items() if b} for k in ("ids", "first", "mid")}


def test_same_answers_as_the_database_after_many_changes(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    rnd = random.Random(7)
    with TestClient(server.app):
        _fill(server, 1500)
        with server.open_db() as conn:
            server._fuzzy_index(conn, words=True)
        for step in range(25):
            with server.open_db() as conn:
                ids = [r[0] for r in conn.execute("SELECT id FROM medicines ORDER BY random() LIMIT 6")]
                conn.execute("DELETE FROM medicines WHERE id = ?", (ids[0],))
                conn.execute("UPDATE medicines SET name = ? WHERE id = ?", (f"{_name(rnd)} R{step}", ids[1]))
                conn.execute("UPDATE medicines SET company = ? WHERE id = ?", (f"NEW CO {step}", ids[2]))
                conn.execute("INSERT INTO medicines (id, name) VALUES (?, ?)", (f"n{step}", f"{_name(rnd)} N{step}"))
            for q in ("do", "pan 500", "cefpro", "sun", f"new co {step}", f"R{step}", "dolo (tab)"):
                exact = _plain_answer(server, q)
                assert _ask(server, q)[:len(exact)] == exact, (step, q)
        # the words for spelling mistakes, kept up to date bit by bit, equal the ones made from nothing
        with server.open_db() as conn:
            kept = server._fuzzy_index(conn, words=True)
            assert _words_as_sets(kept["words"]) == _words_as_sets(server._index_words(kept["names"]))


def test_added_renamed_and_deleted_show_at_once(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        names = lambda q: [m["name"] for m in c.get("/api/medicines/suggest", params={"q": q}, headers=e).json()]
        assert names("betadine") == []
        mid = c.post("/api/medicines", json={"name": "BETADINE OINTMENT"}, headers=a).json()["id"]
        assert names("betadine") == ["BETADINE OINTMENT"] and names("betadien") == ["BETADINE OINTMENT"]
        with server.open_db() as conn:
            conn.execute("UPDATE medicines SET name = 'SOFRAMYCIN CREAM', title = 'SOFRAMYCIN', form = 'CREAM' WHERE id = ?", (mid,))
        assert names("betadine") == [] and names("soframycin") == ["SOFRAMYCIN CREAM"] and names("soframicyn") == ["SOFRAMYCIN CREAM"]
        with server.open_db() as conn:
            conn.execute("DELETE FROM medicines WHERE id = ?", (mid,))
        assert names("soframycin") == [] and names("soframicyn") == []


def test_many_people_at_once_make_the_list_only_once(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app):
        _fill(server, 3000)
        made, real = [], server._index_build

        def slow(conn, sig, old):
            made.append(1)
            time.sleep(0.2)
            return real(conn, sig, old)

        monkeypatch.setattr(server, "_index_build", slow)
        answers = []
        ts = [threading.Thread(target=lambda: answers.append(_ask(server, "dolo"))) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert len(made) == 1
        assert len(answers) == 8 and all(x == answers[0] for x in answers) and answers[0]


def test_unsaved_changes_are_never_kept(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app):
        _fill(server, 20)
        assert _ask(server, "ghostmycin") == []
        conn = server.connect()
        conn.execute("INSERT INTO medicines (id, name) VALUES ('g', 'GHOSTMYCIN 5')")
        assert [r["id"] for r in server.suggest_medicines(q="ghostmycin", returns=False, user=ADMIN, conn=conn)] == ["g"]
        conn.rollback()
        conn.close()
        assert _ask(server, "ghostmycin") == []
        with server.open_db() as c2:  # the same number of changes, but another medicine
            c2.execute("INSERT INTO medicines (id, name) VALUES ('r', 'REALMYCIN 5')")
        assert _ask(server, "ghostmycin") == [] and _ask(server, "realmycin") == ["r"]


def test_shops_never_see_each_other_and_memory_is_limited(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app):
        sids = [server.shops.MAIN]
        for i in range(3):
            sids.append(server.shops.create(f"Shop {i}", "Owner", f"98765432{i:02d}", f"o{i}@example.com"))
        for i, sid in enumerate(sids):
            with server.shops.use(sid):
                if sid != server.shops.MAIN:
                    server.shops.folder(sid).mkdir(parents=True, exist_ok=True)
                    server.init_db()
                with server.open_db() as conn:
                    conn.executemany("INSERT INTO medicines (id, name) VALUES (?, ?)",
                                     [(f"s{i}-{k}", f"COMMONCILLIN {k} SECRET{i}X") for k in range(100)])
        monkeypatch.setattr(server, "INDEX_MAX_MEDICINES", 250)
        for _ in range(2):
            for i, sid in enumerate(sids):
                with server.shops.use(sid):
                    got = _ask(server, "commoncillin")
                    assert len(got) == 100 and all(m.startswith(f"s{i}-") for m in got)
                    assert not [m for m in _ask(server, f"secret{(i + 1) % 4}x") if not m.startswith(f"s{i}-")]
                assert sum(len(x["names"]) for x in server._FUZZY.values()) <= 250
        # the version phones compare says which shop it is
        versions = set()
        for sid in sids:
            with server.shops.use(sid), server.open_db() as conn:
                versions.add(json.loads(server.medicine_names(v="", user=ADMIN, conn=conn).body)["v"])
        assert len(versions) == 4


def test_after_restoring_a_backup_the_old_list_is_gone(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.post("/api/medicines", json={"name": "OLDMYCIN"}, headers=a)
        backup = server.sqlite3.connect(str(tmp_path / "copy.db"))
        with server.open_db() as conn:
            conn.backup(backup)
        backup.close()
        c.post("/api/medicines", json={"name": "NEWMYCIN"}, headers=a)
        find = lambda q: [m["name"] for m in c.get("/api/medicines/suggest", params={"q": q}, headers=a).json()]
        assert find("newmycin") == ["NEWMYCIN"]
        v = c.get("/api/medicines/names", headers=a).json()["v"]
        r = c.post("/api/backup/restore", files={"file": ("copy.db", (tmp_path / "copy.db").read_bytes())}, headers=a)
        assert r.status_code == 200, r.text
        a = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]}
        c.post("/api/medicines", json={"name": "THIRDMYCIN"}, headers=a)  # as many changes as before the restore
        assert "NEWMYCIN" not in find("newmycin") and find("thirdmycin") == ["THIRDMYCIN"]
        again = c.get("/api/medicines/names", params={"v": v}, headers=a).json()
        assert not again.get("same") and "NEWMYCIN" not in [x[1] for x in again["items"]]


def test_list_is_ready_in_the_background(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app):
        _fill(server, 200)
        stop = threading.Event()
        t = threading.Thread(target=server._index_loop, args=(stop,), daemon=True)
        t.start()
        key = str(server.shop_db())

        def wait(ok):
            end = time.time() + 10
            while time.time() < end and not ok():
                time.sleep(0.05)
            return ok()

        assert wait(lambda: key in server._FUZZY and server._FUZZY[key]["words"])
        with server.open_db() as conn:
            conn.execute("INSERT INTO medicines (id, name) VALUES ('late', 'LATEMYCIN')")
        server._changed()
        assert wait(lambda: any(e[2] == "late" for e in server._FUZZY[key]["names"]))
        stop.set()
        server._index_wake.set()
        t.join(5)
        assert not t.is_alive()


def test_search_speed_line(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    assert server._search_speed_line()["ok"] is None
    server._SEARCH_MS.extend([10] * 95 + [400] * 5)
    line = server._search_speed_line()
    assert line["ok"] is True and "usually 10 ms" in line["text"] and "slowest 400 ms" in line["text"]


def test_a_shop_too_big_to_keep_gets_the_same_answers(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app):
        _fill(server, 1200)
        asked = ("do", "pan 500", "cefpro", "sun", "dolo (tab)", "parra", "cefprro", "metfro 65o", "opdlo", "xelo")

        def answers():
            with server.open_db() as conn:
                return [(_ask(server, q), sorted(server.fuzzy_medicine_ids(conn, q, limit=10_000).items())) for q in asked]

        usual = answers()
        assert any(near for _, near in usual)
        monkeypatch.setattr(server, "INDEX_MAX_MEDICINES", 1000)
        assert answers() == usual
        assert not server._FUZZY  # and nothing of it stays in memory


def test_lists_of_two_shops_are_never_made_together(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app):
        sids = [server.shops.MAIN] + [server.shops.create(f"Shop {i}", "Owner", f"98765431{i:02d}", f"p{i}@example.com") for i in range(3)]
        for sid in sids:
            with server.shops.use(sid):
                server.shops.folder(sid).mkdir(parents=True, exist_ok=True)
                server.init_db()
                _fill(server, 100, seed=sid)
        monkeypatch.setattr(server, "INDEX_MAX_MEDICINES", 250)
        now, most, kept, real = [], [], [], server._index_build

        def slow(conn, sig, old):
            now.append(1)
            most.append(len(now))
            kept.append(sum(len(i["names"]) for i in server._FUZZY.values()))
            time.sleep(0.05)
            try:
                return real(conn, sig, old)
            finally:
                now.pop()

        monkeypatch.setattr(server, "_index_build", slow)

        def person(sid):
            with server.shops.use(sid):
                _ask(server, "do")

        ts = [threading.Thread(target=person, args=(sid,)) for sid in sids * 3]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert max(most) == 1
        assert max(kept) <= 150  # room is made before a list is made, not after


def _search_while(server, monkeypatch, sid, meanwhile):
    """A search is in the middle of making the list when `meanwhile` happens. Returns the errors it got."""
    reading, go, real, errors = threading.Event(), threading.Event(), server._index_build, []

    def slow(conn, sig, old):
        made = real(conn, sig, old)
        reading.set()
        assert go.wait(20)
        return made

    monkeypatch.setattr(server, "_index_build", slow)

    def person():
        with server.shops.use(sid):
            try:
                with server.open_db() as conn:
                    server._fuzzy_index(conn)
            except server.HTTPException as e:
                errors.append(e.status_code)

    t = threading.Thread(target=person)
    t.start()
    assert reading.wait(20)
    monkeypatch.setattr(server, "_index_build", real)
    meanwhile()
    go.set()
    t.join(20)
    assert not t.is_alive()
    return errors


def test_a_search_going_on_cant_bring_back_the_list_from_before_a_restore(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        c.post("/api/medicines", json={"name": "OLDMYCIN"}, headers=a)
        copy = server.sqlite3.connect(str(tmp_path / "copy.db"))
        with server.open_db() as conn:
            conn.backup(copy)
        copy.close()
        c.post("/api/medicines", json={"name": "NEWMYCIN"}, headers=a)
        server._FUZZY.clear()

        def restore():
            r = c.post("/api/backup/restore", files={"file": ("copy.db", (tmp_path / "copy.db").read_bytes())}, headers=a)
            assert r.status_code == 200, r.text

        assert _search_while(server, monkeypatch, server.shops.MAIN, restore) == []
        assert not server._FUZZY  # what that search made is not kept
        with server.open_db() as conn:
            assert [r["name"] for r in server.suggest_medicines(q="mycin", returns=False, user=ADMIN, conn=conn)] == ["OLDMYCIN"]


def test_a_search_going_on_cant_bring_back_the_list_of_a_removed_shop(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app):
        for i, how in enumerate(("delete", "purge", "delete and restore")):
            sid = server.shops.create(f"Shop {i}", "Owner", f"98765433{i:02d}", f"q{i}@example.com")
            folder = server.shops.folder(sid)
            with server.shops.use(sid):
                folder.mkdir(parents=True, exist_ok=True)
                server.init_db()
                _fill(server, 50)

            def remove():  # the same steps as in Stockbook Master
                server.shops.delete(sid)
                if how == "purge":
                    server.shops.purge(sid)
                server._forget_index(server.shops.BASE / "shops" / str(sid))
                if how == "delete and restore":
                    server.shops.restore(sid)

            errors = _search_while(server, monkeypatch, sid, remove)
            assert errors == ([] if how == "delete and restore" else [401])
            assert str(folder / "stockbook.db") not in server._FUZZY
