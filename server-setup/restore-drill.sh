#!/usr/bin/env bash
# Stockbook - restore drill: open an off-site backup and run the app from it, cut off from the internet.
#
#   bash restore-drill.sh BACKUP.tar.gz.age PRIVATE-KEY-FILE
#
# Run it on a TEST machine (staging server or a spare Linux box), never on the live server, and only
# with the owner's approval when the backup holds real shop data. Nothing is sent anywhere:
#   - the app runs with STOCKBOOK_ISOLATED=1: no emails, no Gmail backups, no Tally pulls, no Gemini, no
#     updates, no background jobs, and any internet connection is refused; the pages show "TEST COPY";
#   - it listens only on 127.0.0.1 (this machine), never on the network;
#   - the Tally computers keep sending to the real server, because they only know its address.
#
# It prints: each database checked against INVENTORY.txt, how long the restore took (recovery time),
# how old the data is (data age), and whether the app answers and logs in (if DRILL_USER/DRILL_PASS given).
# KEEP=1 leaves the app running on http://127.0.0.1:${PORT:-8099} to look around; Ctrl-C stops it.
# The opened copy is deleted at the end (it holds every record and the login key).
set -euo pipefail
umask 077
BACKUP="${1:-}"; KEY="${2:-}"
[ -f "$BACKUP" ] && [ -f "$KEY" ] || { echo "Use: bash $0 BACKUP.tar.gz.age PRIVATE-KEY-FILE"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="${APP_DIR:-$(dirname "$HERE")}/backend"
PY="${PYTHON:-$( [ -x "$APP/.venv/bin/python" ] && echo "$APP/.venv/bin/python" || echo python3)}"
PORT="${PORT:-8099}"
die() { echo "STOP: $*" >&2; exit 1; }
[ -f "$APP/server.py" ] || die "Stockbook app not found in $APP (set APP_DIR)"
command -v age >/dev/null || die "age is missing (v1.3 or newer for post-quantum keys)"

START=$(date +%s)
W=$(mktemp -d); APPPID=""
cleanup() { [ -n "$APPPID" ] && kill "$APPPID" 2>/dev/null || true; rm -rf "$W"; }
trap cleanup EXIT

echo "1. Opening the locked copy with the private key"
age -d -i "$KEY" -o "$W/b.tar.gz" "$BACKUP" || die "the key does not open this backup"
mkdir "$W/x"; tar -xzf "$W/b.tar.gz" -C "$W/x"; rm -f "$W/b.tar.gz"
[ -f "$W/x/INVENTORY.txt" ] || die "no INVENTORY.txt inside: not a Stockbook off-site backup"

echo "2. Checking every database against INVENTORY.txt and putting it back in place"
"$PY" - "$W/x" "$W/data" <<'PY'
import hashlib, pathlib, shutil, sqlite3, sys
x, data = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
data.mkdir()
want = {}
for line in (x / "INVENTORY.txt").read_text().splitlines():
    parts = line.split()
    if parts and parts[0].endswith(".db"):
        want[parts[0]] = dict(p.split("=", 1) for p in parts[1:] if "=" in p)
bad = 0
for name, info in want.items():
    f = x / name
    sha = hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else "missing"
    ok = sqlite3.connect(str(f)).execute("PRAGMA integrity_check").fetchone()[0] if f.exists() else "missing"
    same = sha == info.get("sha256")
    print(f"   {name}: checksum {'same' if same else 'DIFFERENT'}, integrity {ok}")
    bad += (not same) or ok != "ok"
    parts = name[: -len(".db")].split("__")          # stockbook / accounts / shops__2__stockbook
    dst = data.joinpath(*parts[:-1], parts[-1] + ".db")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(f, dst)
if (x / "jwt_secret.txt").exists():
    shutil.copy2(x / "jwt_secret.txt", data / "jwt_secret.txt")
else:
    print("   WARNING: no jwt_secret.txt: logins work, but saved passwords and keys (Gmail etc.) won't open")
for p in (x / "photos").glob("*") if (x / "photos").exists() else []:
    rel = p.name.split("__")                          # photos / shops__2__photos
    shutil.copytree(p, data.joinpath(*rel), dirs_exist_ok=True)
sys.exit(1 if bad else 0)
PY

echo "3. Starting the app as a TEST COPY (no internet, only on this machine)"
( cd "$APP" && STOCKBOOK_ISOLATED=1 STOCKBOOK_NO_BACKGROUND=1 STOCKBOOK_DATA_DIR="$W/data" STOCKBOOK_SELF_UPDATE=0 \
  exec "$PY" -m uvicorn server:app --host 127.0.0.1 --port "$PORT" --log-level warning ) &
APPPID=$!
for _ in $(seq 1 60); do
  H=$(curl -s -m 2 "http://127.0.0.1:$PORT/api/health" || true)
  [[ "$H" == *'"ok":true'* ]] && break; sleep 1
done
[[ "$H" == *'"isolated":true'* ]] || die "the app did not start as a test copy (answer: ${H:-none})"
READY=$(date +%s)
echo "   the app answers: $H"

if [ -n "${DRILL_USER:-}" ]; then
  TOKEN=$(curl -s -m 10 -H 'Content-Type: application/json' \
    -d "$("$PY" -c 'import json,os;print(json.dumps({"username":os.environ["DRILL_USER"],"password":os.environ["DRILL_PASS"]}))')" \
    "http://127.0.0.1:$PORT/api/auth/login" | "$PY" -c 'import json,sys;print(json.load(sys.stdin).get("token",""))' || true)
  [ -n "$TOKEN" ] || die "login with DRILL_USER failed"
  N=$(curl -s -m 30 -H "Authorization: Bearer $TOKEN" "http://127.0.0.1:$PORT/api/medicines" | "$PY" -c 'import json,sys;print(len(json.load(sys.stdin)))')
  echo "   logged in as $DRILL_USER; the medicines list answers (first page: $N rows)"
fi

"$PY" - "$W/data" "$BACKUP" <<'PY'
import datetime, os, re, sqlite3, sys, pathlib
data, backup = pathlib.Path(sys.argv[1]), sys.argv[2]
for db in [data / "stockbook.db"] + sorted(data.glob("shops/*/stockbook.db")):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    n = lambda t: c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] if c.execute(
        "SELECT 1 FROM sqlite_master WHERE name=?", (t,)).fetchone() else "-"
    print(f"   {db.relative_to(data)}: medicines={n('medicines')} suppliers={n('suppliers')} "
          f"shortage={n('logs')} tally_bills={n('tally_bills')} users={n('users')}")
m = re.search(r"(\d{8})-(\d{4})", os.path.basename(backup))
if m:
    made = datetime.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M")
    print(f"4. Data age: the backup was made {made:%d %b %Y %H:%M} (server time); "
          f"anything entered after that is not in it")
PY
echo "5. Recovery time: $(( READY - START )) seconds from the locked file to a working app"
if [ "${KEEP:-}" = "1" ]; then
  echo "Running as a TEST COPY on http://127.0.0.1:$PORT . Ctrl-C stops it and deletes the opened copy."
  wait "$APPPID"
fi
echo "Done. The opened copy is being deleted."
