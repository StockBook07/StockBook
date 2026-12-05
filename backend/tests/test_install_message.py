from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


def test_admin_can_edit_and_reset_install_message(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        assert c.get("/api/install-message", headers=a).json() == {"text": ""}  # standard message
        r = c.put("/api/install-message", json={"text": "Line 1\r\nLine 2\n"}, headers=a)
        assert r.json() == {"text": "Line 1\nLine 2"}
        assert c.get("/api/install-message", headers=a).json()["text"] == "Line 1\nLine 2"
        # Employees can't see or change it
        assert c.get("/api/install-message", headers=e).status_code == 403
        assert c.put("/api/install-message", json={"text": "x"}, headers=e).status_code == 403
        assert c.put("/api/install-message", json={"text": ""}, headers=a).json() == {"text": ""}
