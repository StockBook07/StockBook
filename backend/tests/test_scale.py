"""Many phones at the same time (Prompt 4, Batch 4.6). Measured with tools/loadtest."""
import importlib
import threading
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def shop(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCKBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STOCKBOOK_NO_BACKGROUND", "1")
    monkeypatch.setenv("ADMIN_PASSWORD", "Test-Admin-1")
    import server
    importlib.reload(server)
    with TestClient(server.app) as c:
        token = c.post("/api/auth/login", json={"username": "admin", "password": "Test-Admin-1"}).json()["token"]
        yield c, {"Authorization": f"Bearer {token}"}, server


def test_a_waiting_screen_keeps_no_database_open(shop, monkeypatch):
    c, a, server = shop
    opened, closed, real = [], [], server.connect

    class Watched:
        def __init__(self, conn):
            self.__dict__["conn"] = conn
            opened.append(self)

        def __getattr__(self, n):
            return getattr(self.conn, n)

        def close(self):
            closed.append(self)
            self.conn.close()

    stamp = c.get("/api/changes", headers=a).json()["stamp"]
    monkeypatch.setattr(server, "connect", lambda *x, **k: Watched(real(*x, **k)))
    got = []
    t = threading.Thread(target=lambda: got.append(c.get("/api/changes/wait", params={"since": stamp}, headers=a)))
    t.start()
    for _ in range(100):
        if server._CHANGE_WAITERS.get(1):
            break
        time.sleep(.02)
    time.sleep(.1)
    assert opened and len(opened) == len(closed) and not got  # it waits, and its login was checked
    c.post("/api/suppliers", json={"name": "New one"}, headers=a)
    t.join(5)
    assert got and got[0].status_code == 200 and got[0].json()["stamp"] != stamp
    c.cookies.clear()
    assert c.get("/api/changes/wait", params={"since": stamp}).status_code == 401


def _shops(server, count, medicines):
    sids = [server.shops.MAIN] + [server.shops.create(f"Shop {i}", "Owner", f"98765430{i:02d}", f"q{i}@example.com") for i in range(count - 1)]
    for sid in sids:
        with server.shops.use(sid):
            server.shops.folder(sid).mkdir(parents=True, exist_ok=True)
            server.init_db()
            with server.open_db() as conn:
                conn.executemany("INSERT INTO medicines (id, name, company) VALUES (?, ?, ?)",
                                 [(f"s{sid}-{k}", f"Commoncillin-{k} (TAB)", "SUN") for k in range(medicines)])
    return sids


def _ask(server, sid, q):
    with server.shops.use(sid), server.open_db() as conn:
        return [m["id"] for m in server._suggest_medicines(q, False, {"role": "admin"}, conn)]


def test_more_busy_shops_than_lists_fit_do_not_push_each_other_out(shop, monkeypatch):
    _, _, server = shop
    sids = _shops(server, 4, 100)
    asked = ("commoncillin", "commoncillin 42", "sun", "comoncilin 7", "xyz")
    right = {sid: [_ask(server, sid, q) for q in asked] for sid in sids}
    server._FUZZY.clear()
    monkeypatch.setattr(server, "INDEX_MAX_MEDICINES", 250)
    made, real = [], server._index_build
    monkeypatch.setattr(server, "_index_build", lambda *a: made.append(1) or real(*a))
    for _ in range(3):
        for sid in sids:
            assert [_ask(server, sid, q) for q in asked] == right[sid]
    assert len(made) == 2 and len(server._FUZZY) == 2  # the other two are searched straight from their database
    # a list nobody used for a while makes room
    monkeypatch.setattr(server, "INDEX_IN_USE_SECONDS", 0)
    _ask(server, sids[3], "sun")
    assert str(server.shops.folder(sids[3]) / "stockbook.db") in server._FUZZY


def test_a_search_does_not_wait_for_another_shops_list(shop):
    _, _, server = shop
    first, second = _shops(server, 2, 50)
    got = []
    with server._index_making:  # the first shop's list is being made just now
        server._index_maker = str(server.shops.folder(first) / "stockbook.db")
        try:
            t = threading.Thread(target=lambda: got.append(_ask(server, second, "commoncillin 42")), daemon=True)
            t.start()
            t.join(3)
        finally:
            server._index_maker = None
    assert got and got[0][0] == f"s{second}-42"


def test_the_server_may_open_as_many_files_as_linux_allows(shop):
    resource = pytest.importorskip("resource")
    _, _, server = shop
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    try:
        resource.setrlimit(resource.RLIMIT_NOFILE, (512, hard))
        server._allow_many_files()
        now = resource.getrlimit(resource.RLIMIT_NOFILE)[0]
        assert now == min(hard, server.MAX_OPEN_FILES) if hard != resource.RLIM_INFINITY else now == server.MAX_OPEN_FILES
    finally:
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))


def test_search_keys_keep_exactly_the_letters_and_digits(shop):
    _, _, server = shop
    every = "".join(map(chr, range(0x110000)))
    assert server.search_key(every) == "".join(ch for ch in every.lower() if ch.isalnum())
    assert server.search_key("ARIP-MT_2 (TAB)") == "aripmt2tab" and server.search_key(None) == ""


def _old_shops(server, count):
    """Shops whose database still has to be brought up to date (one column and a table are missing)."""
    sids = _shops(server, count, 3)[1:]
    for sid in sids:
        conn = server.sqlite3.connect(str(server.shops.folder(sid) / "stockbook.db"))
        conn.execute("DROP TRIGGER IF EXISTS x")
        for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall():
            conn.execute(f'DROP TRIGGER "{name}"')
        conn.execute("ALTER TABLE suppliers DROP COLUMN deals_in")
        conn.execute("DROP TABLE return_pool")
        conn.commit()
        conn.close()
    return sids


def _up_to_date(server, sid):
    conn = server.sqlite3.connect(str(server.shops.folder(sid) / "stockbook.db"))
    try:
        return "deals_in" in {r[1] for r in conn.execute("PRAGMA table_info(suppliers)")}
    finally:
        conn.close()


def test_with_few_shops_all_are_up_to_date_before_the_server_answers(shop):
    _, _, server = shop
    sids = _old_shops(server, 4)
    server._start_shops()
    assert all(_up_to_date(server, s) for s in sids) and not server._SHOPS_WAITING


def test_with_many_shops_the_rest_are_brought_up_to_date_at_their_first_use(shop, monkeypatch):
    c, a, server = shop
    sids = _old_shops(server, 4)
    monkeypatch.setattr(server, "START_SECONDS", 0)
    monkeypatch.setattr(server, "_prepare_rest", lambda: None)  # the background is slow today
    server._start_shops()
    assert server._SHOPS_WAITING == set(sids) and not any(_up_to_date(server, s) for s in sids)
    made, real = [], server.init_db
    monkeypatch.setattr(server, "init_db", lambda: made.append(server.shops.current()) or time.sleep(.05) or real())
    token = server._SAVING_REQUEST.set({"told": False})
    got = []

    def person():
        with server.shops.use(sids[1]), server.open_db() as conn:
            got.append(conn.execute("SELECT deals_in FROM suppliers").fetchall())
    try:
        ts = [threading.Thread(target=person) for _ in range(5)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        with server.shops.use(sids[0]), server.open_db() as conn:  # while something else is being saved
            conn.execute("SELECT deals_in FROM suppliers")
        assert server._SAVING_REQUEST.get() == {"told": False}  # the update itself is not that person's change
    finally:
        server._SAVING_REQUEST.reset(token)
    assert got == [[]] * 5 and sorted(made) == sids[:2]  # once for each shop, and nobody saw the old one
    assert server._SHOPS_WAITING == {sids[2]} and not _up_to_date(server, sids[2])


def test_the_rest_is_brought_up_to_date_in_the_background(shop, monkeypatch):
    _, _, server = shop
    sids = _old_shops(server, 4)
    monkeypatch.setattr(server, "START_SECONDS", 0)
    server._start_shops()
    for _ in range(200):
        if not server._SHOPS_WAITING:
            break
        time.sleep(.05)
    assert all(_up_to_date(server, s) for s in sids)


def test_a_shop_that_cannot_be_updated_does_not_stop_the_others(shop, monkeypatch):
    _, _, server = shop
    sids = _old_shops(server, 4)
    (server.shops.folder(sids[0]) / "stockbook.db").write_bytes(b"not a database" * 500)
    monkeypatch.setattr(server, "START_SECONDS", 0)
    server._start_shops()
    for _ in range(200):
        if not server._SHOPS_WAITING:
            break
        time.sleep(.05)
    assert not server._SHOPS_WAITING and all(_up_to_date(server, s) for s in sids[1:])


def test_every_minute_only_shops_with_something_switched_on_are_opened(shop, monkeypatch):
    _, _, server = shop
    sids = _shops(server, 4, 1)
    looked, synced, real = [], [], server._get_settings
    monkeypatch.setattr(server, "_get_settings", lambda conn, keys: looked.append(server.shops.current()) or real(conn, keys))
    monkeypatch.setattr(server, "run_tally_sync", lambda: synced.append(server.shops.current()))
    minute = lambda: (looked.clear(), server._each_shop(server._tally_auto_shop, remember_off=True))
    minute()
    assert looked == sids
    minute()
    assert looked == [] == synced
    with server.shops.use(sids[2]), server.open_db() as conn:
        server._put_settings(conn, {"tally_auto_minutes": "5"})
    minute()
    assert looked == [sids[2]] and synced == [sids[2]]
    minute()  # it is on: looked at every minute
    assert looked == [sids[2]] and len(synced) == 2
    # the two jobs don't mix up what they remember
    looked.clear()
    server._each_shop(server._gbackup_shop, remember_off=True)
    assert looked == sids
    with server.shops.use(sids[1]), server.open_db() as conn:  # still open: what it saved is only in the -wal file
        server._put_settings(conn, {"gbackup_on": "1"})
        conn.commit()
        looked.clear()
        server._each_shop(server._gbackup_shop, remember_off=True)
        assert looked == [sids[1]]


def test_the_split_name_list_is_made_once_and_always_fresh(shop, monkeypatch):
    c, a, server = shop
    one = c.post("/api/medicines", json={"name": "ROSUVAS-10MG (10TAB)"}, headers=a).json()
    c.post("/api/medicines", json={"name": "DOLO 650"}, headers=a)
    made, real = [], server._name_sent
    monkeypatch.setattr(server, "_name_sent", lambda *m: made.append(m[1]) or real(*m))
    first = c.get("/api/medicines/names", headers=a).json()
    assert c.get("/api/medicines/names", headers=a).json() == first and len(made) == 2  # the second phone: the same one
    assert c.put(f"/api/medicines/{one['id']}", json={"name": "ROSUVAS-10MG (10TAB)", "title": "ROSUVAS-10MG", "form": "CAP"}, headers=a).status_code == 200
    after = {m[0]: m for m in c.get("/api/medicines/names", headers=a).json()["items"]}
    assert after[one["id"]][4][:2] == ["ROSUVAS-10MG", "CAP"]


def test_searching_does_not_look_up_the_columns_each_time(shop):
    c, a, server = shop
    c.post("/api/medicines", json={"name": "DOLO 650"}, headers=a)
    asked = []
    with server.open_db() as conn:
        server.med_form.ready(conn)
        conn.set_trace_callback(asked.append)
        assert server._suggest_medicines("dolo", False, {"role": "admin"}, conn)
    assert asked and not [q for q in asked if "table_info" in q]
