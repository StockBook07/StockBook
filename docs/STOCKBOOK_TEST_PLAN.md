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
