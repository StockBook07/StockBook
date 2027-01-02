# Money and dates: the rules

## Money
- Added up in whole paise (integers): `backend/money.py`, `frontend/src/lib/money.js`. Never add rupees with fractions.
- An amount is rounded once, to the nearest paisa. Exactly half goes up (away from zero): 1.005 is 1.01.
- A line (quantity x price) is rounded first, then the lines are added. A quantity with a fraction counts as written (2.5).
- Purchase rates, discounts and free pieces keep all decimals while they are worked out (decimal numbers); the result is rounded.

### Worked out exactly, stored as before
- Sums are worked out in whole paise (integers) or exact decimals. **The database itself is unchanged**: amounts and rates stay
  ordinary numbers (`REAL`) and prices on returns and medicines stay text, exactly as before. Batch 4.5 has no database step and
  rewrites no old record. Changing the storage itself to paise would be a separate, approved step.
- `python manage.py check-data` compares the old way of adding with the new one (read only) and counts what is missing or
  unclear. What differs is told, never corrected by itself.
- Checked on a real backup: of 593 purchase rates 2 differ, by 1 paisa. Worked out separately with exact fractions, both end in
  exactly half a paisa: the new answer (half goes up) is right, the old one came from the tiny error of fractions.

### Typed numbers
One set of rules in `backend/money.py` and `frontend/src/lib/money.js`; `backend/tests/typed_numbers.json` is read by both sides' tests.
- Price: `20`, `.5`, `0.5`, `1,250.50`, `1,23,456`, with or without Rs / ₹ / `/-`. Not read: `.`, `12/15`, `1,5`, `1.2.3`, `1e5`, words.
- Quantity: the first number: `2.5 strips`, `.5`, `2×10` (2 packs of 10, the MRP is for one pack). Nothing typed is 1.
  Not read: `10+1`, `1/2`, `1-2`, `2 strips 5 tab`, `2×10×10`, `100 ml`, a word without a number.
- What is missing or can't be read for sure is **not counted and shown as such** ("Check MRP", "3 items not counted"). It is saved as typed
  and never guessed or repaired. An amount for the credit book or a rate that can't be read is refused.
- Supplier balances from Tally are shown as "not verified": which sign means a due and which an advance belongs to the Tally audit.

## Dates
- The shop's day is the day in India (`entry_times.shop_now()`), whatever the server's or the phone's clock says. On the
  phone it is `shopDay()`, by the server's clock as last seen. Moments are stored in UTC.
- Money written without internet carries the phone's clock and the last time the phone and the server talked; the server works
  out the true day (`entry_times.py`). It is never dated ahead. When the day isn't today's, differs from what the phone said, or
  could not be checked, the activity log always says so, also when the day comes out as today.
