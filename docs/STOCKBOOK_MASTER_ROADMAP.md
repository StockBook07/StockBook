# Stockbook — Master Roadmap

Audit date: 2026-12-14 · Branch audited: `claude/new-session-tdq4r3` (main + the Master feedback change) · Status: **owner-approved; updated 2026-12-16**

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
| [ENGINEERING_STANDARDS.md](ENGINEERING_STANDARDS.md) | Permanent engineering principles and how every change is made |
| [KNOWLEDGE_BASE.md](KNOWLEDGE_BASE.md) | Verified support knowledge (features, messages, fixes) for the future Help Centre and assistant |

## Update after Prompt 2 (2026-12-14)

Done on branch `commercial-readiness` (not merged, not live): REL-01, REL-03, REL-05, REL-07 (release channels), ARC-03,
SEC-07, DAT-01, DAT-02, **DAT-05** (new: nightly backup missed every shop but the owner's), encrypted full server backup
(part of SEC-05), Master action log (part of SEC-03), feedback private by default. Still P0: **REL-02** (owner's GitHub
settings) and **SEC-01 + SEC-13** (Prompt 3). All P0s are present in the live version; see the hotfix proposal in the tracker.

## Owner's 15-prompt master roadmap (consolidated 2026-12-16)

This replaces the earlier 5-prompt plan. Nothing from earlier prompts is dropped: every task ID in the tracker keeps its
place and is now filed under the prompt below that owns it. **Status words:** *done* (released and checked live),
*developed* (on a branch), *tested* (automatic tests pass on a branch), *deployed* (live), *verified* (checked live by
the owner or on the live server), *planned* (not started). A planned item is **not** built yet.

| # | Prompt | Status (2026-12-25) |
|---|---|---|
| 1 | Application audit | done; inventories kept current (`STOCKBOOK_FEATURE_INVENTORY.md`, `API_ACCESS_INVENTORY.md`, `STOCKBOOK_SECURITY_AUDIT.md`) |
| 2 | Backups, data protection and release safety | done and verified: PR #143; encrypted pre-release backups; nightly off-site backup (age, write-only private bucket, 30-day lock), laptop key opens it. **Open:** pen-drive key copy, full real-data restore drill |
| 3 | Authentication, security and infrastructure | **in review.** Batches 1–4 deployed (PRs #144–#147); Batches 1–3 owner-verified; Batch 4 server-verified 25 Dec, owner phone checks partly done. **Open:** PR #148 (off-site status visible to the app), shop backup password and controlled release still off (owner turns on), pen-drive key copy, staging, real-data DR drill, Tally key rotation, private repository, Ubuntu updates |
| 4 | Database reliability, offline, scalability, portability | planned (next, after Prompt 3 review) |
| 5 | Legal, privacy, data governance, AI disclosure, licensing | planned |
| 6 | Modern UI/UX, accessibility, Hindi/English/Punjabi, Hinglish guidance, Help & Support entry | planned |
| 7 | Intelligent digital shortbook | planned (today's shortbook is live and is the base) |
| 8 | Suppliers, orders, returns, procurement | planned (supplier board, returns live) |
| 9 | Universal accounting integration and inventory intelligence | planned. Tally v4 live; Tally v5 enrichment developed (not released, not tested on real Tally); BUG-T1 fix developed separately (not released) |
| 10 | Subscriptions, payments, commercial model | planned. Prices and limits are proposals only |
| 11 | SB Master business control centre | partly: Security Centre and shop devices live (Batch 3); support, integration, AI knowledge, technology health and analytics centres planned |
| 12 | AI ecosystem (assistant, RAG, gateway, knowledge centre, evaluation, cost control) | planned; verified knowledge collection started (`KNOWLEDGE_BASE.md`, `knowledge/kb.jsonl`) |
| 13 | Official website, acquisition, support | planned |
| 14 | QA, compatibility, pharmacy pilot | planned (automatic test suite and CI exist) |
| 15 | Commercial launch and continuous evolution | planned (maintenance schedule written in `ENGINEERING_STANDARDS.md`) |

The full wording of every prompt is in `MASTER_DIRECTIVE.md` (owner's directive of 2026-12-25, the source of truth).

### Added by the 25 Dec directive (all planned; none built by writing them down)

| Requirement | Prompt |
|---|---|
| Product philosophy: minimum necessary data, complement (not replace) accounting software | all |
| Continuously updated inventories (features, APIs, schemas, dependencies, auth, integrations, infrastructure, technical debt) | 1 |
| Immutable backup protection, independent recovery copies, provider migration; no plaintext fall-back | 2 (no plaintext fall-back: deployed with Batch 4) |
| Interrupted-migration recovery, money and timezone correctness, Unicode, provenance, open-format exports, documented schemas, conflict handling, measured scaling for 100 / 1,000 / 10,000 shops | 4 |
| Legal set (terms, privacy, AUP, refunds, AI and third-party disclosures, grievance, incident response, IP/trademark, open-source licences, vendor permissions, liability), reviewed by an Indian lawyer; not clinical software | 5 |
| Design system, light/dark, low-bandwidth, affordable phones, **Punjabi**, Hinglish guidance, Help & Support entry, feedback moderated in Master | 6 |
| Shortbook: duplicate prevention, priority ordering, partial deliveries, repeat patterns, customer requests | 7 |
| Effective unit cost, scheme normalisation, delivery performance, savings analysis; historical rate ≠ current offer; approval before orders | 8 |
| Candidate list of 20+ accounting products, verified integration registry, common engine + adapters, versioned connector interface, capability declarations, lawful methods only, Connector SDK; sync safeguards; read-only first | 9 |
| Free / Plus / Pro proposals (₹0 / ₹149 / ₹299 a month; 3/6/15 users, 5/10/25 devices), one branch per subscription, graceful downgrade, no loss of records after expiry | 10 |
| Master: shop management, customer support, integration management, AI knowledge, technology health and business analytics centres; measured data only; least privilege | 11 |
| Assistant in app and website, EN/HI/Hinglish/PA, identifies as AI; structured knowledge records; RAG; provider-independent gateway; evaluation set; prompt-injection limits; cost limits; notebook/invoice scan allowances to validate | 12 |
| Website with help centre, tickets, status page, release notes, compatibility list; shared support system; consent-based testimonials only | 13 |
| Real Android, Windows and accounting software tests; pilot metrics | 14 |
| Launch readiness, incident response, permanent modernization | 15 |
| Engineering standards: SBOM, EOL detection, licence checks, certificate expiry, maintenance calendar, release workflow with staging, succession documents, cost tracking | standards (all prompts) |

### Overlaps merged and decisions superseded (25 Dec)

| Item | Resolution |
|---|---|
| Directive lists Batch 4 as "final release preparation" | Superseded by fact: Batch 4 deployed 25 Dec (PR #147, build `539ec8ad`) |
| Release workflow step 5 "staging validation" | No staging exists yet (Oracle free capacity unavailable; laptop WSL guide written). Until then releases use isolated tests in the development container with synthetic data, and this is stated in each release checklist |
| Prompt 11 "first small Master security screen with Batch 2" | Done in Batch 3 as the Security Centre; Prompt 11 extends it |
| Help Centre listed under 6 and website under 13 | Help & Support entry and in-app help: 6; public help centre and tickets: 13; ticket handling in Master: 11 — one shared support system |
| Multilingual: Hindi + English earlier; directive adds Punjabi | Punjabi added to Prompt 6 and 12 |
| C3 (trial that pauses a shop) | Directive confirms a permanent Free plan (Prompt 10) |
| CLAUDE.md "merge into main yourself" | Remains superseded by controlled releases (C1); every merge needs the owner's written approval |
| Strategy documents on a public repository | Business plans in `docs/` are visible while the repository is public; no security secrets are in them. Private repository transition stays an owner decision |

### Permanent requirements (all planned unless a status says otherwise)

| Requirement | Prompt |
|---|---|
| Stockbook AI Support Assistant | 12 |
| Own knowledge base: versioned, exportable, verified entries only | 12 (collection started now: `KNOWLEDGE_BASE.md`) |
| RAG-based AI design; provider-independent AI gateway; optional later fine-tuning; AI cost limits | 12 |
| AI data governance (what the assistant may see; no customer secrets or records) | 5, 12 |
| Official Stockbook website; Help Centre; Contact Us; support tickets | 6 (Help Centre), 13 (website), 11 (tickets) |
| SB Master: Customer Support Centre, AI Knowledge Centre, Security Centre, Integration Management Centre, Technology Health Centre | 11, 12 |
| Modern, accessible, multilingual interface | 6 |
| Continuous modernization; dependency lifecycle and vulnerability monitoring | 15 (monitoring started: dependency audit check in CI) |
| Long-term maintainability; developer succession and business continuity; affordable step-by-step scaling | 4, 15 (`ENGINEERING_STANDARDS.md`) |
| Universal accounting, billing, POS and ERP integration through separate adapters (Tally first) | 9 |
| Universal import and export; no customer data lock-in | 4, 9 |
| Connector SDK for other software | 9 (later) |
| Integration licensing and terms | 5 |

### Six default synchronization categories (Prompt 9)

Only the minimum needed for these uses: shortage prediction, smart purchasing, supplier comparison, scheme
calculations, expiry management, dead stock, working capital and savings. Stockbook does **not** become a second
accounting program (no ledgers, vouchers, GST returns or customer bills are copied).

| # | Category | Fields | Today |
|---|---|---|---|
| 1 | Medicine master | name, stable ID, packing, MRP, optional manufacturer | name + ID live (Tally v4); packing/MRP/manufacturer developed (Tally v5), not released |
| 2 | Current stock | quantity and unit per medicine | planned |
| 3 | Purchase history | rate, quantity, date, supplier | partly live (Tally purchase bills) |
| 4 | Sales summary | quantity sold per medicine (no customer details) | planned |
| 5 | Purchase schemes | discount, free quantity | planned |
| 6 | Batch and expiry | batch, remaining quantity, expiry date, alerts | planned (manual expiry list is live) |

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
