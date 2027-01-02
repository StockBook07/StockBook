"""A restore stopped on the way (Prompt 4, P4-R3): the entries of a backup are never here without their photos."""
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


@pytest.fixture()
def shop(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app, raise_server_exceptions=False) as c:
        a, _, _ = logins(c)
        server.PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
        names = [f"p{i}.jpg" for i in range(4)]
        for n in names:
            (server.PHOTOS_DIR / n).write_bytes(n.encode() * 100)
        c.post("/api/medicines", json={"name": "FROMBACKUP"}, headers=a)
        raw = c.get("/api/backup/download", headers=a).content
        assert set(names) <= {n[7:] for n in zipfile.ZipFile(io.BytesIO(raw)).namelist() if n.startswith("photos/")}
        for n in names[1:]:
            (server.PHOTOS_DIR / n).unlink()
        (server.PHOTOS_DIR / "p0.jpg").write_bytes(b"newer")
        with server.open_db() as conn:
            conn.execute("DELETE FROM medicines")
        yield c, a, server, names, lambda: c.post("/api/backup/restore", files={"file": ("b.zip", raw)}, headers=a)


def _restored(server):
    with server.open_db() as conn:
        return conn.execute("SELECT count(*) FROM medicines WHERE name = 'FROMBACKUP'").fetchone()[0] == 1


def _photos(server):
    return sorted(p.name for p in server.PHOTOS_DIR.iterdir())


def test_stopped_right_after_the_database_all_photos_are_there(shop, monkeypatch):
    _, _, server, names, restore = shop
    real = server.backup.replace_data
    monkeypatch.setattr(server.backup, "replace_data", lambda *x: (real(*x), 1 / 0))  # the server stops here
    assert restore().status_code == 500
    assert _restored(server) and _photos(server) == names
    assert (server.PHOTOS_DIR / "p0.jpg").read_bytes() == b"newer"  # a photo that is here is never replaced


def test_when_photos_do_not_fit_nothing_is_changed(shop, monkeypatch):
    _, _, server, names, restore = shop
    real, done = server.os.replace, []

    def full(a, b):
        if str(b).endswith(".jpg"):
            if len(done) == 2:
                raise OSError(28, "No space left on device")
            done.append(b)
        return real(a, b)
    monkeypatch.setattr(server.os, "replace", full)
    r = restore()
    assert r.status_code == 500 and "nothing was changed" in r.json()["detail"]
    assert not _restored(server) and [p for p in _photos(server) if p.endswith(".jpg")] == ["p0.jpg"]
    monkeypatch.setattr(server.os, "replace", real)
    assert restore().status_code == 200 and _restored(server) and [p for p in _photos(server) if p.endswith(".jpg")] == names
