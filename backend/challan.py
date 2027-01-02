"""Medicines from a challan or bill photo.

The photo is read on the phone itself (frontend/src/lib/challan/): it never comes here and goes to nobody else.
The admin checks the list, and only what they approved is sent to /medicines/challan and saved, all or nothing,
as one Activity that can be undone.
"""
import json
import med_form
import money
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

MAX_ITEMS = 200


class LookIn(BaseModel):
    supplier: str = Field("", max_length=200)
    other_names: List[str] = Field(default_factory=list, max_length=20)  # other lines at the top of the paper
    names: List[str] = Field(default_factory=list, max_length=MAX_ITEMS)
    companies: List[str] = Field(default_factory=list, max_length=MAX_ITEMS)


class ItemIn(BaseModel):
    medicine_id: Optional[str] = None  # already in the list: this one; None = a new medicine
    name: str = Field("", max_length=120)
    company: str = Field("", max_length=80)
    printed_company: str = Field("", max_length=80)  # as the paper has it: known next time
    pack: str = Field("", max_length=40)
    mrp: str = Field("", max_length=20)
    replace: bool = False       # the one in the list becomes this one: name, company, packing, MRP and default supplier
    make_default: bool = False  # the challan's supplier becomes its default supplier


class SaveIn(BaseModel):
    supplier_id: Optional[str] = None
    supplier_name: str = Field("", max_length=120)  # a supplier who is not in the list yet
    printed_name: str = Field("", max_length=120)   # the admin said this name on the paper is supplier_id: known next time
    items: List[ItemIn] = Field(max_length=MAX_ITEMS)


def _letters(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


class Companies:
    """Bills print companies cut short ("SUN PH", "NOVARTI"). Finds the whole name among the shop's own companies:
    filled in where there is no real doubt, else a few to choose from."""

    def __init__(self, conn: sqlite3.Connection, learned: dict):
        spell, self.brands = {}, {}
        for r in conn.execute("SELECT name, company FROM medicines WHERE company != ''"):
            c, k = " ".join(r["company"].split()), _letters(r["company"])
            if not k:
                continue
            spell.setdefault(k, {}).setdefault(c, 0)
            spell[k][c] += 1
            self.brands.setdefault(self._brand(r["name"]), {}).setdefault(k, 0)
            self.brands[self._brand(r["name"])][k] += 1
        self.name = {k: max(v, key=v.get) for k, v in spell.items()}  # one company, whatever its capitals and spaces
        self.uses = {k: sum(v.values()) for k, v in spell.items()}
        self.learned = learned

    @staticmethod
    def _brand(name: str) -> str:
        w = re.findall(r"[a-z]+", (name or "").lower())
        return w[0] if w and len(w[0]) >= 4 else ""

    def _fits(self, s: str, words: List[str], k: str) -> int:
        """0 = not at all; 1 = the name begins so; 2 = so but for one letter at the start; 3 = its first letters, or nearly so."""
        full = re.findall(r"[a-z0-9]+", self.name[k].lower())
        if k.startswith(s) or (len(words) > 1 and len(words) <= len(full) and all(f.startswith(w) for w, f in zip(words, full))):
            return 1
        if len(s) >= 4 and (k[1:].startswith(s) or (len(s) >= 5 and k.startswith(s[1:]))):
            return 2
        if len(s) >= 3 and "".join(f[0] for f in full).startswith(s):
            return 3
        if len(s) >= 5 and SequenceMatcher(None, s, k[:len(s)], autojunk=False).ratio() >= 0.8:
            return 3
        return 0

    def guess(self, printed: str, medicine: str = ""):
        """-> (company to fill in, others to choose from)"""
        as_printed = " ".join((printed or "").split())
        s, brand = _letters(as_printed), self.brands.get(self._brand(medicine), {}) if self._brand(medicine) else {}
        if not s:  # not printed or not read: who makes the other medicines of this name?
            return "", [self.name[k] for k in sorted(brand, key=brand.get, reverse=True)[:3]]
        words = re.findall(r"[a-z0-9]+", as_printed.lower())
        fits = {k: f for k in self.name if (f := self._fits(s, words, k))} if len(s) >= 2 else {}
        # Who makes this very medicine comes before the admin's last choice: "AB" is Abbott on one line, Abbvie on the next
        known = _letters(self.learned.get(s, ""))
        if known in self.name and len([k for k in brand if k in fits and k != s]) != 1:
            return self.name[known], []
        order = sorted(fits, key=lambda k: (k not in brand, fits[k], -self.uses[k]))
        options = [self.name[k] for k in order if k != s][:4]
        if not order:
            return as_printed, []
        best = None
        same_brand = [k for k in order if k in brand and k != s]
        longer = [k for k in order if fits[k] < 3 and k != s]
        # "AB" left as it is on an earlier challan is not a company by itself: still asked
        left = s in self.name and len(s) <= 3 and bool(longer) and max(map(self.uses.get, longer)) >= 5 * self.uses[s]
        if s in self.name and not left:  # also a company by itself, unless that is only an earlier cut-short one
            if not (longer and self.uses[longer[0]] >= 10 * self.uses[s] and len(s) >= 4):
                return self.name[s], []
            best = longer[0]
        elif len(same_brand) == 1:
            best = same_brand[0]
        elif longer and len(s) >= 3 and not left:
            top = min(fits[k] for k in longer)
            rank = sorted((k for k in longer if fits[k] == top), key=self.uses.get, reverse=True)
            if len(rank) == 1 or (len(s) >= 4 and self.uses[rank[0]] >= 5 * self.uses[rank[1]]):
                best = rank[0]
        return (self.name[best], [o for o in options if o != self.name[best]]) if best else (as_printed, options)


# Words that many suppliers share: they say nothing about which one it is
COMMON = set("""medical medicals medico medicos medicose medicine medicines pharma pharmacy pharmaceutical pharmaceuticals agency agencies
trader traders trading distributor distributors enterprise enterprises store stores surgical surgicals drug drugs house company co and sons
bros brothers pvt private ltd limited m s ms the new""".split())


def near_suppliers(name: str, known: List[dict]) -> List[dict]:
    """Suppliers whose own name is nearly the printed one ("SACHDEV MEDICOS" ~ "Sachdeva Medical Agency").
    Two real suppliers can be this close, so these are only asked about, never chosen."""
    def own(name):
        words = re.findall(r"[a-z0-9]+", name.lower())
        return [w for w in words if w not in COMMON] or words

    a, found = own(name), []
    if len("".join(a)) < 4:
        return []
    for s in known:
        b = own(s["name"])
        short, long_ = sorted((a, b), key=len)
        score = SequenceMatcher(None, "".join(a), "".join(b), autojunk=False).ratio()
        if len("".join(short)) >= 4 and set(short) <= set(long_):
            score = max(score, 0.9)
        if score >= 0.8:
            found.append((-score, s["name"], s["id"]))
    return [{"id": i, "name": n} for _, n, i in sorted(found)[:3]]


def _plain(mrp: str) -> str:
    """"₹1,250.50" -> "1250.50"; "" when missing or unclear (the same rule as everywhere: money.py)."""
    p = money.typed_price(mrp)
    return "" if p is None else f"{p:f}"


def make_router(d) -> APIRouter:
    r = APIRouter()
    get_db, admin_dep, log, new_id = d["get_db"], d["require_admin"], d["log_activity"], d["new_id"]

    def _learned(conn) -> dict:
        """{letters of a company as printed: the company the admin gave it}"""
        r = conn.execute("SELECT value FROM settings WHERE key = 'challan_companies'").fetchone()
        try:
            return json.loads(r["value"]) if r and r["value"] else {}
        except ValueError:
            return {}

    def _learn(conn, items: List[ItemIn]):
        """What the admin made of a printed company, if it was the same on every line of the challan."""
        seen = {}
        for it in items:
            k = _letters(it.printed_company)
            if len(k) >= 2 and it.company.strip():
                seen.setdefault(k, set()).add(d["clean_company"](it.company))
        new = {k: c for k, v in seen.items() if len(v) == 1 for c in v if _letters(c) != k}
        old = _learned(conn)
        if any(old.get(k) != c for k, c in new.items()):
            for k in new:
                old.pop(k, None)
            d["put_settings"](conn, {"challan_companies": json.dumps(dict(list({**old, **new}.items())[-1000:]))})

    def _view(conn, mid: str) -> dict:
        m = conn.execute(
            "SELECT m.id, m.name, m.company, m.pack, m.mrp, m.default_supplier_id, COALESCE(s.name, '') AS default_supplier_name "
            "FROM medicines m LEFT JOIN suppliers s ON s.id = m.default_supplier_id WHERE m.id = ?", (mid,)).fetchone()
        return dict(m) if m else {}

    def _replace(conn, m, name: str, it: ItemIn, admin: dict):
        """The old medicine becomes the one on the challan. It stays the same record, so its history, barcodes and
        entries stay with it. The old name goes to Recently deleted: Tally won't add it again."""
        other = d["same_medicine"](conn, name)
        if other and other["id"] != m["id"]:
            raise HTTPException(status_code=409, detail=f"{name} is already in the list as another medicine, so it can't replace {m['name']}")
        if d["search_key"](name) != d["search_key"](m["name"]):
            links = [dict(x) for x in conn.execute("SELECT * FROM medicine_suppliers WHERE medicine_id = ?", (m["id"],))]
            conn.execute("INSERT OR REPLACE INTO deleted_medicines (id, name_key, name, batch, deleted_at, deleted_by, data) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (m["id"], d["name_key"](m["name"]), m["name"], secrets.token_urlsafe(12), datetime.now(timezone.utc).isoformat(),
                          admin.get("name", ""), json.dumps({"medicine": dict(m), "links": links})))
            conn.execute("DELETE FROM deleted_medicines WHERE name_key = ?", (d["name_key"](name),))  # wanted again
        conn.execute("UPDATE medicines SET name = ?, company = ? WHERE id = ?",
                     (name, d["clean_company"](it.company) if it.company.strip() else m["company"], m["id"]))
        if name != m["name"]:
            med_form.split_new(conn, m["id"], again=True)

    def _make_default(conn, m, sid: str):
        """The old default supplier stays under "Also available from"; items on today's board follow."""
        before = d["medicine_links"](conn, m["id"])
        d["link_supplier"](conn, m["id"], m["default_supplier_id"])
        conn.execute("UPDATE medicines SET default_supplier_id = ?, default_manual = 1 WHERE id = ?", (sid, m["id"]))
        d["link_supplier"](conn, m["id"], sid)
        d["board_follows"](conn, m["id"], m["default_supplier_id"], before)

    @r.post("/medicines/challan/look")
    def look(p: LookIn, _: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """For each name read: the same medicine in the list, or ones that are nearly the same. Changes nothing."""
        printed = [n.strip()[:200] for n in (p.supplier, *p.other_names) if n.strip()]
        known_sup = [dict(s) for s in conn.execute("SELECT id, name FROM suppliers")]
        sid, near_sup, read = None, [], p.supplier.strip()
        for n in printed:
            sid = d["find_supplier"](conn, n)
            if sid:
                read = n
                break
        for n in [] if sid else printed:  # the biggest line first: a town's name further down is not the supplier
            near_sup = near_suppliers(n, known_sup)
            if near_sup:
                read = n
                break
        by_loose = {}
        for m in conn.execute("SELECT id, name FROM medicines"):
            by_loose.setdefault(d["loose_key"](m["name"]), []).append(m["id"])
        out = []
        for raw in p.names:
            name = d["clean_name"](raw)
            same = d["same_medicine"](conn, name)
            if same:
                out.append({"match": _view(conn, same["id"]), "near": [], "twin": False})
                continue
            loose = d["loose_key"](name)
            twins = by_loose.get(loose, []) if loose else []
            ids = twins or sorted((f := d["fuzzy"](conn, name)), key=f.get)
            out.append({"match": None, "near": [_view(conn, i) for i in ids[:3]], "twin": bool(twins)})
        known = Companies(conn, _learned(conn))
        guesses = [known.guess(c, p.names[i] if i < len(p.names) else "") for i, c in enumerate(p.companies)]
        return {"supplier_id": sid, "supplier_near": near_sup, "supplier_read": read, "items": out, "companies": [g[0] for g in guesses],
                "company_options": [g[1] for g in guesses]}

    @r.post("/medicines/challan")
    def save(p: SaveIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Saves what the admin approved. New medicines are added; one already in the list keeps its name, and gets
        the new MRP (the old one stays in its MRP history), and its packing and company only where they were empty,
        unless the admin chose to replace it."""
        items = [(it, d["clean_name"](it.name)) for it in p.items]
        if not items:
            raise HTTPException(status_code=400, detail="Tick at least one medicine")
        for it, name in items:
            if not it.medicine_id and not name:
                raise HTTPException(status_code=400, detail="A medicine has no name")
            if it.mrp.strip() and not re.fullmatch(r"\d{1,6}(\.\d{1,2})?", _plain(it.mrp)):
                raise HTTPException(status_code=400, detail=f"The MRP of {name or 'a medicine'} is not a number")
        sid = p.supplier_id or None
        if sid and not conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (sid,)).fetchone():
            raise HTTPException(status_code=400, detail="This supplier is no longer in the list. Choose another one.")
        if not sid and p.supplier_name.strip():
            sid = d["find_supplier"](conn, p.supplier_name) or d["make_supplier"](conn, p.supplier_name)
        if p.supplier_id and p.printed_name.strip() and not d["find_supplier"](conn, p.printed_name):
            d["remember_name"](conn, p.printed_name.strip(), sid)
        old_ids = [it.medicine_id for it in p.items if it.replace and it.medicine_id]
        if len(set(old_ids)) != len(old_ids):
            raise HTTPException(status_code=400, detail="Two lines replace the same medicine. Keep only one of them.")
        added = prices = known = replaced = defaults = 0
        for it, name in items:
            mrp = _plain(it.mrp)
            if it.medicine_id:
                m = conn.execute("SELECT * FROM medicines WHERE id = ?", (it.medicine_id,)).fetchone()
                if not m:
                    raise HTTPException(status_code=409, detail=f"{name or 'A medicine'} was deleted meanwhile. Read the photo again.")
            else:
                m = d["same_medicine"](conn, name)  # twice on the challan, or added meanwhile: never twice in the list
                m = conn.execute("SELECT * FROM medicines WHERE id = ?", (m["id"],)).fetchone() if m else None
            if m:
                mid, known = m["id"], known + 1
                swap = bool(it.replace and it.medicine_id)
                if swap:
                    if not name:
                        raise HTTPException(status_code=400, detail="A medicine has no name")
                    _replace(conn, m, name, it, admin)
                    replaced += 1
                elif it.company.strip() and not m["company"]:
                    conn.execute("UPDATE medicines SET company = ? WHERE id = ?", (d["clean_company"](it.company), mid))
                if sid and (swap or it.make_default) and m["default_supplier_id"] != sid:
                    _make_default(conn, m, sid)
                    defaults += 1
                elif sid and not m["default_supplier_id"]:
                    conn.execute("UPDATE medicines SET default_supplier_id = ? WHERE id = ?", (sid, mid))
                before = m["mrp"] or ""
                d["remember_price"](conn, mid, mrp, it.pack if swap or not m["pack"] else "", admin, "Challan photo")
                prices += (conn.execute("SELECT mrp FROM medicines WHERE id = ?", (mid,)).fetchone()["mrp"] or "") != before
            else:
                mid, added = new_id(), added + 1
                conn.execute("DELETE FROM deleted_medicines WHERE name_key = ?", (d["name_key"](name),))  # wanted again
                conn.execute("INSERT INTO medicines (id, name, company, default_supplier_id, default_manual) VALUES (?, ?, ?, ?, ?)",
                             (mid, name, d["clean_company"](it.company), sid, 1 if sid else 0))
                med_form.split_new(conn, mid)
                d["remember_price"](conn, mid, mrp, it.pack, admin, "Challan photo")
            d["link_supplier"](conn, mid, sid)
        _learn(conn, p.items)
        who = conn.execute("SELECT name FROM suppliers WHERE id = ?", (sid,)).fetchone()["name"] if sid else "no supplier"
        aid = log(conn, admin, "Added medicines from a challan", f"{who}: {added} new, {prices} MRP changed, {known} already in the list"
                  + (f", {replaced} replaced" if replaced else "") + (f", {defaults} default supplier changed" if defaults else ""))
        return {"added": added, "mrp_changed": prices, "already": known, "replaced": replaced, "defaults": defaults, "quick_undo": d["quick_undo"](aid, admin)}

    return r
