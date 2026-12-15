"""A live server's logins and Tally key do not work on a test server, and the other way round: each server makes
its own sign-in secret and keys in its own data folder. The API needs a login on a test server as on the live one."""
import importlib
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app  # noqa: E402


def creds(server):
    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]
        key = c.post("/api/keys/tally_push_key/show", headers={"Authorization": "Bearer " + tok}, json={"admin_password": "pw1234"}).json()["key"]
    return tok, key


def test_live_and_test_server_credentials_do_not_cross(tmp_path, monkeypatch):
    live_dir, test_dir = tmp_path / "live", tmp_path / "test"
    live_dir.mkdir(); test_dir.mkdir()
    monkeypatch.delenv("STOCKBOOK_STAGING", raising=False)
    live = make_app(live_dir, monkeypatch)
    live_tok, live_key = creds(live)
    monkeypatch.setenv("STOCKBOOK_STAGING", "1")
    import staging
    importlib.reload(staging)
    test = make_app(test_dir, monkeypatch)   # same admin name and password on purpose
    test_tok, test_key = creds(test)
    assert (live_dir / "jwt_secret.txt").read_text() != (test_dir / "jwt_secret.txt").read_text()
    assert live_key != test_key

    with TestClient(test.app) as c:
        # No login: refused; the live server's login and Tally key: refused
        assert c.get("/api/logs").status_code == 401
        assert c.get("/api/logs", headers={"Authorization": "Bearer " + live_tok}).status_code == 401
        assert c.get("/api/tally/push-state", headers={"X-Stockbook-Key": live_key}).status_code == 401
        assert c.get("/api/logs", headers={"Authorization": "Bearer " + test_tok}).status_code == 200
        # Too many wrong passwords: the login waits (same protection as live)
        for _ in range(test.LOGIN_MAX_PER_USER):
            c.post("/api/auth/login", json={"username": "papa", "password": "wrong"})
        assert c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).status_code == 429

    monkeypatch.delenv("STOCKBOOK_STAGING", raising=False)
    importlib.reload(staging)
    live = make_app(live_dir, monkeypatch)
    with TestClient(live.app) as c:
        assert c.get("/api/logs", headers={"Authorization": "Bearer " + test_tok}).status_code == 401
        assert c.get("/api/tally/push-state", headers={"X-Stockbook-Key": test_key}).status_code == 401
        assert c.get("/api/logs", headers={"Authorization": "Bearer " + live_tok}).status_code == 200
