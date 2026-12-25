#!/usr/bin/env bash
# Stockbook - nightly off-site backup to the owner's private Oracle Object Storage bucket.
#
#   sudo bash offsite-backup.sh install-age            # once: the age tool, pinned version, checksum checked
#   sudo bash offsite-backup.sh setup PUBLIC-KEY-FILE  # once: the owner's PUBLIC key file (age1...) and the
#                                                      #  bucket's write-only upload link (pasted, not shown)
#   sudo bash offsite-backup.sh run       # one backup now: copy -> lock -> upload -> status (the timer runs this)
#   sudo bash offsite-backup.sh verify-locks  # shows the server can only add files, nothing else
#   sudo bash offsite-backup.sh timer     # once: run it every night at 02:30 (systemd timer)
#   sudo bash offsite-backup.sh status    # the last result
#
# Locking: age (https://age-encryption.org) with the owner's PUBLIC key. The server can lock but can never
# open these files: only the private key, kept by the owner off the server, opens them.
# Upload: an Oracle "pre-authenticated request" that only allows writing new files to one private bucket. It
# can't read, list or delete anything. Content-MD5 makes Oracle refuse a file that arrived damaged.
# Nothing live is changed: the databases are read with SQLite's online backup (consistent while the app runs).
set -euo pipefail
umask 077

D="${SB_DATA_DIR:-/var/lib/stockbook}"
ETC="${SB_ETC:-/etc}"
CONF="${SB_OFFSITE_CONF:-$ETC/stockbook/offsite.conf}"
# The status lives in its own root-owned folder: the app (user stockbook) may read it through its group but can't
# change, replace or delete it (it owns $D, so a file there could be replaced by the app).
STATUS_DIR="${SB_STATUS_DIR:-/var/lib/stockbook-offsite}"
STATUS="$STATUS_DIR/offsite_status.json"
OLD_STATUS="$D/offsite_status.json"   # where versions before PR #148 wrote it
APP_GROUP="${SB_APP_GROUP:-stockbook}"
PREFIX="${SB_OFFSITE_PREFIX:-stockbook-offsite}"
BIN="${SB_BIN:-/usr/local/bin}"
# age v1.4.0 (post-quantum keys by default). Ubuntu's own age package is older and can't use those keys.
AGE_URL="https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-linux-amd64.tar.gz"
AGE_SHA256="63d2f666efd5456eff86c956449ecb322f2b6eb6c5a5af4714ebb318650867cd"

die() { echo "STOP: $*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || [ -n "${SB_TEST:-}" ] || die "run it with sudo"

status() {  # status ok|failed  message  [object bytes sha256]
  python3 - "$STATUS" "$OLD_STATUS" "$APP_GROUP" "$@" <<'PY'
import datetime, grp, json, os, sys, tempfile
path, old_path, group, ok, msg = sys.argv[1:6]
st = {"time": datetime.datetime.now().isoformat(timespec="seconds"), "ok": ok == "ok", "message": msg[:300]}
if len(sys.argv) > 8:
    st.update(object=sys.argv[6], bytes=int(sys.argv[7]), sha256=sys.argv[8])
old = {}
for p in (path, old_path):
    try:
        old = json.load(open(p))
        break
    except Exception:
        pass
if st["ok"]:
    st["last_ok"] = st["time"]
elif old.get("last_ok"):
    st["last_ok"] = old["last_ok"]
try:
    gid = grp.getgrnam(group).gr_gid
except KeyError:
    gid = -1  # no app group here (a test machine): keep the file private to its owner
root = os.geteuid() == 0
d = os.path.dirname(path)
os.makedirs(d, exist_ok=True)
os.chown(d, 0 if root else -1, gid)
os.chmod(d, 0o750 if gid != -1 else 0o700)
# Written to a new file and swapped in, so the owner, group and 0640 are set again on every run
fd, tmp = tempfile.mkstemp(dir=d, prefix=".status-")
with os.fdopen(fd, "w") as f:
    json.dump(st, f, indent=1)
os.chown(tmp, 0 if root else -1, gid)
os.chmod(tmp, 0o640 if gid != -1 else 0o600)
os.replace(tmp, path)
PY
}

case "${1:-}" in
install-age)
  [ "$(uname -m)" = "x86_64" ] || die "this server is not x86_64; ask for the right age build"
  T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
  curl -fsSL --retry 3 -o "$T/age.tgz" "$AGE_URL" || die "could not download age"
  echo "$AGE_SHA256  $T/age.tgz" | sha256sum -c --quiet - || die "the age download does not match the expected checksum"
  tar -xzf "$T/age.tgz" -C "$T"
  install -m 755 "$T/age/age" "$BIN/age"
  echo "Installed: $("$BIN/age" --version) in $BIN/age (checksum ok)"
  ;;
setup)
  command -v age >/dev/null || die "the 'age' tool is missing. Run first: sudo bash $0 install-age"
  KEYFILE="${2:-}"
  [ -n "$KEYFILE" ] && [ -f "$KEYFILE" ] || die "give the public key file: sudo bash $0 setup stockbook-offsite-public.txt"
  TXT=$(LC_ALL=C tr -d '\000\r\357\273\277\376\377 ' < "$KEYFILE")   # also a Windows UTF-16 or BOM file
  ! grep -q "AGE-SECRET-KEY" <<<"$TXT" || die "that file holds the PRIVATE key. Never copy it to the server. Delete it here now: rm $KEYFILE"
  PUB=$(grep -v '^#' <<<"$TXT" | grep -m1 '^age1' || true)
  [[ "$PUB" =~ ^age1(pq1)?[0-9a-z]{50,2500}$ ]] || die "no age public key (age1...) found in $KEYFILE"
  echo test | age -r "$PUB" >/dev/null 2>&1 || die "age can't lock with that key. If it starts with age1pq, run: sudo bash $0 install-age"
  mkdir -p "$(dirname "$CONF")"; chmod 700 "$(dirname "$CONF")"
  REC="$(dirname "$CONF")/offsite-recipient.txt"
  printf '%s\n' "$PUB" > "$REC"; chmod 600 "$REC"
  echo "Paste the bucket upload link (it starts with https://objectstorage. and ends with /o/), then press Enter."
  echo "(Nothing shows while you paste. That is normal.)"
  read -rs PAR; echo
  [[ "$PAR" =~ ^https://objectstorage\.[a-z0-9-]+\.oraclecloud\.com/p/.+/o/$ ]] || die "that is not an Oracle upload link ending with /o/"
  printf 'RECIPIENTS=%s\nUPLOAD_URL=%s\n' "$REC" "$PAR" > "$CONF"; chmod 600 "$CONF"
  echo "Saved in $CONF (root only). Public key: ${PUB:0:16}... (${#PUB} letters). Next: sudo bash $0 run"
  ;;
run)
  [ -f "$CONF" ] || die "not set up yet: sudo bash $0 setup"
  # shellcheck disable=SC1090
  . "$CONF"
  command -v age >/dev/null || { status failed "the age tool is missing"; die "age is missing"; }
  TAG=$(date +%Y%m%d-%H%M)
  W=$(mktemp -d "$D/.offsite-XXXXXX"); trap 'rm -rf "$W"' EXIT
  mkdir "$W/copy"
  if ! python3 - "$D" "$W/copy" <<'PY'
import sqlite3, sys, pathlib, shutil, hashlib
d, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
dbs = [d / "stockbook.db", d / "accounts.db"] + sorted(d.glob("shops/*/stockbook.db"))
lines = []
for src in dbs:
    if not src.exists():
        continue
    name = str(src.relative_to(d)).replace("/", "__")
    a = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    b = sqlite3.connect(str(out / name))
    with b:
        a.backup(b)
    ok = b.execute("PRAGMA integrity_check").fetchone()[0]
    table = "shops" if name == "accounts.db" else "medicines"
    try:
        n = b.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    except sqlite3.Error:
        n = "?"
    a.close(); b.close()
    sha = hashlib.sha256((out / name).read_bytes()).hexdigest()
    lines.append(f"{name}  check={ok}  {table}={n}  bytes={(out / name).stat().st_size}  sha256={sha}")
    if ok != "ok":
        print("\n".join(lines)); sys.exit(f"database {name} failed its check")
if (d / "jwt_secret.txt").exists():
    shutil.copy2(d / "jwt_secret.txt", out / "jwt_secret.txt")
    lines.append("jwt_secret.txt  (login key: needed so saved passwords and keys keep working after a restore)")
photos = 0
for p in [d / "photos"] + sorted(d.glob("shops/*/photos")):
    if p.is_dir():
        dst = out / "photos" / str(p.relative_to(d)).replace("/", "__")
        shutil.copytree(p, dst)
        photos += sum(1 for f in dst.rglob("*") if f.is_file())
lines.append(f"photos  files={photos}")
(out / "INVENTORY.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
PY
  then status failed "the copy of the databases failed its check"; die "copy failed"; fi
  mkdir "$W/copy/config"
  for f in "$ETC"/systemd/system/stockbook*.service "$ETC"/systemd/system/stockbook*.timer "$ETC"/caddy/Caddyfile; do
    [ -f "$f" ] && cp -p "$f" "$W/copy/config/"
  done
  OBJ="$PREFIX-$TAG.tar.gz.age"
  tar -C "$W/copy" -czf - . | age ${RECIPIENTS:+-R "$RECIPIENTS"} ${PUBLIC_KEY:+-r "$PUBLIC_KEY"} -o "$W/$OBJ" || { status failed "locking failed"; die "locking failed"; }
  BYTES=$(stat -c %s "$W/$OBJ"); SHA=$(sha256sum "$W/$OBJ" | cut -d' ' -f1)
  MD5=$(openssl dgst -md5 -binary "$W/$OBJ" | base64)
  sha256sum "$W/$OBJ" | sed "s#  .*/#  #" > "$W/$OBJ.sha256"
  code=$(curl -sS -o "$W/answer" -w '%{http_code}' --retry 3 --retry-delay 20 -X PUT -H "Content-MD5: $MD5" \
              -H "Content-Type: application/octet-stream" --upload-file "$W/$OBJ" "$UPLOAD_URL$OBJ" || true)
  code=${code:-000}
  if [ "$code" != "200" ]; then
    status failed "upload refused (HTTP $code)"; die "upload failed: HTTP $code"
  fi
  curl -sS -o /dev/null -X PUT --upload-file "$W/$OBJ.sha256" "$UPLOAD_URL$OBJ.sha256" || true
  status ok "uploaded" "$OBJ" "$BYTES" "$SHA"
  echo "Uploaded $OBJ ($((BYTES / 1024)) KB). SHA-256: $SHA"
  ;;
verify-locks)
  # Shows that this server can only ADD files: it can't list, read, delete or overwrite them.
  # Leaves one tiny file (lock-check-....txt) that the 30-day rule keeps, then the lifecycle rule removes.
  [ -f "$CONF" ] || die "not set up yet: sudo bash $0 setup"
  # shellcheck disable=SC1090
  . "$CONF"
  P="lock-check-$(date +%Y%m%d-%H%M%S).txt"; T=$(mktemp); echo "Stockbook lock check" > "$T"
  try() { curl -sS -o /dev/null -w '%{http_code}' "$@" 2>/dev/null || true; }
  add=$(try -X PUT --upload-file "$T" "$UPLOAD_URL$P"); add=${add:-000}
  over=$(try -X PUT --upload-file "$T" "$UPLOAD_URL$P"); over=${over:-000}
  list=$(try "$UPLOAD_URL"); list=${list:-000}
  read=$(try "$UPLOAD_URL$P"); read=${read:-000}
  del=$(try -X DELETE "$UPLOAD_URL$P"); del=${del:-000}
  rm -f "$T"
  bad=0
  line() { printf '  %-22s HTTP %s  %s\n' "$1" "$2" "$3"; }
  if [ "$add" = 200 ]; then line "add a new file" "$add" "allowed (needed)"; else line "add a new file" "$add" "FAILED"; bad=1; fi
  for x in "overwrite it:$over" "list the files:$list" "download a file:$read" "delete a file:$del"; do
    c=${x##*:}; n=${x%:*}
    case "$c" in 2*) line "$n" "$c" "ALLOWED - not safe"; bad=1;; *) line "$n" "$c" "refused (good)";; esac
  done
  [ $bad = 0 ] && echo "RESULT: this server can only add new files" || die "something is not locked as it should be"
  ;;
timer)
  install -m 700 "$(readlink -f "$0")" /usr/local/sbin/stockbook-offsite-backup.sh
  cat > "$ETC/systemd/system/stockbook-offsite.service" <<EOF
[Unit]
Description=Stockbook off-site backup (locked, to Oracle Object Storage)
After=network-online.target
[Service]
Type=oneshot
ExecStart=/bin/bash /usr/local/sbin/stockbook-offsite-backup.sh run
EOF
  cat > "$ETC/systemd/system/stockbook-offsite.timer" <<'EOF'
[Unit]
Description=Stockbook off-site backup every night
[Timer]
OnCalendar=*-*-* 02:30:00
RandomizedDelaySec=600
Persistent=true
[Install]
WantedBy=timers.target
EOF
  systemctl daemon-reload && systemctl enable --now stockbook-offsite.timer
  systemctl list-timers stockbook-offsite.timer --no-pager | head -2
  ;;
status)
  cat "$STATUS" 2>/dev/null || cat "$OLD_STATUS" 2>/dev/null || echo "No off-site backup yet"
  ;;
*)
  echo "Use: sudo bash $0 install-age | setup PUBLIC-KEY-FILE | run | verify-locks | timer | status"; exit 1;;
esac
