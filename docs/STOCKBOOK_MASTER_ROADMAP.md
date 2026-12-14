# Stockbook — Master Roadmap

Audit date: 2026-12-14 · Branch audited: `claude/new-session-tdq4r3` (main + the Master feedback change) · Status: **draft for the owner's review**

This is the one place that says *what we do next and why*. The details live in the other documents; this file only links to them by task ID so nothing is written twice.

| Document | What it holds |
|---|---|
| [STOCKBOOK_FEATURE_INVENTORY.md](STOCKBOOK_FEATURE_INVENTORY.md) | Every feature, how well it is proven, duplicates and features we could drop |
| [STOCKBOOK_SECURITY_AUDIT.md](STOCKBOOK_SECURITY_AUDIT.md) | Security, privacy and compliance findings (SEC-, PRV-) |
| [STOCKBOOK_ARCHITECTURE.md](STOCKBOOK_ARCHITECTURE.md) | How the system is built, release path, technical debt (ARC-, REL-) |
| [STOCKBOOK_TEST_PLAN.md](STOCKBOOK_TEST_PLAN.md) | Test results today and the tests still missing (TST-) |
| [STOCKBOOK_COMMERCIAL_READINESS.md](STOCKBOOK_COMMERCIAL_READINESS.md) | Plans, prices, costs, launch checklist (COM-) |
| [STOCKBOOK_PROGRESS_TRACKER.md](STOCKBOOK_PROGRESS_TRACKER.md) | Every task ID with its priority and status |
| [RUNBOOK_RELEASE_AND_RECOVERY.md](RUNBOOK_RELEASE_AND_RECOVERY.md) | How to release, roll back, back up and recover (step by step) |

## Update after Prompt 2 (2026-12-14)

Done on branch `commercial-readiness` (not merged, not live): REL-01, REL-03, REL-05, REL-07 (release channels), ARC-03,
SEC-07, DAT-01, DAT-02, **DAT-05** (new: nightly backup missed every shop but the owner's), encrypted full server backup
(part of SEC-05), Master action log (part of SEC-03), feedback private by default. Still P0: **REL-02** (owner's GitHub
settings) and **SEC-01 + SEC-13** (Prompt 3). All P0s are present in the live version; see the hotfix proposal in the tracker.

## How findings are marked

- **Confirmed** — seen in the code or proved by a test run in this audit.
- **Confirmed in code, not reproduced** — the code clearly does it, but nobody has run the real situation yet.
- **Assumption** — likely, but not checked; needs a look before acting.

Priorities: **P0 Critical** (fix before any paid customer or any wider rollout), **P1 Essential** (needed for a trustworthy paid product), **P2 Improvement**, **P3 Deferred**.

## Where Stockbook stands (summary)

- **Product:** a broad, working daily tool for pharmacies: shortlist, supplier board, WhatsApp/PDF orders, returns, customers, credit book, expiry, H1 register, lost sales, Tally link, offline use, Android app, multi-shop server and Stockbook Master. 130 of 130 backend tests pass (run 2026-12-14).
- **Biggest risks:** staff passwords can be read back by admins (SEC-01); a change merged to `main` reaches every shop within minutes with no test gate and no staging (REL-01, REL-02); entries saved offline are not tied to the person or shop that made them and can be dropped without telling anyone (SEC-07, DAT-01); the shared accounts database is not in the backups (DAT-02); backups are not encrypted (SEC-05).
- **Commercial:** ready for a **free pilot** with a few known shops. **Not ready to charge money**: no payments, no plan limits, no terms acceptance, and the privacy page does not mention that notebook photos are read by Google Gemini. See COMMERCIAL_READINESS.

## Contradictions found and how they are resolved

| # | Contradiction | Resolution (proposed) |
|---|---|---|
| C1 | `CLAUDE.md` says "merge every finished change into `main` yourself, without asking". The new strategy asks for controlled releases and no automatic merge. | **Controlled releases win.** From this audit on, Claude does not merge into `main`; it pushes a branch and asks. `CLAUDE.md` itself will be rewritten in REL-03 (Prompt 2), with the owner's approval. |
| C2 | Earlier rule: "never return app passwords except through the admin eye endpoints" (so password viewing is a feature). New security goal: remove recoverable passwords. | **Remove viewing** (SEC-01). Shop admins get "Reset password" and "Send a new password on WhatsApp" instead. Needs the owner's OK because shop admins use the eye button today. |
| C3 | New shops get a 30-day trial that ends in a pause. The strategy asks for a permanent Free plan. | Trial becomes **Free forever**; a 30-day **Pro trial** can be offered on top (COM-02). |
| C4 | Features list promises "Works without internet" and "Your data is yours"; the offline queue drops entries the server refuses without telling anyone (DAT-01). | Fix DAT-01 before advertising offline use to paid customers. |
| C5 | Privacy page says what is stored, but not that notebook photos go to Google Gemini. | Add it (PRV-01) and ask consent before the first photo. |
| C6 | Shops could edit the Stockbook owner's name/phone and the public reviews. | Fixed on this branch (commit 6666867): Master-only, shops send feedback instead. **Not merged** (waits for the owner). |
| C7 | "Works without internet" appears twice in the features list. | Merge into one entry (INV-01). |

## Development priorities

### P0 — before charging anyone or adding more shops
| ID | Task | Area |
|---|---|---|
| REL-01 | Run the backend tests automatically on every pull request; block the merge when they fail | Release |
| REL-02 | Protect `main`: changes only by pull request, tests must pass, owner approves | Release |
| REL-03 | Rewrite `CLAUDE.md`: no automatic merge, no automatic APK publish | Release |
| SEC-01 | Remove recoverable password storage and the password-viewing screens (reset-only) | Security |
| SEC-07 | Tie offline entries to the shop and person who made them; never send them under another login | Data |
| DAT-01 | Never drop an offline entry silently; keep refused ones in a "Couldn't send" list | Data |
| DAT-02 | Include `accounts.db` (shop list, Master login, devices, feedback) in backups | Data |
| DAT-05 | Nightly backup of **every** shop, not only the owner's | Data |
| REL-07 | Servers follow a release branch moved only by the owner, never `main` | Release |

### P1 — essential for a trustworthy paid product
| ID | Task |
|---|---|
| SEC-03 | Master: two-step login (authenticator code), shorter Master sessions, log of Master actions |
| SEC-02 | Shop logins expire after inactivity (e.g. 60 days) instead of never |
| SEC-05 | Encrypt backups before they leave the server (Gmail copy, laptop download) |
| SEC-04 | Keep login-attempt limits across restarts; check every sign-in/OTP path |
| TST-01 | Cross-shop tests for every kind of data (each endpoint group) |
| REL-04 | Staging: a test shop gets a new version first; one-click roll back |
| REL-05 | Android APK: build automatically, publish only when the owner approves |
| PRV-01 | Privacy page: mention Gemini photo reading; ask before the first photo |
| PRV-02 | Terms of use + privacy acceptance with version and date recorded per shop |
| DAT-03 | Restore drill: restore a real backup onto a spare server every month |
| COM-01 | Plan limits in code (Free / Plus / Pro), switchable per shop from Master |
| COM-03 | Payment collection (UPI / payment link) and GST invoice |

### P2 — improvements
SEC-06 supplier links can expire · SEC-09 Android: allow plain http only for local network addresses · ARC-01 split `server.py` · ARC-02 stop committing built files · TST-02 browser tests for the main screens · INV-01 tidy the features list · COM-04 usage numbers per shop in Master · OPS-01 server health and disk alerts to Master.

### P3 — deferred
Business plan (multi-branch) · PostgreSQL (only if SQLite limits are actually hit) · iOS app · paid ads (never intrusive) · daily-content features review (INV-03).

## Recommended first implementation batch

Small, low-risk, and it makes every later change safer:

1. **REL-01** tests run on every pull request (adds a GitHub workflow; changes no app behaviour).
2. **REL-03** rewrite `CLAUDE.md` release rules (owner approves the text).
3. **REL-02** branch protection on `main` (owner clicks it on GitHub; Claude gives the steps).
4. **SEC-07 + DAT-01** offline queue: tag entries with shop and user, keep refused entries visible (frontend only, with tests).
5. **DAT-02** add `accounts.db` to the backup set (small backend change + test).

Then batch 2: SEC-01 (password viewing removal — needs the owner's OK and a message to shop admins), SEC-03 (Master two-step login), SEC-05 (encrypted backups), PRV-01/PRV-02.

This order follows Prompts 2 → 3 → 4 → 5 of the owner's plan.
