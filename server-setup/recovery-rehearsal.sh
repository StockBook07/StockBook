#!/usr/bin/env bash
# Stockbook - the whole disaster, rehearsed with MADE-UP data on one test computer, with times:
# locked off-site copy -> server lost -> new empty server -> everything back -> log in, photos, saved keys.
#   bash recovery-rehearsal.sh FOLDER      (FOLDER made by tools/loadtest/make_shops.py)
# The upload goes to a small receiver on this computer, never to the internet.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; F="$(realpath "$1")"; PY="${PYTHON:-python3}"
[ -f "$F/logins.json" ] || { echo "Only for made-up shops"; exit 1; }
W=$(mktemp -d); R=""; trap 'kill $R 2>/dev/null || true; rm -rf "$W"' EXIT
mkdir -p "$F/photos"; for i in $(seq 1 "${PHOTOS:-200}"); do [ -f "$F/photos/made-$i.jpg" ] || head -c 250000 /dev/urandom > "$F/photos/made-$i.jpg"; done
age-keygen -o "$W/key.txt" 2>/dev/null; age-keygen -y "$W/key.txt" > "$W/public.txt"; mkdir "$W/bucket"
"$PY" -I - "$W/bucket" 8098 <<'P' &
import http.server, pathlib, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_PUT(self):
        (pathlib.Path(sys.argv[1]) / pathlib.Path(self.path).name).write_bytes(self.rfile.read(int(self.headers["Content-Length"])))
        self.send_response(200); self.end_headers()
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", int(sys.argv[2])), H).serve_forever()
P
R=$!; sleep 1
printf 'RECIPIENTS=%s\nUPLOAD_URL=%s\n' "$W/public.txt" "http://127.0.0.1:8098/" > "$W/conf"
t0=$(date +%s.%N)
SB_TEST=1 SB_DATA_DIR="$F" SB_STATUS_DIR="$W/status" SB_OFFSITE_CONF="$W/conf" SB_ETC="$W/etc" no_proxy=127.0.0.1 bash "$here/offsite-backup.sh" run | tail -1
t1=$(date +%s.%N)
DRILL_USER=admin DRILL_PASS=load-Test-1 PYTHON="$PY" bash "$here/restore-drill.sh" "$(ls "$W"/bucket/*.age)" "$W/key.txt" | grep -v "checksum same, integrity ok" 
t2=$(date +%s.%N)
mkdir "$W/opened"; age -d -i "$W/key.txt" "$W"/bucket/*.age | tar -xzf - -C "$W/opened"
same=0; for f in "$F"/photos/*; do cmp -s "$f" "$W/opened/photos/photos/$(basename "$f")" && same=$((same + 1)); done
echo "photos back exactly as they were: $same of $(ls "$F/photos" | wc -l); login key $(cmp -s "$F/jwt_secret.txt" "$W/opened/jwt_secret.txt" && echo same || echo DIFFERENT)"
echo "shops $(ls "$F/shops" | wc -l), data $(du -sm "$F" | cut -f1) MB: copy made and sent in $(echo "$t1-$t0" | bc | cut -c1-5) s, everything back and checked in $(echo "$t2-$t1" | bc | cut -c1-5) s"
