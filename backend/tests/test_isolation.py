"""A restore / test copy (STOCKBOOK_ISOLATED=1) must never reach the internet or run background jobs."""
import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]

CHECK = r'''
import os, socket, smtplib, imaplib, urllib.request
import isolation
isolation.install()
assert os.environ["STOCKBOOK_NO_BACKGROUND"] == "1"
blocked = 0
for try_it in (
    lambda: socket.create_connection(("8.8.8.8", 53), timeout=3),
    lambda: smtplib.SMTP("203.0.113.5", 587, timeout=3),
    lambda: imaplib.IMAP4_SSL("203.0.113.5", 993, timeout=3),
    lambda: urllib.request.urlopen("http://203.0.113.5/", timeout=3),
):
    try:
        try_it()
    except Exception as e:
        assert isolation.MESSAGE in str(e) or isinstance(getattr(e, "reason", None), isolation.Blocked), repr(e)
        blocked += 1
print("blocked", blocked)
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
c = socket.create_connection(srv.getsockname(), timeout=3); c.close(); srv.close()
print("local ok")
'''


def _run(code, extra_env):
    env = {**os.environ, **extra_env}
    env.pop("STOCKBOOK_NO_BACKGROUND", None)  # isolation itself must turn the jobs off
    return subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=60)


def test_isolated_copy_refuses_the_internet_but_works_locally():
    r = _run(CHECK, {"STOCKBOOK_ISOLATED": "1"})
    assert r.returncode == 0, r.stderr
    assert "blocked 4" in r.stdout and "local ok" in r.stdout


def test_normal_mode_is_untouched():
    r = _run("import socket, isolation; isolation.install(); print(getattr(socket.socket, '_sb_isolated', False))",
             {"STOCKBOOK_ISOLATED": "0"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "False"


def test_health_says_it_is_a_test_copy(tmp_path):
    code = r'''
import threading
from fastapi.testclient import TestClient
import server
with TestClient(server.app) as c:
    print(c.get("/api/health").json())
    print("threads", sorted(t.name for t in threading.enumerate()))
'''
    r = _run(code, {"STOCKBOOK_ISOLATED": "1", "STOCKBOOK_DATA_DIR": str(tmp_path)})
    assert r.returncode == 0, r.stderr[-2000:]
    assert "'isolated': True" in r.stdout
    threads = [l for l in r.stdout.splitlines() if l.startswith("threads")][0]
    for job in ("tally-auto-sync", "health-monitor", "gmail-backup", "auto-update", "upkeep"):
        assert job not in threads
