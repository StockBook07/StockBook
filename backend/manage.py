"""Stockbook maintenance commands.

    python manage.py run             start the app (also prints the addresses to open)
    python manage.py create-admin    create an admin, or reset the password of an existing user
    python manage.py backup          save a dated copy of all data (also on the USB drive, if set)
    python manage.py set-backup-dir E   keep an extra copy of every backup on another drive, e.g. E:
    python manage.py restore FILE    replace all data with a backup (stop the app first)
    python manage.py verify-backup FILE   check a full server backup (.sbk) opens and is complete
    python manage.py master-2step-off   lost phone AND recovery codes: turn off Master's 2-step login
    python manage.py master-logout-all  log Stockbook Master out on every phone and computer
    python manage.py restore-system FILE EMPTY_FOLDER   unpack a full server backup into a NEW, empty
                                     data folder (for a new or spare server; never over live data)
"""
import os
import sys
import socket
import shutil
import sqlite3
import getpass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))
os.chdir(str(ROOT))

import server  # noqa: E402  (loads .env, creates data folder)
import backup  # noqa: E402

PORT = int(os.environ.get("STOCKBOOK_PORT", "8000"))


def local_addresses():
    addrs = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addrs.add(info[4][0])
    except OSError:
        pass
    try:  # the address used to reach the internet / LAN
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        addrs.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(a for a in addrs if not a.startswith("127."))


def cmd_run():
    import uvicorn
    print("=" * 60)
    print(" Stockbook is starting. Keep this window open.")
    print(" Open one of these addresses in a phone or computer browser:")
    print(f"   On this computer:  http://localhost:{PORT}")
    for a in local_addresses():
        print(f"   {'Shop Wi-Fi:':20s} http://{a}:{PORT}")
    print(f" Data file: {server.DB_PATH}")
    print("=" * 60)
    uvicorn.run(server.app, host="0.0.0.0", port=PORT, log_level="warning")


def cmd_create_admin():
    server.init_db()
    print("Create an admin login (or reset the password of an existing user).")
    username = input("Username (e.g. papa): ").strip()
    if not username:
        print("No username given — nothing changed.")
        return 1
    while True:
        pw = getpass.getpass("Password (typing is hidden): ")
        if len(pw) < 4:
            print("  Please use at least 4 characters.")
            continue
        if pw != getpass.getpass("Type the password again: "):
            print("  The two passwords did not match, try again.")
            continue
        break
    with server.open_db() as conn:
        existing = conn.execute("SELECT id, name FROM users WHERE username = ?", (username,)).fetchone()
        if existing:
            server.set_user_password(conn, existing["id"], pw)
            print(f"Password updated for existing user '{username}'.")
        else:
            name = input("Display name (e.g. Papa): ").strip() or username
            conn.execute(
                "INSERT INTO users (id, username, name, role, password_hash, created_at) VALUES (?, ?, ?, 'admin', ?, ?)",
                (server.new_id(), username, name, server.hash_password(pw), datetime.now(timezone.utc).isoformat()),
            )
            print(f"Admin '{username}' created.")
    first = server.DATA_DIR / "FIRST_LOGIN.txt"
    if first.exists():
        first.unlink()
    return 0


def cmd_backup():
    """The nightly backup (server-setup: stockbook-backup.timer): the owner's shop, then every other shop
    in its own folder, then the shop list (accounts.db), then the encrypted full server backup when a backup
    password is set (Stockbook Master → Backups). Returns 3 if anything failed (the others still run)."""
    server.init_db()
    code = 0
    st = backup.run_backup(server.DB_PATH, server.PHOTOS_DIR, server.DATA_DIR)
    print(f"Backup saved on this computer: {Path(st['local_dir']) / st['file']}"
          + (f" (+{st['photos_copied']} new photos)" if st["photos_copied"] else ""))
    if st["extra_ok"] is True:
        print(f"Extra copy saved on: {st['extra_dir']}")
    elif st["extra_ok"] is False:
        print(f"WARNING: could not save the extra copy to {st['extra_dir']}: {st['extra_error']}")
        code = 3
    for sid in server.shops.all_ids():
        if sid == server.shops.MAIN:
            continue
        try:
            with server.shops.use(sid):
                server._backup_shop()
            print(f"Shop {sid}: backup saved")
        except Exception as e:  # one shop failing must not stop the others
            print(f"WARNING: backup of shop {sid} failed: {e}")
            code = 3
    try:
        print(f"Shop list (accounts.db) saved: {server._backup_accounts()}")
    except Exception as e:
        print(f"WARNING: backup of the shop list failed: {e}")
        code = 3
    if server.system_backup.key_info(server.DATA_DIR)["set"]:
        sb = server.run_system_backup()
        if sb.get("ok"):
            print(f"Full server backup (encrypted, checked): {sb['file']}, {sb['shops']} shops")
            if sb.get("offsite_error"):
                print(f"WARNING: not copied off the server: {sb['offsite_error']}")
        else:
            print(f"WARNING: full server backup failed: {sb.get('error')}")
            code = 3
    else:
        print("Note: no backup password yet, so no encrypted full server backup (Stockbook Master → Backups).")
    return code


def cmd_verify_backup(path: str):
    import system_backup
    src = Path(path)
    if not src.is_file():
        print(f"File not found: {src}")
        return 1
    pw = getpass.getpass("Backup password (typing is hidden): ")
    try:
        m = system_backup.verify(src.read_bytes(), password=pw)
    except system_backup.BackupError as e:
        print(f"NOT OK: {e}")
        return 2
    print(f"OK: made {m['created_at']} (version {m.get('app_version') or '?'}), {len(m['shops'])} shops:")
    for s_ in m["shops"]:
        print(f"  {s_['id']}: {s_['name']}" + (f" ({s_['photos']} photos)" if s_.get("photos") else ""))
    print(f"Every file matches its checksum and every database passed SQLite's integrity check.")
    return 0


def cmd_restore_system(path: str, target: str):
    import system_backup
    src, dest = Path(path), Path(target).resolve()
    if not src.is_file():
        print(f"File not found: {src}")
        return 1
    if dest == Path(server.DATA_DIR).resolve():
        print("That is the data folder this Stockbook is using. Restore into a NEW, empty folder.")
        return 1
    pw = getpass.getpass("Backup password (typing is hidden): ")
    import shops as shop_layout
    main_layout = lambda sid: (dest / "stockbook.db") if sid == shop_layout.MAIN else dest / "shops" / str(sid) / "stockbook.db"  # noqa: E731
    try:
        m = system_backup.restore(src.read_bytes(), dest, pw, main_layout)
    except system_backup.BackupError as e:
        print(f"NOT restored: {e}")
        return 2
    print(f"Restored {len(m['shops'])} shops and the shop list into {dest}.")
    print("To use it: stop Stockbook, point STOCKBOOK_DATA_DIR at that folder (or move it into place), start Stockbook.")
    print("Then log in to Stockbook Master and to one shop to check. See docs/RUNBOOK_RELEASE_AND_RECOVERY.md.")
    return 0


def cmd_set_backup_dir(value: str):
    target = backup.normalize_backup_dir(value)
    data_drive = Path(server.DATA_DIR).resolve().anchor.upper()
    if not target.anchor or not Path(target.anchor).exists():
        print(f"Drive {target.anchor or value} not found. Check the drive letter and try again.")
        return 1
    if target.anchor.upper() == data_drive:
        print(f"WARNING: {target.anchor} is the same drive as the Stockbook data. Pick a DIFFERENT drive, otherwise one fault can lose both.")
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"Could not create {target}: {e}")
        return 1
    backup.set_env_value(ROOT / ".env", "BACKUP_DIR", str(target))
    os.environ["BACKUP_DIR"] = str(target)
    print(f"Backups will now also be saved in: {target}")
    print("Making a first backup to check it works...")
    return cmd_backup()


def cmd_restore(path: str):
    src = Path(path)
    if not src.is_file():
        print(f"File not found: {src}")
        return 1
    # Sanity check that it is a Stockbook database
    try:
        c = sqlite3.connect(str(src))
        c.execute("SELECT count(*) FROM logs").fetchone()
        c.close()
    except sqlite3.Error:
        print("That file is not a Stockbook backup.")
        return 1
    if server.DB_PATH.exists():
        cmd_backup()  # keep a copy of the current data, just in case
    for suffix in ("-wal", "-shm"):
        p = Path(str(server.DB_PATH) + suffix)
        if p.exists():
            p.unlink()
    shutil.copyfile(str(src), str(server.DB_PATH))
    # Bring back any photos that are missing (backups keep every photo in backups/photos)
    photos_bak = src.parent / "photos"
    if photos_bak.is_dir():
        server.PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
        for f in photos_bak.iterdir():
            if f.is_file() and not (server.PHOTOS_DIR / f.name).exists():
                shutil.copy2(str(f), str(server.PHOTOS_DIR / f.name))
    print(f"Restored data from {src}. Start the app again.")
    return 0


def cmd_master_2step_off():
    """Only from the server itself (needs the server's SSH key): for a lost phone and lost recovery codes.
    Also logs Master out everywhere; the next login needs only the password, then 2-step can be set up again."""
    import master_auth
    with server.shops.accounts() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM masters")]
    for mid in ids:
        master_auth.turn_off(mid)
        with server.shops.accounts() as c:
            c.execute("UPDATE masters SET token_version = token_version + 1 WHERE id = ?", (mid,))
        server.devices.end_user(server.MASTER_SHOP_ID, server._master_uid(mid))
    server.shops.master_log("server (SSH)", "Turned off 2-step login from the server and logged Master out everywhere")
    print("2-step login is off and Stockbook Master is logged out everywhere. Log in with the Master password,")
    print("then turn 2-step on again in Master -> Account -> Security.")
    return 0


def cmd_master_logout_all():
    with server.shops.accounts() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM masters")]
        c.execute("UPDATE masters SET token_version = token_version + 1")
    for mid in ids:
        server.devices.end_user(server.MASTER_SHOP_ID, server._master_uid(mid))
    server.shops.master_log("server (SSH)", "Logged Master out everywhere from the server")
    print("Stockbook Master is logged out on every phone and computer.")
    return 0


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "run":
        marker = ROOT.parent / "NOT-THE-MAIN-COMPUTER.txt"
        if marker.exists() and "--force" not in argv:
            print("WARNING: this is NOT the main Stockbook computer (see NOT-THE-MAIN-COMPUTER.txt).")
            print("Starting here would create a second, separate set of data. Open the Stockbook app instead.")
            print("To make this the main computer, run 1-Setup.bat again and answer Y.")
            return 2
        return cmd_run()
    if cmd == "create-admin":
        return cmd_create_admin()
    if cmd == "master-2step-off":
        return cmd_master_2step_off()
    if cmd == "master-logout-all":
        return cmd_master_logout_all()
    if cmd == "backup":
        return cmd_backup()
    if cmd == "set-backup-dir" and len(argv) == 2:
        return cmd_set_backup_dir(argv[1])
    if cmd == "restore" and len(argv) == 2:
        return cmd_restore(argv[1])
    if cmd == "verify-backup" and len(argv) == 2:
        return cmd_verify_backup(argv[1])
    if cmd == "restore-system" and len(argv) == 3:
        return cmd_restore_system(argv[1], argv[2])
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
