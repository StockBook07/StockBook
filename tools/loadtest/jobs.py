"""How long the background jobs that visit every shop take, for the made-up shops in FOLDER (see make_shops.py).
    python jobs.py FOLDER"""
import json, logging, os, sys, time
from pathlib import Path

base = Path(sys.argv[1]).resolve()
if not (base / "logins.json").exists():
    sys.exit("Only for a folder made by make_shops.py")
os.environ.update(STOCKBOOK_DATA_DIR=str(base), STOCKBOOK_NO_BACKGROUND="1", STOCKBOOK_ISOLATED="1", ADMIN_PASSWORD="load-Test-1")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
logging.disable(logging.CRITICAL)
import server  # noqa: E402

ids, out = server.shops.all_ids(), {}


def timed(name, job, shops):
    t, c = time.perf_counter(), time.process_time()
    job()
    out[name] = {"shops": shops, "milliseconds a shop": round((time.perf_counter() - t) * 1000 / shops, 2),
                 "processor ms a shop": round((time.process_time() - c) * 1000 / shops, 2)}


for when in ("first minute", "every next minute"):
    timed(f"Tally: anything due? ({when})", lambda: server._each_shop(server._tally_auto_shop, remember_off=True), len(ids))
    timed(f"Gmail backup: anything due? ({when})", lambda: server._each_shop(server._gbackup_shop, remember_off=True), len(ids))
timed("health check: is every shop backed up?", server._every_shop_backup, len(ids))
some = ids[:200]


def backups():
    for sid in some:
        with server.shops.care_for(sid):
            server._backup_shop()


timed("nightly backup", backups, len(some))
timed("weekly clean-up", lambda: [server.upkeep._vacuum(server.shops.db_path(s)) for s in some], len(some))
size = [sum(f.stat().st_size for f in (server.shops.folder(s) / "backups").rglob("*") if f.is_file()) for s in some if s != 1]
out["one night's backup of a shop, MB"] = round(sum(size) / len(size) / 1e6, 2)
print(json.dumps(out, indent=1))
