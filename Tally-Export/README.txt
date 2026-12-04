STOCKBOOK - TALLY EXPORT (for the computer where Tally Prime is installed)

A) STOCKBOOK ON AN INTERNET SERVER (e.g. https://myshop.duckdns.org): AUTOMATIC
  1. Copy this folder to the Tally computer's disk, e.g. C:\Stockbook-Tally
  2. One-time in Tally Prime: F1 > Settings > Connectivity > Client/Server configuration
     TallyPrime acts as: Both   Port: 9000   (Ctrl+A, restart Tally)
  3. Double-click Setup-Auto-Upload.bat and enter the server address and the
     Tally upload key (Stockbook > Settings > Keys for other computers).
  It then sends new items and bills every 30 minutes while Tally is open, and
  "Sync now" in Stockbook (Settings > Tally connection) works from any phone or
  computer within about 2 minutes.
  To sync only when you press "Sync now", switch "Automatic sync" off there.
  "Read all old bills" there reads every bill of every company open in Tally.
  If older years are separate companies, open them all in Tally first (F3),
  so more medicines get their supplier.
  It reads gently (a short rest between months) so the Stockbook website stays
  quick; it can run all night. If something goes wrong in the middle (Tally slow,
  internet gone for a while) it goes on by itself about 30 minutes later from the
  month it reached. Keep the computer from sleeping and Tally open.
  "Connect to Tally" only checks that Tally is open and which companies; it
  syncs nothing.

B) PEN DRIVE (when the Stockbook computer can't be reached over the internet)

Keep this whole "Tally-Export" folder on your pen drive.

ONE-TIME SETUP IN TALLY PRIME
  F1 (Help) > Settings > Connectivity > Client/Server configuration
  TallyPrime acts as: Both      Port: 9000      (save with Ctrl+A, then restart Tally)

EVERY TIME (once or twice a week is enough)
  1. Open Tally Prime with your company.
  2. Plug in the pen drive and double-click  Export-From-Tally.bat
  3. A file like  Stockbook-Tally-2026-11-29_2015.zip  appears in this folder.
  4. At the shop: Stockbook > Medicine Database > Import from Tally > choose that file.

Nothing is sent over the internet. The script only talks to Tally on this computer.
The first export reads the last 1 year; after that only what is new (plus one week,
so late entries are not missed). Importing the same bills twice is safe.
