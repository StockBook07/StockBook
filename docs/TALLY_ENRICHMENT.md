# Packing, MRP and manufacturer from Tally (safe enrichment)

Status 2026-12-14: built and tested on branch `claude/new-session-tdq4r3` (on top of `commercial-readiness`).
**Not released.** Nothing has been run against a real Tally or the live shop data. The ~16,000 live medicines are
changed only after a successful preview, a checked backup and the owner's explicit approval.

## 1. What stays exactly as before
Bills, batches, expiry, stock, purchase rates, suppliers and their mappings, customers, order history and the Tally
connection settings are read and saved the same way. The only change to the normal import: a Tally stock item that
was **renamed** in Tally (same Tally id) no longer becomes a second, duplicate medicine.

## 2. Fields: verified from code vs. needing real Tally data

Read by Stockbook (connector v5 and the direct sync ask Tally for
`Name, GUID, Parent, Category, ClosingBalance, BaseUnits, AdditionalUnits, Conversion, Denominator, Description, MRPDetails`
and any `UDF_…` custom fields that come with them):

| Field | Status |
|---|---|
| Name, stock group (Parent), closing stock | Verified in code and tests; already used before this work. |
| GUID (Tally's id of the item) | Asked for and stored; **needs real data** to confirm every Tally version sends it. Without it, matching falls back to the name (never guessed when two medicines share it). |
| Base unit, alternate unit, conversion | Parsed (e.g. `Strip of 10 Tab`, `Tab`/`Strip` with 15) — synthetic tests only. |
| Description | Used for packing only when it is clearly a packing (e.g. `100 ML bottle`). |
| MRP details (rate, applicable-from date, per unit) | Parsed: newest date not after today; future-dated ignored; per-tablet, zero, negative, non-numbers, above ₹2,00,000 are flagged and never used. **Needs real data** for the exact layout of state-wise MRP. |
| Category | Used for the manufacturer only by the admin's choice or mapping. |
| Custom fields (UDF), e.g. a packing or manufacturer field | Read if Tally sends them; the admin names which field (Settings). **Needs real data.** |
| Batch, batch MRP, expiry | Already read from purchase bills (separate, unchanged). Batch MRPs are **never** overwritten by the item MRP. |
| Barcode/part number, HSN, GST rate, last purchase rate/date | **Not used** for this work. The field check (below) reports whether Tally has them. |

### Field check (read-only discovery)
Settings → Tally → "Check which fields your Tally has" → the shop computer reads about 25 stock items with every
field Tally offers (an export, nothing is written in Tally), saves that sample **on the shop computer only**
(`tally-fields-sample.xml`), and sends it to the Stockbook server, which keeps only a short list: which fields were
found, in how many items, with one example cut to 40 characters. The full sample is not stored on the server and
is never sent to GitHub, a public service or an AI service. A field not seen is shown as "not found", never invented.
Needs connector v5 (approval below).

## 3. Rules

**Matching:** Tally item → medicine by Tally id (GUID) once linked, otherwise by exactly one medicine with the same
letters and digits. Two or more → "unclear match" for the admin to choose; never guessed, never merged. Different
strength/form (e.g. DOLO 500 vs DOLO 650) are different names → different medicines. Links are per Tally company
and per shop (each shop has its own database). Medicine ids never change.

**MRP:** today's MRP = the Tally item MRP with the newest "applicable from" date that is not in the future. Changes
go into the medicine's MRP history (source "Tally"); old MRPs stay. A missing or invalid Tally MRP never blanks a
good value.

**Packing:** order: the admin's custom packing field → a packing field → base/alternate units (tablet/capsule
conversion only) → a clear description → the item name only for unmistakable forms (`1x10`, `10'S`). Strengths
(500 MG, 228.5mg/5ml) are never taken as packing. Examples: 10 TAB, 15 TAB, 10 CAP, 100 ML, 200 ML, 20 GM, 1 VIAL.
Note: Stockbook stores `1x10`/`10x10` as "10" (tablets per strip), as it always has.

**Manufacturer (optional):** modes — Automatic (a manufacturer field in Tally, or the admin's mapping), Only a
manufacturer field, Stock group, Stock category, Only my mapping, Off. Generic groups ("Tablets", "Syrup",
"General", …) are never a manufacturer; nor are suppliers (distributors), the shop's own name or its Tally
companies. The mapping screen lists the groups/categories with item counts. A missing manufacturer never holds up
MRP or packing.

**Source of each value:** `mrp_src`, `pack_src`, `company_src` record where Tally's value came from (Tally MRP, Tally
units, description, item name, custom field, group, category, mapping); `tally_mrp/pack/company` hold the last value
Tally gave. A value that differs from `tally_*` was typed in Stockbook = a manual override.

## 4. Four ways to update

1. **Normal sync (automatic, every sync):** remembers what Tally says; updates only medicines Tally created and
   values Tally gave last time. Never fills or overwrites a value typed in Stockbook. Existing empty values wait
   ("waiting for Fill missing").
2. **Fill missing information (recommended first):** preview → only empty fields are filled.
3. **Refresh Tally-managed fields:** empty fields + values that came from Tally; other differences are shown as
   **conflicts**, left out unless the admin includes them.
4. **Full refresh (admin only):** every selected field; detailed preview; the word REFRESH must be typed; invalid
   or missing Tally values are still never used; MRP history kept.

MRP, packing and manufacturer can be chosen separately for each.

## 5. Safe backfill of the existing ~16,000 medicines (owner's steps)
1. Release this work first (separate approval), then let the shop computer update to connector v5 (owner approves
   it, section 7) and let one normal sync run.
2. Optional: "Check which fields your Tally has"; if packing/manufacturer are in custom fields, name them.
3. Tick MRP (and/or Packing, Manufacturer) → **Fill missing information**. Nothing changes yet.
4. Read the preview: counts, the "Will change", "Not usable", "Unclear match" tabs; untick anything doubtful;
   **Download report** (CSV) to check in Excel.
5. **Apply.** The server first makes a backup of the shop and checks it (integrity and medicine count); if that
   fails, nothing changes. Then it updates in batches of 400 in the background (progress shown).
6. Check a few medicines. If wrong: **Roll back** (all or one field).

## 6. Dry run, apply, interruption, rollback — how it behaves
- Preview is a stored run with one row per (medicine, field): old, proposed, source, action, note. Only one open
  preview; one older than 24 hours must be made again.
- Apply: one update at a time per shop (a second gets "already running"); each batch is saved by itself; a row whose
  value changed after the preview is skipped ("changed"); a failing row is marked and the rest continue
  ("Retry failed"). If the server restarts mid-way the run can be continued (after 3 minutes without progress);
  rows already done are not done again.
- Roll back: per field; puts back the old value **only where the value is still what the update wrote**; later
  edits (by a person or a sync) are kept and counted. MRP history rows the update added are removed.
  Rolled-back changes are not in Activity's per-row undo (the run's own Roll back is the undo).
- Nothing is deleted; no medicine id changes; supplier mappings and batch MRPs are untouched; each shop's run uses
  only its own database.

## 7. Connector v5 update security
- The server offers only the connector version the owner approved in `Tally-Export/agent-release.json`
  (`approved_version`, now **"4"** = what shops run today). v5 is in the code but **not offered** until the owner
  changes that file to "5" in an approved release. Shops on v4 keep working (basic names/stock; no GUID/MRP details).
- When offered, the server sends the script's SHA-256 with the check-in. The connector downloads it with the shop's
  Tally key over HTTPS, refuses it if the checksum does not match, if the version line is not the one offered, or if
  PowerShell cannot parse it. It keeps the old script as `upload-to-stockbook.ps1.prev`; if the owner later sets
  the approved version back, the connector restores `.prev` without downloading. Settings
  (`upload-settings.txt`) and logs are separate files and are not touched.
- Limits (honest): the checksum comes from the same server as the script, so it protects against a broken or
  partial download, not against a compromised server. A code-signing certificate would be the stronger option; not
  needed for now. **The PowerShell script could not be syntax-checked here** (PowerShell is not installed in this
  environment); it must be tried on the shop computer (or any Windows PC: `powershell -File
  upload-to-stockbook.ps1` with a test server) before approving v5. The field-check request uses a Tally filter on
  line number; if a Tally version refuses it, the connector falls back to the normal item fields.

## 8. Tests and performance (synthetic data only)
- `backend/tests/test_tally_details.py` (15 tests): packing and MRP rules; normal sync (new vs existing, manual
  override kept, MRP history, invalid never blanks); old connector / basic fields; direct sync fallback and a
  failed connection; GUID link and rename; ambiguous names; preview counts for all modes; include/exclude;
  apply with backup; "changed since preview"; repeat apply refused; field-by-field rollback keeping later edits;
  full refresh needs REFRESH; one run at a time; interrupted run continues; retry failed; old preview refused;
  manufacturer modes, mapping and distributors; two shops kept apart; field check; connector offer only when
  approved, with checksum.
- `backend/tests/test_tally_scale.py`: 16,000 existing medicines + 200 new Tally items (some with future MRPs,
  per-tablet MRPs, no MRP, typed values). Measured on this environment (4 CPUs, Python 3.13, memory traced, which
  slows it):

| Step | Time | Peak memory (Python) |
|---|---|---|
| Upload + normal sync (9 MB XML, 16,200 items) | 16.3 s | 44 MB |
| Same sync again | 15.2 s | 43 MB |
| Preview "fill" (MRP + packing) | 3.2 s | 34 MB |
| Apply 24,397 changes (batches of 400) | 7.3 s | <1 MB |
| Roll back all | 2.1 s | 17 MB |

  Preview found 12,969 MRPs and 11,428 packings to fill, 383 unusable Tally values, 1,533 values typed in Stockbook
  kept. After apply, no value typed in Stockbook changed, no medicine was deleted; after roll back every medicine was
  exactly as before. Database size 29.5 MB. The live server is slower than this machine; expect a few times longer.

**Not done:** no test against a real Tally or real shop data. Real Tally layouts (GUID, MRP details, custom fields)
must be confirmed with the field check on the shop computer after approval.

## 9. Bug found and fixed on the way
A Tally upload from any shop other than shop 1 was checked against shop 1's key (the upload runs in a worker thread
that did not know the shop), so it was refused ("Wrong or missing Tally upload key"). No data went to the wrong
shop (the key never matched), but Tally upload did not work for shops 2+. Fixed in this branch; the same code is
on the live server.
