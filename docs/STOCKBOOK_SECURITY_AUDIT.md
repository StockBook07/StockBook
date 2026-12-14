# Stockbook — Security, Privacy and Compliance Audit

Audit date: 2026-12-14 · Type: **read-only code audit** (no live server, live data or settings were touched) · Status: draft, updated after Prompt 2 (branch `commercial-readiness`)

No secret values are written in this document. Where a secret exists, only its *location* is named.

Marking: **Confirmed** = seen in code or proved by a test · **Code, not reproduced** = the code does it, the real situation was not run · **Assumption** = not checked.

## What is already good (confirmed)

- Passwords are hashed with **bcrypt** (`backend/server.py`, `hash_password`).
- Login cookie is `httponly`, `samesite=lax`; the server installer sets `COOKIE_SECURE=true` (`server-setup/install.sh`).
- Every shop has its own SQLite file; the shop is taken from the login token and checked on each request (`_shop_of_request`, `get_current_user`). Tests: `test_multishop::test_shops_are_kept_apart`, `test_restore_keeps_shops_apart`.
- Owner-only actions are checked on the server (`require_owner`, `require_master`), not only hidden in the app. Of 184 server routes, the 20 without a login check are all meant to be public (login, sign-up, forgot password, health, version files, APK download, public features page, Tally upload with its own key, "new version" ping).
- Sign-up / forgot-password codes are hashed and have a try limit (`shops.py`, `CODE_TRIES`).
- Failed logins are limited per user and per address, with a threat monitor that emails the owner (`_login_check`, `monitor.py`).
- Logged-in phones can be seen and logged out (`devices.py`, token `sid` + `token_version`).
- The Gemini key stays on the Stockbook HQ server; shops call HQ with a plan code (`notebook.py`).
- Android: `allowBackup=false`, signing keys come from GitHub secrets, not the repo.
- `.gitignore` covers keystores, `.env`, `backend/data`, backups and the Tally/Server-Backup settings files.
- **Secret scan of the Git history**: 0 findings — see *Repository secret scan* below for exactly what was and was not covered.

## Findings

| ID | Pri | Finding | Status | Where | Fix |
|---|---|---|---|---|---|
| SEC-01 | **P0** | **Passwords can be read back.** Besides the bcrypt hash, every password is stored reversibly in `users.password_view` (a keystream derived from the JWT secret), and `GET /users/{id}/password` returns it to admins. Anyone who gets a backup file *and* the JWT secret file can read every staff password; people reuse passwords. | Confirmed (`seal_password`, `test_passwords_view`) | `backend/server.py` | Reset-only design: remove the endpoint and the eye button, then empty the column (needs owner approval: it changes live data). |
| SEC-07 | **P0** | **Offline entries are not tied to who made them.** The queue in the phone's storage (`stockbook-offline-queue`) is kept on logout and sent with *whoever logs in next*. On a shared phone, entries can land under another person — or another shop. | Code, not reproduced | `frontend/src/lib/offlineQueue.js`, `context/AuthContext.jsx` (logout clears saved copies, not the queue) | Store shop + user with each entry; send only for the same login; show the rest as "waiting for <name>". |
| REL-01/02 | **P0** | **No gate before production.** Any push to `main` is pulled by every server within minutes (`tell-server.yml` + `updater.py`); there is no automatic test run, no branch protection, no staging. | Confirmed (`.github/workflows`) | Workflows, `backend/updater.py` | See ARCHITECTURE → Release path. |
| SEC-03 | P1 | **Stockbook Master has one password and no second step**, a 180-day token, and controls every shop (pause, delete, backups). No separate log of Master actions. | Confirmed | `require_master`, `master_login` | Authenticator-app code, 7–30 day Master sessions, Master action log. |
| SEC-02 | P1 | **Shop logins never expire** by default (`SESSION_DAYS=0`, cookie 10 years). A lost phone stays logged in until an admin removes it. | Confirmed | `server.py` ~line 884 | Expire after N days without use (sliding), keep "remember this phone". |
| SEC-05 | P1 | **Backups are not encrypted** — local copies, the second drive, the Gmail copy and the laptop download are plain SQLite/zip. They hold customer names, phone numbers, credit amounts and H1 entries. | Confirmed (no encryption code in `backup.py`, `gmail_backup.py`) | Backups | Encrypt with a key kept by the owner (not on the same disk); document recovery. |
| DAT-02 | P0 | **`accounts.db` is not backed up.** It holds the shop list, plans/`paid_until`, Master login, devices and feedback. Per-shop databases are backed up, this shared one is not. | Code, not reproduced | `_backup_all` → `backup.run_backup` per shop only | Add it to the backup set and to Master → Backups. |
| SEC-04 | P1 | Login limits are kept in memory: a restart clears them. Fine for one process; weak if restarts are frequent. | Confirmed | `_login_check` | Store counters in `accounts.db`. |
| SEC-06 | P2 | Supplier links never expire (they can be revoked/renewed). | Confirmed | `desk.py` | Optional expiry (e.g. 90 days) and "last opened" date. |
| SEC-09 | P2 | Android allows plain `http` to every address (needed for shop Wi-Fi mode), and the APK is not shrunk/obfuscated. | Confirmed | `network_security_config.xml`, `build.gradle` | Allow http only for private network ranges; turn on minify. |
| SEC-10 | P3 | `POST /system/new-version` needs no login; it can only make the server check GitHub, at most every 20 s. | Confirmed | `server.py` | Acceptable; could add a shared header. |
| SEC-11 | P2 | One JWT secret both signs logins and seals viewable passwords. | Confirmed | `seal_password` | Goes away with SEC-01. |
| SEC-12 | P2 | Permissions are checked per route by hand (`Depends(...)` on 157 places). No test lists every route with the roles allowed. | Confirmed | `server.py` | TST-01: route-by-role table test so a forgotten check fails CI. |
| DAT-01 | P0 | Offline entries that the server refuses (anything except "no internet" and "logged out") are **dropped without telling anyone**. | Confirmed in code | `offlineQueue.js` `flush()` | Keep them in a visible "Couldn't send" list with the reason. |

## Status after Prompt 2 (on branch `commercial-readiness`, not merged, not live)

| ID | Status | Proof |
|---|---|---|
| SEC-07, DAT-01 | **Fixed on branch.** Entries carry `shop:user`; only that login sends them; refused ones go to a "Couldn't send" list with the reason; 5xx/429 are retried, after 30 tries kept as failed; old untagged entries are quarantined for an admin to review, never sent automatically. The server already rejects forged names/shops and dedupes per user (`test_offline_server_side.py`). | `frontend/src/lib/offlineQueue.test.js`: 16 of 19 scenarios **failed on the old code**, 20/20 pass now |
| DAT-02 | **Fixed on branch.** `accounts.db` copied nightly (`data/backups-accounts/`) and inside the encrypted full backup | `test_system_backup.py` |
| DAT-05 | **New, P0, confirmed and fixed on branch.** The 9 PM timer (`manage.py backup`) backed up only the owner's shop; other shops only got a copy before an update. | `test_daily_command_backs_up_every_shop_and_the_shop_list` |
| SEC-05 | **Partly fixed.** Full server backup is AES-256-GCM with a key from the owner's backup password (scrypt; the password is not stored); verified after writing; tamper and wrong password detected. Per-shop daily copies, shop Gmail backups and laptop downloads are still plain. | `test_system_backup.py` |
| REL-01/02/07 | CI + owner-run Release on branch; servers follow `release/stable`. Branch protection **not enabled** (owner setting; see RUNBOOK §2). | `ci.yml`, `release.yml`, `test_release_channels.py` |
| SEC-03 | Master action log on branch (plans, delete/restore shop, password set for a shop user, feedback shown/deleted, contact/reviews changed, backups). Two-step login still todo. | `test_system_backup.py`, `test_feedback.py` |
| SEC-13 | **New, P0 (with SEC-01).** `GET /gmail-account/password` returns the saved Gmail app password to shop admins (another recoverable secret). | Confirmed in code |
| SEC-14 | **New, fixed on branch.** The Release / Publish workflows pasted the typed version and reason into shell scripts; now passed as data and checked. | `actionlint` clean |
| SEC-01 | Not started (approved for the security phase). | — |

### Update 2026-12-14 (emergency hotfix, not live)
- SEC-07, DAT-01, DAT-02, DAT-05: the same fixes, kept small, are on `hotfix/critical-offline-backup-security`
  (`46b543d`, made from live `5451466`). New storage keys (`…-v2`); the old app's own queue is moved aside, never
  sent and never deleted automatically; admin can save it to a file or add one entry explicitly. 26/26 JS tests; 23
  of them fail on the live code.
- **SEC-14 (new, P1): the full server backup was copied into shop 1's Gmail** (the owner's own shop), mixing the
  platform backup with one pharmacy's account. Removed on `commercial-readiness`: copies go only to
  `SYSTEM_BACKUP_COPY_DIR`. Existing copies were not deleted.
- **SEC-15 (new, P1): the server could open its own encrypted backups** (the derived key was stored next to them).
  Now only a public key is stored (`SBK2`, X25519 + HKDF + AES-256-GCM); opening needs the password. Tested.
- **SEC-16 (new, P1): the repository is public**, so this audit is readable by anyone. Owner to decide (RUNBOOK §2).
- Note for Prompt 3: saved app passwords are sealed with a home-made HMAC-SHA256 stream + HMAC tag keyed from
  `jwt_secret.txt`; replace with a standard AEAD (AES-GCM) when SEC-01 is done.

## Feedback checks (Part D) — on branch, not released

| Requirement | Result |
|---|---|
| Shops can't change the founder contact or reviews | Confirmed: once Master exists, `PUT /app-features/contact` and `/reviews` return 403 for every shop, even the owner's (`test_feedback_and_brochure_in_master`) |
| Only Master publishes; only reviews the sender allowed | Confirmed: `/master/feedback/*` needs the Master key (401 for shops); a review without permission or an idea/problem is refused (400) |
| Private by default | **Was not**: the "may show my words" box was ticked by default in the app. **Fixed**: unticked by default; the server default was already private. |
| No unintended personal info | Shown: the name the sender typed, shop name, town, words. Not shown: phone, email, user name. The box text now names all four. |
| Auth and abuse limits | Login required (401 without); 10 per shop per day (429); text 800 chars, name 60, town 40 |
| Safe rendering | React escapes text (no raw HTML anywhere in the app); the PDF escapes `<`, `>`, `&` (test with markup passes) |
| Admin actions audited | Master action log (new) |
| No fabricated reviews | No reviews are shipped in code or data. Master can still type a review by hand (`PUT /app-features/reviews`); the screen says to use only real words. PRV-07 (withdrawing a published review) still open. |

## Repository secret scan (Part F)

| Item | Detail |
|---|---|
| Tool | gitleaks 8.21.2 (default rules), `gitleaks git --redact --log-opts=--all`; plus a regex scan (Google/GitHub/Slack/AWS/`sk-` keys, private-key blocks) and a filename scan (`.db .jks .keystore .pem .p12 .env jwt_secret`) of every object in history |
| Scope | All 10 branches on GitHub and the heads of all 141 pull requests (fetched temporarily, then deleted locally); 295 commits (152 non-merge) — the full history of every reachable commit |
| Result | **0 findings**; no sensitive file names in any commit |
| Not covered | APK files (not decompiled); release assets; GitHub Actions logs; issue / PR comments; GitHub secrets and settings; the live server, its databases, backups, exports and `.env`; Gmail backups; forks or clones elsewhere; anything deleted from GitHub before this scan |
| Production data inspected? | **No** — no access, and not wanted |
| Limits | Pattern-based: a secret in an unusual format, split across lines or encoded would not be found. **A clean scan is not proof that nothing confidential was ever exposed.** |
| Ongoing | The "Secret scan" job in `ci.yml` runs gitleaks on every PR and push and fails the checks on a finding; it also fails if a database, keystore, `.env`, `jwt_secret` or backup file is committed |

## Privacy and compliance (India) — risks, not legal advice

These are risks found in the product, not a legal opinion. A lawyer should review before paid launch.

| ID | Pri | Risk | Status |
|---|---|---|---|
| PRV-01 | P1 | Notebook photos are sent to **Google Gemini**; the privacy page (`PrivacyPage.jsx`) does not say so, and the shop is not asked first. Photos may show customer or prescription details. | Confirmed |
| PRV-02 | P1 | No record that a shop accepted the Terms / Privacy text, or which version. Needed for DPDP Act 2023 style consent and for any dispute. | Confirmed (no table or screen) |
| PRV-03 | P1 | Stockbook holds the shops' customers' names, phones, credit amounts, refill medicines (health-related personal data). Stockbook acts as a *data processor* for the shop; there is no data-processing statement, no deletion-on-request flow for a customer, and no breach-notice plan. | Confirmed (feature gap) |
| PRV-04 | P2 | Each shop's Gmail backup goes to that shop's own Gmail (plain). The new full server backup goes to the owner's Gmail only **encrypted**. | Confirmed in code (branch) |
| PRV-05 | P2 | Health tips and same-salt substitutes are shown without a "check with a pharmacist/doctor" note. Health tips have no source. | Confirmed (no such text in UI) |
| PRV-06 | P2 | Schedule H1 register format has not been checked against the Drugs and Cosmetics Rules. | Assumption |
| PRV-07 | P3 | Feedback with "may show my words" ticked is published with the shop name; there is no way for a shop to withdraw it later except asking. | Confirmed (on branch) |

## Owner-held secrets (locations only)

`backend/data/jwt_secret.txt` (or `JWT_SECRET` env) · server `.env` · GitHub Actions secrets (keystore, deploy) · server deploy key (stays on the server) · Gemini key (HQ only) · Gmail app password (stored in shop settings). None found in Git.

## Suggested order
Done on branch: SEC-07 + DAT-01 + DAT-02 + DAT-05 + REL-01/07. Next: REL-02 (owner settings) → SEC-01 + SEC-13 → SEC-03 two-step → SEC-05 rest → PRV-01/02/03 → the rest.
