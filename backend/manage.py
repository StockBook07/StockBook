"""Stockbook maintenance commands.

    python manage.py run             start the app (also prints the addresses to open)
    python manage.py create-admin    create an admin, or reset the password of an existing user
    python manage.py backup          save a dated copy of all data (also on the USB drive, if set)
    python manage.py set-backup-dir E   keep an extra copy of every backup on another drive, e.g. E:
    python manage.py restore FILE    replace all data with a backup (stop the app first)
    python manage.py open-backup FILE   open a locked backup (.sblock) with its backup password
    python manage.py check-data      report on the health of the data: versions, damage, broken links (changes nothing)
    python manage.py check-data FILE    the same for one database file, e.g. from an opened backup
    python manage.py master-2step-off   lost phone AND recovery codes: turn off Master's 2-step login
    python manage.py master-logout-all  log Stockbook Master out on every phone and computer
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


def cmd_open_backup(path: str):
    """A locked backup (.sblock, from Gmail or Download) opened with its backup password, on any computer:
    writes the .zip next to it. Needs no server, no login and no server secret."""
    import backup_lock
    src = Path(path)
    blob = src.read_bytes()
    if not backup_lock.is_locked(blob):
        print("This file is not locked; it can be restored as it is.")
        return 1
    data = backup_lock.unlock(blob, getpass.getpass("Backup password: "))
    if data is None:
        print("Wrong backup password, or the file is damaged.")
        return 2
    out = src.with_name(src.name[:-len(backup_lock.SUFFIX)] if src.name.endswith(backup_lock.SUFFIX) else src.name + ".zip")
    out.write_bytes(data)
    print(f"Opened: {out}")
    return 0


def cmd_backup():
    """The nightly backup (server-setup: stockbook-backup.timer): the owner's shop, then every other shop
    in its own folder, then the shop list (accounts.db). Returns 3 if anything failed (the others still run)."""
    server.init_db()
    code = 0
    try:
        st = backup.run_backup(server.DB_PATH, server.PHOTOS_DIR, server.DATA_DIR)
    except Exception as e:
        backup.record_failure(server.DATA_DIR, e)
        raise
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
        s = server.shops.get(sid) or {}
        if s.get("deleted_at"):
            continue  # a deleted shop keeps its last copies; nothing new to save
        try:
            with server.shops.care_for(sid):  # a paused shop is still backed up
                server._backup_shop()
            print(f"Shop {sid}: backup saved")
        except Exception as e:  # one shop failing must not stop the others
            backup.record_failure(server.shops.folder(sid), getattr(e, "detail", None) or e)
            print(f"WARNING: backup of shop {sid} failed: {e}")
            code = 3
    try:
        print(f"Shop list (accounts.db) saved: {server._backup_accounts()}")
    except Exception as e:
        print(f"WARNING: backup of the shop list failed: {e}")
        code = 3
    return code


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
    # A private copy next to the data, with what is still in the backup's own -wal file. Only this copy is checked and used.
    fresh = server.DB_PATH.with_name("stockbook-to-restore.db")
    try:
        try:
            fresh.unlink(missing_ok=True)  # left over from a restore that was stopped
            backup.copy_db(src, fresh)
            c = sqlite3.connect(str(fresh))
            try:
                c.execute("SELECT count(*) FROM logs").fetchone()
                problem = server.migrations.damage(c)
            finally:
                c.close()
        except sqlite3.Error:
            print("That file is not a Stockbook backup. Nothing was changed.")
            return 1
        except OSError as e:
            print(f"The backup could not be copied ({e}). Nothing was changed.")
            return 1
        if problem:
            print("That backup is damaged, so nothing was changed. Choose an older backup.")
            return 1
        list_no = 0  # the number of the medicine list phones have seen: it must never be used again for another list
        try:
            with server.open_db() as now:
                list_no = now.execute("SELECT n FROM med_version WHERE k = 1").fetchone()[0]
        except Exception:
            pass  # the data being replaced may be the damaged one
        try:
            kept = backup.replace_data(server.DB_PATH, fresh, lambda: backup.keep_current(
                server.DB_PATH, server.PHOTOS_DIR, server.DATA_DIR))
        except backup.NotKept as e:
            print(f"The current data could not be saved safely first ({e}). Nothing was changed.")
            return 1
    finally:
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(fresh) + suffix).unlink(missing_ok=True)
    if kept:
        print(f"The data from before is kept: {kept}")
    server.init_db()  # an older backup gets the newer columns
    with server.open_db() as conn:
        conn.execute("UPDATE med_version SET n = max(n, ?) + 1000 WHERE k = 1", (list_no,))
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
    if cmd == "check-data" and len(argv) <= 2:
        import data_check
        return data_check.main(server.DATA_DIR, argv[1] if len(argv) == 2 else None)
    if cmd == "open-backup" and len(argv) == 2:
        return cmd_open_backup(argv[1])
    if cmd == "set-backup-dir" and len(argv) == 2:
        return cmd_set_backup_dir(argv[1])
    if cmd == "restore" and len(argv) == 2:
        return cmd_restore(argv[1])
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]) or 0)
