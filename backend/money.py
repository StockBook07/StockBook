"""Money is added up in whole paise (integers), never in fractions: 0.1 + 0.2 is exactly 0.30.

Rounding rules (docs/MONEY_AND_DATES.md):
- an amount is rounded once, to the nearest paisa; exactly half goes up (away from zero): 1.005 -> 1.01;
- a line (quantity x price) is rounded to the paisa first, then the lines are added;
- purchase rates keep all their decimals while a discount or free pieces are worked out; only the result is rounded.
Stored amounts are not changed by any of this."""
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Optional

ZERO = Decimal(0)


def dec(x) -> Decimal:
    """The number as it was written: 0.1 is exactly 0.1. Nothing readable, nan or infinity: 0."""
    try:
        d = x if isinstance(x, Decimal) else Decimal(str(x if x is not None else 0).strip() or "0")
        return d if d.is_finite() else ZERO
    except InvalidOperation:
        return ZERO


def round_to(x, places: int = 2) -> float:
    return float(dec(x).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP))


def paise(x) -> int:
    return int((dec(x) * 100).quantize(Decimal(1), ROUND_HALF_UP))


def rupees(p: int) -> float:
    return float(Decimal(int(p)) / 100)


def typed_price(text: Optional[str]) -> Optional[Decimal]:
    """A price somebody typed ("₹1,250.5"), or None when it isn't a plain number."""
    t = re.sub(r"[₹,\s]", "", text or "")
    return Decimal(t) if re.fullmatch(r"\d{1,12}(\.\d*)?|\.\d+", t, re.ASCII) else None


def line_paise(price, quantity) -> int:
    """The price in a text times the first number in the quantity ("2.5 strips" -> 2.5; none -> 1)."""
    p = re.search(r"\d+(?:\.\d+)?|\.\d+", (price or "").replace(",", ""), re.ASCII)
    q = re.search(r"\d+(?:\.\d+)?", quantity or "", re.ASCII)
    return paise(Decimal(p.group(0) if p else 0) * Decimal(q.group(0) if q else 1))


# In SQL: a stored amount in whole paise
SQL_PAISE = "CAST(ROUND({0} * 100) AS INTEGER)"
