# Stockbook — Security, Privacy and Compliance Audit

Audit date: 2026-12-14 · Type: **read-only code audit** (no live server, live data or settings were touched) · Status: draft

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
- **Secret scan of the full Git history** (Google API keys, GitHub tokens, private keys, Slack, AWS, `sk-` keys, `.db` and keystore files): **0 hits**.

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

## Privacy and compliance (India) — risks, not legal advice

These are risks found in the product, not a legal opinion. A lawyer should review before paid launch.

| ID | Pri | Risk | Status |
|---|---|---|---|
| PRV-01 | P1 | Notebook photos are sent to **Google Gemini**; the privacy page (`PrivacyPage.jsx`) does not say so, and the shop is not asked first. Photos may show customer or prescription details. | Confirmed |
| PRV-02 | P1 | No record that a shop accepted the Terms / Privacy text, or which version. Needed for DPDP Act 2023 style consent and for any dispute. | Confirmed (no table or screen) |
| PRV-03 | P1 | Stockbook holds the shops' customers' names, phones, credit amounts, refill medicines (health-related personal data). Stockbook acts as a *data processor* for the shop; there is no data-processing statement, no deletion-on-request flow for a customer, and no breach-notice plan. | Confirmed (feature gap) |
| PRV-04 | P2 | Backups copied into the owner's personal Gmail contain all shops' data when run on the multi-shop server. | Assumption — check which account the server's Gmail backup uses |
| PRV-05 | P2 | Health tips and same-salt substitutes are shown without a "check with a pharmacist/doctor" note. Health tips have no source. | Confirmed (no such text in UI) |
| PRV-06 | P2 | Schedule H1 register format has not been checked against the Drugs and Cosmetics Rules. | Assumption |
| PRV-07 | P3 | Feedback with "may show my words" ticked is published with the shop name; there is no way for a shop to withdraw it later except asking. | Confirmed (on branch) |

## Owner-held secrets (locations only)

`backend/data/jwt_secret.txt` (or `JWT_SECRET` env) · server `.env` · GitHub Actions secrets (keystore, deploy) · server deploy key (stays on the server) · Gemini key (HQ only) · Gmail app password (stored in shop settings). None found in Git.

## Suggested order
SEC-07 + DAT-01 + DAT-02 + REL-01/02 → SEC-01 → SEC-03 → SEC-05 → PRV-01/02/03 → the rest.
