# Stockbook — Test Plan

Audit date: 2026-12-14

## Actual results recorded in this audit

| When | What | Result |
|---|---|---|
| 2026-12-14 | Full backend suite `cd backend && python -m pytest -q tests` (51 files) | **130 passed, 0 failed**, 352 s |
| 2026-12-14 | `test_feedback.py` + `test_app_features.py` + `test_multishop.py` | 9 passed |
| 2026-12-14 | Frontend production build (`craco build`) | Compiled successfully |
| 2026-12-14 | ESLint (undefined-names config) on changed files | No real errors |
| 2026-12-14 | Browser run (Playwright, local server, test data): shop Settings has no contact/reviews editor; feedback sent from Help; Master inbox badge 4; "Show on page" adds the review; contact edit shows on public page; no page errors | Passed |
| 2026-12-14 | Secret scan of the whole Git history (patterns for API keys, tokens, private keys, `.db`, keystores) | 0 hits |
| 2026-12-14 (Prompt 2) | Offline queue JS tests **against the old code** (`offlineQueue.test.js`) | 16 of 19 scenarios failed — the problems were real |
| 2026-12-14 (Prompt 2) | Same tests after the fix | 20 passed |
| 2026-12-14 (Prompt 2) | Full backup → restore into an empty folder → app started there → owner shop, second shop, Master, shop plan and feedback all work (`test_system_backup.py`, temp folders only) | Passed |
| 2026-12-14 (Prompt 2) | Full backend suite, local (Python 3.13) | **140 passed**, 356 s |
| 2026-12-14 (Prompt 2) | Frontend jest (`yarn test`) and production build (`craco build`) | 20 passed; compiled successfully |
| 2026-12-14 (Prompt 2) | GitHub Checks on `75b4ac6`: Backend tests (3.10) · Python 3.9 start · Frontend build and tests · Secret scan · Dependency audit | **all 5 passed** (Backend on GitHub: 139 passed, 1 skipped). Earlier runs on `e5d26bd` / `119eb0c` failed and caught two real problems: two update tests still expecting `main`, and reportlab 5 not working on Python 3.9 — both fixed |
| Not run | Android build, real phone tests, real Tally, real Gemini, live server | — |

No test touched the live server or any customer data.

## What the 130 tests cover (summary)

Shortlist entry/edit/merge/duplicates · search and fuzzy suggestions · supplier board, WhatsApp/PDF lists · returns · customers, refills, substitutes, H1, lost sales, expiry, dues · credit book · supplier links · Tally import/export/agent · Marg/Busy import · backups (USB, Gmail, retention) · restore keeps shops apart · undo/trash · devices and sessions · desk login · password viewing · multi-shop sign-up, forgot password, Master set-up, shop delete · auto-update access · threat monitor · daily content · feedback (branch).

## Gaps and planned tests

| ID | Pri | Test to add | Why |
|---|---|---|---|
| TST-00 | P0 | **on branch (`ci.yml`)** — Run the suite on every pull request (GitHub Actions: Python 3.11, `pip install -r backend/requirements.txt`, `pytest -q`; plus `npm ci && craco build`) | Today tests run only when someone remembers (REL-01) |
| TST-01 | P1 | **Cross-shop table test**: for every route, call it with shop A's login against shop B's record IDs; expect 403/404. Plus a "route × role" table (employee/desk/admin/Master/none) that fails when a new route has no rule | Tenant isolation is sampled today, not complete (SEC-12) |
| TST-03 | P0 | **on branch** — Offline queue (JS unit tests): entry saved under user A is not sent after user B logs in; refused entry is kept and shown; duplicates never stored twice (`client_id`) | SEC-07, DAT-01 |
| TST-04 | P0 | **on branch** — Backup includes `accounts.db`; restore of a full backup brings back shop list and Master login | DAT-02 |
| TST-05 | P1 | Password: no endpoint returns a password; `password_view` empty after migration | SEC-01 |
| TST-06 | P1 | Master two-step login: wrong code refused; old Master token refused after password change | SEC-03 |
| TST-07 | P1 | Login expiry: token older than N days without use is refused | SEC-02 |
| TST-08 | P1 | Updater: bad version → health check fails → automatic return to previous commit (in a temp Git repo) | REL-06 |
| TST-02 | P2 | Browser smoke tests (Playwright) for login, add item, board, WhatsApp text, returns, Master | UI breakage |
| TST-09 | P2 | Plan limits: Free shop blocked from Pro-only actions on the **server** (not only hidden) | COM-01 |
| TST-10 | P2 | automated part **on branch** (`test_system_backup.py`) — Restore drill script on a spare machine, monthly, with the result written in PROGRESS_TRACKER | DAT-03 |
| TST-11 | P3 | Android: instrumented test that the app opens, logs in and receives an urgent alert | Android has no tests |

## Offline / reliability scenarios (to be detailed in Prompt 4)

Phone offline → add 5 items → online: all 5 once · offline edit + another phone edits same item · logout while items wait · different user logs in on same phone · server refuses an item (deleted section) · phone storage full with photos · server restarts during upload · update during the working day · backup during heavy use · restore old backup over newer data · two shops on one phone · Master deletes a shop with waiting phone entries · clock wrong on phone · very slow network (timeouts).

## How to run locally

```
cd backend
python -m pytest -q tests -p no:warnings          # ~6 minutes
cd ../frontend && CI=false npx craco build        # frontend build check
```

## Results 2026-12-14 — emergency hotfix (each commit tested separately)

**Hotfix commit `46b543de5a4cf6e3a58072bee1165c5c2dabd22a`** (branch `hotfix/critical-offline-backup-security`, from live `5451466`):

| Check | Result |
|---|---|
| Backend tests (`pytest`, Python 3.13 on this machine) | **132 passed** (live `5451466`: 129 passed; +3 new) |
| New backup tests on the live code | fail as expected: shops 2+ get no nightly copy, `cmd_backup` reports success anyway |
| Offline queue JS tests | **26/26 pass**; the same tests against the live `offlineQueue.js`: **23 of 26 fail** |
| Frontend build (craco) | OK, build `88f7af63`; eslint (undefined names) clean on changed files; actionlint clean |
| GitHub Checks on that exact commit (run 49305858192) | Backend tests ✅ · Python 3.9 start ✅ · Frontend build and tests ✅ · Secret scan ✅ · Dependency audit (report only) ✅ |
| Android build | not run: the hotfix changes nothing under `android/` and phones load the web app; the APK is unchanged |
| Restore test | `test_daily_backup_all_shops.py`: 3 shops + Master backed up by the nightly command, restored into a new empty folder; every login works and each shop sees only its own entries |
| Browser compatibility (Playwright, Chromium, real servers on this machine) | 9/9 scenarios — table below |

Browser scenarios ("old" = live files `5451466`/`ab23f883`, "new" = hotfix):

| # | Case (owner's list) | Result |
|---|---|---|
| 1 | old app + new server | offline entry sent on reconnect, as its maker |
| 2 | new app + old server | sent once, as its maker |
| 3, 8, 9, 15 | new + new: other login, other shop, app restart | not sent under the other login or into shop 2; after restart sent once as the maker |
| 10–13 | login ended (401), server busy (503), refused (400), answer lost | 401/503 kept; refused shown with the server's reason and "Try again" sent it; lost answer → stored once (no duplicate) |
| 4, 7 | upgrade with old-app entries, maker logged out **with no internet** | the live app's logout does not finish offline (maker still signed in); the first opening after the update ran the cached live app and sent it as the real maker |
| 7b | upgrade with old-app entries, maker's logout finished | new app kept it aside (not sent as the next login or the admin); admin sees it under "Older entries — not sent" |
| 4b | first opening after the update | can still run the cached live app for that one opening (service worker); the live behaviour applies during it |
| 5 | rollback with new-format entries waiting | nothing lost or misattributed (cached new app sent it as the maker; otherwise the old app leaves it alone) |
| 16 | new app, log out with no internet and entries waiting | warning shown; entry kept; not sent as the next login; sent once when the maker logs in again |

Not tested (no device or production access): the Android app on a real phone (its WebView uses the same web code and
browser storage), phone storage full, a phone actually rebooted, the live server. Not covered: case 6 "legacy entries
with known ownership" — the live app never stored an owner, so every old entry is treated as unknown (by design).

**`commercial-readiness` after merging the hotfix** — tested separately (see the progress tracker for the commit id):
backend **143 passed**; offline JS tests 26/26; build OK; GitHub Checks: read from the commit page after the push.
Checks that passed on older commits (e.g. `75b4ac6`, `8ad3991`) say nothing about later commits.

## Results — Prompt 2.2 (safe Tally enrichment), 2026-12-14

Branch `claude/new-session-tdq4r3` (based on `commercial-readiness` `91396fa`). Nothing merged, nothing deployed.
No real Tally company was available: every Tally result below uses synthetic Tally XML shaped like Tally's export.

| Check | Result |
|---|---|
| Backend tests (`pytest`, Python 3.13) | **159 passed**, 0 failed (7 min 43 s) |
| `test_tally_details.py` (15 tests) | pass: packing rules, MRP rules (future / zero / per-tablet / batch MRP kept), normal sync keeps typed values, old connector does not wipe values, GUID rename → review, same name for two medicines → review, 4 modes in preview, apply makes a checked backup first, changed-since-preview skipped, field rollback, full refresh needs `REFRESH`, interrupted apply + retry, stale preview refused, 6 manufacturer modes + mapping, two shops kept apart, field check, connector offer only for the approved version |
| `test_tally_scale.py` (16,000 medicines, 16,200 Tally items, 9 MB upload) | pass — numbers below |
| Offline queue JS tests | 26/26 pass |
| Frontend build (craco) | OK (`main.7eae7499.js`) |
| PowerShell connector (`upload-to-stockbook.ps1` v5) | **not syntax-checked**: PowerShell could not be installed here |
| Real Tally | **not tested** — needs the owner's shop computer (see `TALLY_ENRICHMENT.md`, "Field check") |

Scale test (4 CPUs, SQLite file 29.5 MB at the end):

| Step | Time | Peak extra memory |
|---|---|---|
| Normal sync (first) | 16.3 s | 44 MB |
| Normal sync (again, nothing new) | 15.2 s | 43 MB |
| Preview "Fill missing" | 3.2 s | 34 MB |
| Apply (12,969 MRP + 11,428 packing changes) | 7.3 s | 1 MB |
| Roll back the whole run | 2.1 s | 17 MB |

Preview counts: 16,200 matched, 383 invalid values refused, 1,533 typed-by-hand values kept.
