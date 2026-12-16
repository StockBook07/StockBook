# Stockbook — Engineering Standards

Owner-approved 2026-12-17. These apply to every change, in every prompt.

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
