"""The form of a medicine (TAB, SYRUP, CREAM...) kept apart from its name.

medicines.name stays the full name, exactly as Tally or the person wrote it: everything that recognises a medicine
(Tally, imports, barcodes, deleted names, orders) goes by it. What people see is medicines.title and medicines.form:
"ROSUVAS-10MG (10TAB)" -> title "ROSUVAS-10MG", form "TAB", packing "10". Both are NULL while nobody has split it.

The app splits names by the same rules (frontend/src/lib/medForm.js); backend/tests/med_form_cases.json holds both to it."""
import functools
import json
import re
from pathlib import Path
from typing import NamedTuple, Optional

FORMS = json.loads((Path(__file__).parent / "med_forms.json").read_text(encoding="utf-8"))
_OF = {w: form for form, words in FORMS.items() for w in words}
_WORDS = "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in sorted(_OF, key=len, reverse=True))
# A form word alone: not part of a longer word ("GELUSIL", "TABLOID"). A number may touch it ("500TAB").
_FORM = re.compile(rf"(?<![A-Z])({_WORDS})(?![A-Z0-9])\.?", re.I | re.A)
# Nothing but a packing after the form: "TAB 15'S", "TAB 1X15", "SYP 100ML", "CREAM (30 GM)"
_AFTER = re.compile(r"[\s\-]*\(?\s*(?:(\d+)\s*'?\s*S|\d+\s*[X*]\s*(\d+)|(\d+(?:\.\d+)?\s*(?:ML|GMS?|G)))\.?\s*\)?\s*", re.I | re.A)
# "(10TAB)", "(10 TABS.)", "(1X10 TAB)", "(60ML SYP)": only a packing and the form
_BRACKET = re.compile(rf"\(\s*(?:(?:\d+\s*[X*]\s*)?(\d+(?:\.\d+)?\s*(?:ML|GMS?|G)?)\s*)?[.\-]?\s*(?<![A-Z])({_WORDS})\.?\s*\)", re.I | re.A)


class Split(NamedTuple):
    title: str
    form: str   # "" = none found
    pack: str
    sure: bool  # False: a form word is there, but it may belong to the name


def one_form(text: Optional[str]) -> str:
    """What was typed in the Form box, the way the shop writes it: "tablet" -> "TAB", "gummies" -> "GUMMIES"."""
    t = " ".join((text or "").upper().split()).strip(".")[:20].strip()
    return _OF.get(t, t)


def compose(title: str, form: str) -> str:
    return f"{title} {form}".strip() if form else title


def _pack(s: Optional[str]) -> str:
    return re.sub(r"\s+", "", s or "").upper()


def _tidy(s: str) -> str:
    return re.sub(r"[\s\-,/]+$", "", re.sub(r"^[\s\-,/.]+", "", " ".join(re.sub(r"\(\s*\)", " ", s).split()).replace("( ", "(").replace(" )", ")")))


@functools.lru_cache(maxsize=40_000)  # every phone asks for the whole list again after a change
def split(name: Optional[str]) -> Split:
    name = " ".join((name or "").split())
    found = list(_FORM.finditer(name))
    if not found:
        return Split(name, "", "", True)
    no = Split(name, "", "", False)
    forms = {_OF[" ".join(m[1].upper().split())] for m in found}
    if len(forms) > 1 or len(found) > 1:
        return no
    m, form, pack = found[0], forms.pop(), ""
    b = _BRACKET.search(name)
    if b:
        start, end = b.span()
        pack = _pack(b[1])
        if pack.isdigit() and int(pack) > 100:
            return no  # "(500 TAB)": a strength or a packing?
        inside = True
    else:
        start, end = m.span()
        open_, close = name.rfind("(", 0, start), name.find(")", end)
        inside = open_ >= 0 and close >= 0 and name.find(")", open_, start) < 0
    after = None if pack else _AFTER.fullmatch(name, end)
    if after:
        pack, end = _pack(after[1] or after[2] or after[3]), len(name)
    elif not inside and name[end:].strip(" .-,") and name[:start].strip(" .-,("):
        return no  # in the middle: "METAPRO TAB 50"
    title = _tidy(name[:start] + " " + name[end:])
    if len(re.findall(r"[^\W\d_]", title)) < 2:
        return no  # nothing that is a name is left: "GEL", "TAB 10"
    return Split(title, form, pack, True)


# ---------- In the database ----------
_READY: set = set()  # shop files known to have a place for it: asked at every search, so not read from the disk each time


def ready(conn) -> bool:
    """A database that could not be updated (see migrations.py) has no place for it yet."""
    file = getattr(conn, "file", None)
    if file in _READY:
        return True
    found = conn.execute("SELECT 1 FROM pragma_table_info('medicines') WHERE name = 'form'").fetchone() is not None
    if found and file and not conn.in_transaction:
        _READY.add(file)
    return found


def split_new(conn, medicine_id: str, again: bool = False):
    """A medicine just added (Tally, challan, import, by hand) gets its form at once. Called before its own packing
    is saved, so that one wins. Where the form is not sure, it waits in the list an admin looks at.
    again: it got another name, so what was split before no longer counts."""
    if not ready(conn):
        return
    m = conn.execute("SELECT name, pack, title FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
    if not m or (m["title"] is not None and not again):
        return
    s = split(m["name"])
    conn.execute("UPDATE medicines SET title = ?, form = ?, pack = ? WHERE id = ?",
                 (s.title if s.sure else None, s.form if s.sure else None, m["pack"] or s.pack, medicine_id))


def parts(name: str, title: Optional[str], form: Optional[str], pack: Optional[str]) -> tuple:
    """(title, form, packing that came out of the name) to show for a medicine of the list."""
    if title is None:
        return name, "", ""
    own = split(name).pack
    return title, form or "", (pack or own) if own else ""


def form_text(form: str, pack: str) -> str:
    """TAB + 10 -> "TAB 10's"; SYRUP + 100ML -> "SYRUP 100ML"."""
    return " ".join(x for x in (form, f"{pack}'s" if pack.isdigit() else pack) if x)


def _key(s: Optional[str]) -> str:
    return "".join(c for c in (s or "").lower() if c.isalnum())


def show(conn, rows: list, name: str = "medicine_name") -> list:
    """Adds med_title and med_form to rows that go on paper or into a message. An entry of a medicine that is not
    split yet keeps its full name; a name that is not in the list is split by the rules."""
    out, known = [dict(r) for r in rows], {}
    if out and ready(conn):
        wanted = sorted({_key(r.get(name)) for r in out} - {""})
        for i in range(0, len(wanted), 500):
            part = wanted[i:i + 500]
            for m in conn.execute(f"SELECT name, title, form, pack FROM medicines WHERE sbkey(name) IN ({','.join('?' * len(part))})", part):
                known.setdefault(_key(m["name"]), m)
    for r in out:
        full = r.get(name) or ""
        m = known.get(_key(full))
        if m:
            title, form, pack = parts(full, m["title"], m["form"], m["pack"])
        else:
            title, form, pack, _ = split(full)
        r["med_title"], r["med_form"] = title, form_text(form, pack)
    return out


def as_text(r: dict) -> str:
    return f"{r['med_title']} {r['med_form']}".strip()
