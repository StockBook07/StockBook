"""Tests never sign in to a real mail server: the login checks succeed unless a test says otherwise."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def _no_real_mail_logins(monkeypatch):
    import gmail_backup
    import monitor
    monkeypatch.setattr(monitor, "check_login", lambda cfg: None)
    monkeypatch.setattr(gmail_backup, "check_login", lambda user, pw: None)
