# Batch 3 release checklist

Release candidate: **PR #146**, commit `cce565872b535bc8461e5c3a387659857c487e46`, directly on `main` `1e5433a`
(live build `66e8551f`, checked 16 Dec 2026). Contains no Batch 4 files (no backup password, no controlled release).
Nothing is merged, deployed or restarted without the owner's written approval:
"Batch 3 backup verified, release approved."

## Before release

| # | Check | Who | Status |
|---|---|---|---|
| 1 | Live build is still `66e8551f`, `main` still `1e5433a`, PR #146 still mergeable with 5 green checks | Claude | done 16 Dec, again just before merge |
| 2 | Fresh backup: copy, lock, laptop download, SHA-256 match, open and check, then clean | Owner (Claude guides) | **done 16 Dec 16:57**: `pre-release-20261216-1657.tar.enc`, SHA-256 `ae8d058eedef0dfe7629800ae4c92c7216345d4691a72ece375713666d9740a8` same on server and laptop; opens, both databases ok; download copy cleaned (owner confirmed) |
| 3 | Database integrity (`pragma integrity_check` = ok for both) and record counts noted | Owner runs, Claude reads | **done**: both ok. medicines 16613, suppliers 75, medicine_suppliers 8432, medicine_mrps 176, logs 123, purchase_lines 615, returns 167, tally_bills 814, users 2, activity 1293; accounts: logins 2, masters 1, master_2step 1, recovery codes 10 |
| 4 | Backup holds: every shop database, shop list, login key (`jwt_secret.txt`, also opens the locked keys), photos, server settings | script inventory | **done**: 1 shop database, shop list, login key, photos 0 (none on server), 4 setting files |
| 5 | Quiet time agreed (no staff using the app) | Owner | pending |
| 6 | Owner's written approval | Owner | pending |

## Rollback readiness (tested automatically, not on the live server)

- Live code -> Batch 3 -> Batch 3 again -> live code again on the same data: all records kept, the old code starts
  and its 90-day clean-up runs (security records are skipped, not an error). 12/12 checks.
- If something breaks: fix forward with a small change. Going back to `1e5433a` keeps all data. Undo of security
  changes would then be possible again, so a rollback is the last choice.
- Never restore an old backup over newer records without checking what is newer first.

## After release (Claude from outside, owner on the server and the phone)

Server (owner pastes one block, Claude reads):

- `stockbook` and `caddy` active.
- No errors in the log.
- `integrity_check` = ok.
- Counts the same as before. Activity may grow.
- The two new rules exist: `keep_security_update` and `keep_security_delete`.

From outside (Claude):

- Health shows the new build.
- No-login requests refused.
- Master routes refused without Master login.

Phone and computer (owner):

1. Open the app (close it fully first). It opens without asking to log in again.
2. Search a medicine. It shows at once.
3. Shortage list. Old entries are there. Add one test entry with note `TEST`, then delete it.
4. Supplier list and an order screen open as before.
5. Settings → Activity. Try deleting a login-related record: it stays, with a message.
6. Settings → Team accounts. Yatin and Admin are there.
7. Tally: Last sync time keeps moving (the computer syncs every 30 minutes).
8. Gmail backup → Test. "OK".
9. SB Master → Security: the checklist shows real backup states (a shop with no nightly backup yet shows "!", not ✓).
10. SB Master → Shops: open a shop's devices. The list shows.
    Do not press the Emergency logout unless you want to log in again everywhere.

## What could not be checked before release

- A full restore of the live backup on a separate server: no staging server yet. The backup is opened and every
  database is checked, but it is not started as a running app.
- A real Android phone, and a real Windows Tally computer, on the new version: only after release, by the owner.
- Behaviour with more than one real shop: the live server has one shop, so the paused-shop parts were tested on test data only.

## Result (16 Dec 2026)

Merged at `cce5658` (merge `62916dd`), live build `85970555`. Server checks, outside checks and the owner's
10 phone and Master steps all passed. Counts equal the pre-release backup. Open item: the phone Stockbook Master
app does not send its login (Chrome works) — tracked as B4-12.
