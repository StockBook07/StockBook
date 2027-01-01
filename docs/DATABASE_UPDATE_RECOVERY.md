# When a database update is refused, and how to go back

A new version may bring database steps (`backend/migrations.py`). They run once, when the server starts.

## What protects the data
1. Before anything is changed, SQLite's full check (`PRAGMA integrity_check`) reads the whole database.
2. Each step runs in one transaction. Before it is saved, records are counted and the full check runs again.
3. Anything wrong: the step is undone as a whole and the database stays as it was. This is never silent:
   - the server log says `The database of shop N was NOT updated`;
   - Health & alerts shows the critical problem "A database could not be updated", and it is emailed.
4. That shop keeps working on the old structure (late entries then don't keep their own time). Other shops are updated.
5. Every start, and the nightly backup command, tries again. Steps already done are not repeated.

The list of shops and logins (`accounts.db`) follows the same rules since Batch 4.3, with its own version and history.
If it can't be updated, everyone can still log in, and the alert names it "Shops and logins".

## Looking at the data without changing it
`python manage.py check-data` prints, for every shop and for `accounts.db`: version, history, damage check, number of
records, and records that point to something that isn't there. The files are opened read-only and only numbers are
printed. `python manage.py check-data FILE` does it for one file, e.g. `stockbook.db` from an opened backup.
- **broken links**: a record points to something missing. Nothing is deleted or repaired by itself; decide per case.
- **points to something deleted since, name kept**: normal, e.g. an old entry of a medicine that was deleted later.

SQLite's foreign keys stay off. They can be considered once every shop's report has no broken links.

## What to do when it was refused
1. Delete nothing. Download a full backup of the shop as it is now, for safety.
2. Read the reason in Health & alerts.
   - **Disk full:** free space, restart. The update finishes by itself.
   - **Only an index is wrong** (`row … missing from index …`, `wrong # of entries in index …`): the records are whole.
     On a *copy* run `REINDEX;` and then `PRAGMA integrity_check;`. If the copy says `ok`, do the same on the server
     with Stockbook stopped, then start it.
   - **Anything else:** restore the newest good backup (Settings → Backups). A damaged backup is refused and changes
     nothing. After a good one is restored the update runs by itself. Entries made since that backup must be added
     again: compare with the copy from point 1 first.
3. Check: the alert is gone, and the number of entries, medicines and logins is right.

Work on a real shop's data needs the owner's approval.

## Before approving a version with database steps
- Make a fresh locked backup, open it on another computer with `python manage.py open-backup <file>`, run
  `PRAGMA integrity_check`, and compare the number of records with the live app.
- Have the way back (below) ready and tried on made-up data.

## Saving and sending again
- "Saved" is answered only after the change is on the disk (`Depends(get_db, scope="function")`, FastAPI 0.121 or newer).
- The app repeats a change by itself only when the server says nothing was saved (`X-Stockbook-Not-Saved: 1`). After any
  other 502/503/504, or no answer, it is sent once and the person is told to check. Reading is always tried again.
- Changes kept on a phone carry their own key, saved together with the change (table `done_changes`, step 3). The same
  change arriving again is recognised and not done twice. Clearing out old keys belongs to Batch 4.4.

## What a restore does (app and `manage.py restore`)
1. The backup is copied privately, with anything still in its `-wal` file, and that copy gets the full check.
2. SQLite's write lock is taken on today's data and held until the restore is finished. Nobody can save in between:
   phones, Tally uploads, background jobs and other programs wait (15 seconds, then they are told that nothing was
   saved and the app sends it again). Reading goes on. If the lock can't be had in 30 seconds, nothing is changed.
3. Under that lock, today's data gets a normal backup, which is opened and checked. If that is not possible, the files
   are copied exactly (`stockbook-before-restore-*.db`) and compared. If neither works, nothing is changed.
   Then the new data goes in as one step. Stopped at any moment, the data is all old or all new; run the restore again.
4. The result gets the full check. Database backups and recovery copies are readable only by the app's own user.
Delete a `stockbook-before-restore-*` file only when the owner agrees that it is no longer needed.

## Going back to the version before
Steps only add columns, so the version before works on the updated database. Never undo a step by hand.
Approving an older version does nothing: the server only installs the newest commit on `main`. Going back is a new
commit on `main`, with its own two approvals (merge, then the exact commit).

**Batch 4.3** can be taken back whole: it adds one history table to `accounts.db`, which the version before ignores.

**Planned way for Batch 4.2: take back the server part only, and keep the phone part**
(`frontend/` and `backend/static/`). The phone part works with the earlier server, and entries still waiting on
phones, with their photos, go on being sent.

Taking back the phone part too is safe but not wanted: the earlier app can't see entries this version keeps on a
phone. They stay there, are not lost, and go after the next update that has the phone part again.

## Tried on made-up data (31 December 2026)
A shop with 50,000 entries, 17,000 medicines and 20,000 returns, on a development computer (the real server is slower):
- version before, new version, back to the version before, forward again: every start worked, an entry was saved each
  time, and no entry was lost;
- backup restored into an empty folder with `manage.py restore`: under 2 seconds for a 74 MB database, all entries there;
- a damaged backup is refused by `manage.py restore`, and data that can't be read any more is kept next to the restored one.

This does not measure a real recovery: getting a new server, its settings and the backup file takes far longer.

## Going back from step 6 (two people, one record)
Step 6 only adds columns to `done_changes` and the table `money_conflicts`, so the version before it runs on the same
database. Rehearsed on made-up data on 1 Jan 2027: payments, returns and customer orders still waiting on a phone were
sent once by the earlier app, and once after coming forward again. The earlier version has no conflict check: an offline
*edit* of an existing record that arrives there could replace a newer value.

So never use a plain revert. Use branch `revert/batch4.4`: the earlier server, the phone part of 4.4, and a guard on the
server. An edit or delete that waited on a phone is not saved (409): it stays on that phone under "couldn't be sent", and
goes only after a person looked and pressed Try again. The guard looks at what the request says, not at clocks or lists
of phones, so a phone that was away for weeks is covered too. New payments, returns, orders and notes still go by
themselves, once. A phone that hasn't loaded this app yet has its edits refused until it is opened again.
Kept from 4.4 as well: a new customer's first amount, and the list a return item belongs to.
Also take back later merges that build on 4.4, take in `main`, rebuild, retest, then the two usual approvals.
