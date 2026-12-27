"""When was an entry really written? (Prompt 4, Batch 4.2)

An entry written without internet can arrive hours or days later, and a phone's clock can be wrong. The phone sends:
  noted_at     its clock when the entry was written
  sent_at      its clock when this request was sent
  seen_server, seen_phone   the server's time, and the phone's own clock, the last time they talked before that
The difference between the two clocks shows how wrong the phone is; the last contact shows the earliest moment the
entry can have been written.
"""
from datetime import datetime, timedelta, timezone
from typing import NamedTuple, Optional

SLACK = timedelta(minutes=2)    # smaller differences are normal (slow internet, clocks a little apart)
OLDEST = timedelta(days=90)     # without any earlier contact to compare with, older than this isn't believed


class Times(NamedTuple):
    noted_at: str
    noted_at_phone: Optional[str]
    noted_day: str
    time_check: str  # ok / corrected / unknown


def parse(text) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(text or "").strip()[:40].replace("Z", "+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else None  # without a time zone it says nothing
    except (ValueError, OverflowError):
        return None


def shop_day(d: datetime) -> str:
    """The day at the shop (the server runs on India time, like server.today_str())."""
    return d.astimezone().strftime("%Y-%m-%d")


def work_out(now: datetime, noted_at=None, sent_at=None, seen_server=None, seen_phone=None) -> Times:
    noted, sent, seen_s, seen_p = parse(noted_at), parse(sent_at), parse(seen_server), parse(seen_phone)
    raw = str(noted_at).strip()[:40] if noted_at else None

    def result(d: datetime, check: str) -> Times:
        d = min(d, now)
        return Times(d.isoformat(), raw, shop_day(d), check)

    if noted is None:
        return result(now, "unknown" if raw else "ok")  # an app that doesn't send times writes straight to the server
    if seen_s and seen_s > now + SLACK:
        seen_s = seen_p = None  # not a time this server gave
    earliest = (seen_s - SLACK) if seen_s else now - OLDEST

    def moment(off: Optional[timedelta]) -> Optional[datetime]:
        if off is None:
            return None
        try:
            d = noted if abs(off) <= SLACK else noted - off
        except OverflowError:
            return None
        return d if earliest <= d <= now + SLACK else None

    off_then = (seen_p - seen_s) if seen_s and seen_p else None
    off_now = (sent - now) if sent else None
    then, at_send = moment(off_then), moment(off_now)
    best = then or at_send  # the difference nearest to the moment of writing
    if best is None:
        return result(now, "unknown")
    wrong = [o for o in (off_then, off_now) if o is not None and abs(o) > SLACK]
    return result(best, "corrected" if wrong else "ok")
