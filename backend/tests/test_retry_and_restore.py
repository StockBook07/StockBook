"""Batch 4.3: a change is never done twice by itself, "saved" is only said once it is on the disk,
and a restore never starts before today's data is safely put aside."""
import os
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backup  # noqa: E402
import migrations  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from test_multishop import H, setup  # noqa: E402

ENTRY = {"medicine_name": "Dolo 650", "quantity": "2", "category": "ethical"}
WHO = ("employee", "background", "tally", "program")
BACKEND = Path(__file__).resolve().parents[1]


def _login(c):
    return H(c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"])


def _names(path):
    c = sqlite3.connect(path)
    try:
        return [r[0] for r in c.execute("SELECT client_id FROM logs ORDER BY client_id")]
    finally:
        c.close()


def _copy(server, to):
    a, b = server.connect(), sqlite3.connect(to)
    a.backup(b)
    a.close()
    b.close()


def _add(c, a, name):
    r = c.post("/api/logs", json=dict(ENTRY, client_id=name, medicine_name=f"Med {name}"), headers=a)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _locked(monkeypatch, server):
    real = server.connect
    monkeypatch.setattr(server, "connect", lambda: (lambda k: (k.execute("PRAGMA busy_timeout = 200"), k)[1])(real()))
    return real


# ---------- Point 2: saving and repeating ----------
def test_saved_is_only_said_when_it_is_on_the_disk(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app, raise_server_exceptions=False) as c:
        a = _login(c)
        real = server._settle_undo

        def full(conn):
            if conn.total_changes:
                raise sqlite3.OperationalError("database or disk is full")
            return real(conn)
        monkeypatch.setattr(server, "_settle_undo", full)
        r = c.post("/api/logs", json=dict(ENTRY, client_id="x"), headers=a)
        assert r.status_code == 500 and "x-stockbook-not-saved" not in r.headers
        assert _names(server.DB_PATH) == []


def test_every_route_saves_before_it_answers():
    for f in BACKEND.glob("*.py"):
        assert "Depends(get_db)" not in f.read_text(encoding="utf-8"), f.name


def test_busy_says_not_saved_only_when_nothing_was_saved(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app, raise_server_exceptions=False) as c:
        a = _login(c)
        real = _locked(monkeypatch, server)
        holder = real()
        holder.execute("BEGIN IMMEDIATE")
        r = c.post("/api/logs", json=dict(ENTRY, client_id="x"), headers=a)
        assert r.status_code == 503 and r.headers["x-stockbook-not-saved"] == "1"
        holder.rollback()
        holder.close()
        # A part was saved in the middle (as the Tally upload does), then the database was busy
        was = server._set_log_suppliers

        def part(conn, *more):
            was(conn, *more)
            conn.commit()
            raise sqlite3.OperationalError("database is locked")
        monkeypatch.setattr(server, "_set_log_suppliers", part)
        r = c.post("/api/logs", json=dict(ENTRY, client_id="y"), headers=a)
        assert r.status_code == 500 and "x-stockbook-not-saved" not in r.headers
        assert _names(server.DB_PATH) == ["y"]


def test_a_change_sent_again_is_done_once(tmp_path, monkeypatch):
    """The answer to a change got lost; meanwhile a colleague changed the same entry. The phone sends its change
    again with the same key: the colleague's change stays."""
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = _login(c)
        lid = _add(c, a, "one")
        mine = dict(a, **{"X-Stockbook-Change": "q-1", "X-Stockbook-Live": "1"})
        assert c.put(f"/api/logs/{lid}/urgent", json={"urgent": True}, headers=mine).status_code == 200
        assert c.put(f"/api/logs/{lid}/urgent", json={"urgent": False}, headers=a).status_code == 200
        r = c.put(f"/api/logs/{lid}/urgent", json={"urgent": True}, headers=mine)
        assert r.status_code == 200 and r.json()["already_done"] is True
        with server.open_db() as conn:
            assert conn.execute("SELECT urgent FROM logs").fetchone()[0] == 0
        # Refused changes are not remembered as done
        gone = dict(a, **{"X-Stockbook-Change": "q-2", "X-Stockbook-Live": "1"})
        for _ in range(2):
            assert c.put("/api/logs/nope/urgent", json={"urgent": True}, headers=gone).status_code == 404
        # A delete whose answer got lost
        d = dict(a, **{"X-Stockbook-Change": "q-3", "X-Stockbook-Live": "1"})
        assert c.delete(f"/api/logs/{lid}", headers=d).status_code == 200
        assert c.delete(f"/api/logs/{lid}", headers=d).json()["already_done"] is True


def test_the_same_change_twice_at_the_same_moment(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a = _login(c)
        lid = _add(c, a, "one")
        h, out = dict(a, **{"X-Stockbook-Change": "q-9", "X-Stockbook-Live": "1"}), []
        go = threading.Barrier(6)

        def send():
            go.wait()
            out.append(c.put(f"/api/logs/{lid}", json={"order_qty": "5"}, headers=h))
        ts = [threading.Thread(target=send) for _ in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert [r.status_code for r in out] == [200] * 6
        assert sum(1 for r in out if not r.json().get("already_done")) == 1


@pytest.fixture(autouse=True)
def own_backup_folder(tmp_path, monkeypatch):
    """Not the shared backend/backups: other test runs write there too."""
    monkeypatch.setattr(backup, "local_dir", lambda: tmp_path / "own-backups")


# ---------- Point 3: backups and restore ----------
def test_backups_are_private_and_never_half(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        _add(c, _login(c), "one")
        folder = tmp_path / "copies"
        folder.mkdir()
        old = folder / "stockbook-2026-12-30_000000.db"
        old.write_bytes(b"x")
        os.chmod(old, 0o644)
        st = backup.run_backup(server.DB_PATH, tmp_path / "none", tmp_path, local=folder)
        for f in (old, folder / st["file"]):
            assert stat.S_IMODE(f.stat().st_mode) == 0o600
        assert _names(folder / st["file"]) == ["one"]

        def broken(*_a):
            raise OSError("No space left on device")
        monkeypatch.setattr(backup, "_flush", broken)
        before = sorted(p.name for p in folder.iterdir())
        with pytest.raises(OSError):
            backup.run_backup(server.DB_PATH, tmp_path / "none", tmp_path, local=folder)
        assert sorted(p.name for p in folder.iterdir()) == before


def _ready(tmp_path, monkeypatch, c, server):
    a = _login(c)
    _add(c, a, "one")
    good = tmp_path / "good.db"
    _copy(server, good)
    _add(c, a, "two")
    return a, good


def test_restore_stops_when_the_current_data_cannot_be_kept(tmp_path, monkeypatch, capsys):
    server, _ = setup(tmp_path, monkeypatch)
    import manage
    monkeypatch.setattr(manage, "server", server)
    with TestClient(server.app) as c:
        a, good = _ready(tmp_path, monkeypatch, c, server)

        def full(*_a, **_k):
            raise OSError("No space left on device")
        monkeypatch.setattr(backup, "run_backup", full)
        monkeypatch.setattr(backup, "keep_exact", full)
        r = c.post("/api/backup/restore", files={"file": ("b.db", good.read_bytes())}, headers=a)
        assert r.status_code == 500 and "nothing was changed" in r.json()["detail"]
        assert _names(server.DB_PATH) == ["one", "two"]
        assert manage.cmd_restore(str(good)) == 1 and "Nothing was changed" in capsys.readouterr().out
        assert _names(server.DB_PATH) == ["one", "two"]
        assert not list(server.DB_PATH.parent.glob("*restoring*"))


def test_a_damaged_safety_backup_is_noticed_and_an_exact_copy_kept(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, good = _ready(tmp_path, monkeypatch, c, server)
        real = backup.run_backup

        def damaged(*args, **k):
            st = real(*args, **k)
            (Path(st["local_dir"]) / st["file"]).write_bytes(b"rubbish" * 999)
            return st
        monkeypatch.setattr(backup, "run_backup", damaged)
        assert c.post("/api/backup/restore", files={"file": ("b.db", good.read_bytes())}, headers=a).status_code == 200
        kept = list(server.DB_PATH.parent.glob("stockbook-before-restore-*.db"))
        assert len(kept) == 1 and _names(kept[0]) == ["one", "two"]
        assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in server.DB_PATH.parent.glob("stockbook-before-restore-*"))
        assert _names(server.DB_PATH) == ["one"]


def test_changes_still_in_the_wal_are_kept_on_both_sides(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    import manage
    monkeypatch.setattr(manage, "server", server)
    with TestClient(server.app) as c:
        a, good = _ready(tmp_path, monkeypatch, c, server)
        # The backup has its newest entry only in its own -wal file; the current data too
        src, cur = sqlite3.connect(good), sqlite3.connect(server.DB_PATH)
        for k, name in ((src, "in-wal"), (cur, "three")):
            k.execute("PRAGMA journal_mode = WAL")
            k.execute("PRAGMA wal_autocheckpoint = 0")
            k.execute("UPDATE logs SET client_id = ? WHERE client_id = 'one'", (name,))
            k.commit()
        exact = backup.keep_exact(server.DB_PATH)
        assert _names(exact) == ["three", "two"]
        assert manage.cmd_restore(str(good)) == 0
        assert _names(server.DB_PATH) == ["in-wal"]
        src.close()
        cur.close()
        newest = max(Path(backup.local_dir()).glob("stockbook-*.db"))
        assert _names(newest) == ["three", "two"]


@pytest.mark.parametrize("way", ["app", "command line"])
def test_nobody_can_save_between_the_safety_backup_and_the_restore(tmp_path, monkeypatch, way):
    """Phones, the Tally upload, a background job and another program all try to save the whole time. What was answered
    as saved is in the safety backup or in the data afterwards; nothing gets in between the two."""
    server, _ = setup(tmp_path, monkeypatch)
    import manage
    monkeypatch.setattr(manage, "server", server)
    with TestClient(server.app, raise_server_exceptions=False) as c:
        a, good = _ready(tmp_path, monkeypatch, c, server)
        saved, stop, inside, late, kept = [], threading.Event(), threading.Event(), [], []

        def keep_on(name, save):
            n = 0
            while not stop.is_set():
                n += 1
                was_inside = inside.is_set()
                if save(f"{name}-{n}"):
                    saved.append(f"{name}-{n}")
                    if was_inside and inside.is_set():
                        late.append(f"{name}-{n}")  # started and ended inside the closed time
                stop.wait(0.01)

        def employee(n):
            return c.post("/api/logs", json=dict(ENTRY, client_id=n, medicine_name=f"Med {n}"), headers=a).status_code == 200

        def background(n):
            try:
                with server.open_db() as conn:
                    conn.execute("INSERT INTO tally_bills (key, imported_at) VALUES (?, 'x')", (n,))
                return True
            except sqlite3.OperationalError:
                return False

        def tally(n):  # the upload's own saving code, a batch at a time with its rests in between
            try:
                with server.open_db() as conn:
                    conn.execute("INSERT INTO tally_bills (key, imported_at) VALUES (?, 'x')", (n,))
                    server._rest(conn)
                return True
            except sqlite3.OperationalError:
                return False

        other = tmp_path / "other.txt"
        program = subprocess.Popen([sys.executable, "-c", """
import sqlite3, sys, time
n = 0
while True:
    n += 1
    try:
        c = sqlite3.connect(sys.argv[1], timeout=20)
        c.execute("INSERT INTO tally_bills (key, imported_at) VALUES (?, 'x')", (f"program-{n}",))
        c.commit()
        c.close()
        print(f"program-{n}", file=open(sys.argv[2], "a"), flush=True)
    except sqlite3.Error:
        pass
    time.sleep(0.01)
""", str(server.DB_PATH), str(other)])
        real = backup.keep_current

        def slow(*args, **k):
            inside.set()
            before = other.read_text() if other.exists() else ""
            path = real(*args, **k)
            time.sleep(1.5)  # plenty of time for everyone to try after the backup
            after = other.read_text() if other.exists() else ""
            late.extend(after[len(before):].split()[1:])  # the first may have been saved just before, and only noted now
            kept.append(path)
            inside.clear()
            return path
        monkeypatch.setattr(backup, "keep_current", slow)
        ts = [threading.Thread(target=keep_on, args=x) for x in (("employee", employee), ("background", background), ("tally", tally))]
        [t.start() for t in ts]

        def all_save_once_more():  # however slow this computer is
            def count(who):
                return sum(x.startswith(who) for x in saved + (other.read_text().split() if other.exists() else []))
            had, until = {w: count(w) for w in WHO}, time.monotonic() + 30
            while any(count(w) < had[w] + 2 for w in WHO) and time.monotonic() < until:
                time.sleep(0.05)
        try:
            all_save_once_more()
            if way == "app":
                r = c.post("/api/backup/restore", files={"file": ("b.db", good.read_bytes())}, headers=a)
                assert r.status_code == 200, r.text
            else:
                assert manage.cmd_restore(str(good)) == 0
            all_save_once_more()
        finally:
            stop.set()
            [t.join() for t in ts]
            program.terminate()
            program.wait()

        def everything(path):
            k = sqlite3.connect(path)
            try:
                return {r[0] for r in k.execute("SELECT client_id FROM logs UNION SELECT key FROM tally_bills")}
            finally:
                k.close()
        assert late == [] and len(kept) == 1
        old, new = everything(kept[0]), everything(server.DB_PATH)
        said = set(saved) | set(other.read_text().split())
        assert said - old - new == set(), "answered as saved, but in neither"
        assert {"one", "two"} <= old and "one" in new and "two" not in new
        for who in WHO:  # each of them saved before and after
            assert any(x.startswith(who) for x in old) and any(x.startswith(who) for x in new), who


def test_restore_gives_up_when_the_database_stays_busy(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, good = _ready(tmp_path, monkeypatch, c, server)
        monkeypatch.setattr(backup, "WAIT_FOR_LOCK", 0.3)
        monkeypatch.setattr(backup, "keep_current", lambda *_a: pytest.fail("the safety backup needs the lock first"))
        holder = server.connect()
        holder.execute("BEGIN IMMEDIATE")
        r = c.post("/api/backup/restore", files={"file": ("b.db", good.read_bytes())}, headers=a)
        assert r.status_code == 500 and "nothing was changed" in r.json()["detail"]
        holder.rollback()
        holder.close()
        assert _names(server.DB_PATH) == ["one", "two"]


def test_two_backups_in_the_same_second_are_both_kept(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        _add(c, _login(c), "one")
        files = [backup.run_backup(server.DB_PATH, tmp_path / "none", tmp_path, local=tmp_path / "copies")["file"] for _ in range(4)]
        assert len(set(files)) == 4 and all(_names(tmp_path / "copies" / f) == ["one"] for f in files)


KILL = """
import os, sqlite3, sys
sys.path.insert(0, sys.argv[1])
import backup
from pathlib import Path
db, new, at = Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4])
n = 0
def tick(*_):
    global n
    n += 1
    if n == at:
        os._exit(9)
sys.addaudithook(lambda e, a: tick() if e in ("open", "os.rename", "os.remove", "sqlite3.connect", "os.chmod") else None)
backup.PAGES, backup.on_pages = 1, tick
backup.replace_data(db, new, lambda: backup.keep_current(db, db.parent / "photos", db.parent, db.parent / "b"))
print("finished", n)
"""


@pytest.mark.parametrize("damaged", [False, True])
def test_killed_at_any_moment_the_data_is_the_old_or_the_new(tmp_path, damaged):
    def make(path, names):
        c = sqlite3.connect(path)
        c.execute("PRAGMA journal_mode = WAL")
        c.execute("CREATE TABLE logs (client_id TEXT, pad TEXT)")
        c.executemany("INSERT INTO logs VALUES (?, ?)", [(n, "x" * 3000) for n in names])
        c.commit()
        c.close()
    script = tmp_path / "kill.py"
    script.write_text(KILL)
    at, seen = 1, set()
    while True:
        d = tmp_path / f"run{at}"
        d.mkdir()
        db, new = d / "stockbook.db", d / "new.db"
        make(db, ["old"] * 4)
        make(new, ["new"] * 4)
        if damaged:
            db.write_bytes(b"not a database at all" * 500)
        was = db.read_bytes()
        r = subprocess.run([sys.executable, str(script), str(BACKEND), str(db), str(new), str(at)], capture_output=True, text=True)
        if damaged and db.read_bytes() == was:
            seen.add("old")
        else:
            now = _names(db)
            assert now in (["old"] * 4, ["new"] * 4), (at, now)
            seen.add(now[0])
            c = sqlite3.connect(db)
            assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            c.close()
            if now[0] == "new" and damaged:
                assert any(p.read_bytes() == was for p in d.glob("stockbook-before-restore-*.db"))
            if now[0] == "new" and not damaged:
                assert any(_names(p) == ["old"] * 4 for p in (d / "b").glob("stockbook-*.db"))
        # Whatever is left over: trying again simply works
        if r.returncode == 9 and at % 5 == 0:
            again = subprocess.run([sys.executable, str(script), str(BACKEND), str(db), str(new), "0"], capture_output=True, text=True)
            assert again.returncode == 0, again.stderr
            assert _names(db) == ["new"] * 4
        if r.returncode == 0:
            break
        assert r.returncode == 9, r.stderr
        at += 1
    assert seen == {"old", "new"} and at > 10


def test_the_new_step_adds_only_a_table(tmp_path, monkeypatch):
    server, _ = setup(tmp_path, monkeypatch)
    with TestClient(server.app):
        with server.open_db() as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == migrations.STEPS[-1].version == 5
            assert conn.execute("SELECT COUNT(*) FROM done_changes").fetchone()[0] == 0
            assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 0  # not enforced until old links are checked
