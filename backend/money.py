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


# Typed numbers. The app reads them by the same rules (frontend/src/lib/money.js); tests/typed_numbers.json holds both to it.
_NUM = r"((?:\d{1,2}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+|\d{1,9})(?:\.\d{0,6})?|\.\d{1,6})"  # 20, .5, 1,250.50, 1,23,456
_PRICE = re.compile(r"(?:₹|rs\.?|inr)?\s*" + _NUM + r"\s*(?:/-)?", re.I | re.ASCII)
_COUNT = re.compile(_NUM + r"\s*[^\d+/&×*,-]*", re.I | re.ASCII)  # "2", "2.5 strips"
_PACKED = re.compile(_NUM + r"\s*(?:x\s*\d|[^\d+/&×*,-]*\sx\s*\d|[^\d+/&×*,-]*[×*]\s*[^\s+,&×*])[^+,&×*]*", re.I | re.ASCII)  # "2×10", "2 strips × 10"
_MEASURE = re.compile(_NUM + r"\s*(?:ml|mg|gm?|gms|kg|l|ltr|litres?)\.?", re.I | re.ASCII)  # "100 ml" doesn't say how many

_TIMES = re.compile(r"[×*]|(?<![a-z])x\s*(?=\d)", re.I)  # "2×10×10" can be read in two ways


def typed_price(text: Optional[str]) -> Optional[Decimal]:
    """A price somebody typed ("₹1,250.5", ".5"), or None when it is missing or can be read in more than one way."""
    m = _PRICE.fullmatch((text or "").strip())
    return Decimal(m.group(1).replace(",", "")) if m else None


def typed_count(text: Optional[str]) -> Optional[Decimal]:
    """How many: "2.5 strips" is 2.5, "2×10" is 2 (packs of 10), nothing typed is 1. None when unclear ("10+1", "1/2", "strip")."""
    t = (text or "").strip()
    if not t:
        return Decimal(1)
    m = None if _MEASURE.fullmatch(t) or len(_TIMES.findall(t)) > 1 else _COUNT.fullmatch(t) or _PACKED.fullmatch(t)
    return Decimal(m.group(1).replace(",", "")) if m else None


def line_paise(price, quantity) -> Optional[int]:
    """Price x quantity in paise. None when either can't be read or there is no price: such a line is shown, never guessed."""
    p, q = typed_price(price), typed_count(quantity)
    return None if not p or q is None else paise(p * q)


# In SQL: a stored amount in whole paise
SQL_PAISE = "CAST(ROUND({0} * 100) AS INTEGER)"
