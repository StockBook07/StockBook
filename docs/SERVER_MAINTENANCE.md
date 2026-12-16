# Server maintenance: Ubuntu updates and restart

The server says "5 updates can be applied" and "System restart required". This is the safe way to do it.
**Nothing here is done without the owner's approval and a chosen time.** About 20 minutes, of which the app
is away for about 2–5 minutes.

## Before

1. **Time:** late evening when no one uses the app and no Tally sync or backup is due (not 21:00, not
   02:30). Tell the staff the app will be away for 5 minutes.
2. **Fresh backup:** the 6-step `pre-release-backup.sh` (copy, lock, laptop, hash match, check, clean), and
   note the counts (medicines, suppliers, shortage, Tally bills, users).
3. **What will change** (read only):
   ```
   apt list --upgradable
   ```
   Send a screenshot to Claude. Kernel, openssl, python3 and sqlite updates are normal. If `python3.x`
   itself changes version, or a `do-release-upgrade` is offered, don't do that part: a new Ubuntu version
   (22.04 → 24.04) is a separate, bigger job.
4. **Disk space:** `df -h /` (needs a few GB free; it is about 5% used now).

## During

5. Install the updates (no new Ubuntu version):
   ```
   sudo apt-get update && sudo apt-get upgrade -y
   ```
   If it asks about a changed config file, keep the current one (press Enter / "N").
6. Restart:
   ```
   sudo reboot
   ```
   The connection closes. Wait 2 minutes, then connect again with the usual `ssh` line.

## After (checks)

7. Services and errors:
   ```
   systemctl is-active stockbook caddy
   systemctl list-timers stockbook-backup.timer stockbook-offsite.timer --no-pager
   sudo journalctl -u stockbook --since "-10 min" -p err --no-pager | tail
   ```
   Both `active`, both timers have a next time, no errors.
8. Databases and counts: the usual count block (same as after each release). Every count must equal the
   "Before" counts and `check=ok`.
9. App: `https://stockbook07.duckdns.org/api/health` shows the same build as before. On the phone: open the
   app, search a medicine, open the shortage list, log in to Master (2-step).
10. Tally: wait for the next sync (within 30 minutes) and check Settings → Tally "Last sync".
11. Off-site: next morning `sudo bash offsite-backup.sh status` shows `"ok": true` with the new night.

## If something goes wrong

- **The server doesn't come back after 10 minutes:** Oracle → Compute → Instances → Stockbook07 →
  Console connection / Reboot. If it still doesn't start: Disaster recovery, section 1 (new server from the
  off-site copy).
- **The app doesn't start (`stockbook` not active):** `sudo journalctl -u stockbook -n 50 --no-pager`,
  screenshot to Claude. The data is not touched by updates; the usual cause is a Python package that needs
  reinstalling in the app's own folder (`/opt/stockbook/backend/.venv`).
- **Counts differ:** stop, don't use the app, screenshot to Claude. The pre-maintenance backup is on the
  laptop.
- Don't roll back by restoring an old database over a newer one: see Disaster recovery.
