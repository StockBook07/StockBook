# Hotfix release gate: `hotfix/critical-offline-backup-security`

Prepared 2026-12-14 for the owner's decision. **Nothing in this document has been done on the live server.**
Merging and deploying wait for the owner's explicit approval of this exact change.

| Item | Value |
|---|---|
| Live server (read-only check, `GET /api/health`) | `{"ok": true, "build": "ab23f883"}` |
| `main` (what the live server follows today) | `5451466fd6dc21deaaea1e3feb70d8ecc096de5d` |
| Hotfix commit (exact) | `46b543de5a4cf6e3a58072bee1165c5c2dabd22a` on `hotfix/critical-offline-backup-security` |
| Merge result | The hotfix is one commit directly on top of `main` (fast-forward). The merged `main` is byte-for-byte this commit. |

## A1–A3. What is being released, and that it is only that

- `46b543d` has exactly one parent, `5451466` = current `main`. No other work is included.
- Changed files (besides the rebuilt `backend/static`): `.github/workflows/ci.yml`, `CLAUDE.md`, `backend/manage.py`,
  `backend/requirements.txt`, `backend/requirements-dev.txt`, `backend/server.py` (+38 lines: `_backup_accounts`),
  two new backend tests, and in the app: `AppShell.jsx`, `OfflineSync.jsx`, `AuthContext.jsx`, `offlineQueue.js`
  (+ its test).
- Searched the diff for Tally, feedback, plans/subscriptions, dashboard and Master code: **none included.** These stay
  on `commercial-readiness` (not released).
- Checks on GitHub for `46b543d`: Backend tests, Python 3.9 start, Frontend build and tests, Secret scan, Dependency
  audit: **all passed**.
- Checked again here on a clean copy of `46b543d` (2026-12-14): backend tests **132 passed**; frontend tests
  **26 of 26 passed**; frontend build **compiled successfully**.
  Honest note: the JavaScript file built here (`main.409561a5.js`) has a different name from the one in the commit
  (`main.88f7af63.js`). The build includes the computer's folder path and build tool cache, so the name differs from
  one computer to another; the committed one (built and tested with this commit) is what the server will serve.

## A4. Backups that cover every pharmacy and the shop list

After the hotfix, every night (`manage.py backup`, run by the server's backup timer) and before every update
(`_backup_all`):
- the owner's shop database (`stockbook.db`), then each other shop (`shops/<id>/stockbook.db`) into its own
  `backups/` folder — one shop failing does not stop the others, and the command reports failure;
- the shop list `accounts.db` (shops, plans, login index, Master login) into `data/backups-accounts/`, made with
  SQLite's online backup (consistent while the app runs), checked with `PRAGMA integrity_check` and a shop count,
  folder `0700`, file `0600`; never sent to any shop's Gmail or download.

Before the hotfix (today): only the owner's shop was copied every night; shops 2+ and `accounts.db` were **not**
(that was one of the reasons for this hotfix). The live updater does copy every shop before an update, but not
`accounts.db`.

## A5. Off-server backup BEFORE deploying (owner runs this; Claude cannot)

Updated 2026-12-15 (Prompt 2.4 final): one script, `server-setup/pre-release-backup.sh`, tried here end to end on
test files (including a wrong passphrase, which is refused). It covers every shop database, the shop list
(`accounts.db`), the login key (`jwt_secret.txt`), all photos, the server set-up files (service and web server
files) and an inventory. Everything is readable by root only; the unlocked copy is deleted as soon as it is locked.
The passphrase is typed only in the server window when `openssl` asks; it is never stored or sent anywhere.

| Step | Where | What |
|---|---|---|
| 1 | Laptop PowerShell | `ssh -i <key file> ubuntu@<server>`; on the first connection compare the fingerprint with the one in Oracle Cloud (instance → console connection / boot log) before typing `yes` |
| 2 | Server | download the script from a fixed commit (link given by Claude), then `sudo bash pre-release-backup.sh copy` — every line `check=ok` |
| 3 | Server | `sudo bash pre-release-backup.sh lock` — passphrase twice; note the SHA-256 |
| 4 | Laptop PowerShell | `scp -i <key file> ubuntu@<server>:pre-release-*.tar.enc C:\Stockbook-Backups\` then `Get-FileHash ... -Algorithm SHA256` = the same value |
| 5 | Server | `sudo bash pre-release-backup.sh check` — opens the locked copy in a temporary folder, checks every database, counts photos, deletes the folder |
| 6 | Server | only after 4 and 5 passed: `sudo bash pre-release-backup.sh clean` (removes the download copy; the locked copy in `/var/lib/stockbook` stays) |

Step 5 proves the passphrase works and the databases open; the checksum only proves the laptop copy is identical.
A restore onto a separate server is the runbook's restore drill (can be done on the staging server, never on live).
Never restore this copy over the live data; it is only for an emergency (runbook section 4, into a new folder).

## A6. Protection on the server against old phones (old cached app)

What the server already enforces for every offline entry, whatever app version sends it:
- the entry is saved as made by **the person whose login sends it**, in **that login's shop** (shop isolation is by
  the login token; no shop id from the phone is trusted);
- `client_id` makes a repeated send of the same entry count once (per user);
- logins of a paused or deleted shop are refused.

What the server **cannot** do: tell an old app's queued entry from a new one. The old app sends no owner and no
time of creation, so if an old phone still holds another person's unsent entry and sends it after the update, the
server sees a normal entry by the logged-in person. This is the remaining risk until every phone has the new app;
it is the same risk as today, not a new one. It is reduced by: deploying after shop hours, the first opening with
internet (A7), and the advice in runbook section 6.

## A7. App update on phones and browsers (service worker)

- The service worker (`stockbook-v3`) shows the saved copy of the app at once, then fetches the new one in the
  background; the app checks `/api/health` every 60 seconds and reloads to the new build at a quiet moment.
- On the **old** app, the first thing it does when opened is to send any waiting entries — before it can reload.
  So the first opening after the update may still run the old sending code once (A6).
- The hotfix does not change the service worker or its cache name, and does not clear anything stored on the
  phone.

## A8. Old entries are never given to someone else automatically

The new app moves entries saved by the old app (key `stockbook-offline-queue`, no owner recorded) aside to
"Older entries — not sent" (`stockbook-offline-legacy`). They are **not** sent, not deleted, and not assigned to
whoever is logged in. Only a shop owner/admin sees them (Settings → Offline entries) and can save them to a file,
add one to their own shop on purpose, or delete one after confirming. New entries are stored with their maker and
shop (`stockbook-offline-queue-v2`) and are sent only when that same person is logged in to that same shop.
Tested in `offlineQueue.test.js` (26 tests).

## A9. Short check on a real Android phone (owner or staff; Claude cannot do this)

Claude has no phone and no login to the live app, so **no device test has been done**. After the deploy, with one
phone and two staff logins (A, B) of the same shop:
1. Open the app with internet. Master/Settings shows the new build `46b543d…` (or `/api/health`).
2. Login A. Turn internet off. Add a shortage entry "TEST A". The orange "saved on this phone" note shows 1.
3. Still offline, press Log out: the app warns that 1 entry is waiting. Cancel. Turn internet on: the entry is sent,
   shows under A, note disappears.
4. Offline again, login A, add "TEST A2". Log out anyway (confirm). Log in as B, internet on: "TEST A2" must
   **not** appear under B. Log in as A again: it is sent under A.
5. If an old phone (not yet updated) had waiting entries: Settings → Offline entries shows them under "Older
   entries — not sent" for an admin only.
6. Delete the TEST entries (undo / delete in the app).
Write down: phone model, app version, time, result of each step.

## A10. Rollback

- How: revert the merge commit on `main` (a new commit; no force-push, no history rewrite) — needs the owner's OK.
  The live updater backs up every shop, test-starts the old version on copies, switches. Or on the server:
  `cd /opt/stockbook && git reset --hard 5451466 && sudo systemctl restart stockbook` only if the app cannot start.
- Data: the hotfix adds no tables or columns. Entries made after the update stay. Do **not** restore a backup to
  roll back (that would lose them).
- On phones: the old app ignores the new `-v2` entries (they stay on the phone, unsent, until the new app comes back),
  and moved-aside legacy entries stay aside. But the old app's unsafe behaviour returns for **new** offline entries
  made while rolled back. So roll back only for a serious fault, and repeat the runbook section 6 advice to shops.
- The new backup folders (`backups-accounts`, shop backups) are kept; nothing deletes them.

## A11. After the deploy (owner, about 15 minutes)

1. `/api/health` shows the new build; Master → Updates shows the update and "ok".
2. Log in as the owner; open shop 1's board; the shortage list loads.
3. If there is a second shop: log in there; it shows only its own list.
4. Add one shortage entry online; it appears on the board; undo it.
5. Offline test A9 steps 2–3 on one phone.
6. Tally: Settings → Tally shows the last sync; press Sync now once; it finishes.
7. Next morning: `ls -lt /var/lib/stockbook/backups-accounts | head -3` and
   `ls -lt /var/lib/stockbook/shops/*/backups | head` show new files from last night; Master → Server shows disk and
   memory fine; the backup timer `systemctl status stockbook-backup.timer` is active.

## Incident review (replaces the earlier "no formal response needed")

The earlier note said no formal incident process was needed until a real case is found. That was too strong:
**no evidence of a problem is not evidence that none happened.**

- **Evidence available:** none of a wrong or lost entry has been reported to Claude. Claude has not looked at
  any live data and cannot. No sign of outside misuse is known.
- **Limits of what can be checked:** a wrongly sent entry is stored as a normal entry by the person logged in, in
  that person's shop; an entry refused by the server was deleted on the phone and left no trace. So the database
  alone cannot prove either way. Server logs (if kept) show requests, not which phone queued an entry when.
- **Data that could have been affected:** shortage-list entries (medicine name, quantity, company, supplier, note,
  photo) made offline on a shared phone: (a) saved under another staff member of the same shop, (b) saved into
  another shop on the same phone (cross-shop, only if a phone was used for two shops), or (c) lost. No passwords,
  payment or customer health records are in these entries; customer names can appear only if typed in a note.
- **Containment:** the hotfix (when approved) stops new cases; until then, the runbook section 6 advice; old
  entries are kept aside, never auto-assigned.
- **What the owner should do:** (1) ask every shop the questions in runbook section 7 and keep their answers;
  (2) where a shop reports a case, check that shop's own list with its owner, fix by hand, and tell both shop
  owners in writing if an entry crossed shops; (3) keep a short written record (date, shop, what, action);
  (4) if any customer's personal details are found in another shop's list, get advice from a lawyer or data
  protection professional on whether the shop or customers must be informed under India's data protection law
  (Digital Personal Data Protection Act, 2023, and its rules) — Claude cannot give that legal opinion.

## Exact release procedure (to be run only after the owner says "release the hotfix")

1. Owner: confirm no shop is busy (after shop hours). Run A5 and keep the `.enc` file and its sha256 off the server.
2. Claude (with approval): open the PR `hotfix/critical-offline-backup-security` → `main` via the GitHub API;
   confirm the checks on `46b543d` are green; the owner approves the merge (or tells Claude to merge it).
   Because the server follows `main`, the `tell-server` workflow pokes it and it updates within about a minute
   (backup of every shop → test start on copies → switch).
3. Owner: A11 steps 1–6 straight away; step 7 the next morning; A9 on one phone when staff are in.
4. If something is wrong: runbook section 5, then A10.
5. Afterwards: record the result in `STOCKBOOK_PROGRESS_TRACKER.md`. The Tally and other `commercial-readiness`
   work is a separate release with its own approval.
