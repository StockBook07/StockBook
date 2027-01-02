# Stockbook — Progress Tracker

Last updated: 2027-01-01 (Batch 4.4 closed; Batch 4.5 started)

Doc key RUNBOOK = `RUNBOOK_RELEASE_AND_RECOVERY.md` (release, rollback, backups, recovery).

Doc keys: R = MASTER_ROADMAP, F = FEATURE_INVENTORY, S = SECURITY_AUDIT, A = ARCHITECTURE, T = TEST_PLAN, C = COMMERCIAL_READINESS.

## P0 — Critical

| ID | Task | Doc | Status | Owner approval needed? |
|---|---|---|---|---|
| REL-01 / TST-00 | Tests run automatically on every pull request and push (`.github/workflows/ci.yml`) | A, T | **on branch** `commercial-readiness` | To merge |
| REL-02 | Protect `main` and `release/*` (PR only, checks pass, owner approves) | RUNBOOK §2 | **done 17 Dec for `main` (owner, checked by API)**: PR required, 4 checks must pass, applies to admins too, no force-push, no delete. `release/*` not yet. Note: GitHub Free does not enforce this if the repo becomes private | Yes |
| REL-03 | `CLAUDE.md`: no merge, release, APK publish or server change without the owner | R | **on branch** | To merge |
| REL-07 | Servers follow `release/stable` (not `main`); owner-run Release workflow refuses failed versions; test-start on copies before switching | RUNBOOK §1 | **on branch** | To merge, then first Release |
| SEC-07 | Offline entries tied to shop + user; old-app entries of unknown owner kept aside, never sent | S | **done** — live since 2026-12-15 (PR #143, build `26abdb77`), verified in production and on the owner's phone | Approved 2026-12-14 |
| DAT-01 | Refused offline entries kept and shown, never dropped | S | **hotfix ready** `46b543d` | **Yes — merge = live** |
| DAT-02 | `accounts.db` in backups | S | **hotfix ready** `46b543d` (checked local copy every night) | **Yes — merge = live** |
| DAT-05 | Nightly backup covered only the owner's shop; other shops only at update time | S | **hotfix ready** `46b543d` (every shop; one failing does not stop the others) | **Yes — merge = live** |
| DAT-06 | Full server backup must not go to any shop's Gmail; server must not be able to open its own backups | RUNBOOK §3 | **on branch** `commercial-readiness` (public-key lock, `SYSTEM_BACKUP_COPY_DIR`) | To merge (track 2) |
| REL-08 | Repository is **public** (code + security docs readable by anyone) | RUNBOOK §2 | **owner decides** | Yes |
| REL-09 | Release / Publish workflows run only for the owner's account | RUNBOOK §1.1 | **on branch** | To merge |
| SEC-01 | Remove recoverable passwords and password viewing (incl. Gmail app-password eye, SEC-13); owner reset tools (temporary password, must-change, block/unblock, login history); integration secrets locked; computer keys masked | S | **done — live since 2026-12-16** (PR #144, build `8cbb9198`). Verified in production: counts unchanged, readable copies 0, column removed after one restart, saved keys locked, Gmail backup ran after release; owner's phone test all ✅. Rotation: owner + staff passwords ✅, Gmail app password ✅ (old one revoked), **Tally key: pending (owner at the shop computer)**, Gemini: never set | Fresh encrypted backup `pre-release-20261216-0023` verified before release |
| SEC-02 | Stockbook Master: optional 2-step login (authenticator app, QR), one-time recovery codes, guessing limit, codes can't be reused; forgotten password still asks for the code; server command for a lost phone; with 2-step on, deleting a shop and changing the backup password also need a code (`ece4920`) | M | **done (live, verified)** | **Live and verified 2026-12-16** (PR #145, commit `30ca7c6`, build `66e8551f`): fresh backup `pre-release-20261216-1438` checked; record counts unchanged; owner turned on Master 2-step and checked app code, one-time recovery code, old login ended, device logout |
| SEC-03 | Master logins expire (7 days, or 24 h unused), list of logged-in devices, log out one / all others, recent and failed logins; shop logins unused 60 days log in again | S | **on branch** `security/batch2`; not released | Old Master logins (before this) must log in once after release |

## P1 — Essential

| ID | Task | Doc | Status |
|---|---|---|---|
| SEC-02 | Logins expire after N days without use | S | **done (live 2026-12-16)**: shop logins unused for 60 days and Master logins (24 h, or 30 min unused) must log in again |
| SEC-03 | Master two-step login, shorter Master sessions, **Master action log** | S | **done** — 2-step and short sessions live 2026-12-16 (PR #145); Master record of shop-level steps (shop changes, backup downloads, password sets, device logouts/blocks, shop brought back) and a security checklist + emergency "log out everywhere" **on branch** `security/batch3` (`cecbcfe`), tests pass, not released |
| SEC-04 | Login limits survive restarts; review every sign-in path | S | todo |
| SEC-05 | Encrypted backups | S | **partly on branch**: full server backup is encrypted (AES-256-GCM); per-shop daily/Gmail copies still plain |
| TST-01 | Cross-shop and route × role tests | T | todo |
| REL-04 | Test server first, then "release to all" | A | **on branch** (beta channel); needs a test server |
| REL-05 | APK published only on owner approval | A | **on branch** (`publish-android.yml`, manual) |
| REL-06 | Automatic roll back when the new version fails | A | **partly**: new version is test-started on copies first and refused if it fails; no roll back after restart yet |
| ARC-03 | Pin Python package versions | A | **on branch** (upper limits) |
| DAT-03 | Monthly restore drill | T | automated drill **on branch** (`test_system_backup.py`); manual drill todo |
| PRV-01 | Privacy page mentions Gemini; ask before first photo | S | todo (approved: privacy wording) |
| PRV-02 | Terms/privacy acceptance with version and date | S | todo |
| PRV-03 | Data-processing statement, customer deletion flow, breach plan | S | draft in Prompt 5; offline-entry incident review written (`HOTFIX_RELEASE_GATE.md`) — owner to ask shops and keep a record |
| COM-01 | Plan limits (Free / Plus / Pro) set from Master | C | todo (approved for its phase) |
| COM-02 | Free forever + one-time Pro trial | C | todo |
| COM-03 | Payment + GST invoice | C | todo |
| COM-07 | Business details for Terms and invoices | C | **blocked — needs the owner's real details** |
| COM-08 | Trademark / product name decision | C | blocked — owner decision |

## P2 — Improvement

SEC-06 supplier-link expiry · SEC-09 Android http only on local network + minify · SEC-12 route permission table (**Batch 3, on branch `security/batch3`**: automatic test of every route — no login, staff, Master, cross-shop, forged shop number; `tests/test_access_control.py`) · ARC-01 split `server.py` · ARC-02 stop committing built files · ARC-05 shared state out of memory · TST-02 browser smoke tests · TST-09 plan-limit tests · INV-01 one "Works without internet" entry · INV-02 retire old owner shop page · INV-03 health tips: source + disclaimer, or off by default · INV-04/OPS-02 one backup status in Master · PRV-04 which Gmail holds server backups · PRV-05 "check with pharmacist" note on substitutes · PRV-06 H1 format check · COM-04 usage per shop · COM-05 announcements · COM-06 referrals · OPS-01 health/disk alerts · DAT-04 written rule for offline edit conflicts.

## P3 — Deferred

Business plan · PostgreSQL (only with evidence) · Vite instead of Create React App (ARC-04) · iOS · task #19 cleanup (ARC-06) · shloka on business documents opt-in · TST-11 Android tests · PRV-07 withdraw a published review.

## Done in this session

| ID | What | Status |
|---|---|---|
| — | Speed work (#141): faster board, returns, medicine search | done (in `main`, live) |
| FB-01 | Stockbook contact/reviews moved to Master; shops send feedback; Master inbox | on branch (`claude/new-session-tdq4r3` 6666867, also in `commercial-readiness`) — not merged; ready for a controlled beta after the Part D fixes |
| AUD-01 | Prompt 1 read-only audit + these documents | on branch, not merged |
| P2-A | Release protection: CI, release channels, owner-run Release/Publish, CLAUDE.md, runbook | on branch `commercial-readiness` |
| P2-B | Full encrypted server backup + `accounts.db` + every shop nightly + Master → Backups + restore tested | on branch |
| P2-C | Offline queue: owner-tagged, refused kept with reason, retry, legacy quarantine | on branch; hotfix version (v2 storage keys) merged into `commercial-readiness` |
| HF-01 | Emergency hotfix branch + checks + browser compatibility test | **done** — PR #143 merged 2026-12-15 (`5ed9b89`), live build `26abdb77`; fresh encrypted backup verified first; post-release checks and owner phone test passed |
| P2-D | Feedback checks: private by default (was ticked), Master action log, markup-safe test | on branch |
| TAL-01 | Packing/MRP/company from Tally, first version (`91396fa`) | in `commercial-readiness` (approved), **replaced by TAL-02** |
| TAL-02 | Safe Tally enrichment (Prompt 2.2): GUID matching, review of unclear/renamed items, MRP rules (no future, no per-tablet), packing rules, manufacturer modes + mapping, 4 update modes, preview → backup → apply → field rollback, dashboard, field check, 16k scale test | **in `commercial-readiness`** (`8adfda4`, approved 2026-12-14, Prompt 2.3); **not released**; real-Tally check: `TALLY_REAL_VALIDATION.md`; see `TALLY_ENRICHMENT.md`; tests: TEST_PLAN "Results — Prompt 2.2" |
| TAL-03 | Tally connector v5 offered only when approved (`Tally-Export/agent-release.json`, now "4"), SHA-256 check, keeps `.prev` for rollback | on branch; v5 not approved; PowerShell grammar checked (PowerShell 7 on Linux, 2026-12-14) — **not run on Windows**; approved version stays 4 |
| BUG-T1 | Tally upload from shops 2+ was refused (checked against shop 1's key) — no cross-shop data, but upload did not work | minimal fix on `hotfix/tally-multishop-upload`, brought up to the live `main` (`036e57e`): 137 tests and all GitHub checks pass; **waiting for separate approval**; **live has the bug** |
| HF-02 | Hotfix release gate: re-verified `46b543d`, off-server backup commands, device checklist, rollback, incident review | `HOTFIX_RELEASE_GATE.md`; waiting for the owner's release approval |
| REPO-01 | Plan for making the repository private (dependencies, order, limits) | `PRIVATE_REPO_PLAN.md`; visibility **not changed**; server's own APK copies checked (1.22); deploy key still to be confirmed by the owner in Master → Updates |
| TAL-04 | Owner's guide for checking the Tally features on real Tally (test server, Tally copy, sample, preview only) | `TALLY_REAL_VALIDATION.md`; needs a test server (owner approval) |
| HF-03 | Older cached app copies (including those from before 10 Dec) may not change the shortage list until they load the new app (401, the one refusal every older version keeps entries for) | **done** — live in PR #143; checked in production (old-app request gets the "refresh" message) |
| STG-01 | Test server (staging) mode + installer + guide; live/test logins and keys do not cross (tested) | on `commercial-readiness`; **server not created yet** (owner: second Oracle Always Free server, ₹0) |
| TST-12 | The old-Excel (.xls) test was skipped (test-only package `xlwt` missing) | `xlwt` added to `requirements-dev.txt` on `commercial-readiness`; passes on the hotfix, BUG-T1 and commercial-readiness copies |
| BAK-01 | Off-server backup before the hotfix: databases, shop list, login key, photos, set-up files, inventory, restore check | **done 2026-12-15 12:55 by the owner**: 1 shop, 16,613 medicines, all `check=ok`; locked copy on the owner's laptop, SHA-256 matched; opened again with the passphrase and every database checked ok; download copy removed, locked copy kept on the server. Not yet restored onto a separate server (staging drill later) |

## Emergency hotfix (2026-12-14) — ready, **not merged, not deployed**

| Item | Value |
|---|---|
| Branch | `hotfix/critical-offline-backup-security` |
| Made from | live `main` `5451466fd6dc21deaaea1e3feb70d8ecc096de5d` (build `ab23f883`, checked on `/api/health`) |
| Hotfix commit | `46b543de5a4cf6e3a58072bee1165c5c2dabd22a` |
| In it | offline queue v2 (owner-tagged, refused kept, old entries kept aside), Offline entries screen, logout warning, nightly backup of every shop + `accounts.db`, Checks workflow, `requirements-dev.txt`, `CLAUDE.md` rules |
| Not in it | feedback, design, dashboard, plans, release channels/updater, full encrypted backup, Android changes |
| Phone app update needed | No — the phone apps load the web app from the server |
| Database change | None — rollback = revert commit |
| Tests on that commit | see TEST_PLAN "Results 2026-12-14"; re-run 2026-12-14 (Prompt 2.2): backend 132 passed, JS 26/26, build ok; GitHub checks all green |
| Release steps | `HOTFIX_RELEASE_GATE.md` (A1–A11, incident review, exact procedure) |

## Production versions (recorded 2026-12-14, read-only)

| Part | Version |
|---|---|
| Server | build `ab23f883` = `main` `5451466` (follows `main` today) |
| Android Stockbook / Stockbook Master | 1.22 (versionCode 22), `apk-files` commit `5c7627828f8a7edfd0585cbb4aca31ace30a3250`, release `apk-latest` |
| Stockbook.apk SHA-256 | `1e8f05155eaa75d4ddcf4d7d7657e6ded92957b6403af1f809615d1dc746007b` |
| StockbookMaster.apk SHA-256 | `5833798f88f6758e91c1d4ffeb6b1c363768a3998485f05a4f86140ba4929224` |
| Tags to create by hand | `prod-2026-12-14-ab23f883` → `5451466`, `apk-stable-1.22` → `5c76278` (RUNBOOK §2.5) |

## Production risk and hotfix proposal (Part E) — **proposal only, nothing deployed**

All P0 problems are in the live version (`5451466`): offline entries can go out under another login or shop and refused
ones vanish (SEC-07, DAT-01); the nightly backup copies only the owner's shop and never `accounts.db` (DAT-05, DAT-02);
passwords can be read back (SEC-01); any merge to `main` goes live within minutes (REL-01/07).
The phone apps open the server's web app, so **offline and web fixes reach phones without a new APK**.

| Order | Group | What | How |
|---|---|---|---|
| 1 | Security / data — urgent | Offline queue fix (commit `e5d26bd`) + nightly backup of every shop and `accounts.db` | Either (A) a small `hotfix/p0-offline-backup` branch from `main` with only these, or (B) merge the whole `commercial-readiness` branch after review. Both need the owner's approval to merge; merging to `main` **is** a deployment today, because the live updater still follows `main`. (B) also switches servers to `release/stable`, so later merges stop going live by themselves — **but it also brings the feedback feature (FB-01) live**, because this branch contains it. If feedback must wait, use (A). |
| 2 | Security | SEC-01 password viewing removal | Prompt 3, separate approval (changes live data) |
| 3 | Feedback | FB-01 | Controlled beta after the owner tries it; not part of the hotfix |
| 4 | Cosmetic | none pending | — |
| 5 | Commercial | Plans, payments, terms | Later prompts |

## Owner's plan

The 5-prompt plan became the **15-prompt master roadmap** on 2026-12-16: see `STOCKBOOK_MASTER_ROADMAP.md`
("Owner's 15-prompt master roadmap"). Prompts 1–2 done; Prompt 3 in progress (Batch 1 live and verified, Batch 2
live and verified 2026-12-16, Batches 3–4 next); Prompts 4–15 planned. Knowledge collection for the future assistant has started
(`KNOWLEDGE_BASE.md`).

## Prompt 3 Batch 3 (LIVE: PR #146, commit `cce5658`, merge `62916dd`, build `85970555`, verified 16 Dec)

| ID | Task | Status |
|---|---|---|
| B3-01 | Every API route checked by an automatic test: none answers without a login (except the listed open ones), staff can't use owner or Master routes, shop and Master logins don't mix, a shop never sees another shop's records (also with a forged shop number), staff never see supplier names or download backups | **tested on branch** (`tests/test_access_control.py`) |
| B3-02 | Login page's daily quote no longer shows a shop's name to someone not logged in to that shop | **fixed on branch** |
| B3-03 | Security records in Activity (logins, passwords, keys, blocks, restores) can't be deleted from the app; kept 1 year (others 90 days); backup restore recorded | **on branch**, tested |
| B3-04 | Master record of shop-level steps; Master security checklist; emergency log-out-everywhere | **on branch**, tested |
| B3-05 | Supplier links: 144-bit random token, guessing limit, only today's needs (no prices), owner-only to make or stop | reviewed, no change needed |
| B3-06 | Unknown shop numbers in keys or links: refused, nothing created on disk | reviewed and tested |
| B3-07 | Master can't manage logins/devices of a **paused** shop | **fixed on branch**: Master can see / log out / block / set password; the shop's own logins, keys and offline entries stay stopped; paused shops now backed up nightly and kept up to date at start |
| B3-08 | Tally upload for shops other than shop 1 (BUG-T1) | kept separate (`hotfix/tally-multishop-upload`) |
| B3-09 | Writes from another shop (every POST/PUT/PATCH/DELETE, also with a forged shop number) never change a shop's records; blocked / deleted logins and old tokens refused; open routes show nothing private | **tested on branch** (`tests/test_access_more.py`) |
| B3-10 | Security records: Undo refuses login / security changes (a deleted login can't come back with its old password); database refuses changes, skips deletes before a year | **on branch**, tested |
| B3-11 | Master checklist measured from the real backup file: ok / failed / none yet / too old / can't be checked / Gmail not set up (grey, never green unless checked) | **on branch**, tested |
| B3-12 | Emergency Master logout: one server step ends every Master login, this one too, recorded | **on branch**, tested |
| B3-13 | API access inventory `docs/API_ACCESS_INVENTORY.md` (175 paths, 196 path + method pairs), made from code by `backend/tools_route_inventory.py` | on branch |
| **Batch 3 status** | PR #146 merged at `cce565872b535bc8461e5c3a387659857c487e46` (merge `62916dd`); live build `85970555` | **Live and verified 16 Dec.** Server: both services active, no errors, both databases `ok`, every count equal to the pre-release backup (activity +1), both security-record locks present, Tally sync and Gmail backup working, nightly timer set. Outside: no-login, Master and forged-key requests refused. Owner: Master Security checklist and shop devices (Chrome), shop app steps 1-8 all OK. Found: the phone **Stockbook Master app** sends no login to the server (laptop and phone Chrome work) — to look at in Batch 4 (B4-12). Yatin's shop password was visible in a screenshot: owner asked to reset it |

### Prompt 3 Batch 4 (branch `security/batch4`, draft PR #147, not merged, not live; kept in draft)

Encryption review (16 Dec), plain answers:
- The backup password is not kept. The key made from it (scrypt + the shop's random salt) **is** kept in the shop's settings, sealed with AES-256-GCM using a key from the server secret (`jwt_secret.txt`, root-only). That is how night backups are locked without the password. Someone with the whole server (database + server secret) could open them, but such a person can already read the live data. Someone with only the backup file or the Gmail account cannot.
- Backups made before the password was set stay **unlocked** (old downloads, the previous Gmail copy until it goes to Gmail Trash, the server's own nightly copies). They still restore.
- Forgotten password: locked backups can't be opened by anyone. While the server is alive the owner sets a new one (login password needed) and makes a fresh backup. Forgotten **and** server lost means locked backups are lost. A recovery copy of the key held by Master is a possible later choice, not built.
- Two shops with the same password: each has its own random salt, so the keys differ, but the password still opens any file locked with it (the salt is in the file). The password is the secret. One shop can't get another's file through Stockbook.
- **Found in this review (B4-11, to fix before Batch 4 is released):** after restoring onto a new server (different server secret), the sealed key can't be opened, so later backups would quietly stop being locked. Fix: notice it and ask the owner to set the password again.
- Windows: restore runs in the app (any browser) and was tested automatically on Linux only. The `python backup_lock.py` opener and the PowerShell download script were **not run on Windows**. To test on staging or a Windows computer before release.


| # | What | Status |
|---|---|---|
| B4-01 | Shop backup password: Gmail and downloaded backups locked (AES-256-GCM, scrypt key); password never kept; owner password needed to set; security record | **on branch**, tested (`tests/test_backup_lock.py`) |
| B4-02 | Restore asks for the backup password; wrong password / changed file refused, data untouched | **on branch**, tested |
| B4-03 | Server lost: a locked backup opens on any computer with only the password (`python backup_lock.py FILE`, `manage.py open-backup`) | tested on a plain computer copy (automatic); not tried on Windows |
| B4-04 | One shop's backup never opens with another shop's password; each shop its own salt and key | **on branch**, tested |
| B4-05 | Daily download script names locked files `.sblock`; old copies of the script still work (restore reads the file, not the name) | on branch; **PowerShell not run here** |
| B4-06 | Master checklist: shops without a backup password (grey, not red) | on branch, tested |
| B4-07 | Controlled release: Master approves one exact version; newer pushes wait; update refuses any other version before changing anything; **off by default** | **on branch**, tested (`tests/test_release_pin.py`); turning it on needs owner approval |
| B4-08 | GitHub review (read-only): public, `main` unprotected, no rulesets; collaborators / deploy keys / Actions settings not readable here | **17 Dec, owner checked:** 0 collaborators (only the owner); one deploy key, the server's own (fingerprint matched on the server), changed from read/write to **read-only**; Actions default token set to **read-only**, Actions may not create or approve PRs (every workflow states its own permissions, so builds keep working); `main` protected (REL-02). Repo still public |
| B4-09 | Staging server | code ready earlier (`STAGING_ENVIRONMENT.md`); **server not created** (owner's Oracle step) |
| B4-11 | After a restore onto a new server the stored key can't be opened, so backups would silently stop being locked | **found in review, not fixed yet** |
| B4-10 | Full-server backup (`pre-release-backup.sh`) and platform backups: kept separate from shops' Gmail | unchanged; done in Prompt 2 |

| B4-12 | Phone Stockbook Master app: login press never reached the server; Chrome on the same phone worked | **resolved by owner**: the app logs in again (screenshot 16 Dec 17:40). Cause most likely the app's old saved copy; no server change needed |
| B4-11 fix | Backup password key that can't be opened (shop moved to a new server) | **fixed on `security/batch4`**: Settings asks to set it again, Master checklist shows a problem, 15-minute check emails it; test added |
| B4-13 | Backup failure alerts | **on `security/batch4`**: a failed nightly backup of any shop (paused ones too) is emailed at once; missing backup file and "set backup password again" are warnings; test added |
| B4-14 | Off-site backup | **set up on the live server 16 Dec (owner did each step over SSH)**: private Oracle Always Free bucket (30-day retention rule, delete after 31 days), write-only upload link, age v1.4.0 post-quantum key pair (private key only on the owner's laptop + pen drive), nightly timer 02:30. First copy (2.8 MB) uploaded, downloaded on the laptop, opened with the owner's key: checksum and database checksum match, 16,613 medicines, check=ok. **Not yet done:** a full app restore from it on a separate test server (needs staging); failure email + Master checklist for it arrive with the Batch 4 release **17 Dec: first unattended night copy worked** (02:36 IST, 2.9 MB, ok) |
| B4-15 | Restore test copy mode | **on branch** `security/batch4` (`360089a`): `STOCKBOOK_ISOLATED=1` turns off every background job and refuses any internet connection (no emails, Gmail, Tally pulls, Gemini, updates); pages show a TEST COPY bar. 3 tests + browser check |
| B4-16 | Restore drill | **on branch**: `server-setup/restore-drill.sh` opens an off-site copy, checks each database against INVENTORY, starts the app as an isolated test copy, logs in, prints data age and recovery time. Run on **synthetic data only**: 2,000 medicines, about 1 second to a working, logged-in app. Real-data drill needs the owner's approval and a test server |
| B4-17 | Bucket lock check | **on branch**: `offsite-backup.sh verify-locks` (add allowed; overwrite, list, read, delete refused). Tested against fake safe and unsafe buckets; **not yet run on the real bucket** **17 Dec, real bucket (owner ran it): add 200; overwrite 403, list 404, read 404, delete 404 = only adding works** (tested on its own lock-check file, no backup touched) |
| B4-18 | Recovery and maintenance guides | `docs/DISASTER_RECOVERY.md` (server lost, damaged database, deleted records, leaked keys, moving host, lost laptop, key recovery), `docs/SERVER_MAINTENANCE.md` (Ubuntu updates + restart, not done yet) |
| Batch 4 status | Branch `security/batch4` commit `4c9fa03` (25 Dec: restore keeps the backup password; no fall-back to unlocked backups; 5 checks green; checklist `BATCH4_RELEASE_CHECKLIST.md`), draft PR #147 | Backend 182 pass / 0 fail / 0 skip, frontend 27 pass, build OK. **Not merged, not live** |
| B4-19 | Release check 25 Dec | Upgrade drill live code → Batch 4 on synthetic data passed; found and fixed: restoring an old plain backup removed the backup password (`8cb4c3b`, test added). Backend 187 pass, frontend 27, build OK. Oracle test server: out of capacity (17, 25 Dec), stack saved; laptop (WSL) option written in `LAPTOP_TEST_COPY.md`. **Real-data restore drill still open** |
| B4-20 | No plaintext fall-back | If a set backup password can't be used on the server, Gmail backup and download stop with an alert instead of going out unlocked (`4c9fa03`). Dependency audit reviewed: Pillow (brochure icon only) and frontend build tools; separate dependency update after Batch 4 |
| B4-21 | **Batch 4 LIVE (25 Dec)** | PR #147 merged pinned to `6685e07` (merge `e6681b6`), owner approved after the 9 PM pre-release backup (opens, `check=ok`, laptop E: + F:). Live build `539ec8ad`. Server: services active, no errors, both databases integrity ok, counts equal (medicines 16,613, suppliers 75, links 8,432, MRP 176, shortage 123, purchase 615, returns 167, Tally bills 814, users 2). Timers set (off-site 02:37, nightly 21:00). Outside checks: logins/backup/Master/release-pin refused without login, wrong keys 401. Owner phone checks: pending. Shop backup password and controlled release: off until the owner turns them on |
| B4-22 | Off-site key copies | Laptop E: and F: copies open an off-site backup (16,613, `check=ok`); duplicate in the code folder deleted; never in GitHub history. **Pen-drive copy: still open (medium since 26 Dec: the owner chose the external hard disk instead, and that copy opened a backup)** |
| B4-23 | Off-site status visible to the app | **LIVE 25 Dec 23:05 IST** (PR #148 merged pinned to `12495772`, merge `42ce631`; app restarted by the updater, no errors). Script re-installed (hash = repo). Nightly job run once by hand: ok; new folder `root:stockbook 0750`, file `0640`; app user can read, not write/replace/delete/create/chmod. Records unchanged (16,613 medicines …), both databases ok, Gmail backup ok. Failed and stale give warnings; **missing/unreadable gives none yet** → B4-25. Persistence after the next timer run (26 Dec ~02:33) still to check; Master screen to be checked by the owner |
| DIR-01 | Master directive 25 Dec | Saved word for word (`MASTER_DIRECTIVE.md`); roadmap status, new requirements per prompt, overlaps and superseded items updated; engineering standards extended (monitoring, maintenance calendar, release workflow, succession, cost); structured knowledge records started (`knowledge/kb.jsonl`; from 27 Dec the current copy is on this branch, 17 records). Documentation only: nothing new is built by it |
| DIR-02 | Owner's permanent requirements, 1 Jan 2027: automated integration audit and self-service onboarding; flexible historical data synchronization | Documented in `docs/MASTER_DIRECTIVE.md` on this branch (now the newest copy; the one on `security/batch2` is older) under Prompt 9, with responsibilities under 11, 12, 13 and 14. Nothing built; starts with Prompt 9 and the owner's approval. Source of the test cases: the Tally audit (tracked separately) |
| B4-24 | Alert emails restored | Owner approved option A. Alert login uses the working backup app password (encrypted). Test alert received by the owner 25 Dec 23:04 ✅. Alerts now go to two addresses (owner's Gmail + the shop Gmail), owner's choice; second test sent |
| B4-25 | Alert reliability (PR #149) | **LIVE 26 Dec 01:44 IST**: merged pinned to `10c4e319d1a338c99b85c122afb6966f3d1ab4e0`, merge commit `d69d8e4`; the app restarted by the updater with no errors. Before the release: a fresh locked copy (`stockbook-prerelease-20261226-0142`) was opened on the laptop with the offline key; both databases ok, same checksums as on the server, counts matched; locked copy kept on E: and F:. The rollback helper was put in `/usr/local/sbin` (outside the code folder, same checksum as the release). After the release: medicines 16,613, suppliers 75, links 8,432, MRPs 176, logs 123, purchase lines 615, returns 167, Tally bills 814, users 2; accounts: logins 2, shops 1; both databases ok. Alerts now use the shared, locked Gmail login (smtp.gmail.com:587); the separate copy is removed. Real sign-in ok for both the Gmail backup and the alerts. A TEST email was sent to both addresses at 01:45: the owner confirmed both arrived. Master lines are green for backups, off-site, Gmail backup, the health check and alert emails. Still to do (next session, remote access off overnight by the owner's choice): check that the unattended off-site run kept `root:stockbook 0750/0640`, and that the owner's refreshed Master shows the login-check line. Then this work is closed |
| DOC-01 | Internal documents on a public repository | Security audit, tracker, roadmap and directive are public. Plan: move to private storage; preferred end state is the main repository private (`PRIVATE_REPO_PLAN.md`). No new repository and no visibility change without approval |

## Prompt 3 closure (26 Dec 2026)

Verified on the live server today: unattended off-site backup, alert email login, shop backup password, a locked
downloaded backup opened with the owner's password, a locked Gmail backup read back and opened, phone entry made and
deleted, controlled release on and pinned to the live commit (blocking of unapproved versions was tested on a throwaway
copy with the real updater, not by triggering an update on the live server).

Seen on 27 Dec: automatic nightly (9 PM), locked Gmail (12 AM and 12 PM) and off-site (2:31 AM) backups all succeeded, records and live version unchanged. An automatic Gmail backup (27 Dec) was opened with the owner's password: PASSED, counts equal to the server.

**Prompt 3 closed 27 Dec 2026.** Development done and live, checks above passed; the open tasks below are tracked on their own and do not block Prompt 4. Details of open security items are kept in the
owner's private closure report, because this repository is public.

| # | Open task | Priority | Risk | Done when | Responsible |
|---|---|---|---|---|---|
| P3-01 | Tighten server file permissions | High | Data readable more widely than needed | **Done 26 Dec**, access checks and an off-site run passed; 9 PM nightly run seen 27 Dec, see P3-15 | Claude (owner approved) |
| P3-02 | Rotate server access key | High | An old key stays valid | **Done 26 Dec**: new and emergency keys log in, old key refused everywhere, old copies removed | Claude and owner |
| P3-03 | Restore drill with real data | High | Recovery time unknown | App runs from an off-site copy, login works, counts match | Claude and owner |
| P3-04 | Make repository or internal docs private (DOC-01) | High | Security documents are public | Docs need a login; updates still work | Owner decision |
| P3-05 | Password on the external recovery-key copy | High | Whoever holds the disk holds the key | **Done 26 Dec**: protected copy opened a real backup; open copy removed from the disk | Owner, with Claude |
| P3-06 | Rotate the Tally key | Medium | An old key could be reused | Sync works with the new key; old one refused | Owner, at the shop's Tally computer |
| P3-07 | Ubuntu updates and restart | Medium | Known system flaws stay open | Updates installed; app and timers run after restart | Claude, in a quiet hour with approval |
| P3-08 | Staging server (B4-09) | Medium | Changes go straight to live | A test copy runs on a separate server. 26 Dec: stack plan ok (1 to add), apply failed again, out of host capacity; the Micro shape failed the same way. Free fallback, planned after Prompt 3 closes: laptop test copy (WSL) | Owner (Oracle capacity), Claude for the laptop copy |
| P3-09 | Retire old backups made before the backup password | Medium | Those files open without a password | Restore drill passed, owner approved the file list | Claude, after owner approval |
| P3-10 | Remove obsolete laptop tasks (checked: they protect nothing) | Low | None; they already fail | **Done 26 Dec**: settings exported, tasks disabled, then removed | Owner, with Claude |
| P3-11 | Update Pillow and frontend build tools | Low | Low | Tests and build pass; separate small release | Claude |
| P3-12 | Hosting provider may reclaim an idle free server (7-day CPU 95th percentile and network under 20%) | **Critical** | The live app could be stopped, and a stopped or new free server needs free capacity, which was missing on 17, 25 and 26 Dec. 7-day CPU average about 0.4%, peak about 2% | **Accepted by the owner 26 Dec: stay on the free account.** Done 26 Dec: Claude checks from outside every hour that the app responds, and reads provider emails, and warns the owner. Still to do: a rebuild plan that does not rely on free capacity. If a notice email comes: decide the same day (a paid-account upgrade can take 1-2 days). If stopped: press Start, never Terminate | Claude (hourly watch and plan), Owner (acts on a warning) |
| P3-13 | Check after the hosting trial ends (1 Jan 2027 by our notes) | Medium | None expected: server type, disk and bucket are within the always-free limits | On 2 Jan: app opens, nightly, Gmail and off-site backups ran, no charge shown | Owner, with Claude |
| P3-14 | Failed-backup email seen end to end on the live server | Low | Automated tests cover the failure alerts, and a test email and one real alert reached the owner, but no record shows a simulated backup failure sending a real email | **Done 27 Dec 00:03 IST** (login shared and encrypted, status file rights, five warning cases, both emails accepted by the mail server). The owner confirmed both emails arrived, the simulated failure included | Owner, with Claude |
| P3-15 | Nightly backup files should be private themselves, not only their folder | Low | The folder already blocks other accounts; this is a second layer | New nightly files are readable by the app only; test added; small release with the owner's approval | Claude |
| P3-16 | Review recent server logins and stopped services | Low | None found | **Done 27 Dec**: only known keys logged in, nothing with the old key after its removal, no failed services | Claude, with the owner's key |
| P3-17 | Open one of the oldest encrypted backup archives | Low | Never test-opened, so they can't be counted on | One opens and its counts are right, or they join the retirement list (P3-09) | Owner, with Claude |

The slow first search moves to Prompt 4, first batch.

## Prompt 4 plan (approved by the owner 26 Dec 2026, with conditions)

Order of work: Prompt 3 closure first, then one batch at a time, each on its own branch. Merge needs the owner's GitHub
approval, then approval of the exact commit in SB Master. Nothing deploys by itself. 
The full plan and the owner's conditions are in the owner's private plan document.

| Batch | Scope | Status |
|---|---|---|
| 4.1 | Baselines (median and p95, cold and warm, low-cost phones), first search under 1 second, safe caches per shop | PR #151 merged 27 Dec with the owner's approval: main `491d234b`. Controlled release was confirmed on first. Live since 27 Dec 20:18 after approval in SB Master, server check passed at 22:56 on `dfbd0d7e` (4.1 plus PRs #153 and #154); rollback: see P4-R1 (replaces `ea45a89`, which lacked the built app and is not to be released). Owner's seven pre-merge checks of 27 Dec done. First search on a slowed phone 1.8 s to 0.5 s. **Closed 27 Dec 23:00**: phone checks passed, the owner says the first search now comes quickly (no seconds measured) and that they deleted the 2 shortage entries themselves; the 21:00 nightly backup ran on the new code. Follow-ups: Tally sync (the owner will run it when needed; shop connector is version 3), 28 Dec Gmail and off-site backups, test on a real low-cost phone |
| 4.3a | Schema versions, migration history, interruption-safe migrations | Built and tested 27 Dec inside the 4.2 branch (PR #158, live 28 Dec). accounts.db joins in 4.3b |
| 4.2 | Offline entries: original, received and business dates; clock checks; nothing lost silently | Owner's seven safeguards (28 Dec) done: login change half-way, confirmed safe storage, removed entries stay removed, several tabs, damaged database not updated, India business day and time certainty, PR wording. PR #158, commit `3e59c282`, merged 28 Dec 13:10 IST with the owner's approval: main `a5ee194f6901c93146dfe39399875c09c32ec547`. LIVE 28 Dec 13:39 IST after the owner's SB Master approval; server check 13:51: database steps 1 and 2 done, integrity ok, all counts unchanged, 0 app errors, memory 372 MB available. 300 server and 125 app tests pass, 41 browser checks pass. Way back prepared and tested, not merged: branch `revert/batch4.2-server`, commit `26f113a` (earlier server, phone part stays): 223 server tests and 12 browser checks pass, a waiting entry and its photo still arrive. Before approval: fresh locked backup opened, counts equal to live, 138 GB disk and 328 MB memory free, version confirmed. Still open: phone checks, midnight check, first Gmail and off-site backup of the upgraded database. After deployment, on a real phone: offline, app killed, photo recovery, account switch, sync across midnight. 29 Dec: phone checks passed (entry sent once under its own login, app closed with a photo, account change, two tabs); Gmail backup 00:00 and off-site backup 02:35 of the upgraded database made. 31 Dec: entry across midnight passed at the owner's request on a separate copy of the live version (86e4388, build c9614235; also fae9041) with the clock moved (7 checks: written 31 Dec 11:55 PM offline, app closed, arrived 1 Jan 12:12 AM once, counted for 31 Dec; another written after midnight counted for 1 Jan); not repeated on the owner's own phone. 31 Dec 13:33 release check: live commit = approved commit `5008223`, database steps 1 and 2 present, integrity ok, 0 app errors since going live, 474 MB available, 0 automatic restarts, nightly, Gmail and off-site backups ok; medicines 16625 -> 16619 (the owner confirmed 31 Dec they removed or merged them). A locked backup of 31 Dec opened on the laptop 13:37: integrity ok, version 2. **CLOSED 31 Dec 2026.** Carried on, not blocking: Tally sync on the live version (connector v3, last sync 13 Dec). |
| 4.3b | Integrity, orphan report, indexes, locking, rollback and forward recovery | PR #176 (a4534ea) MERGED 1 Jan 2027 with the owner's approval: main 6571e42. LIVE 1 Jan about 18:30 IST after the owner's SB Master approval. Fresh locked backup of 09:34 opened and checked first. **Closed 1 Jan 19:22**: the full health check run by the owner at 19:20 shows everything green (database health, database update, every shop's backup, off-site, server errors, logins and data), and the 150 app files matched `main`. Exact record counts were not read again after going live. 342 backend + 371 frontend tests. Way back ready and rehearsed: branch `revert/batch4.3` (same code as 785dc6e, works with database version 3) |
| 4.4 | Idempotency, conflict detection, role-based resolution, offline returns, credit and orders. Carried over from 4.2 (owner, 28 Dec): concurrent edit conflicts; idempotency of updates and deletions of existing records; long-term keeping of removal marks and protection against delayed replay; offline returns, credit records and customer orders | **Merged 1 Jan 2027** with the owner's approval: PR #184 at cc5e623, main `1b196ce23bacbb66c97d70e9bba4f014624cdb3f`. **Live since 1 Jan 22:45 IST** (build cbbb1e6f), approved by the owner before the pre-deploy list was finished; done afterwards at 22:57: fresh locked backup made, opened and whole; step 6 on the copy from just before it left all 37,726 old records of 40 tables the same; the 9 supplier links unchanged; foreign keys off; 0 errors in the log. Phone workflows passed on an emulated phone with made-up data, not on a real phone. **Closed 1 Jan 23:10.** Way back ready, not merged: branch `revert/batch4.4`. Database step 6 (only adds). Left out: offline deletes of returns, credit entries and orders. The way back refuses edits that waited on a phone until a person has looked (see P4-R5). Report: https://claude.ai/artifact/THjzNfxkAsQ9drepse3xvL. Started 1 Jan. Also: 9 supplier offers (`log_offers`, 7 to 9 Dec) whose entry is gone: find the cause, delete nothing automatically; history of deleted users and medicines stays; foreign keys stay off until links are reconciled; clear old `done_changes` keys |
| 4.5 | Financial accuracy and time: exact money, one rule for typed numbers, unclear amounts shown, comparison of historical amounts, Asia/Kolkata business day, clocks | **Closed 2 Jan 2027**: PR #190, main `0b63832`, live, owner's health check all green; phone workflows on an emulated phone only. Supplier dues signs: under the Tally audit, shown as not verified |
| 4.6 | Documented open-format export (customer phones off by default), load tests for 100, 1,000 and 10,000 shops | **Built 2 Jan 2027**, PR #194 at b7132c0 (with main 1e28c56), waits for the owner's merge approval. Numbers: `docs/LOAD_TESTS.md`, `docs/DATA_EXPORT.md` on that branch |
| All | Disaster recovery: measured RTO and RPO, full restore, move to another host. Synthetic data first | Runs alongside every batch |

### Performance and scalability review (opened with Batch 4.1)

| # | Item | What is known | Done when |
|---|---|---|---|
| P4-P1 | Later searches got slower at the 95th percentile | Slowed phone test: 873 ms before, 1,075 ms at `86f2e7a`, 40 searches each; an earlier run of the new code gave 419 ms, so the spread is large and the cause is not known **2 Jan 2027 (PR #194):** the spread came from searches of many shops waiting for one list at a time and from long lists read row by row; both changed. 200 phones on 100 shops, one full processor: median 24 ms, p95 154 ms. Real low-cost phone still not tried. | 27 Dec, live code `f04ede3`, one shop, 6 phones for 60 s, server side only: median 17 ms, p95 87 ms (quarter speed: 112 and 593 ms, slowest 1,003), 183+ searches, no errors. **Target (300 ms, p95 under 1 s) met on the server side, not yet shown on a slow phone and network.** Still to do: real low-cost phone |
| P4-P2 | Shops above the memory limit (50,000 medicines) | Not made ready in the background; each search reads the database, about 0.5 s on the test machine for 100,000 medicines and up to 11 s for the slowest of several at once **2 Jan 2027 (PR #194):** 100,000 medicines: median 208 ms, p95 922 ms, one search at a time; several at once not measured again. Memory stays level. Limit of 50,000 kept. | Limit and background warming reviewed with realistic load |
| P4-P3 | How many pharmacies one server supports | **Not known.** No number may be claimed. The memory tests used made-up shops searching at the same moment, not a realistic load **2 Jan 2027 (PR #194):** realistic load measured for 100, 1,000 and 10,000 registered shops, on a faster test computer and for short runs. The number for the live server is still not known; it needs hours on a server like it. | Realistic load test (Batch 4.6) |
| P4-R1 | Going back to an older version | Approving an older commit in SB Master does **not** roll back: the updater installs only the newest commit on `main`, and only when that exact commit is approved. Today it takes a revert commit merged into `main`, then approval of that new commit | Rollback steps corrected in the runbook and tried on a test copy (Batch 4.3b) |
| P4-R2 | Complete disaster recovery | Open (owner, 1 Jan 2027): a full restore on another server with real data; needs approval first. Includes putting back attachments (photos), see P4-R3 **2 Jan 2027 (PR #194):** rehearsed with made-up data: about 100 shops and 200 photos back in 6 s on an empty server. Real data on a second server still needs approval. | Batch 4.4 onwards |
| P4-R3 | Restore interrupted while photos are being put back | Open (owner, 1 Jan 2027): database is all old or all new, photos are added one by one after it; each photo is whole, but a stopped restore can leave some missing until it is run again **2 Jan 2027 (PR #194):** photos are now put back before the database, so a stopped restore never leaves entries without photos (built, not live). | Batch 4.4 onwards |
| P4-R4 | No double saving across a restore or going back | Open (owner, 1 Jan 2027): the keys in `done_changes` go back with the database, and the version before 4.3 does not read them, so a phone's late repeat is not recognised then | Batch 4.4 |
| P4-R5 | Conflict protection when going back | Open (owner, 1 Jan 2027). For 4.4: branch `revert/batch4.4` has a guard on the server, rehearsed on made-up data, also with a phone that was offline throughout. Every later way back must keep this guard **2 Jan 2027 (PR #194):** 4.6: a plain revert keeps 4.4's guard, no database step. | Every batch |
| AUD-1 | For the comprehensive application audit: voice box error | Found 1 Jan 2027, older than 4.4, not fixed: `frontend/src/lib/useVoiceBoxes.js`, "Cannot read properties of null (reading 'field')" when a return item is added very quickly. Nothing was lost in the tests | Comprehensive audit |
| LANG-1 | Search in Hindi and Punjabi | **Deferred** by the owner, 1 Jan 2027, until customers ask for it. A tried first version is kept as a patch in the project files (batch4.5/hindi-punjabi-search-deferred.patch). Known and left as it is: two names in Hindi letters that differ only in vowel signs have the same search key | When there is demand |
| P4-R6 | Short local backup history on days with many releases | Every update makes a copy, and only the newest 14 are all kept (then weekly and monthly), so several releases in a day push out recent daily copies on the server. Off-site copies are separate | Keep plan reviewed: update copies counted apart from daily ones (needs approval) |

Live server before the Batch 4.1 release (27 Dec 20:06, idle): 956 MB memory in all, 430 MB available, swap 220 MB used, app 185 MB (highest 188 MB), CPU 0%, no app errors, both databases ok. After it (22:56, live `dfbd0d7e`): 435 MB available, swap 220 MB, app 160 MB (highest 182 MB), CPU 0%, no app errors, both databases ok; medicines, suppliers, returns and Tally bills unchanged, shortage entries 123 to 121. 71 live searches on the server: median 10 ms, p95 268 ms, slowest 408 ms.

Not approved: Oracle Pay As You Go, any paid resource, Tally v5, BUG-T1, bulk changes to existing medicines.

Read-only baseline, 26 Dec, 16,613 made-up medicines on a cloud test machine (not the live server): first search after a
restart 309 ms median, 431 ms p95; after one medicine changed 230 / 372 ms; warm 3 / 4 ms; five people searching at once
after a restart 9,145 / 9,359 ms, because each request builds the same list again.
