"""Medicine Database > Medicine forms: the list of names with their form taken out, looked at before anything changes,
then done in one go with a backup, and a way back at any time. The full names never change (see med_form.py)."""
import re
import sqlite3
from collections import Counter
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import med_form

# Every medicine split by the button, so exactly those can be put back
TABLE = ("CREATE TABLE IF NOT EXISTS form_moved (medicine_id TEXT PRIMARY KEY, title TEXT NOT NULL, form TEXT NOT NULL, "
         "pack TEXT NOT NULL DEFAULT '')")
_LAST = re.compile(r"([A-Za-z]{3,})[.)\s]*$")


class MoveIn(BaseModel):
    skip: List[str] = Field(default_factory=list, max_length=5000)  # unticked ones: they stay as they are


class OneIn(BaseModel):
    title: str = Field(max_length=200)
    form: str = Field("", max_length=40)


def make_router(d) -> APIRouter:
    r = APIRouter()
    get_db, admin_dep, log = d["get_db"], d["require_admin"], d["log_activity"]

    def _ready(conn):
        if not med_form.ready(conn):
            raise HTTPException(status_code=503, detail="Stockbook's database is waiting for an update. Please try again later.")

    def _waiting(conn):
        for m in conn.execute("SELECT id, name, company, pack FROM medicines WHERE title IS NULL ORDER BY name COLLATE NOCASE"):
            yield m, med_form.split(m["name"])

    @r.get("/medicines/forms/used")
    def used(_: dict = Depends(d["get_current_user"]), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """The forms this shop's medicines have, the most used first."""
        if not med_form.ready(conn):
            return []
        return [x[0] for x in conn.execute("SELECT form FROM medicines WHERE form != '' GROUP BY form ORDER BY COUNT(*) DESC, form LIMIT 100")]

    @r.get("/medicines/forms/preview")
    def preview(kind: str = "sure", form: str = "", q: str = "", offset: int = 0, limit: int = 200,
                _: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """What would change. Changes nothing."""
        _ready(conn)
        forms, last, unsure, none, found = Counter(), Counter(), 0, 0, []
        want = d["search_key"](q)
        for m, s in _waiting(conn):
            if not s.sure:
                unsure += 1
            elif s.form:
                forms[s.form] += 1
            else:
                none += 1
                w = _LAST.search(m["name"])
                if w:
                    last[w[1].upper()] += 1
            mine = "unsure" if not s.sure else "sure" if s.form else "none"
            if mine == kind and (not form or s.form == form) and want in d["search_key"](m["name"]):
                found.append({"id": m["id"], "name": m["name"], "company": m["company"] or "", "title": s.title, "form": s.form, "pack": s.pack})
        offset, limit = max(0, offset), max(1, min(limit, 500))
        return {"sure": sum(forms.values()), "unsure": unsure, "none": none, "forms": forms.most_common(),
                "words": [w for w in last.most_common(40) if w[1] > 1], "total": len(found), "items": found[offset:offset + limit],
                "moved": conn.execute("SELECT COUNT(*) FROM form_moved").fetchone()[0]}

    @r.post("/medicines/forms/move")
    def move(p: MoveIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        _ready(conn)
        try:
            done = d["backup"]()
        except Exception as e:
            raise HTTPException(status_code=500, detail="The backup could not be made, so nothing was changed.") from e
        if not (done or {}).get("file"):
            raise HTTPException(status_code=500, detail="The backup could not be made, so nothing was changed.")
        skip, n = set(p.skip), 0
        for m, s in list(_waiting(conn)):
            if not s.sure or m["id"] in skip:
                continue
            pack = s.pack if not m["pack"] else ""
            conn.execute("UPDATE medicines SET title = ?, form = ?, pack = ? WHERE id = ?", (s.title, s.form, m["pack"] or s.pack, m["id"]))
            conn.execute("INSERT OR REPLACE INTO form_moved (medicine_id, title, form, pack) VALUES (?, ?, ?, ?)", (m["id"], s.title, s.form, pack))
            n += 1 if s.form else 0
        log(conn, admin, "Forms moved out of medicine names", f"{n} medicines")
        return {"moved": n}

    @r.post("/medicines/forms/back")
    def back(admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Names as they were. A medicine somebody changed since keeps that change."""
        _ready(conn)
        conn.execute("UPDATE medicines SET pack = '' WHERE id IN (SELECT f.medicine_id FROM form_moved f WHERE f.medicine_id = medicines.id "
                     "AND f.pack != '' AND f.pack = medicines.pack AND f.title = medicines.title AND f.form = medicines.form)")
        n = conn.execute("UPDATE medicines SET title = NULL, form = NULL WHERE id IN (SELECT f.medicine_id FROM form_moved f "
                         "WHERE f.medicine_id = medicines.id AND f.title = medicines.title AND f.form = medicines.form)").rowcount
        conn.execute("DELETE FROM form_moved")
        log(conn, admin, "Forms put back into medicine names", f"{n} medicines")
        return {"back": n}

    @r.put("/medicines/{medicine_id}/form")
    def set_form(medicine_id: str, p: OneIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """The admin says what is the name and what is the form. The full name (Tally's) stays."""
        _ready(conn)
        title = d["clean_name"](p.title)
        m = conn.execute("SELECT name FROM medicines WHERE id = ?", (medicine_id,)).fetchone()
        if not m:
            raise HTTPException(status_code=404, detail="Not found")
        if not title:
            raise HTTPException(status_code=400, detail="Name required")
        form = med_form.one_form(p.form)
        conn.execute("UPDATE medicines SET title = ?, form = ? WHERE id = ?", (title, form, medicine_id))
        log(conn, admin, "Changed medicine form", f"{m['name']} → {title}" + (f" · {form}" if form else ""))
        return {"ok": True, "title": title, "form": form}

    return r
