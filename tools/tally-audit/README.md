# Tally audit tools (read only)

Audit branch only: not part of the app, never merged or deployed by itself. No real data belongs in this folder
(`results/` and `audit-settings.txt` are ignored by Git).

| Step | Where | File | Reads | Writes |
|---|---|---|---|---|
| 1 | Laptop | `1-Server-Audit.bat` | StockBook's Tally tables on the server | one PRIVATE file in `results` |
| 2 | Tally computer | `2-Tally-Audit.bat` | open Tally companies, and the connector's folder | one PRIVATE file in `results` |
| 3 | Laptop | `3-Compare.bat` | the two PRIVATE files | `SAFE-report-*.txt`, `PRIVATE-details-*.csv` |

## How reading only is enforced
- **Server:** the database is opened with `mode=ro`, `PRAGMA query_only`, and an authorizer that refuses everything but
  reading. Before it reads, the program tries to create, delete and update, and stops unless all three are refused.
- **Tally:** every request passes `Assert-ReadOnly`: only "Export a Collection" made of 20 known tags, only to this computer,
  bills only with the purchase or Debit Note filter. An import request cannot be built from what is allowed.
- **Never asked for:** Day Book, sales, Credit Notes, ledgers and their balances, users, notes, customer orders, keys.
  The party name of a Debit Note is dropped, and bank details inside a bill are not looked at.
- **Comparing** changes neither file and corrects nothing.

## What the words mean
`CONFIRMED` both sides were read completely and differ; `SUSPECTED` another explanation is possible; `UNCHECKED` not read or
not read completely. A bill missing from Tally's list counts as "probably deleted" only if that company's list was complete:
the last two lists agree, and every bill on the last one was read as it is now.

## Step 2 has two parts
- **Part 1, while the shop works:** bills only. It starts with one day, takes at most a month at a time, rests twice as long as
  Tally was busy, and leaves the rest for part 2 when one day takes over 8 seconds.
- **Part 2, after work:** starts only when `go` is typed. Items, stock, returns, batches, and every bill that is new or changed
  since part 1.

## Tests
`python -m pytest tools/tally-audit/tests` with a made-up Tally and database. The *Tally audit tools* workflow runs them on
Windows PowerShell 5.1. **Not yet proven on a real Tally:** the field names, the batch request and the speed.
