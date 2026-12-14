"""Test server (staging) mode: labelled, no emails out, no Gmail backup, no self-update, and its own
Tally upload-script version; without the setting everything is as before."""
import importlib
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app  # noqa: E402


def staging_app(tmp_path, monkeypatch, on=True, agent=""):
    if on:
        monkeypatch.setenv("STOCKBOOK_STAGING", "1")
    else:
        monkeypatch.delenv("STOCKBOOK_STAGING", raising=False)
    if agent:
        monkeypatch.setenv("STOCKBOOK_AGENT_APPROVED", agent)
    else:
        monkeypatch.delenv("STOCKBOOK_AGENT_APPROVED", raising=False)
    import staging
    importlib.reload(staging)
    import monitor, gmail_backup, updater  # noqa: E401
    for m in (monitor, gmail_backup, updater):
        importlib.reload(m)
    return make_app(tmp_path, monkeypatch)


@pytest.fixture(autouse=True)
def _back_to_normal(monkeypatch):
    yield
    monkeypatch.delenv("STOCKBOOK_STAGING", raising=False)
    monkeypatch.delenv("STOCKBOOK_AGENT_APPROVED", raising=False)
    import staging
    importlib.reload(staging)


def test_staging_is_labelled_and_sends_nothing(tmp_path, monkeypatch):
    server = staging_app(tmp_path, monkeypatch, agent="5")
    import smtplib
    monkeypatch.setattr(smtplib, "SMTP", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no email on staging")))
    monkeypatch.setattr(smtplib, "SMTP_SSL", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no email on staging")))
    with TestClient(server.app) as c:
        h = c.get("/api/health").json()
        assert h["staging"] is True and "STAGING" in h["label"]
        # Email goes to the outbox file, not out
        server.monitor.send_email({"host": "smtp.example.com", "to": "someone@example.com"}, "Your code 123456", "body")
        box = tmp_path / "staging-outbox.log"
        assert "Your code 123456" in box.read_text() and "someone@example.com" in box.read_text()
        # Gmail backup is off
        with pytest.raises(RuntimeError):
            server.gmail_backup.upload("u", "p", b"x", "f.zip", "b")
        with pytest.raises(RuntimeError):
            server.gmail_backup.check_login("u", "p")
        # No self-update
        ok, why = server.updater.can_update()
        assert not ok and "test server" in why
        # This server's own Tally script version
        assert server._agent_release() == "5"


def test_without_staging_nothing_changes(tmp_path, monkeypatch):
    server = staging_app(tmp_path, monkeypatch, on=False, agent="5")
    with TestClient(server.app) as c:
        assert c.get("/api/health").json() == {"ok": True, "build": server.BUILD_ID}
        assert server._agent_release() == "4"  # the override counts only on a test server
        assert not (tmp_path / "staging-outbox.log").exists()
