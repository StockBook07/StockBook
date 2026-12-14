# Stockbook — Architecture

Audit date: 2026-12-14 · Describes the code as it is, then the technical debt and the release path we want.

## Size

487 tracked files, 293 commits. Backend Python ≈ 12.5k lines (of which `server.py` 7,425). Frontend ≈ 17k lines (20 pages, ~57 components). Android: 5 Java files. 51 backend test files, 130 tests.

## Parts

```
 Phones / computers                       Server (one per installation)
 ┌───────────────────────────┐            ┌─────────────────────────────────────────┐
 │ Web app (React PWA)       │  HTTPS     │ Caddy (free HTTPS)                      │
 │  - offline queue (local)  │──────────▶ │  └ uvicorn + FastAPI  backend/server.py │
 │  - saved copies (IndexedDB)│           │     ├ data/accounts.db  (shared)        │
 │ Android app (WebView)     │            │     ├ data/shops/<id>/stockbook.db      │
 │  - shop flavour           │            │     ├ photos per shop                   │
 │  - master flavour         │            │     ├ backups (local + 2nd drive)       │
 │  - urgent alerts worker   │            │     └ updater.py (git fetch main)       │
 └───────────────────────────┘            └──────────┬──────────────────────────────┘
 Windows shop PC: 1-Setup.bat / 2-Start          │ Gmail (backup copy, IMAP)
 (same server, local mode)                       │ Stockbook HQ → Google Gemini (notebook photos)
 Tally PC: Tally-Export agent  ─────────────────▶│ GitHub (new versions, APK)
```

### Backend
- **FastAPI + SQLite.** One database per shop; `accounts.db` holds shops, plans, Master logins, devices, sign-in codes, feedback.
- **Which shop:** middleware `_shop_of_request` sets `shops.current()` from the login token's `shop`, the `X-Stockbook-Key` tag, a `/api/link/<tag>` supplier link, or `X-Master-Token` (Master → owner's shop). `get_current_user` refuses a token from another shop.
- **Roles:** `admin`, `employee`, `desk` per shop; `require_owner` (Master, or shop-1 admin before Master exists); `require_master`.
- **Modules:** `pharmacy.py` (customers, refills, expiry, H1, lost sales, dues), `desk.py` (desk mode, supplier links), `notebook.py` (photo → list via HQ/Gemini), `tally*.py`, `backup.py`, `gmail_backup.py`, `devices.py`, `monitor.py`, `daily.py`, `updater.py`, `shops.py`, `feedback.py` (branch).
- **Background jobs** in-process threads: auto update check, backups, health check every 6 h, auto-dedupe, purge of deleted shops.

### Frontend
React 19 (Create React App via craco), Tailwind, sonner toasts, lucide icons. Pages load on demand. `lib/offlineQueue.js` keeps new entries and changes in `localStorage` when offline, each with a `client_id` so the server never stores one twice. `lib/savedCopy.js` keeps a read-only copy of lists in IndexedDB (cleared at logout/login). Built files are copied into `backend/static` and **committed to Git**.

### Android
WebView app, two flavours (shop, master). Updates itself from the server (`AppUpdater.java`). Background workers for urgent-item alerts and the morning notification. Built and signed by GitHub Actions.

## Release path today (confirmed)

1. Change merged into `main`.
2. `tell-server.yml` pokes `/api/system/new-version` on the server.
3. `updater.py`: safety backup of every shop → `git fetch main` → `pip install -r requirements.txt` → `git reset --hard` → restart.
4. Android: any push to `main` touching `android/**` builds, signs and **publishes** the APK (apk-files branch + `apk-latest` release) and tells the server.

**Problems:** no tests run before step 1 (REL-01); `main` is not protected (REL-02); every shop updates at once, no test shop first (REL-04); no automatic health check after restart and no one-click roll back (REL-06); APK goes out without approval (REL-05); `requirements.txt` uses `>=` only, so an update can silently pull a new major version of FastAPI/PyJWT/bcrypt (ARC-03).

## Release path built in Prompt 2 (on branch `commercial-readiness`)

Checks on every PR/push → owner merges to `main` → owner runs **Release** (beta, then stable) → `release/stable` moves →
server backs up every shop, **test-starts the new version on copies of the databases**, switches only if it starts.
Phone app: **Publish Android app** by the owner only; builds on PRs are check-only and unsigned. Steps and rollback:
`docs/RUNBOOK_RELEASE_AND_RECOVERY.md`. Still missing: roll back *after* a restart that fails (REL-06), branch protection (REL-02).

## Release path we want (proposed before Prompt 2)

1. Work on a branch → pull request → **tests run automatically** (backend pytest + frontend build).
2. `main` protected: pull request only, tests must pass, owner approves the merge.
3. Merge → **staging shop/server** updates first → smoke check → owner presses "Release to all" in Master (or a `stable` branch/tag that production servers follow).
4. Updater checks `/api/health` after restart; if it fails, it goes back to the previous commit by itself and tells Master.
5. APK: built on every merge, published only when the owner approves (manual workflow run or GitHub release).

## Technical debt

| ID | Pri | Debt | Effect |
|---|---|---|---|
| ARC-03 | P1 | Unpinned Python packages (`>=`) | An update can break all servers through a library change nobody tested |
| REL-06 | P1 | No automatic roll back after a bad update | A broken version stays until someone fixes it by hand |
| ARC-01 | P2 | `server.py` is 7,400 lines | Hard to review; permission checks easy to miss |
| ARC-02 | P2 | Built files committed (`backend/static`) | Big diffs, merge conflicts on every change; needed today because servers have no Node. Alternative: build in CI and attach to a release |
| ARC-04 | P2 | Create React App is no longer maintained | Move to Vite when convenient (P3) |
| ARC-05 | P2 | In-memory state (login limits, update status, event wake-ups) | Only one server process can run; fine for now |
| TST-02 | P2 | No frontend tests | UI breakage found only by users |
| ARC-06 | P3 | Task #19: unused UI files/libraries, font weights | Bigger download |

## Performance (confirmed or measured)

- Medicine search: memoised rows + transitions, ~65 ms per keystroke in the browser test (was ~236 ms) — merged in #141.
- SQLite per shop is fine for one pharmacy's volume (thousands of rows a month). The limit is one server process writing; not a problem at tens of shops. **PostgreSQL is not justified by current evidence.**
- Every update installs packages and restarts (a few seconds of downtime per merge); with many small merges this adds up — batching releases (REL-04) fixes it.
- Gemini calls go through HQ with a 180 s timeout per photo; cost grows with use (see COMMERCIAL_READINESS).

## Data reliability (Prompt 4 inputs)

Confirmed: SQLite online backup API (safe while running); retention 14 recent / 8 weekly / 12 monthly; backup before every update; `client_id` idempotency for offline entries; undo history and trash. Gaps (Prompt 2 fixed DAT-01, DAT-02, DAT-05, SEC-07 and added an encrypted, verified full server backup with an automated restore test — on branch): no manual restore drill yet (DAT-03), no conflict rule written down for two phones editing the same item offline (DAT-04, last write wins today — assumption, to verify).
