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

## Going back to the version before
Steps only add columns, so the version before works on the updated database. Never undo a step by hand.
Approving an older version does nothing: the server only installs the newest commit on `main`. Going back is a new
commit on `main`, with its own two approvals (merge, then the exact commit).

**Planned way for Batch 4.2: take back the server part only, and keep the phone part**
(`frontend/` and `backend/static/`). The phone part works with the earlier server, and entries still waiting on
phones, with their photos, go on being sent.

Taking back the phone part too is safe but not wanted: the earlier app can't see entries this version keeps on a
phone. They stay there, are not lost, and go after the next update that has the phone part again.
