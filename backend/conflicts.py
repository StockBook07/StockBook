"""Two people change the same record at the same time (Batch 4.4).

The app sends, with a change, the values the person was looking at (header X-Stockbook-Seen: JSON, URL-encoded).
Field by field the server then compares them with what is saved now:
- still as the person saw it: their change is made;
- changed by someone else, but not touched by this person: the other change stays (this is the only automatic combining);
- changed by both, to different values: nothing at all is saved. The answer (409) carries both values and the person
  chooses. Their choice arrives as the same change with the newer values as "seen", so a third change is noticed too.
Money (the fields a caller names as `money`) has stricter rules, and all of them are kept here on the server:
- an app copy that doesn't say what the person saw may fill an empty money field, but not change or delete a value: it
  is asked to update. Everything else in such a copy works as before;
- when an employee's change collides with another person's money value, the server notes it (money_conflicts). From then
  on only an admin can change that value, whatever the app sends along; an admin's save settles it.
get_db takes the write lock before the record is read, so nothing
can slip in between comparing and saving.
"""
import json
from datetime import datetime, timezone
from typing import Callable, Iterable, Optional
from urllib.parse import unquote

from fastapi import HTTPException, Request

import migrations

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


ASK_ADMIN = "Money is involved: ask your admin to settle this one."
UPDATE_APP = ("This app copy is out of date, so it can't change an amount that is already saved. Nothing was changed. "
              "Close Stockbook, open it again, and then make the change.")


def _empty(v) -> bool:
    return v is None or str(v).strip() in ("", "0", "0.0", "0.00")


def _refuse(conn, log, user: dict, rec: str, what: str, fields: list, money: Iterable[str]):
    """Nothing is saved. An employee's wish for a money field is noted for the admin, and the field is theirs to decide."""
    ask = [f for f in fields if f["field"] in money] if user.get("role") != "admin" else []
    if ask and rec and migrations.columns(conn, "money_conflicts"):
        conn.rollback()  # nothing was changed yet: the callers compare first
        for f in ask:
            row = (rec, f["field"], str(f["yours"]), user["id"], user.get("name") or "")
            if conn.execute("SELECT 1 FROM money_conflicts WHERE record = ? AND field = ? AND wanted = ? AND by_id = ?", row[:4]).fetchone():
                continue
            conn.execute("INSERT OR REPLACE INTO money_conflicts (record, field, wanted, by_id, by_name, at) VALUES (?, ?, ?, ?, ?, ?)",
                         (*row, datetime.now(timezone.utc).isoformat()))
            log(conn, user, "An admin is needed", f"{what}, {f['label']}: saved is “{f['theirs']}”, {row[4] or 'an employee'} wanted “{f['yours']}”")
        conn.commit()
    raise HTTPException(status_code=409, detail={
        "code": "conflict", "record": what, "fields": fields, **({"ask_admin": True} if ask else {}),
        "msg": f"Someone else changed {what} meanwhile. Nothing was overwritten." + (f" {ASK_ADMIN}" if ask else "")})


def _open(conn, rec: str) -> dict:
    """{field: row} the money fields of this record that wait for an admin."""
    if not rec or not migrations.columns(conn, "money_conflicts"):
        return {}
    return {r["field"]: dict(r) for r in conn.execute("SELECT * FROM money_conflicts WHERE record = ?", (rec,))}


def _money_rules(conn, user: dict, rec: str, changed: Iterable[str], saw: dict, now: dict, need_seen: Iterable[str]) -> dict:
    """Refuses a change of money that this person or this app copy may not make. Returns what waited for an admin."""
    if any(f in need_seen and f not in saw and not _empty(now.get(f)) for f in changed):
        raise HTTPException(status_code=409, detail=UPDATE_APP)
    waiting = _open(conn, rec)
    if user.get("role") != "admin" and any(f in waiting for f in changed):
        raise HTTPException(status_code=403, detail=ASK_ADMIN)
    return waiting


def _decided(conn, log, user: dict, rec: str, waiting: dict, fields: Iterable[str], what: str, labels: dict, saved):
    """An admin saved (or deleted) what an employee and someone else disagreed about."""
    if user.get("role") != "admin":
        return
    for f in fields:
        if f in waiting:
            conn.execute("DELETE FROM money_conflicts WHERE record = ? AND field = ?", (rec, f))
            log(conn, user, "Settled a conflict", f"{what}, {labels.get(f, f)}: “{saved(f)}” ({waiting[f]['by_name']} wanted “{waiting[f]['wanted']}”)")


def _audit(conn, log, user, what, saw, labels, show, mine, money):
    """The person chose their own value over the other person's: written in Activity with both values."""
    against = saw.get(SETTLED)
    if not isinstance(against, dict) or not against:
        return
    fields = [f for f in against if f in labels]
    if user.get("role") != "admin" and any(f in money for f in fields):
        raise HTTPException(status_code=403, detail=ASK_ADMIN)
    for f in fields:
        log(conn, user, "Settled a conflict", f"{what}, {labels[f]}: kept “{_show(f, mine(f), show)}” instead of “{_show(f, against[f], show)}”")


def combine(conn, log, user: dict, saw: dict, what: str, now: dict, new: dict, labels: dict,
            show: Optional[Callable] = None, money: Iterable[str] = (), rec: str = "",
            need_seen: Optional[Iterable[str]] = None) -> dict:
    """The part of `new` that may be saved over `now`: callers save THIS, never `new`. Raises 409 when both changed the
    same field. rec: the record's own name ("return:<id>"), needed where there are money fields.
    need_seen: the money fields an older app copy may not change (all of them unless said otherwise)."""
    out, both = {}, []
    touched = [f for f in new if f in money and not _same(now.get(f), new[f]) and not (f in saw and _same(new[f], saw[f]))]
    waiting = _money_rules(conn, user, rec, touched, saw, now, money if need_seen is None else need_seen) if money else {}
    for f, value in new.items():
        if f not in saw or _same(now.get(f), saw[f]) or _same(now.get(f), value):
            out[f] = value
        elif _same(value, saw[f]):
            continue  # not touched by this person: the other change stays
        else:
            both.append({"field": f, "label": labels.get(f, f), "yours": _show(f, value, show),
                         "theirs": _show(f, now.get(f), show), "now": now.get(f)})
    if both:
        _refuse(conn, log, user, rec, what, both, money)
    _audit(conn, log, user, what, saw, labels, show, lambda f: new.get(f), money)
    _decided(conn, log, user, rec, waiting, out, what, labels, lambda f: _show(f, out[f], show))
    return out


def still_same(conn, log, user: dict, saw: dict, what: str, now: dict, labels: dict, action: str = "Delete",
               show: Optional[Callable] = None, money: Iterable[str] = (), rec: str = "", need_seen: Iterable[str] = ()):
    """For deleting: the record must still be what the person saw. Only the fields in `labels` are ever compared or shown.
    need_seen: money fields an app copy must have shown before the record may go."""
    waiting = _money_rules(conn, user, rec, [f for f in money if f in labels], saw, now, need_seen) if money else {}
    diff = [{"field": f, "label": labels[f], "yours": action, "theirs": _show(f, now.get(f), show), "now": now.get(f)}
            for f in labels if f in saw and not _same(now.get(f), saw[f])]
    if diff:
        _refuse(conn, log, user, rec, what, diff, money)
    _audit(conn, log, user, what, saw, labels, show, lambda f: action, money)
    _decided(conn, log, user, rec, waiting, list(waiting), what, labels, lambda f: action)
