"""When was an entry really written? (Prompt 4, Batch 4.2)

An entry written without internet can arrive hours or days later, and a phone's clock can be wrong. The phone sends:
  noted_at     its clock when the entry was written
  sent_at      its clock when this request was sent
  seen_server, seen_phone   the server's time, and the phone's own clock, the last time they talked before that
The difference between the two clocks shows how wrong the phone is; the last contact shows the earliest moment the
entry can have been written.

time_check says how far that time can be trusted:
  verified    the phone's clock was right both before the entry was written and when it was sent
  corrected   the phone's clock was wrong; how wrong is known, and noted_at has the right time
  uncertain   the clock could not be checked, or it was changed in between: noted_at is the best guess (the time
              it arrived, when the phone's time can't be true)
  arrival     the app sent no time: noted_at is when the server got it
What the phone's clock said is always kept word for word in noted_at_phone and sent_at_phone.

This file is also where "today" comes from: the shop's day is India's, whatever the server's own clock is set to.
"""
from datetime import datetime, timedelta, timezone
from typing import NamedTuple, Optional

SLACK = timedelta(minutes=2)    # smaller differences are normal (slow internet, clocks a little apart)
OLDEST = timedelta(days=90)     # without any earlier contact to compare with, older than this isn't believed


# India has had one time zone and no summer time since 1945, so this needs no time zone files (Windows has none)
SHOP_ZONE = timezone(timedelta(hours=5, minutes=30), "Asia/Kolkata")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def shop_now() -> datetime:
    """The date and time on the shop's wall clock (without a time zone, like datetime.now())."""
    return utc_now().astimezone(SHOP_ZONE).replace(tzinfo=None)


class Times(NamedTuple):
    noted_at: str
    noted_at_phone: Optional[str]
    noted_day: str
    time_check: str
    sent_at_phone: Optional[str]


def parse(text) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(text or "").strip()[:40].replace("Z", "+00:00"))
        return d.astimezone(timezone.utc) if d.tzinfo else None  # without a time zone it says nothing
    except (ValueError, OverflowError):
        return None


def shop_day(d: datetime) -> str:
    return d.astimezone(SHOP_ZONE).strftime("%Y-%m-%d")


def _raw(text) -> Optional[str]:
    return str(text).strip()[:40] if text else None


def work_out(now: datetime, noted_at=None, sent_at=None, seen_server=None, seen_phone=None) -> Times:
    noted, sent, seen_s, seen_p = parse(noted_at), parse(sent_at), parse(seen_server), parse(seen_phone)

    def result(d: datetime, check: str) -> Times:
        d = min(d, now)
        return Times(d.isoformat(), _raw(noted_at), shop_day(d), check, _raw(sent_at))

    if noted is None:
        return result(now, "uncertain" if _raw(noted_at) else "arrival")
    if seen_s and seen_s > now + SLACK:
        seen_s = seen_p = None  # not a time this server gave
    earliest = (seen_s - SLACK) if seen_s else now - OLDEST

    def moment(off: Optional[timedelta]) -> Optional[datetime]:
        """When it was written, if the phone's clock was wrong by this much. None when that can't be."""
        if off is None:
            return None
        try:
            d = noted if abs(off) <= SLACK else noted - off
        except OverflowError:
            return None
        return d if earliest <= d <= now + SLACK else None

    before = (seen_p - seen_s) if seen_s and seen_p else None  # how wrong the clock was at the last contact before
    after = (sent - now) if sent else None                     # and when the entry was sent
    by_before, by_after = moment(before), moment(after)
    best = by_before or by_after  # the difference nearest to the moment of writing
    if best is None:
        return result(now, "uncertain")
    if before is None or after is None:
        return result(best, "uncertain")
    if abs(before - after) > SLACK and by_before and by_after:
        return result(best, "uncertain")  # changed in between, before or after writing: both can be true
    used = before if by_before else after
    return result(best, "verified" if abs(used) <= SLACK else "corrected")
