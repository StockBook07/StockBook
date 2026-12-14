# Stockbook — Release, Rollback and Recovery Runbook

Last updated: 2026-12-14 · Applies from the commit that adds this file (branch `commercial-readiness`).
Nothing in this runbook has been run on the live server yet. Every step that changes the live server, a
release branch or the phone app needs the owner's approval in the conversation first (see `CLAUDE.md`).

No secret values are written here; only where each one lives.

---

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

### 1.1 First switch-over (one time)
Servers running today (build `ab23f883`, main `5451466`) still follow `main`. The first approved merge of
this work into `main` is therefore picked up by the old updater; from that version on the server follows
`release/stable`. So, in order, once the owner approves each step:
1. Owner approves merging `commercial-readiness` into `main` (PR). The live server updates once more from `main`.
2. Owner runs **Release → stable → version `main`** straight away, so `release/stable` exists and points at the same version. Until it exists the server just reports "Nothing has been released on the stable channel yet" and does not update.
3. From then on, merging to `main` changes nothing on the server until the owner runs Release.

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

**Not done yet — nothing below has been switched on or verified.** Claude has no permission to change repository settings.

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
| **Full server backup** (`.sbk`) | `accounts.db` + every shop's database (+ manifest with checksums, integrity result and schema) | every night 9 PM via the timer; the running server makes one itself if none succeeded in 24 h; **Master → Server → Back up now** | `data/system-backups/` + a copy in the owner's Gmail (label *Stockbook System Backup*, last 3) when the owner's shop has Gmail backup on | **Yes** — AES-256-GCM, key from the backup password (scrypt) |
| Shop's own Gmail backup | that shop's database + photos | every 12 h, if the shop switched it on | that shop's Gmail | No |
| Download to the shop laptop | one shop | when the shop sets it up | the shop's computer | No |

Retention (all of them): the last 14, then one a week for 8 weeks, then one a month for 12 months.
Each full backup is **read back from disk and verified** (decrypts, every file matches its SHA-256, every database passes
SQLite's `integrity_check`) before it counts. A `.sha256` file sits next to each one.
Failures are recorded in `data/system_backup_status.json` and raised by the health check (Master → Server → health alerts,
email): "Full server backup is not set up", "did not run" (critical after 3 days), "not copied to Gmail".

Photos are **not** in the full backup by default (size); they remain in the per-shop daily copies and Gmail backups.

### 3.1 Secrets are kept apart from backups
Never inside any backup: `data/jwt_secret.txt` (signs logins), the server `.env`, the GitHub access key
(`data/github-access/`), the backup key itself (`data/backup-key/`), Android signing key (GitHub secrets only).
Keep separately, by the owner:
- **Backup password — on paper at home and in a password manager.** It is not on the server (only a derived key,
  readable by the Stockbook service only) and no one can recover it. Changing it later does not re-lock old backups.
- A copy of `jwt_secret.txt` and `.env` in a password manager (optional: without them, a restored server simply
  makes everyone log in again, and saved Gmail / alert-email app passwords must be typed again).

---

## 4. Recovery procedures

Always: **never restore over a live database.** Restore into a new folder or a new server, check it, then switch.

### 4.1 Check a backup file
`cd /opt/stockbook/backend && .venv/bin/python manage.py verify-backup /path/stockbook-system-….sbk` → asks for the
backup password → lists the shops and says OK, or what is wrong.

### 4.2 Whole server lost (new server)
1. Install Stockbook on the new server (`server-setup/install.sh`). Stop it: `sudo systemctl stop stockbook`.
2. Copy the newest `.sbk` (from the owner's computer, or Gmail label *Stockbook System Backup*) to the server.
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
