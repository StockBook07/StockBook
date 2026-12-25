# Batch 4 release checklist (PR #147)

Prepared 2026-12-25. **Not merged, not live.** Live: `main` `62916dd` (Batch 3), build `85970555`.

## Release candidate

- PR **#147**, branch `security/batch4`, commit **`8cb4c3bed6ead41fd8c11c4506bbfeb6877b88e1`** (CI: see Results).
- Contains `main` (`62916dd`); nothing from BUG-T1, Tally v5, feedback, subscriptions or `commercial-readiness`.

## Scope

| Part | What changes on the live server |
|---|---|
| Shop backup password | Owner can set a backup password (Settings). From then on the Gmail backup and the downloaded full backup are locked (AES-256-GCM, key from the password with scrypt). **Off until the owner sets it**: nothing changes for a shop with no password. Plain backups made before still restore. Restoring any backup keeps the password that is set now |
| Open a locked backup without the server | `python backup_lock.py FILE.sblock` or `python manage.py open-backup FILE` on any computer with Python |
| Moved to a new server | If the saved key can't be opened (other server secret), Settings and Master say "set the backup password again"; backups do not quietly go out unlocked |
| Backup alerts | A failed nightly backup of any shop is emailed at once; off-site backup failed / older than 36 h / using over 80 % of the 10 GiB free space are shown in Master's checklist and emailed |
| Gmail card | "Test" button on the Gmail backup card |
| Controlled release | Master can approve one exact version (full commit id, Master password + 2-step code); the server then installs only that version. **Off** after the release; turning it on is a separate owner decision |
| Test-copy mode | `STOCKBOOK_ISOLATED=1` (restore drills only): no internet, no background jobs, TEST COPY bar. Not used on the live server |
| Scripts and guides | `offsite-backup.sh` (already used on live), `restore-drill.sh`, DR, maintenance and off-site guides |

## Migration

- No new tables, no changed columns, no deleted data, no new Python packages (`cryptography` came with Batch 1).
- Only new settings rows when the owner uses the new features.
- Upgrade tested on synthetic data: data made by the live code (`62916dd`) opened by Batch 4: every count equal,
  old employee login works, old plain backup restores.

## Results (2026-12-25)

| Check | Result |
|---|---|
| Backend tests | **187 passed, 0 failed, 0 skipped** |
| Frontend tests | **27 passed** |
| Production build | OK (same files as committed, only the source map path differs) |
| GitHub checks on `8cb4c3b` | see tracker |
| Upgrade drill live → Batch 4 (synthetic, 300 entries) | counts equal; old login ok; old plain backup restores; locked backup: wrong password refused, right one opens on another computer and restores |
| Found and fixed in this check | restoring an older plain backup removed the backup password, so later backups went out unlocked: fixed (`8cb4c3b`), test added (`test_restore_compat.py`) |
| Off-site backup on live (since 16 Dec) | unattended nightly copies; bucket allows only adding (overwrite/list/read/delete refused, 17 Dec); laptop key opened a copy (17 Dec). Owner to recheck `status` before release |

## Not yet possible (kept as open milestones)

- **Full real-data restore drill** (app started from a real off-site copy): needs a test machine. Oracle free
  server: "Out of host capacity" (17 and 25 Dec). Laptop option prepared: `LAPTOP_TEST_COPY.md` (needs the
  owner's approval before real data is used).
- Pen-drive copy of the off-site private key and its recovery test (owner).
- Tally key rotation (owner at the Tally computer).
- Real phone checks of the new Settings cards (owner, after release).

## Before release (owner)

1. Quiet time (no staff using the app).
2. Fresh 6-step backup (`pre-release-backup.sh`: copy, lock, download, hash match, check, clean) and the counts.
3. `sudo bash offsite-backup.sh status` shows ok and last night's time.
4. Write: **"Batch 4 backup verified, release approved."**

## Release and checks

1. Merge PR #147 through GitHub (protected `main`: 4 checks green), pinned to the approved commit.
2. The server updates itself (safety backup first). Outside checks: health build, logins refused without
   a key, Master and forged-key requests refused.
3. Server checks over SSH: services active, no errors, both databases `ok`, counts equal to the backup,
   off-site timer still set.
4. Owner phone checks: app opens, search, shortage entry and delete, Settings → Backup password card shows
   "not set", Gmail card **Test** OK, Master → Security checklist shows the off-site backup line.
5. Optional, owner decides: set the shop backup password (write it on paper; if it is forgotten, locked
   backups can't be opened by anyone).

## If something goes wrong

- The app does not start or behaves wrongly: Master → Updates shows the version; GitHub revert PR of the
  merge → the server goes back to `62916dd`. No data change to undo (no migration).
- Never restore an old database over newer records; the pre-release backup is for an emergency only.
- Controlled release stays off, so a rollback does not wait for an approval.
