# Stockbook — Release, Rollback and Recovery Runbook

Last updated: 2026-12-14 · Applies from the commit that adds this file (branch `commercial-readiness`).
Nothing in this runbook has been run on the live server yet. Every step that changes the live server, a
release branch or the phone app needs the owner's approval in the conversation first (see `CLAUDE.md`).

No secret values are written here; only where each one lives.

---

## 0. Four tracks (decided 2026-12-14)

| Track | Branch | What | Reaches shops when |
|---|---|---|---|
| 1. Emergency hotfix | `hotfix/critical-offline-backup-security` (from live `5451466`) | Offline entries only under their maker, refused ones kept, old-app entries kept aside; nightly backup of every shop + the shop list | Owner approves merging it into `main` (= live today, see 1.1) |
| 2. Switch servers to release branches | `commercial-readiness` (Release workflow, updater channels) | Servers stop following `main` | Owner approves, steps in 1.1 |
| 3. Feedback | `commercial-readiness` (FB-01) | Shops send feedback to Master | Separate approval, after track 2 |
| 4. Commercial / security | later prompts | Plans, payments, SEC-01 … | Separate approvals |

The hotfix branch contains **no** feedback, design, dashboard, plan or release-channel changes. `commercial-readiness`
already contains the hotfix (merged in), so nothing is lost or done twice when track 2 follows.

## 1. How a change reaches shops

```
feature branch ──PR──▶ main ──(owner runs "Release", beta)──▶ release/beta ──▶ test server
                         │
                         └──(owner runs "Release", stable)──▶ release/stable ──▶ every shop's server
phone app: owner runs "Publish Android app" ──▶ apk-files-beta / apk-files ──▶ servers copy it ──▶ phones
```

| Piece | What it does | Who starts it |
|---|---|---|
| `.github/workflows/ci.yml` ("Checks") | On every PR and push: backend tests (Python 3.10), "Python 3.9 start" (the server's Python), frontend tests + build, secret scan (gitleaks), dependency audit (report only) | Automatic |
| `.github/workflows/android-apk.yml` | Builds the phone app to check it compiles. **No signing key, never published.** | Automatic |
| `.github/workflows/release.yml` ("Release") | Checks that the four required checks passed on that exact commit, moves `release/<channel>` to it, tags it `release-<channel>-<date>-<sha>`, tells the stable server | **Owner only, by hand** |
| `.github/workflows/publish-android.yml` ("Publish Android app") | Checks pass → builds and signs → keeps the old app as tag `apk-<channel>-1.<old>` → puts the new one on `apk-files` (stable) or `apk-files-beta` | **Owner only, by hand** |
| `.github/workflows/tell-server.yml` | When `release/stable` moves, pokes the server so it updates within a minute | Automatic, only after a Release |
| `backend/updater.py` | The server follows **one release branch** (Master → Updates → Release channel: stable / beta / internal=main). Before switching it backs up every shop, then **test-starts the new version on copies of the databases**; if that fails, the server stays on the current version | Server |

Required checks (a release is refused unless all passed): **Backend tests · Python 3.9 start · Frontend build and tests · Secret scan.**
The list lives in `.github/scripts/require-checks.py`.

### 1.1 First switch-over (one time) — nothing here is done yet; every step needs the owner's OK
Servers running today (build `ab23f883`, main `5451466`) still follow `main`: `backend/updater.py` pulls `main`
and `tell-server.yml` pokes the server on every push to `main`. So today **every merge into `main` is a release.**

Step A — hotfix (track 1), when approved:
1. Open a PR `hotfix/critical-offline-backup-security` → `main`; the Checks must be green on its last commit.
2. Best time: after shop hours (see 6.2, "first opening after an update"). Owner approves the merge.
3. The live updater backs up every shop, then updates. Check: `/api/health` shows the new build; Master → Updates;
   the next morning check that `data/backups-accounts/` and `data/shops/<id>/backups/` got a new file.

Step B — switch to release branches (track 2), only after the hotfix has run well for some days:
1. Create the tags of the current version first (section 2, item 5), so there is a named way back.
2. Owner approves the PR `commercial-readiness` → `main`. **This also brings the feedback feature live** unless it is
   switched off first; if feedback must wait, a branch without it is made first (ask Claude).
3. The old updater pulls `main` one last time. The new updater on the server now follows `release/stable`.
4. Straight away: **Actions → Release → channel `stable`, version = the same commit** (`main`). Until
   `release/stable` exists the server only reports "Nothing has been released on the stable channel yet" and stays
   on the version it has — it does not stop or go back. So there is no gap in service.
5. Check: Master → Updates shows channel `stable` and that version. From now on a merge into `main` changes nothing
   on any server until the owner runs Release.

Why this cannot release an unapproved commit afterwards: servers fetch only `release/stable`; only the Release workflow
moves it; Release runs only when started by hand **and** only for the repository owner's account
(`if: github.actor == github.repository_owner`); it refuses a commit whose four required checks did not pass
(`.github/scripts/require-checks.py`) unless the owner ticks *skip_checks*, which is written into the release tag.
What it does **not** stop: someone with write access pushing to `release/stable` directly. On a public repository a
ruleset can block that for free (section 2); otherwise keep write access to the owner alone.

### 1.2 Normal release
1. PR into `main`; the Checks must be green. Owner approves the merge.
2. (If a test server exists) **Actions → Release → Run workflow → channel `beta`, version `main`.** Try it on the test server.
3. **Actions → Release → channel `stable`, version `main`** (or the exact commit id tried on beta).
4. Within about a minute the server: backs up every shop → test-starts the new version on copies → switches → restarts. Master → Updates shows the version and the last 10 updates.

### 1.3 Rollback (server)
1. Actions → Release → channel `stable`, **version = the previous `release-stable-…` tag** (listed under Code → Tags, or in the summary of the previous run).
2. Tick **skip_checks** only when going back to a version made before the Checks existed (anything up to `5451466`).
3. The server goes back the same way (backup, test-start, switch).
4. If the server itself cannot start: on the server, `cd /opt/stockbook && git reset --hard <previous-sha> && sudo systemctl restart stockbook` (owner or someone with SSH; the deploy key stays on the server).

Rollback never overwrites business data: it changes only the program files. The databases stay as they are, so
entries made after the release are kept. Before switching in either direction the updater makes a backup of every
shop. Do not "roll back" by restoring a backup — that would lose those entries (see section 4).

Hotfix rollback (before track 2): revert the merge commit on `main` (a new commit, no history rewrite; needs the
owner's OK). The hotfix changes no database tables. Entries waiting on phones in the new format
(`stockbook-offline-queue-v2`) are ignored by the old app, not deleted, and are sent by their maker after the next upgrade.

### 1.4 Database changes and rollback
- All schema changes so far only **add** tables or columns, with defaults, and are safe to run twice (`ALTER TABLE … ADD COLUMN` inside `init_db` / `shops.configure` / `feedback.configure`). Older code ignores new columns, so rolling back code never needs a database change.
- Rule for new work: **never rename or drop a column, never change what a value means, in the same release that starts using it.** Add first; remove only two releases later. A PR that breaks this rule must say so and include its own rollback steps.
- There is no schema-version table; the full backup's `manifest.json` records every table and column, so the schema in use on any date can be checked.

### 1.5 Phone app
1. **Actions → Publish Android app → channel `beta`** (version: `release/beta` or a commit). Install it on one phone from the beta release (`apk-beta`).
2. When it is good: **Publish Android app → channel `stable`.** Servers pick it up from `apk-files` within hours; phones offer the update.
3. Rollback: the replaced app is kept as tag `apk-stable-1.<old>` (and the release history). Re-run Publish with the version that built it, or attach the old APK to `apk-latest` by hand.
4. Current stable app before this work: version **1.22 (code 22)**, from `apk-files` commit `5c76278`, SHA-256 `1e8f0515…6007b` (Stockbook) and `5833798f…29224` (Stockbook Master). Full hashes: progress tracker, section "Production versions".

---

## 2. Manual GitHub settings (only the owner can do these)

**Not done yet — nothing below has been switched on.** Claude has no permission to change repository settings.

What was checked on 2026-12-14 (read-only, GitHub API):

| Item | Found |
|---|---|
| Repository visibility | **public** (owner type: personal account). Anyone can read the code **and these docs**, including the security audit. |
| Branch protection on `main` | none ("Branch not protected") |
| Rulesets | none |
| Protected branches | none |
| Workflows on `main` today | `android-apk.yml` (build check), `tell-server.yml` (pokes the server on push to `main`) — no tests run before a change goes live |
| Environments, Actions permissions, collaborators, account plan | **could not be read** from here (permission refused) — the owner should look: Settings → Environments, Settings → Collaborators, github.com/settings/billing |

What each GitHub plan gives (GitHub's own documentation, checked 2026-12-14):
- Branch protection and rulesets: **free on public repositories**; private repositories need Pro, Team or Enterprise.
- Environments with **required reviewers**: "If you are on a GitHub Free, GitHub Pro, or GitHub Team plan, required
  reviewers are only available for public repositories." So **GitHub Pro does not add required reviewers for a private
  repository**; only Enterprise does. Do not buy Pro for that.
- Environment secrets and deployment-branch limits: public repositories on every plan; private ones on Pro/Team.

Most affordable secure choice — the owner decides the first point:
1. **Visibility.** Public = every protection below is free, but the code and the docs (with weak spots, until they are
   fixed) are readable by anyone. Private = code hidden, but on GitHub Free rulesets are not enforced. Private + Pro
   (about US$4/month) = rulesets enforced; still no required reviewers — the owner-only check inside the workflows
   (`github.actor == github.repository_owner`) does that job on every plan.
   Claude's recommendation: make it **private** (paying customers' business software should not have its security
   notes public), and add Pro only if more people get write access.
2. Keep **write access to the owner alone** (no collaborators, no deploy keys with write). This is the one protection
   that works on every plan.
3. Turn on 2-step login for the owner's GitHub account (github.com/settings/security).

1. **Protect `main`** — Settings → Rules → Rulesets → New branch ruleset (or Settings → Branches → Add rule):
   target `main`; Require a pull request before merging; Require status checks: `Backend tests`, `Python 3.9 start`, `Frontend build and tests`, `Secret scan`; Block force pushes; Restrict deletions.
2. **Protect `release/*`, `apk-files`, `apk-files-beta`** — ruleset: Restrict updates (allow only GitHub Actions / repository admins), Restrict deletions.
3. **Environments** — Settings → Environments → create `stable`, `beta`, `android-stable`, `android-beta`; on `stable` and `android-stable` add **Required reviewers: the owner**.
4. **Variable** — Settings → Secrets and variables → Actions → Variables: `STOCKBOOK_BETA_SERVER_URL` (only when a test server exists).
5. **Tags for today's live versions** (Claude's network could not create tags): Code → Releases → Draft a new release → "Choose a tag" → type and create on the given commit:
   `prod-2026-12-14-ab23f883` on `5451466` (main) and `apk-stable-1.22` on `5c76278` (branch `apk-files`).

**Plan limits.** For a *private* repository on GitHub Free, rulesets / branch protection and environment
reviewers are **not enforced** (GitHub shows the settings but needs GitHub Pro or Team for private repos).
Options: (a) GitHub Pro for the owner's account (about US$4/month) — then 1–3 work; (b) stay on Free:
the protection is then what this repository enforces itself — only people with write access can run
Release/Publish, the workflows refuse versions whose checks failed, and servers no longer follow `main` —
and nobody else should be given write access. To verify after setting: Settings → Rules shows the ruleset
as **Active**, and a test PR with a failing check shows "Merging is blocked".

---

## 3. Backups — what, where, how often

"`data/`" below means the server's data folder: `/var/lib/stockbook` on the Oracle server (`STOCKBOOK_DATA_DIR`),
`backend/data` on a shop computer. The app itself is in `/opt/stockbook`.

| What | Holds | When | Where | Encrypted |
|---|---|---|---|---|
| Per-shop daily copy | that shop's database (+ new photos) | every night 9 PM (`stockbook-backup.timer` → `manage.py backup`) and before every update | owner's shop: `/opt/stockbook/backend/backups/` (+ second drive if set); other shops: `data/shops/<id>/backups/` | No (same server) |
| Shop list copy | `accounts.db`: shops, plans / paid-until, logins index, Master login, feedback, Master activity | same times | `data/backups-accounts/` | No (same server) |
| **Full server backup** (`.sbk`) | `accounts.db` + every shop's database (+ manifest with checksums, integrity result and schema) | every night 9 PM via the timer; the running server makes one itself if none succeeded in 24 h; **Master → Server → Back up now** | `data/system-backups/` + a copy in the platform's own off-server place (`SYSTEM_BACKUP_COPY_DIR`, see 3.2). **Never in any shop's Gmail.** | **Yes** — see 3.2 |
| Shop's own Gmail backup | that shop's database + photos | every 12 h, if the shop switched it on | that shop's Gmail | No |
| Download to the shop laptop | one shop | when the shop sets it up | the shop's computer | No |

Retention (all of them): the last 14, then one a week for 8 weeks, then one a month for 12 months.
Each full backup is **read back from disk and verified** (decrypts, every file matches its SHA-256, every database passes
SQLite's `integrity_check`) before it counts. A `.sha256` file sits next to each one.
Failures are recorded in `data/system_backup_status.json` and raised by the health check (Master → Server → health alerts,
email): "Full server backup is not set up", "did not run" (critical after 3 days), "not copied off the server".

Photos are **not** in the full backup by default (size); they remain in the per-shop daily copies and Gmail backups.

Four kinds of backup, kept apart:

| Kind | What | Who may see it | Where it may go |
|---|---|---|---|
| A. One pharmacy | that shop's database (+ photos) | that shop's owner | that shop's server folder, that shop's own Gmail, that shop's laptop |
| B. Whole platform | every shop + the shop list (`.sbk`) | StockBook (owner) only | server + `SYSTEM_BACKUP_COPY_DIR` only |
| C. Shop list | `accounts.db` (shops, plans, login index, Master login, feedback) | StockBook only | server `data/backups-accounts/`; inside B |
| D. Login / recovery secrets | `jwt_secret.txt`, `.env`, backup password, GitHub key, Android signing key | owner only | never in any backup; password manager / paper (3.1) |

A shop's backup settings (its Gmail, its laptop download) only ever carry kind A for that one shop
(`_full_backup_zip` reads only the current shop's database and photos). Until 2026-12-14 the full server backup (B)
was also copied into the Gmail of the owner's own shop (shop 1) — that is removed on `commercial-readiness`; copies
already in that Gmail are left there (not deleted); the owner may delete them by hand.

### 3.1 Secrets are kept apart from backups
Never inside any backup: `data/jwt_secret.txt` (signs logins), the server `.env`, the GitHub access key
(`data/github-access/`), the backup key itself (`data/backup-key/`), Android signing key (GitHub secrets only).
Keep separately, by the owner:
- **Backup password — on paper at home and in a password manager.** It is not on the server, nothing that can open a
  backup is on the server (3.2), and no one can recover it. Changing it later does not re-lock old backups: keep the
  old password as long as its backups are kept (up to 12 months).
- A copy of `jwt_secret.txt` and `.env` in a password manager (optional: without them, a restored server simply
  makes everyone log in again, and saved Gmail / alert-email app passwords must be typed again).

### 3.2 How the full server backup is locked (format 2, `SBK2`)
- From the backup password + a random salt, scrypt (N=2^15, r=8, p=1) makes a 32-byte secret; that is an X25519 private
  key. Only its **public** half (+ salt, set date, a 12-character check code) is stored on the server in
  `data/backup-key/key.json` (folder 700, file 600). The password and the private key are never stored or logged.
- Each backup: a new one-time X25519 key pair; shared secret with the stored public key; HKDF-SHA256 → 256-bit content
  key; AES-256-GCM with a random 96-bit nonce; the file header (magic, salt, one-time public key) is authenticated too.
  Layout: `SBK2 | salt(16) | one-time public key(32) | nonce(12) | ciphertext+tag`.
- So the running server can **make** backups unattended but **cannot open any**, even if someone copies the whole
  server disk: opening needs the password (tested: `test_system_backup.py` tries the stored key file and the login
  secret and both fail). Older `SBK1` files (password-derived key kept on the server) still open with the password.
- Integrity: GCM tag over everything + SHA-256 of every file inside, checked by reading the file back after writing;
  each database is copied with SQLite's online backup (a consistent snapshot while shops keep working) and must pass
  `PRAGMA integrity_check`.
- Off-server copy: set `SYSTEM_BACKUP_COPY_DIR=/path` in the server's `.env` to a place StockBook controls that is
  **not** on the server's own disk (for example an Oracle Cloud block volume or an object-storage bucket mounted with
  rclone; Oracle's free tier includes object storage). It is refused if it points inside the data folder. The file is
  copied with a temporary name, compared by SHA-256, then renamed; the same keep plan applies there. Nothing is sent
  anywhere when it is not set; Master → Backups then says so.

Per-shop backups (kind A) are **not encrypted** (on the live version and on these branches): the shop's database in its
own Gmail or laptop is plain SQLite. Saved app passwords inside it are sealed with a key made from `jwt_secret.txt`,
which is never in a backup. Encrypting kind A is task SEC-05 (Prompt 3/4).

---

## 4. Recovery procedures

Always: **never restore over a live database.** Restore into a new folder or a new server, check it, then switch.

### 4.1 Check a backup file
`cd /opt/stockbook/backend && .venv/bin/python manage.py verify-backup /path/stockbook-system-….sbk` → asks for the
backup password → lists the shops and says OK, or what is wrong.

### 4.2 Whole server lost (new server)
1. Install Stockbook on the new server (`server-setup/install.sh`). Stop it: `sudo systemctl stop stockbook`.
2. Copy the newest `.sbk` (from `SYSTEM_BACKUP_COPY_DIR`'s storage, or the owner's computer) to the server.
   If no `.sbk` exists (the hotfix-only version has none): each shop's newest daily copy (that shop's Gmail or laptop,
   kind A) + the newest `data/backups-accounts/` copy, if the disk survived. **On the live version today nothing of
   shops 2+ or of the shop list leaves the server**, so a lost disk loses them — the main remaining risk until
   track 2 + an off-server place are in use.
3. `.venv/bin/python manage.py restore-system FILE /var/lib/stockbook-restored` (the folder must not exist or be empty).
4. Point the service at it (`STOCKBOOK_DATA_DIR`) or move the folder into place, then `sudo systemctl start stockbook`.
5. Check: log in to Stockbook Master; open the shop list (plans and paid-until dates); log in to the owner's shop and one other shop; open Feedback.
6. Set the backup password again in Master → Server (it is not in the backup). Re-enter Gmail / alert-email app passwords if `jwt_secret.txt` was not kept.
7. Phones: everyone logs in again if the old `jwt_secret.txt` was not restored.

### 4.3 One shop's data damaged, server fine
Use that shop's own daily copy (Settings → Backups → Restore from a backup file, or Master → download the shop's backup first).
Shop restore keeps shops apart (`test_restore_keeps_shops_apart`).

### 4.4 Only the shop list (`accounts.db`) damaged
Stop Stockbook; move the damaged `data/accounts.db` aside (do not delete); copy the newest `data/backups-accounts/stockbook-….db`
to `data/accounts.db`; start; check Master → shops and logins. Changes since that copy (new sign-ups, plan changes) must be redone.

### 4.5 Restore drill (monthly, not on the live server)
On any computer: `git clone`, `pip install -r backend/requirements.txt`, then steps 4.1 and 4.2 into a temp folder and
`STOCKBOOK_DATA_DIR=<folder> python manage.py run` on a spare port; log in to Master and two shops. Note the date in the
progress tracker. The automatic version of this drill is `backend/tests/test_system_backup.py`, run on every PR.

---

## 5. If something goes wrong after a release
1. Look: Master → Updates (last update and its result), Master → Server (health).
2. Roll back (1.3). The pre-update backup of every shop is already on the server.
3. If data looks wrong: do **not** restore over it; make a fresh full backup first (Master → Back up now), then follow 4.2/4.3 into a new folder and compare.

---

## 6. Advice for pharmacies until the fix is everywhere (owner can forward this)

1. **Before logging out or letting someone else log in on a phone, wait until the orange "saved on this phone" note is
   gone** (it shows entries not yet sent). If it stays, open the internet and wait, or ask the person who made them to
   log in again.
2. Do not switch to another shop on a phone that still shows entries waiting.
3. After an update, the first opening of the app may still be the old version for a moment; if possible open it once
   with internet before starting work, and after shop hours if an update was announced.
4. **Never clear the app's data / browser storage** to "fix" something — unsent entries are only on that phone.
5. If an entry is missing, or shows under the wrong person or shop, tell the owner with: phone, login, time, medicine
   name. Do not re-enter it until checked (to avoid doubles).
6. Keep the shop's own backup on (Settings → Backups → Gmail or laptop download).

The new version keeps entries from the old app that it cannot place in **"Older entries — not sent"** (Settings →
Offline entries, shop owner/admin only). Nothing there is sent or deleted by itself. The admin can save them to a file,
add one explicitly to their own shop, or delete one after a confirmation.

## 7. Checking whether the old offline problem ever happened (read-only)

No sign of misuse is known; the problem is a fault in the app, triggered only by normal use (an entry saved without
internet on a phone, then a different login or shop on the same phone before it was sent). Claude has not looked at
any live data and cannot.

Honest limit: the database **cannot** show it by itself. A wrongly sent entry is stored as a normal entry by whoever
was logged in, in that person's shop. Refused entries were dropped on the phone and left no trace on the server.
What can be done without exposing anyone's data:
1. Ask each shop (one message from the owner): do staff share phones or switch logins/shops on one phone? Has an
   entry ever gone missing, appeared twice, or appeared under the wrong name?
2. Only where a shop says yes: with that shop's owner, look at that shop's own list for the reported day/person
   (their data, their permission). Fix by hand in the app (edit/undo) — no database edits.
3. If an entry of one shop is found in another shop's list: tell both shop owners, remove it from the wrong shop
   by hand, and note it in the progress tracker. That would count as a (small) data incident to the affected shop.
4. Backups: on the server, read-only — `ls -lt data/shops/*/backups | head` and `ls -lt data/backups-accounts` (the
   latter exists only after the hotfix). Shops 2+ having no daily copy before the hotfix is expected (it was the bug).
Correction (2026-12-14): an earlier version said no formal incident response was needed until a case is found.
No evidence is not proof that nothing happened. Treat this as a possible incident that is being reviewed: keep a
written record of the questions asked and the answers, follow steps 1–4, and see `docs/HOTFIX_RELEASE_GATE.md`
("Incident review") for the evidence, limits, data that could be affected, containment and when to get professional
advice about informing shops or customers.
