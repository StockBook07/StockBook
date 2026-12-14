import subprocess
from pathlib import Path

import pytest

import updater


@pytest.fixture(autouse=True)
def _follow_main(monkeypatch):
    """These tests are about reaching GitHub; the 'internal' channel follows main (release branches: test_release_channels)."""
    monkeypatch.setattr(updater, "channel", "internal")


def _sh(cwd, *args):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


def _repo(tmp_path: Path):
    """A 'GitHub' repository and the server's copy of it."""
    hub, app = tmp_path / "hub.git", tmp_path / "app"
    work = tmp_path / "work"
    _sh(tmp_path, "git", "init", "-q", "--bare", "-b", "main", str(hub))
    _sh(tmp_path, "git", "clone", "-q", str(hub), str(work))
    for cmd in (["git", "config", "user.email", "t@t"], ["git", "config", "user.name", "t"]):
        _sh(work, *cmd)
    (work / "a.txt").write_text("1")
    _sh(work, "git", "add", "."); _sh(work, "git", "commit", "-qm", "one"); _sh(work, "git", "push", "-q", "origin", "main")
    _sh(tmp_path, "git", "clone", "-q", str(hub), str(app))
    (work / "a.txt").write_text("2")
    _sh(work, "git", "commit", "-qam", "two"); _sh(work, "git", "push", "-q", "origin", "main")
    newest = subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=work, capture_output=True, text=True).stdout.strip()
    return app, newest


def test_new_version_is_seen_and_fetched(tmp_path, monkeypatch):
    app, newest = _repo(tmp_path)
    monkeypatch.setattr(updater, "APP_DIR", app)
    monkeypatch.setattr(updater, "KEY_DIR", tmp_path / "keys")
    assert updater.latest_commit() == newest and updater.needs_access is False
    updater._from_github("fetch", "--depth", "1", "{src}", "main")
    updater._git("reset", "--hard", "FETCH_HEAD")
    assert (app / "a.txt").read_text() == "2"


def test_private_repository_asks_for_an_access_key(tmp_path, monkeypatch):
    app, _ = _repo(tmp_path)
    monkeypatch.setattr(updater, "APP_DIR", app)
    monkeypatch.setattr(updater, "KEY_DIR", tmp_path / "keys")
    real = updater._git

    def refused(*args, **kw):
        if args and args[0] in ("ls-remote", "fetch"):
            raise RuntimeError("fatal: could not read Username for 'https://github.com': No such device or address")
        return real(*args, **kw)
    monkeypatch.setattr(updater, "_git", refused)
    assert updater.latest_commit() == ""
    assert updater.needs_access is True
    _sh(app, "git", "remote", "set-url", "origin", "https://github.com/StockBook07/StockBook.git")
    info = updater.access_info()
    assert info["needs_key"] and info["public_key"] == ""
    assert info["add_url"] == "https://github.com/StockBook07/StockBook/settings/keys/new"
    # with a key, the server tries GitHub over SSH first, then the usual address
    keys = tmp_path / "keys"; keys.mkdir()
    (keys / "id_ed25519").write_text("secret"); (keys / "id_ed25519.pub").write_text("ssh-ed25519 AAAA stockbook-server")
    srcs = [s for s, _ in updater._sources()]
    assert srcs == ["git@github.com:StockBook07/StockBook.git", "ssh://git@ssh.github.com:443/StockBook07/StockBook.git", "origin"]
    assert updater.access_info()["public_key"] == "ssh-ed25519 AAAA stockbook-server"
