# Stockbook — Engineering Standards

Owner-approved 2026-12-16. These apply to every change, in every prompt.

## Principles
1. **Security first.** Authorization is checked on the server, never by hidden buttons, client-sent shop IDs or the browser's name.
2. **Minimum necessary data.** Collect and sync only what a feature needs. No passwords, keys or customer records in logs, reports, analytics or AI.
3. **Maximum practical value for pharmacists.** Every feature saves a pharmacy time or money; no features for their own sake.
4. **Modern but maintainable technology.** Prefer the current stack (FastAPI + SQLite, React) until a measured need says otherwise.
5. **Stable and supported dependencies.** Supported versions only; the CI dependency audit is read on every release.
6. **Continuous modernization.** Small, regular upgrades instead of large rewrites.
7. **Affordable operating costs.** Free or low-cost services first; nothing paid without the owner's approval.
8. **No unnecessary architectural complexity.** One server, simple files and clear code until scale requires more.
9. **No advertisements. No essential security behind a paid plan. No customer data lock-in** (full export always available).
10. **No unverified automatic production deployments.** A change reaches shops only after tests, a verified backup and the owner's written approval.
11. **No unsupported claims.** Compatibility, performance or "tested" statements name the test that proved them, and say "simulated" when it was not real hardware or real Tally.

## How a change is made
- Work on a branch; small logical commits; tests with each change; the full backend and frontend suites, build and the 5 GitHub checks pass before a release is proposed.
- A release branch is cut from the live version and holds only the approved change; the PR lists its exact commit.
- Before a release: a fresh encrypted backup, checksum matched on the owner's laptop, restore check passed, record counts noted.
- After a release: live build checked, record counts compared, error log read, owner's phone check.
- Rollback never restores an old database over newer records, and never silently brings back a known unsafe behaviour; prefer a forward fix.
- Sensitive security findings stay out of public branches.

## Continuity
- Every task has an ID in `STOCKBOOK_PROGRESS_TRACKER.md`; plans live in `STOCKBOOK_MASTER_ROADMAP.md`.
- Release and recovery steps live in `RUNBOOK_RELEASE_AND_RECOVERY.md` so another developer can run them.
- Verified support knowledge is written to `KNOWLEDGE_BASE.md` as features are built and problems are solved.

## Added 2026-12-25 (owner's master directive, `MASTER_DIRECTIVE.md` Part D)

### Architecture and technology
Modular code, stable supported technology, few dependencies, no premature microservices or rewrites, versioned APIs
and connector contracts, decisions written down (`STOCKBOOK_ARCHITECTURE.md`), backward compatibility where reasonable,
deprecation before removal, no needless vendor lock-in, open-format exports, small affordable scaling steps.
New technology only for a measured customer or engineering benefit.

### Monitoring (what exists today vs planned)
| Item | Today |
|---|---|
| Vulnerability scan of Python and frontend packages | in CI (report only), read at every release |
| Secret scan | in CI, blocks a release |
| Service health, errors, backups, disk | server monitor + Master checklist + emails (live) |
| Off-site backup status and storage warning | live; the Master line needs PR #148 to read the status file |
| Dependency inventory / software bill of materials, licence checks, end-of-life detection, certificate expiry, performance metrics, deprecated APIs, Android and browser compatibility, technical debt list | planned (Prompts 4, 11, 15) |

Never hide warnings, silence errors or switch tests off to get green checks. Automatic update proposals still need
tests and approval.

### Maintenance calendar
- **Daily:** service health, critical errors, backup status, security alerts (Master checklist and alert emails).
- **Weekly:** dependency and vulnerability report, open incidents.
- **Monthly:** tested dependency updates, performance, compatibility and cost review (Oracle billing 0.00 check).
- **Quarterly:** technical debt, a restore exercise, full regression run, security review.
- **Every six months:** architecture, scalability and technology lifecycle review.
- **Yearly:** business continuity, privacy and legal, infrastructure and AI provider review; roadmap update.
- Critical vulnerabilities are fixed at once, not at the next scheduled date.

### Release workflow
Branch → review → automatic tests → security check → staging (or, until staging exists, an isolated synthetic run,
stated as such) → migration and compatibility check → fresh verified backup → owner's written approval → merge pinned
to the approved commit → post-release checks and monitoring. Critical fixes stay separately releasable. Unverified
AI-written code is never deployed automatically. Checks are proportional to the risk of the change.

### Continuity and succession
Stockbook must not depend on one person, one developer, one AI assistant or one host. Kept in `docs/`: architecture,
set-up, development environment, deployment (`RUNBOOK_RELEASE_AND_RECOVERY.md`), recovery (`DISASTER_RECOVERY.md`),
tests (`STOCKBOOK_TEST_PLAN.md`), integration notes (`TALLY_*.md`), release history (tracker). Still to write: database
schema reference, operational ownership record, credential procedure (where each secret lives and who can rotate it,
without the secrets), source-code ownership and licence record, host migration guide.

### Cost tracking
Track infrastructure cost per active shop, AI cost per query, storage and backup costs, integration upkeep, payment
fees, acquisition and support costs, revenue and retention. Free tiers are used but never a permanent dependency
(today: Oracle Always Free server and Object Storage, GitHub Free, DuckDNS). Nothing paid without the owner's approval.
