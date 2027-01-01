# Money and dates: the rules

## Money
- Added up in whole paise (integers): `backend/money.py`, `frontend/src/lib/money.js`. Never add rupees with fractions.
- An amount is rounded once, to the nearest paisa. Exactly half goes up (away from zero): 1.005 is 1.01.
- A line (quantity x price) is rounded first, then the lines are added. A quantity with a fraction counts as written (2.5).
- Purchase rates, discounts and free pieces keep all decimals while they are worked out (decimal numbers); the result is rounded.
- No stored amount was changed by Batch 4.5, and it has no database step. `python manage.py check-data` compares the old way of
  adding with the new one (read only) and counts amounts that aren't whole paise. What differs is told, never corrected by itself.

## Dates
- The shop's day is the day in India (`entry_times.shop_now()`), whatever the server's or the phone's clock says. On the
  phone it is `shopDay()`, by the server's clock as last seen. Moments are stored in UTC.
