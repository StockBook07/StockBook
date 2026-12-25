"""The off-site backup script's status file must be readable by the app (it runs as another user than root):
otherwise Master says "off-site backup is not set up" and a failed off-site backup is never reported."""
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "server-setup" / "offsite-backup.sh"


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_status_file_is_readable_by_the_app(tmp_path):
    conf = tmp_path / "offsite.conf"
    conf.write_text("")
    # A PATH with every usual tool except age, so the run stops at "age is missing" and writes a status
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for d in ("/usr/local/bin", "/usr/bin", "/bin"):
        for f in Path(d).iterdir() if Path(d).is_dir() else []:
            if f.name != "age" and not (bindir / f.name).exists():
                (bindir / f.name).symlink_to(f)
    env = {"PATH": str(bindir), "SB_TEST": "1", "SB_DATA_DIR": str(tmp_path), "SB_OFFSITE_CONF": str(conf)}
    r = subprocess.run(["bash", str(SCRIPT), "run"], env=env, capture_output=True, text=True)
    assert r.returncode != 0 and "age is missing" in r.stderr
    st = tmp_path / "offsite_status.json"
    assert st.exists()
    mode = stat.S_IMODE(os.stat(st).st_mode)
    assert mode & stat.S_IROTH, oct(mode)
    assert '"ok": false' in st.read_text()
