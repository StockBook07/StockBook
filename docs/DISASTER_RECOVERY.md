# Stockbook disaster recovery

What to do when something goes badly wrong. Written for the owner, step by step. No passwords, keys or
links are in this file: they are only where the steps say (laptop, pen drive, paper, Oracle account).

## What copies exist

| Copy | Where | How often | Opens with | Kept |
|---|---|---|---|---|
| Nightly server backup | on the server, `/opt/stockbook/backend/backups` | every night 21:00 | nothing needed (server only) | a smart set of recent nights |
| **Off-site backup** | private Oracle bucket `stockbook-offsite` | every night ~02:30 IST | **owner's private key** (laptop + pen drive) | 30 days locked, removed after 31 |
| Pre-release backup | owner's laptop `E:\Stockbook-Backups` | before each release | owner's backup password | until the owner deletes it |
| Gmail backup (per shop) | the shop's own Gmail | daily, if set up | the shop's backup password, if set | per Gmail |

What each copy holds: every shop database, the shop list (`accounts.db`), the login key `jwt_secret.txt`
(without it, saved Gmail / Tally / Gemini keys can't be opened after a restore), photos, and the server's
service files. **Data age:** a restore brings back the data as it was when that copy was made. Anything entered
after it (at most about a day for the off-site copy) has to be entered again or recovered from the
pre-release copy, the shop's phones (pending offline entries stay on the phone) or Tally (bills are pulled again).

## The tools

- `server-setup/offsite-backup.sh`: makes and uploads the off-site copy (`run`, `status`, `verify-locks`).
- `server-setup/restore-drill.sh BACKUP.age KEY`: opens an off-site copy, checks every database against
  its INVENTORY, and starts the app as a **TEST COPY** (`STOCKBOOK_ISOLATED=1`): it can't send emails, use
  Gmail, pull from Tally, call Gemini, update itself or reach the internet at all, it listens only on
  127.0.0.1, and every page shows a "TEST COPY" bar. It prints the recovery time and the data age.
- Measured on synthetic data (2,000 medicines): from the locked file to a working, logged-in app in about
  **1 second** (plus download time). The real shop's copy is about 2.8 MB.

**Rules:** a restore drill with real shop data runs only with the owner's approval, only on a test machine,
and the opened copy is deleted afterwards. Never restore an older copy over a live server that has newer
records: restore next to it, compare, and copy across only what is missing.

## 1. The server is gone (Oracle problem, deleted, won't start)

1. Make a new Always Free Ubuntu server in Oracle (same steps as the first time) and install Stockbook on it
   with `server-setup/install.sh`. Don't start using it yet.
2. On the laptop: Oracle → bucket `stockbook-offsite` → Objects → download the newest
   `stockbook-offsite-....tar.gz.age`.
3. Open it on the laptop with the private key (`age -d -i stockbook-offsite-key.txt ...`), check
   `INVENTORY.txt` (every database `check=ok`).
4. Copy the opened files to the new server with `scp`, stop Stockbook there, put them in
   `/var/lib/stockbook` (`stockbook.db`, `accounts.db`, `shops/N/stockbook.db`, `jwt_secret.txt`, photos),
   owner `stockbook`, then start it.
5. Point the address (`stockbook07.duckdns.org`) to the new server's IP in DuckDNS.
6. Check: login, medicine count, shortage list, Master 2-step, Tally sync (the Tally computers keep using
   the same address and key, so they continue by themselves).
7. Set up the off-site backup again on the new server (`install-age`, `setup`, `timer`). Make a **new
   upload link** and delete the old one in Oracle.
8. Delete the opened copy from the laptop.

## 2. A database is damaged

Signs: the app shows errors on every page, the monitor email says the database check failed, or the nightly
backup reports `integrity` not ok.

1. Stop the app: `sudo systemctl stop stockbook`.
2. Keep the damaged file: `sudo cp /var/lib/stockbook/stockbook.db /var/lib/stockbook/damaged-$(date +%F).db`.
3. Take the newest good copy (server nightly backup first, else the off-site copy), check it with
   `PRAGMA integrity_check`, and put it in place.
4. Start the app and check as in 1.6. Records entered after that copy: see "Data age" above.

## 3. Something was deleted by mistake

Most deletions can be undone in the app (Undo, or Deleted items) for a while. If that is past:
1. Do **not** restore the whole database over the live one.
2. Open the newest copy from before the deletion with `restore-drill.sh` on a test machine (owner approval).
3. Find the missing records there and add them back in the live app (or have Claude make a small script that
   copies only those rows). The security records (logins, password resets) can't be deleted by the app.

## 4. Server passwords or keys may be leaked

1. Change the Master password and make new 2-step recovery codes (Master → Account → Security). Use
   "Emergency: logout everywhere".
2. Reset staff passwords (Team accounts → Reset password): their phones log out at once.
3. New Gmail app password (Google account), new Tally key (Computer keys → New, then the Tally computer).
4. In Oracle: delete the old upload link and make a new one; run `offsite-backup.sh setup` again.
   The off-site copies stay safe: the server never had the key that opens them.
5. If the server's SSH key may be leaked: make a new key pair in Oracle and replace it on the server.
6. If `jwt_secret.txt` leaked: all logins must be redone and saved keys entered again (Claude does this
   with the owner, step by step, after a fresh backup).

## 5. Moving to another hosting company

Same as section 1, with the new company's server instead of Oracle. Keep the old server running until the
new one is checked, then switch the DuckDNS address. The off-site bucket can stay in Oracle (it only needs
the upload link), or move to the new company's storage with the same `age` key.

## 6. The laptop is lost or broken

- The private key is also on the **pen drive** (and on paper, if written). Copy it to the new laptop
  (`E:\Stockbook-Offsite-Key\stockbook-offsite-key.txt`, plus the pen-drive copy) and get age again (see section 7).
- The server SSH key: make a new one in Oracle (Compute → instance → console) and add it to the server.
- If the lost laptop was not locked with a password: treat its keys as leaked (section 4) and make a **new
  off-site key pair**: new copies use the new key; old copies still open with the old key from the pen drive.

## 7. Getting the private key back from the pen drive (key recovery test)

Do this once now, and once a year:
1. Put the pen drive in, copy `stockbook-offsite-key.txt` to a new folder, e.g. `C:\KeyTest`.
2. Download age 1.4.0 for Windows from GitHub (FiloSottile/age releases), check its SHA-256
   (`127128B0B996...50B7B45F`), unzip into the same folder.
3. Download the newest off-site copy from Oracle and open it with the pen-drive key:
   `.\age\age.exe -d -i stockbook-offsite-key.txt -o test.tar.gz <file>.age`, then `tar -xzf` and look at
   `INVENTORY.txt`.
4. Delete `C:\KeyTest` afterwards (it holds the opened data).

## 8. Things that still need doing (Dec 2026)

- A full restore of the **real** copy into an isolated test server, with the owner's approval (the drill
  above was run on synthetic data only).
- Key recovery test from the pen drive (section 7), by the owner.
- Failure emails for the off-site copy arrive with the Batch 4 release.

## Measured with made-up data (2 January 2027)
`server-setup/recovery-rehearsal.sh` on a cloud test computer: about 100 shops, 200 photos, 217 MB.
- Locked off-site copy made and sent (to a receiver on the same computer): 7.6 s.
- Everything back on an empty server from the locked file, every database checked, logged in: about 6 s.
  All 200 photos and the login key came back exactly as they were.
- **RTO** (time until it works again): these seconds are only the machine's part. Getting a new server, the download, the address
  (DNS), the certificate and the person doing it come on top. Plan for hours until it was rehearsed on a second real server.
- **RPO** (what can be lost): off-site copy every night, so up to 24 hours; with the Gmail backup on, up to 12 hours.
- Moving to another provider uses the same file: nothing in it belongs to Oracle. Only the upload link of the off-site copy does.
- A restore in the app puts photos back before the database, so one that is stopped on the way never leaves entries without photos.
- Not done: a restore of the real shop's data on a second server (needs the owner's approval).
