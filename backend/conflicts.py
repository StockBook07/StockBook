"""Two people change the same record at the same time (Batch 4.4).

The app sends, with a change, the values the person was looking at (header X-Stockbook-Seen: JSON, URL-encoded).
Field by field the server then compares them with what is saved now:
- still as the person saw it: their change is made;
- changed by someone else, but not touched by this person: the other change stays (this is the only automatic combining);
- changed by both, to different values: nothing at all is saved. The answer (409) carries both values and the person
  chooses. Their choice arrives as the same change with the newer values as "seen", so a third change is noticed too.
App copies that don't send the header work as before. get_db takes the write lock before the record is read, so nothing
can slip in between comparing and saving.
"""
import json
from typing import Callable, Iterable, Optional
from urllib.parse import unquote

from fastapi import HTTPException, Request

HEADER = "X-Stockbook-Seen"
SETTLED = "_settled"  # inside "seen": {field: the other person's value this person decided against}
MAX = 16000


def seen(request: Request) -> dict:
    """What the person was looking at ({} = an older app copy, or nothing to compare)."""
    raw = request.headers.get(HEADER, "")
    if not raw or len(raw) > MAX:
        return {}
    try:
        v = json.loads(unquote(raw))
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


def _same(a, b) -> bool:
    def plain(v):
        if v is None:
            return ""
        if isinstance(v, (list, tuple, set)):
            return sorted(str(x) for x in v)
        if isinstance(v, (bool, int, float)):
            return f"{float(v):.2f}"
        return str(v).strip()
    x, y = plain(a), plain(b)
    if x == y:
        return True
    if isinstance(a, (int, float)) or isinstance(b, (int, float)):  # 1 and "1", nothing and 0
        try:
            return float(x or 0) == float(y or 0)
        except (TypeError, ValueError):
            return False
    return False


def _show(field: str, value, show: Optional[Callable]) -> str:
    text = show(field, value) if show else value
    if isinstance(text, (list, tuple)):
        text = ", ".join(str(x) for x in text)
    return "" if text is None else str(text)


def _refuse(what: str, fields: list):
    raise HTTPException(status_code=409, detail={
        "code": "conflict", "record": what, "fields": fields,
        "msg": f"Someone else changed {what} meanwhile. Nothing was overwritten."})


def _audit(conn, log, user, what, saw, labels, show, mine, money):
    """The person chose their own value over the other person's: written in Activity with both values."""
    against = saw.get(SETTLED)
    if not isinstance(against, dict) or not against:
        return
    fields = [f for f in against if f in labels]
    if user.get("role") != "admin" and any(f in money for f in fields):
        raise HTTPException(status_code=403, detail="Money is involved: ask your admin to settle this one.")
    for f in fields:
        log(conn, user, "Settled a conflict", f"{what}, {labels[f]}: kept “{_show(f, mine(f), show)}” instead of “{_show(f, against[f], show)}”")


def combine(conn, log, user: dict, saw: dict, what: str, now: dict, new: dict, labels: dict,
            show: Optional[Callable] = None, money: Iterable[str] = ()) -> dict:
    """The part of `new` that may be saved over `now`. Raises 409 when both changed the same field."""
    out, both = {}, []
    for f, value in new.items():
        if f not in saw or _same(now.get(f), saw[f]) or _same(now.get(f), value):
            out[f] = value
        elif _same(value, saw[f]):
            continue  # not touched by this person: the other change stays
        else:
            both.append({"field": f, "label": labels.get(f, f), "yours": _show(f, value, show),
                         "theirs": _show(f, now.get(f), show), "now": now.get(f)})
    if both:
        _refuse(what, both)
    _audit(conn, log, user, what, saw, labels, show, lambda f: new.get(f), money)
    return out


def still_same(conn, log, user: dict, saw: dict, what: str, now: dict, labels: dict, action: str = "Delete",
               show: Optional[Callable] = None, money: Iterable[str] = ()):
    """For deleting: the record must still be what the person saw. Only the fields in `labels` are ever compared or shown."""
    diff = [{"field": f, "label": labels[f], "yours": action, "theirs": _show(f, now.get(f), show), "now": now.get(f)}
            for f in labels if f in saw and not _same(now.get(f), saw[f])]
    if diff:
        _refuse(what, diff)
    _audit(conn, log, user, what, saw, labels, show, lambda f: action, money)
