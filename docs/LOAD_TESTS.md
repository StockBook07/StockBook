# Load tests (Batch 4.6, 2 January 2027)

**Registered** pharmacies have a database on the server. **At work** means a phone that is open and used at that moment.
The two are measured apart: 10,000 registered with 200 phones at work is not 10,000 pharmacies at work.

**What this does not show:** how many pharmacies the live server (1 GB, 1/8 processor) can serve. Everything ran on a cloud
test computer with a faster processor and disk, made-up data and phones on the same machine (no internet delay).
No number may be promised from this.

## How
`tools/loadtest/`: `make_shops.py` (made-up shops: 70% 1,000 medicines, 25% 5,000, 5% 16,000), `serve.sh` (server held to a
given memory and processor share, on two processors), `load.py` (phones: two a shop, one action every 5 to 15 s: search,
note an item, payment, open the list, and the waiting "anything new?" request), `jobs.py` (background jobs).
Times are in milliseconds, median / 95 of 100; memory limit 600 MB. Each run lasted about 20 s: short peaks, not days.

## Phones at work, one full processor
| Registered | Phones | Requests/s | Search (small shop) | Note an item | Seen on the other phone | Processor | Memory | Errors |
|---|---|---|---|---|---|---|---|---|
| 100 | 200 | 73 | 24 / 154 | 16 / 200 | not measured | 63% | 190 MB | 0 |
| 1,000 | 200 | 72 | 387 / 765 | 693 / 1,069 | 481 / 1,144 | 80% | 237 MB | 0 |
| 1,000 | 600 | 141 | 8,663 / 10,787 | 8,114 / 11,280 | 10,788 / 14,841 | full | 558 MB | 0, far too slow |
| 10,000 | 200 | 72 | 214 / 543 | 429 / 786 | 283 / 745 | 91% | 233 MB | 0 |
| 10,000 | 400 | 123 | 4,426 / 5,481 | 4,097 / 6,103 | 5,894 / 9,287 | full | 391 MB | 0, too slow |

## Small share of a processor, 100 registered
| Share | Phones | Search (small shop) | Note an item | Errors |
|---|---|---|---|---|
| 13% | 20 | 37 / 1,232 | 199 / 1,023 | 0 |
| 25% | 20 | 14 / 18 | 19 / 110 | 0 |
| 25% | 50 | 22 / 845 | 87 / 586 | 0 |
| 25% | 100 | 5,493 / 7,413 | 6,772 / 10,716 | 0, too slow |

The processor fills up first, not memory or the database. Beyond that point nothing is lost, but everybody waits.

## Found and fixed
1. Each waiting phone kept its database open: errors at about 200 phones (1,024 open files). It is closed while waiting now,
   and the server asks Linux for more files.
2. Search lists of many shops pushed each other out of memory and all searches waited in one line. A shop without room is
   searched in its database; lists in use stay.
3. Reading a long medicine list row by row took 12 times longer with 8 at once. It is read in one piece.
4. Start: every shop was prepared before the server answered (1,000 shops 30 s, 10,000 over 100 s). Now at most about 20 s;
   the rest follow in the background or at their first use.
5. Two jobs opened every database every minute. Shops where they are switched off are skipped (1.1 ms to 0.02 ms a shop).

## Other measures
- **Stopped in the middle** (killed with 100 phones at work, 1,000 shops): back in 18 s, 1,000 of 1,000 databases whole.
- **Locks**: no "database is locked" in any run. Each shop has its own database, so shops never wait for each other's saving.
- **Storage** of a made-up shop: 1.0, 1.7 and 3.7 MB (small, medium, large); 10,000 shops 13 GB without photos and backups.
  One night's backup about 1.7 MB a shop, and several are kept: backups need more room than the data.
- **Nightly backup** 4.5 ms a shop here, one after another, without photos.
- **One very big shop** (search median / 95 of 100): 20,000 medicines 80 / 110; 50,000 9 / 195; 60,000 132 / 576; 100,000
  208 / 922. Above 50,000 it is not kept in memory: slower, memory stays level (137 MB).

## Still limits
- Gmail backups go out one shop after another at 12 AM and 12 PM: with hundreds of shops the last ones are hours later.
- One server, one process: when it is down, all shops are down. The next step for growth is a stronger server, then a second one.
- Before any promise of numbers: the same test on a server like the live one, for hours, with real internet in between.

## With the medicine Form box (2 Jan 2027, 100 registered, 200 phones, one full processor)
Names and forms apart made each search ask for the table's columns and the name list slow to make: searches went from 25 to
about 600 ms. Both changed. Names not split yet: 27 / 252 ms and 67% processor, as before. All names split: the first 20 to 30
seconds after a restart, when every phone loads its list at once, a search takes 1 to 2.5 s; after that 66% processor as before.
Over the whole minute: 58 / 1,918 ms, no errors, memory 309 MB (about 100 MB more).
