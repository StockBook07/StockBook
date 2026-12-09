"""Daily content shared with the app: Bhagavad Gita shlokas, health tips, festival greetings.
The words live in frontend/src/lib/dailyContent.json (the app shows them; the server adds a short
shloka line under WhatsApp lists and PDFs)."""
import json
from datetime import date, datetime
from pathlib import Path
from typing import Optional

CONTENT_FILE = Path(__file__).resolve().parent.parent / "frontend" / "src" / "lib" / "dailyContent.json"
_cache: dict = {}


def content() -> dict:
    if "data" not in _cache:
        try:
            _cache["data"] = json.loads(CONTENT_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _cache["data"] = {"shlokas": [], "thoughts": [], "tips": [], "festivals": []}
    return _cache["data"]


def day_number(d: Optional[date] = None) -> int:
    """Same number as the app's dayNumber(): day of the year + year * 366."""
    d = d or datetime.now().date()
    return d.timetuple().tm_yday + d.year * 366


def shloka_for(d: Optional[date] = None) -> Optional[dict]:
    sh = content()["shlokas"]
    return sh[day_number(d) % len(sh)] if sh else None


def shloka_line(d: Optional[date] = None) -> str:
    """One short line for the bottom of messages: 🙏 “meaning” — Bhagavad Gita 2.47"""
    s = shloka_for(d)
    return f"🙏 “{s['en']}” — Bhagavad Gita {s['ref']}" if s else ""


def shloka_line_plain(d: Optional[date] = None) -> str:
    """The same without emoji / curly quotes, for PDFs and Word files (plain fonts)."""
    s = shloka_for(d)
    return f"\"{s['en']}\" — Bhagavad Gita {s['ref']}" if s else ""


QUOTE_STYLES = ("gita", "thoughts", "off")  # Bhagavad Gita / a good thought for everyone / nothing


def thought_for(d: Optional[date] = None) -> Optional[dict]:
    th = content().get("thoughts") or []
    return th[day_number(d) % len(th)] if th else None


def quote_line(style: str = "gita", d: Optional[date] = None, plain: bool = False) -> str:
    """The line under messages and PDFs for the shop's chosen daily quote ('' when it is off)."""
    if style == "off":
        return ""
    if style == "thoughts":
        t = thought_for(d)
        if not t:
            return ""
        return f"\"{t['en']}\"" if plain else f"🌿 “{t['en']}”"
    return shloka_line_plain(d) if plain else shloka_line(d)
