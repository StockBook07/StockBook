# Test copy on the owner's Windows laptop (free, while Oracle has no free server)

Written 2026-12-25. Not set up yet. Oracle's free test server is still pending ("Out of host capacity" for
both free shapes in Mumbai, 17 and 25 Dec; the saved stack `stockbook-test-stack` is retried by the owner).

## Why the laptop

| Option | Cost | Separation from live | Verdict |
|---|---|---|---|
| **WSL2 (Ubuntu inside Windows)** | ₹0 (part of Windows 10/11) | Separate Linux, separate folders; the restore test copy listens only on the laptop itself (127.0.0.1) and refuses any internet connection | **Recommended** for the restore drill |
| Docker Desktop | ₹0 for personal / small business use | Same, but heavier (about 2 GB more) and more steps | Not needed |
| A paid server | ₹400-900 a month | Separate | Not without the owner's approval |

Limits of the laptop copy: no https and no outside address, so it is for the **restore drill and checks
in the laptop's own browser** only. Phones, Tally computers and Stockbook Master on other devices are not
pointed at it. For those, the Oracle test server is still needed.

## Safety rules

- Synthetic first: stage 1 below uses no shop data.
- Real data only with the owner's written approval (stage 2): the off-site copy is opened **inside WSL**,
  the app runs as an isolated TEST COPY (`STOCKBOOK_ISOLATED=1`: no emails, no Gmail, no Tally pulls, no
  Gemini, no updates, any internet connection refused, orange TEST COPY bar), and the opened copy is
  deleted when the drill ends.
- The private off-site key is copied into WSL only for the drill and deleted after it.
- Nothing on the live server changes.

## Stage 1: set up and check with synthetic data (about 30 minutes, once)

1. PowerShell **as administrator**: `wsl --install -d Ubuntu-22.04`, restart the laptop, then open
   **Ubuntu 22.04** from the Start menu and choose a Linux user name and password (any, new).
2. In Ubuntu:
   ```
   sudo apt-get update && sudo apt-get install -y python3-venv git curl
   git clone --depth 1 --branch security/batch4 https://github.com/StockBook07/Stockbook.git stockbook
   cd stockbook/backend && python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt pytest
   STOCKBOOK_NO_BACKGROUND=1 .venv/bin/python -m pytest -q tests/test_backup_lock.py tests/test_isolation.py tests/test_restore_compat.py
   ```
   Expected: all pass. This proves the laptop can run the app, lock and open shop backups, and run cut off
   from the internet.
3. `sudo bash ../server-setup/offsite-backup.sh install-age` (pinned age v1.4.0, checksum checked).

## Stage 2: full restore drill with the real off-site copy (needs the owner's approval)

1. Download last night's `stockbook-offsite-....tar.gz.age` from the Oracle bucket to Windows Downloads.
2. In Ubuntu (Windows drives are under `/mnt/c`):
   ```
   cp /mnt/c/Users/<name>/Downloads/stockbook-offsite-*.tar.gz.age ~/ && cp /mnt/c/Stockbook-Offsite-Key/stockbook-offsite-key.txt ~/
   chmod 600 ~/stockbook-offsite-key.txt
   cd ~/stockbook && bash server-setup/restore-drill.sh ~/stockbook-offsite-*.tar.gz.age ~/stockbook-offsite-key.txt
   rm -f ~/stockbook-offsite-key.txt ~/stockbook-offsite-*.tar.gz.age
   ```
3. Record: each database `ok` and matching INVENTORY, app isolated, recovery time, data age. With
   `KEEP=1` the owner can look at the TEST COPY at http://127.0.0.1:8099 and log in with the normal owner
   login (counts compared with Settings on the live app).

## Removing it

PowerShell: `wsl --unregister Ubuntu-22.04` (deletes everything inside it). Windows itself is unchanged.
