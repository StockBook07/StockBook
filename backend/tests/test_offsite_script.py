"""Off-site backup status file (written by server-setup/offsite-backup.sh as root, read by the app):
- it lives in its own folder, owned by root, group = the app's group: folder 0750, file 0640, so the app can read it
  (Master's off-site line and the failure alerts) but can't change, replace or delete it;
- the owner, group and mode are set again on every run (the file is replaced each time);
- the app reads the new place, and the old place (data folder) until the new file exists."""
import grp
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "server-setup" / "offsite-backup.sh"


def _path_without_age(tmp_path) -> str:
    """A PATH with the usual tools but no age, so 'run' stops at "age is missing" and writes a failed status."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for d in ("/usr/local/bin", "/usr/bin", "/bin"):
        if not Path(d).is_dir():
            continue
        for f in Path(d).iterdir():
            target = bindir / f.name
            if f.name == "age" or os.path.lexists(target):
                continue
            target.symlink_to(f)
    return str(bindir)


def _run(tmp_path, group):
    conf = tmp_path / "offsite.conf"
    conf.write_text("")
    env = {"PATH": _path_without_age(tmp_path) if not (tmp_path / "bin").exists() else str(tmp_path / "bin"),
           "SB_TEST": "1", "SB_DATA_DIR": str(tmp_path / "data"), "SB_STATUS_DIR": str(tmp_path / "status"),
           "SB_OFFSITE_CONF": str(conf), "SB_APP_GROUP": group}
    (tmp_path / "data").mkdir(exist_ok=True)
    r = subprocess.run(["bash", str(SCRIPT), "run"], env=env, capture_output=True, text=True)
    assert r.returncode != 0 and "age is missing" in r.stderr, r.stderr
    return tmp_path / "status" / "offsite_status.json"


@pytest.mark.skipif(shutil.which("bash") is None or sys.platform == "win32", reason="needs bash on Linux")
def test_status_is_readable_by_the_app_group_only_and_stays_so(tmp_path):
    group = grp.getgrgid(os.getgid()).gr_name  # stands in for the app's group on a test machine
    # an older status in the data folder: its last good time must be kept
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "offsite_status.json").write_text(json.dumps({"ok": True, "last_ok": "2026-12-25T02:38:30"}))
    for _ in range(2):  # the second run replaces the file: owner, group and mode must be set again
        st = _run(tmp_path, group)
        f, d = os.stat(st), os.stat(st.parent)
        assert stat.S_IMODE(f.st_mode) == 0o640, oct(f.st_mode)
        assert stat.S_IMODE(d.st_mode) == 0o750, oct(d.st_mode)
        assert f.st_gid == os.getgid() and d.st_gid == os.getgid()
        # the group may read but not write the file, nor add, replace or delete files in the folder
        assert not f.st_mode & (stat.S_IWGRP | stat.S_IRWXO) and not d.st_mode & (stat.S_IWGRP | stat.S_IRWXO)
        if os.geteuid() == 0:
            assert f.st_uid == 0 and d.st_uid == 0
        data = json.loads(st.read_text())
        assert data["ok"] is False and "age" in data["message"] and data["last_ok"] == "2026-12-25T02:38:30"
    assert not [p for p in st.parent.iterdir() if p.name.startswith(".status-")]  # no half-written files left


@pytest.mark.skipif(shutil.which("bash") is None or sys.platform == "win32", reason="needs bash on Linux")
def test_without_the_app_group_the_status_stays_private(tmp_path):
    st = _run(tmp_path, "no-such-group-here")
    assert stat.S_IMODE(os.stat(st).st_mode) == 0o600


def test_app_reads_the_new_place_and_falls_back_to_the_old(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_multishop import setup
    server, _ = setup(tmp_path, monkeypatch)
    new = tmp_path / "st" / "offsite_status.json"
    monkeypatch.setattr(server, "OFFSITE_STATUS_FILE", new)
    assert server._offsite_status() == {}
    (server.DATA_DIR / "offsite_status.json").write_text(json.dumps({"ok": True, "message": "old place"}))
    assert server._offsite_status()["message"] == "old place"
    new.parent.mkdir()
    new.write_text(json.dumps({"ok": False, "message": "new place"}))
    assert server._offsite_status()["message"] == "new place"
