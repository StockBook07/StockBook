# Checking the new Tally features against the shop's real Tally (owner's guide)

Written 2026-12-14 (Prompt 2.3, Decision 4). **Nothing here has been done yet.** Until these steps pass on the
shop's real Tally, the new packing / MRP / manufacturer features count as tested **only on made-up (synthetic)
Tally data**, not on real Tally.

Safety rules for the whole check:
- The live server and the ~16,000 live medicines are **not** touched. The check runs on a **test server** with a
  **test shop**, and in Tally on a **copy** of the company.
- Do not press **Apply**, **Full refresh** or **Roll back** anywhere except on the test shop.
- Do not send the Tally sample file (`tally-fields-sample.xml`) or screenshots with medicine lists to anyone,
  to GitHub or to any AI chat. To get help, tell Claude only the **field names and counts** from the screen
  (step 4), not the example values.
- The live Tally computer's normal upload (connector version 4) stays exactly as it is. Version 5 is installed
  in a **separate folder** for this check only, and is not given to any shop automatically.

## 0. What is needed first (prerequisites)

| Need | Why | Who |
|---|---|---|
| A test server running branch `commercial-readiness` | The live server does not have these features, and must not get them before this check | Claude prepares it **after the owner approves** (a second small server, or a second copy on the same server on another address). Not done yet. |
| A test shop on that test server, with a **copy** of the medicine list | So preview numbers are realistic without touching live data | Claude, after approval (copy made from a backup, never the live file) |
| A copy of the Tally company | Version 5 can also put new items / purchase orders into Tally when Stockbook asks; on a copy that can never reach the real books | Owner, step 1 |
| The Tally computer (Windows 10/11, Tally Prime) | Version 5 has only been grammar-checked (PowerShell 7 on Linux), never run on Windows | Owner |

## 1. Install the test connector safely

1. In Tally Prime: **Data → Backup** of the company (keep it on a pen drive too).
2. **Data → Restore** that backup into a **new data folder** (for example `C:\TallyTest`). Open the company from
   that folder. Its name in Tally's title bar should show it is the copy; write its exact name down.
3. Make a new folder `C:\Stockbook-Tally-TEST`. Copy into it the `Tally-Export` folder of the test version
   (Claude gives it as a zip from the test server; do **not** copy over `C:\Stockbook-Tally`, the live one).
4. Double-click `Setup-Auto-Upload.bat` **in the TEST folder** and enter the **test server's** address and the
   **test shop's** Tally upload key (test server → Settings → Keys for other computers).
   Never put the live key in the test folder, or the test key in the live folder.
5. Check: `C:\Stockbook-Tally-TEST\upload-log.txt` gets new lines; on the test server, Settings → Tally shows
   "connected" and version 5. The live server must still show version 4 for the live shop.

## 2. Choose the right Tally company

Test server → Settings → Tally connection → **Company name(s) in Tally**: type the exact name of the **copy** from step 1.2
(one per line if older years are separate companies). Press **Connect to Tally**: it only lists the open
companies, it syncs nothing. The copy must be in that list.

## 3. Run "Check which fields your Tally has"

Test server → Settings → Tally → **Packing, MRP and manufacturer from Tally** → **Check which fields your Tally has**.
Within about 2 minutes the Tally computer reads about 25 stock items (read-only) and the screen shows a list of
fields: name, in how many of the items it was found, and one short example.
- A copy of what Tally sent stays only on the Tally computer: `C:\Stockbook-Tally-TEST\tally-fields-sample.xml`.
- If the log says Tally refused the request, it falls back to the normal item fields; note that line.

## 4. Look at a representative sample

Pick about 10 medicines in Tally (Gateway → Display → Stock Item) that cover:

| # | Kind | Example to look for |
|---|---|---|
| 1 | Tablet strip | 1x10 / 10 TAB |
| 2 | Tablet strip of 15 | 15 TAB |
| 3 | Capsule | 10 CAP |
| 4 | Syrup | 100 ML / 200 ML bottle |
| 5 | Cream / gel | 20 GM tube |
| 6 | Injection | 1 VIAL / 1 AMP |
| 7 | An item with several batches | different MRP per batch |
| 8 | An item whose MRP changed this year | two MRP dates |
| 9 | Two strengths of one brand | DOLO 500 / DOLO 650 |
| 10 | Items of 3 different manufacturers | |

For each, write on paper: name, packing as the shop sees it, current MRP, manufacturer. This paper list is the
"answer key" for steps 5–10. Keep it in the shop.

## 5. Where packing is stored

In Tally open each sample item (Alter, then **Esc without saving**) and look at:
**Units** (e.g. `Strip of 10 Tab`), **Alternate units / conversion**, **Description**, and any extra field your
Tally has (e.g. "Packing"). Compare with step 3's field list: the field that has the packing for most items is
the one to use. If it is an extra (custom) field, choose it in the test server's settings card.

## 6. Where MRP is stored

In the item: **Standard rates / MRP details** (Tally Prime: "Set standard rates" or "MRP / Marginal" depending on
GST setup). Note whether there is one MRP or several with **applicable-from dates**, and whether the MRP is per
strip or per tablet. Stockbook takes the newest MRP whose date is not in the future, and ignores per-tablet,
zero or nonsense values.

## 7. Manufacturer field

Look at **Stock group**, **Stock category** and any extra field. Decide which of them is the manufacturer for
most items. Generic groups such as "Tablets", "Syrup", "General" are never used as a manufacturer. If neither is
reliable, keep manufacturer **Off**; MRP and packing still work.

## 8. Batch and old MRPs

For item 7 and 8 of the sample: open a recent purchase bill in Tally and note the batch, its MRP and expiry.
Batch MRPs come from purchase bills (unchanged) and are never overwritten by the item MRP. After the preview
(step 9) check that the item's new MRP is the newest dated one, and that the medicine's MRP history keeps the old
value.

## 9. Preview "Fill missing information"

Test server → the card → tick **MRP**, **Packing** (and Manufacturer only if step 7 found a good field) →
**Fill missing information** → **Preview**. This changes nothing. Look at the counts: Will change, Kept (has a
value), Conflicts, Not usable, Unclear match. Press **Download report** and open it in Excel.

## 10. Check the proposed changes, without changing anything

1. Find the 10 sample medicines in the report; compare each with the paper answer key (step 4).
2. Look at 10 random rows of **Not usable** and **Unclear match**: are they right to be left out?
3. Look at **Conflicts**: Stockbook's value and Tally's value differ; nothing is changed unless chosen.
4. Write down every wrong row (medicine name only; no need to send prices to anyone).
5. Stop here. **Do not press Apply on the live server** — the feature is not there, and it stays off the live
   server until the owner approves a release after this check.

Optional, on the test shop only: press **Apply**, check 5 medicines in the test shop, then **Roll back** MRP only
and check they went back. This proves the safety net on real data.

## What counts as passed

- Version 5 ran on the Windows Tally computer for one day without errors in `upload-log.txt`.
- The field check found the packing and MRP fields; the 10 sample medicines are right in the preview.
- No wrong medicine matched (no DOLO 500 ↔ DOLO 650 mix-up).
- The test shop's Apply and Roll back worked.

Only after that: the owner decides on approving connector version 5 (`Tally-Export/agent-release.json`) and on
releasing the Tally features — two separate approvals.

## Results (fill in)

| Date | Tally version | Windows version | Step | Result | Notes |
|---|---|---|---|---|---|
| | | | | | |
