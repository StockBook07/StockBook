#!/usr/bin/env bash
# Stockbook - one encrypted, checked copy of everything needed to recover the live server, made just before a
# release and taken off the server. Run on the live server (SSH), one part at a time:
#
#   sudo bash pre-release-backup.sh copy    # 1. consistent copy: every shop database, the shop list (accounts.db),
#                                           #    the login key, photos, server set-up files + an inventory
#   sudo bash pre-release-backup.sh lock    # 2. lock it with a passphrase you type (asked twice); prints its SHA-256
#                                           #    and puts a copy in your home folder for downloading
#   sudo bash pre-release-backup.sh check   # 3. after the download: opens the locked copy into a temporary folder,
#                                           #    checks every database and the photo count, deletes the folder
#   sudo bash pre-release-backup.sh clean   # 4. only after the laptop copy is verified: removes the home-folder copy
#
# The passphrase is typed only here when openssl asks; it is never stored. Nothing live is changed or deleted:
# the databases are read with SQLite's online backup (consistent while the app runs). Files are readable by root only.
set -euo pipefail
umask 077

D="${SB_DATA_DIR:-/var/lib/stockbook}"
ETC="${SB_ETC:-/etc}"
NAME="pre-release"
TAG="${SB_TAG:-$(date +%Y%m%d-%H%M)}"
ME="${SUDO_USER:-root}"
HOME_DIR=$(getent passwd "$ME" | cut -d: -f6)

die() { echo "STOP: $*" >&2; exit 1; }
[ "$(id -u)" -eq 0 ] || die "run it with sudo"
command -v python3 >/dev/null || die "python3 is missing"
command -v openssl >/dev/null || die "openssl is missing"
[ -f "$D/stockbook.db" ] || die "no Stockbook data in $D"

latest() { ls -t "$D"/$NAME-*"$1" 2>/dev/null | head -1; }

case "${1:-}" in
copy)
  OUT="$D/$NAME-$TAG"
  [ -e "$OUT" ] && die "$OUT already exists"
  # Room for the copy: databases + photos + 10 %
  NEED=$(( ( $(du -sk "$D/stockbook.db" "$D/accounts.db" $(ls -d "$D"/shops/*/stockbook.db 2>/dev/null) \
                   $(ls -d "$D/photos" "$D"/shops/*/photos 2>/dev/null) 2>/dev/null | awk '{s+=$1} END {print s+0}') * 11 ) / 10 ))
  FREE=$(df -Pk "$D" | awk 'NR==2 {print $4}')
  echo "Space needed about $((NEED/1024)) MB, free $((FREE/1024)) MB"
  [ "$FREE" -gt $(( NEED * 2 + 102400 )) ] || die "not enough free disk for the copy and its locked version"
  mkdir -m 700 "$OUT"
  python3 - "$D" "$OUT" <<'PY'
import sqlite3, sys, pathlib, shutil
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
    lines.append(f"{name}  check={ok}  {table}={n}  bytes={(out / name).stat().st_size}")
    if ok != "ok":
        print("\n".join(lines)); sys.exit(f"database {name} failed its check")
if (d / "jwt_secret.txt").exists():
    shutil.copy2(d / "jwt_secret.txt", out / "jwt_secret.txt")
    lines.append("jwt_secret.txt  (login key, needed to recover logins)")
else:
    lines.append("jwt_secret.txt  NOT FOUND (the server may use JWT_SECRET from its service settings; see config/)")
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
  mkdir -m 700 "$OUT/config"
  for f in "$ETC"/systemd/system/stockbook*.service "$ETC"/systemd/system/stockbook*.timer "$ETC"/caddy/Caddyfile; do
    [ -f "$f" ] && cp -p "$f" "$OUT/config/" && echo "config: $(basename "$f")"
  done
  echo "config  files=$(ls "$OUT/config" | wc -l)" >> "$OUT/INVENTORY.txt"
  tar -C "$OUT" -cf "$OUT.tar" . && rm -rf "$OUT"
  echo "Copy made: $OUT.tar (root only). Next: sudo bash $0 lock"
  ;;
lock)
  f=$(latest ".tar"); [ -n "$f" ] || die "no copy found; run: sudo bash $0 copy"
  echo "Type a NEW backup passphrase (twice). Keep it with you, not on the server. Nothing shows while you type."
  openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -in "$f" -out "$f.enc"
  shred -u "$f" 2>/dev/null || rm -f "$f"
  chmod 600 "$f.enc"
  install -m 600 -o "$ME" "$f.enc" "$HOME_DIR/"
  echo "Locked copy (stays on the server, root only): $f.enc"
  echo "Copy for download: $HOME_DIR/$(basename "$f.enc")"
  echo "SHA-256 (write this down):"
  sha256sum "$f.enc" | cut -d' ' -f1
  ;;
check)
  f=$(latest ".tar.enc"); [ -n "$f" ] || die "no locked copy found"
  echo "Checking $(basename "$f") - type the backup passphrase:"
  T=$(mktemp -d); chmod 700 "$T"
  trap 'rm -rf "$T"' EXIT
  openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in "$f" | python3 -c '
import sqlite3, sys, tarfile, pathlib
t = pathlib.Path(sys.argv[1]); photos = 0; dbs = []
with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as tar:
    for m in tar:
        if not m.isfile():
            continue
        if m.name.startswith("./photos/") or m.name.startswith("photos/"):
            tar.extractfile(m).read(); photos += 1
            continue
        tar.extract(m, t, filter="data") if hasattr(tarfile, "data_filter") else tar.extract(m, t)
        if m.name.endswith(".db"):
            dbs.append(m.name)
print("--- Inventory written at copy time:")
print((t / "INVENTORY.txt").read_text().strip())
print("--- Opened again now:")
bad = 0
for name in sorted(dbs):
    c = sqlite3.connect(str(t / name)); ok = c.execute("PRAGMA integrity_check").fetchone()[0]
    n = c.execute("SELECT count(*) FROM sqlite_master WHERE type=\"table\"").fetchone()[0]; c.close()
    print(name.lstrip("./"), ok, f"{n} tables"); bad += ok != "ok"
print("jwt_secret.txt", "present" if (t / "jwt_secret.txt").exists() else "MISSING")
print("photos read back:", photos)
print("config files:", len(list((t / "config").glob("*"))) if (t / "config").exists() else 0)
sys.exit(1 if bad or not dbs else 0)
' "$T" && echo "RESULT: the locked copy opens and every database checks ok" || die "the locked copy could not be opened or checked (wrong passphrase?)"
  ;;
clean)
  n=$(ls "$HOME_DIR"/$NAME-*.tar.enc 2>/dev/null | wc -l)
  [ "$n" -gt 0 ] || { echo "Nothing to remove in $HOME_DIR"; exit 0; }
  rm -f "$HOME_DIR"/$NAME-*.tar.enc
  echo "Removed the download copy from $HOME_DIR. The locked copy in $D stays."
  ;;
*)
  echo "Use: sudo bash $0 copy | lock | check | clean"; exit 1;;
esac
