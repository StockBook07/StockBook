"""Controlled releases: servers follow a release branch (never main), a new version is test-started on
copies of the databases before switching, and the owner alone picks the channel."""
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins  # noqa: E402

import updater  # noqa: E402
import upkeep  # noqa: E402


@pytest.fixture(autouse=True)
def _stable_channel(monkeypatch):
    monkeypatch.delenv("STOCKBOOK_UPDATE_CHANNEL", raising=False)
    old = updater.channel
    updater.set_channel("stable")
    yield
    updater.channel = old


def test_channels_never_follow_main_by_default():
    assert updater.channel == "stable" and updater.branch() == "release/stable"
    assert updater.set_channel("beta") == "beta" and updater.branch() == "release/beta"
    assert upkeep.apk_branch() == "apk-files-beta"
    updater.set_channel("internal")
    assert updater.branch() == "main"
    updater.set_channel("stable")
    assert upkeep.apk_branch() == "apk-files"
    with pytest.raises(ValueError):
        updater.set_channel("production-now")


def test_owner_picks_channel_and_it_survives_a_restart(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    seen = {}
    monkeypatch.setattr(updater, "_from_github", lambda *a, **k: seen.setdefault("args", a) and "")
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        v = c.get("/api/system/version", headers=a).json()
        assert v["channel"] == "stable" and v["branch"] == "release/stable"
        assert "channel" not in c.get("/api/system/version", headers=e).json()
        assert c.put("/api/system/update-channel", json={"channel": "beta"}, headers=e).status_code == 403
        assert c.put("/api/system/update-channel", json={"channel": "nope"}, headers=a).status_code == 400
        assert c.put("/api/system/update-channel", json={"channel": "beta"}, headers=a).json() == {
            "channel": "beta", "branch": "release/beta"}
        # The check looks at the channel's branch, not main
        updater.latest_commit()
        assert seen["args"][2] == "refs/heads/release/beta"
    updater.set_channel("stable")
    server = make_app(tmp_path, monkeypatch)  # restart
    with TestClient(server.app):
        assert updater.channel == "beta"
    # .env wins over the saved choice
    monkeypatch.setenv("STOCKBOOK_UPDATE_CHANNEL", "stable")
    updater.set_channel("stable")
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app):
        assert updater.channel == "stable"


def test_nothing_released_means_no_update(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    started = []
    monkeypatch.setattr(updater, "can_update", lambda: (True, ""))
    monkeypatch.setattr(updater, "current_version", lambda: {"commit": "aaaaaaa"})
    monkeypatch.setattr(updater, "_from_github", lambda *a, **k: "")  # release/stable doesn't exist yet
    monkeypatch.setattr(updater, "start", lambda make_backup, exit_after=True: started.append(1))
    with TestClient(server.app):
        assert server.auto_update_once({}) == "newest" and not started


def _git(repo: Path, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin:/usr/local/bin"})


def test_preflight_refuses_a_version_that_cannot_start(tmp_path, monkeypatch):
    repo, data = tmp_path / "app", tmp_path / "data"
    (repo / "backend").mkdir(parents=True)
    data.mkdir()
    # Live databases (copied for the test start), a backup and a photo folder (not copied)
    for rel in ("accounts.db", "stockbook.db", "shops/2/stockbook.db", "backups/old.db"):
        p = data / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(p) as c:
            c.execute("CREATE TABLE t (x)")
    good = ("import os, pathlib\n"
            "D = pathlib.Path(os.environ['STOCKBOOK_DATA_DIR'])\n"
            "def on_startup():\n"
            "    assert (D / 'accounts.db').exists() and (D / 'shops/2/stockbook.db').exists()\n"
            "    assert not (D / 'backups').exists()\n"
            "def health():\n    return {'ok': True}\n")
    (repo / "backend" / "server.py").write_text(good)
    _git(repo, "init", "-q")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "good")
    (repo / "backend" / "server.py").write_text("raise ImportError('broken new version')\n")
    _git(repo, "commit", "-qam", "bad")
    monkeypatch.setattr(updater, "APP_DIR", repo)
    monkeypatch.setattr(updater, "DATA_DIR", data)

    updater.preflight("HEAD~1")  # starts fine on copies of the databases
    with pytest.raises(RuntimeError) as err:
        updater.preflight("HEAD")
    assert "stays on the current one" in str(err.value) and "broken new version" in str(err.value)
    # No leftovers: the test folder is removed and the live data untouched
    assert "stockbook-check" not in subprocess.run(["git", "-C", str(repo), "worktree", "list"],
                                                   capture_output=True, text=True).stdout
    assert sorted(p.name for p in data.rglob("*.db")) == ["accounts.db", "old.db", "stockbook.db", "stockbook.db"]


def test_update_history_is_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "HISTORY_FILE", tmp_path / "h.json")
    assert updater.history() == []
    for i in range(25):
        updater._remember({"from": f"a{i}", "to": f"b{i}", "branch": "release/stable", "at": "x", "result": "switched"})
    h = updater.history()
    assert len(h) == 20 and h[0]["from"] == "a24"
