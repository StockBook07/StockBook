"""Admins can see the passwords they set (eye icon) and change anyone's, their own included."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_view_and_change_passwords(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        users = {u["username"]: u for u in c.get("/api/users", headers=a).json()}
        ravi, papa = users["ravi"], users["papa"]
        assert ravi["password_saved"] is True
        # Sealed in the database, never plain
        with server.open_db() as conn:
            stored = conn.execute("SELECT password_view FROM users WHERE id = ?", (ravi["id"],)).fetchone()[0]
        assert stored and "p123" not in stored
        assert c.get(f"/api/users/{ravi['id']}/password", headers=e).status_code == 403
        assert c.get(f"/api/users/{ravi['id']}/password", headers=a).json() == {"password": "p123"}

        # Change an employee's password: old one stops working, new one is shown
        assert c.put(f"/api/users/{ravi['id']}/password", json={"password": "new-ravi"}, headers=a).json() == {"ok": True}
        assert c.get("/api/auth/me", headers=e).status_code == 401
        assert c.post("/api/auth/login", json={"username": "ravi", "password": "new-ravi"}).status_code == 200
        assert c.get(f"/api/users/{ravi['id']}/password", headers=a).json()["password"] == "new-ravi"

        # Change my own (admin) password: this device stays logged in with the new token
        r = c.put(f"/api/users/{papa['id']}/password", json={"password": "papa-new"}, headers=a).json()
        assert r["ok"] and r["token"]
        assert c.get("/api/auth/me", headers=a).status_code == 401  # old token signed out
        a2 = {"Authorization": "Bearer " + r["token"]}
        assert c.get("/api/auth/me", headers=a2).status_code == 200
        assert c.post("/api/auth/login", json={"username": "papa", "password": "papa-new"}).status_code == 200

        # Looking at a password is written in the activity log
        acts = [x["action"] for x in c.get("/api/activity", headers=a2).json()]
        assert "Looked at a password" in acts

        # A password saved before this existed: shown as not saved
        with server.open_db() as conn:
            conn.execute("UPDATE users SET password_view = NULL WHERE id = ?", (ravi["id"],))
        assert c.get(f"/api/users/{ravi['id']}/password", headers=a2).json() == {"password": None}
        assert server.unseal_password(server.seal_password("ठीक है 123")) == "ठीक है 123"
        assert server.unseal_password("garbage") is None
