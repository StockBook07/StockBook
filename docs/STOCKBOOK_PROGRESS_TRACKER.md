# Stockbook — Progress Tracker

Last updated: 2026-12-14 · Every task has one ID; details are in the document named in "Doc". Status: `todo`, `in progress`, `on branch` (done, waiting for the owner to merge), `done` (in `main`), `blocked`.

Doc keys: R = MASTER_ROADMAP, F = FEATURE_INVENTORY, S = SECURITY_AUDIT, A = ARCHITECTURE, T = TEST_PLAN, C = COMMERCIAL_READINESS.

## P0 — Critical

| ID | Task | Doc | Status | Owner approval needed? |
|---|---|---|---|---|
| REL-01 / TST-00 | Tests run automatically on every pull request | A, T | todo | No |
| REL-02 | Protect `main` (pull request only, tests pass, owner approves) | A | todo | Yes — owner clicks it in GitHub settings |
| REL-03 | Rewrite `CLAUDE.md`: no automatic merge, no automatic APK publish | R | todo | Yes — text |
| SEC-07 | Offline entries tied to shop + user | S | todo | No |
| DAT-01 | Refused offline entries kept and shown, never dropped | S | todo | No |
| DAT-02 | `accounts.db` in backups | S | todo | No |
| SEC-01 | Remove recoverable passwords and password viewing | S | todo | **Yes** — removes a screen admins use and empties a column in live data |

## P1 — Essential

| ID | Task | Doc | Status |
|---|---|---|---|
| SEC-02 | Logins expire after N days without use | S | todo |
| SEC-03 | Master two-step login, shorter Master sessions, Master action log | S | todo |
| SEC-04 | Login limits survive restarts; review every sign-in path | S | todo |
| SEC-05 | Encrypted backups | S | todo |
| TST-01 | Cross-shop and route × role tests | T | todo |
| REL-04 | Staging / test shop first, then "release to all" | A | todo |
| REL-05 | APK published only on owner approval | A | todo |
| REL-06 | Automatic roll back when health check fails after update | A | todo |
| ARC-03 | Pin Python package versions | A | todo |
| DAT-03 | Monthly restore drill | T | todo |
| PRV-01 | Privacy page mentions Gemini; ask before first photo | S | todo |
| PRV-02 | Terms/privacy acceptance with version and date | S | todo |
| PRV-03 | Data-processing statement, customer deletion flow, breach plan | S | draft in Prompt 5 |
| COM-01 | Plan limits (Free / Plus / Pro) set from Master | C | todo |
| COM-02 | Free forever + one-time Pro trial | C | todo |
| COM-03 | Payment + GST invoice | C | todo |
| COM-07 | Business details for Terms and invoices | C | **blocked — needs the owner's real details** |
| COM-08 | Trademark / product name decision | C | blocked — owner decision |

## P2 — Improvement

SEC-06 supplier-link expiry · SEC-09 Android http only on local network + minify · SEC-12 route permission table · ARC-01 split `server.py` · ARC-02 stop committing built files · ARC-05 shared state out of memory · TST-02 browser smoke tests · TST-09 plan-limit tests · INV-01 one "Works without internet" entry · INV-02 retire old owner shop page · INV-03 health tips: source + disclaimer, or off by default · INV-04/OPS-02 one backup status in Master · PRV-04 which Gmail holds server backups · PRV-05 "check with pharmacist" note on substitutes · PRV-06 H1 format check · COM-04 usage per shop · COM-05 announcements · COM-06 referrals · OPS-01 health/disk alerts · DAT-04 written rule for offline edit conflicts.

## P3 — Deferred

Business plan · PostgreSQL (only with evidence) · Vite instead of Create React App (ARC-04) · iOS · task #19 cleanup (ARC-06) · shloka on business documents opt-in · TST-11 Android tests · PRV-07 withdraw a published review.

## Done in this session

| ID | What | Status |
|---|---|---|
| — | Speed work (#141): faster board, returns, medicine search | done (in `main`, live) |
| FB-01 | Stockbook contact/reviews moved to Master; shops send feedback; Master inbox | **on branch** `claude/new-session-tdq4r3`, commit 6666867, 130/130 tests — not merged |
| AUD-01 | Prompt 1 read-only audit + these 7 documents | on branch, not merged |

## Owner's 5-prompt plan

| Prompt | Topic | Status |
|---|---|---|
| 1 | Audit and roadmap | **done (this document set)** |
| 2 | Repository and data protection, release rules | waiting for the owner |
| 3 | Security and login | waiting |
| 4 | Database, offline sync, disaster recovery | waiting |
| 5 | Legal, privacy, medicine-safety drafts | waiting |
