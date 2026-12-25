# Stockbook — Knowledge Base (verified entries only)

Started 2026-12-16 for the future Help Centre and Stockbook AI Assistant (Prompts 6 and 12). Kept small and written as
work is done. **Only verified facts** (checked in the app, by a test, or on the live server). Never passwords, keys,
recovery codes, customer or pharmacy records, or security weaknesses.

Each entry: **ID · Topic · Applies to (version) · Verified how · Content**.

## Features
| ID | Topic | Applies to | Verified | Content |
|---|---|---|---|---|
| KB-F001 | Reset a staff password | live since 2026-12-16 (PR #144) | owner's phone test | Settings → Team accounts → staff → Reset password → "Make a temporary password" (owner's password needed). Show it to the staff once; they choose their own at the next login. Old logins of that staff end at once. |
| KB-F002 | Block / unblock staff | live since 2026-12-16 | owner's phone test | Team accounts → staff → Block (owner's password). The staff is logged out; login shows "This login is blocked. Please ask the shop owner." Unblock reverses it. History shows logins and password changes. |
| KB-F003 | Staff passwords can't be viewed | live since 2026-12-16 | live server check | Nobody can see a staff password. Forgotten password = Reset password (KB-F001). |
| KB-F004 | Gmail app password | live since 2026-12-16 | owner's phone test | Settings → Team accounts → Gmail app password. Saved password is never shown; Test checks it with Gmail; Remove deletes it. |
| KB-F005 | Master 2-step login | live since 2026-12-16 (PR #145) | owner set it up on the live server and checked: app code, recovery code once only, old login logged out, one device logged out | Master → Account → Security → Turn on. Scan the QR with any free authenticator app, type the code, write the 10 recovery codes on paper. Turning it on logs out other devices. |
| KB-F006 | Master login time limit | live since 2026-12-16 | automatic + browser tests | Master logs out after 24 hours, or 30 minutes without use; the screen returns to the login page with a message. |

| KB-F007 | Security records in Activity | live since 2026-12-17 (PR #146) | owner's phone test | Entries about logins, passwords, keys and blocks can't be deleted from Activity; they are kept a year. Other entries can be deleted. |

| KB-F008 | Shop backup password | live since 2026-12-25 (PR #147), off until set | automatic tests; live server check | Settings → Backup password. Locks Gmail and downloaded backups. Write it on paper: a locked backup can't be opened without it. If the server can't use it (new server), backups stop instead of going out unlocked. |
| KB-F009 | Gmail backup Test button | live since 2026-12-25 | automatic tests | Settings → Gmail backup → Test checks the Gmail login without sending a backup. |

Structured copy for the Help Centre and AI: `knowledge/kb.jsonl` (format in `knowledge/README.md`).

## Messages and what they mean
| ID | Message | Meaning / what to do |
|---|---|---|
| KB-M001 | "Stockbook has been updated. Please refresh the app…" | An old copy of the app is open. Close the app fully and open it again. Waiting entries are kept. |
| KB-M002 | "This login is blocked. Please ask the shop owner." | The owner blocked this login (KB-F002). |
| KB-M003 | "You were logged out of Stockbook Master (for safety, after 30 minutes without use)…" | Normal Master time limit (KB-F006). Log in again. |
| KB-M004 | "That code is not right (or was already used). Try the newest code." | Wrong or reused 2-step code. Check the phone's time is automatic; use the newest code or an unused recovery code. |
| KB-M005 | "Wrong or missing Tally upload key" | The Tally computer's key does not match Settings → Computer keys. Run Setup-Auto-Upload.bat again with the current key. |

| KB-M006 | "The backup password must be set again…" | The saved backup password can't be used on this server; backups are stopped until it is set again, never sent unlocked. |

## Troubleshooting
| ID | Problem | Confirmed solution |
|---|---|---|
| KB-T001 | Offline entries not sending after a login change | Entries stay on the phone under the login that made them; log in again as that person and they send. They are never moved to another login. |
| KB-T002 | Lost phone and Master recovery codes | Only the server administrator can turn 2-step off, from the server (see runbook). Then log in with the password and turn 2-step on again. |

| KB-T003 | Tally "not connected right now" | Shop computer off, Tally closed or upload script stopped. Turn it on, open Tally, press Sync now; turn on Automatic sync. |

## Compatibility
| ID | Item | Status |
|---|---|---|
| KB-C001 | Tally connector v4 | in use live; still accepted after PRs #144 and #145 (upgrade test) |
| KB-C002 | Tally connector v5 | development and staging only; not verified on real Windows + Tally |
