"""Notebook photo to list: photos of the shop's shortage notebook are read by Google Gemini and come back
as a list (one item per line) that the team checks in the "Paste list" screen before adding.

The admin saves their own Gemini key in Settings; Google bills that account per photo. The key is kept
on the server only and is never sent back to any phone (only its last 4 letters are shown).
"""
import base64
import json
import re
import sqlite3
import urllib.error
import urllib.request
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel

DEFAULT_MODEL = "gemini-flash-latest"
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_PHOTOS = 10            # photos in one go
MAX_PHOTO_BYTES = 12 * 1024 * 1024
KEYS = ["gemini_key", "gemini_model", "notebook_month"]
SECTIONS = {"ethical", "generic", "ayurvedic", "veterinary", "homeopathy", "surgical", "milk"}

PROMPT = """This is a photo of a page from an Indian medical shop's shortage notebook (the list of medicines
that are running low and must be ordered). The writing may be in English, Hindi or both, and may be messy.

Read every item on the page and answer with JSON only, in this shape:
{"items": [{"name": "...", "qty": "...", "company": "...", "section": "...", "unclear": false}]}

Rules:
- name: the medicine or product name in English letters, as written (e.g. "Dolo 650", "Pan 40", "Liv 52 DS").
  Write a Hindi name in English letters. Keep strengths and forms (650, 40, DS, syrup, tab).
- qty: how much is left or needed, as written ("2", "1 strip", "1 bottle"). A line ending in a dash or "nil"
  means nothing is left: write "nil". "LB" means left behind: "1LB" -> "1 left". Empty if nothing is written.
- company: only if written next to the name (often in brackets), else "".
- section: only if the page has a heading like Ethical, Generic, Ayurvedic, Veterinary, Homeopathy, Surgical
  or Milk above the item; use that word in small letters, else "".
- unclear: true if you are not sure you read the name correctly.
- Skip crossed-out lines, dates, page headings, totals and signatures.
- Keep the order of the page. If there are no items, answer {"items": []}."""


class NotebookSettingsIn(BaseModel):
    key: Optional[str] = None
    model: Optional[str] = None
    remove_key: bool = False


class NotReady(Exception):
    pass


def call_gemini(key: str, model: str, data: bytes, mime: str) -> str:
    """Send one photo to Gemini; returns the text it answered. Raises HTTPException with a simple message."""
    body = {
        "contents": [{"parts": [{"text": PROMPT}, {"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}}]}],
        "generationConfig": {"temperature": 0, "response_mime_type": "application/json"},
    }
    req = urllib.request.Request(API.format(model=model), data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            answer = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403):
            detail = ""
            try:
                detail = json.loads(e.read()).get("error", {}).get("message", "")
            except Exception:
                pass
            if "billing" in detail.lower():
                raise HTTPException(status_code=400, detail="Google says billing is not turned on for this Gemini key yet. Turn on billing in Google AI Studio, then try again.")
            raise HTTPException(status_code=400, detail="The Gemini key isn't working. The admin can check it in Settings → Notebook photo to list.")
        if e.code == 404:
            raise HTTPException(status_code=400, detail="Google doesn't know this Gemini model name. Clear the model box in Settings to use the usual one.")
        if e.code == 429:
            raise HTTPException(status_code=429, detail="Google says too many photos right now. Please try again in a minute.")
        raise HTTPException(status_code=502, detail="Google couldn't read the photo just now. Please try again.")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise HTTPException(status_code=502, detail="Couldn't reach Google. Check the internet and try again.")
    try:
        parts = answer["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)
    except (KeyError, IndexError, TypeError):
        raise HTTPException(status_code=502, detail="Google couldn't read this photo. Try a clearer photo, in good light.")


def _clean(v, n=80) -> str:
    return " ".join(str(v or "").replace("\n", " ").split())[:n]


def to_lines(answer: str) -> List[dict]:
    """Gemini's JSON answer -> [{name, qty, company, section, unclear}]."""
    t = (answer or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        data = json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        try:
            data = json.loads(m.group(0)) if m else {}
        except ValueError:
            data = {}
    items = data.get("items") if isinstance(data, dict) else data if isinstance(data, list) else []
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        name = _clean(it.get("name"))
        if not name:
            continue
        sec = _clean(it.get("section"), 20).lower()
        out.append({"name": name, "qty": _clean(it.get("qty"), 30), "company": _clean(it.get("company"), 40),
                    "section": sec if sec in SECTIONS else "", "unclear": bool(it.get("unclear"))})
    return out


def as_text(items: List[dict]) -> str:
    """The list as lines the Paste list screen understands: "Name (Company) - qty", "(?)" when unclear."""
    lines, section = [], ""
    for it in items:
        if it["section"] and it["section"] != section:
            section = it["section"]
            lines.append(section.title() + ":")
        name = it["name"].replace(" - ", " ")
        if it["company"]:
            name += f" ({it['company']})"
        qty = it["qty"]
        if qty.lower() in ("nil", "none", "0"):
            qty = "nil"
        line = f"{name} - {qty}" if qty else name
        if it["unclear"]:
            line += " (?)"
        lines.append(line)
    return "\n".join(lines)


def make_router(d) -> APIRouter:
    r = APIRouter()
    get_db, user_dep, admin_dep, log, get_settings, put_settings = (
        d["get_db"], d["get_current_user"], d["require_admin"], d["log_activity"], d["get_settings"], d["put_settings"])

    def staff_dep(user: dict = Depends(user_dep)) -> dict:
        if user.get("role") not in ("admin", "employee"):
            raise HTTPException(status_code=403, detail="Not allowed")
        return user

    def _state(conn) -> dict:
        s = get_settings(conn, KEYS)
        try:
            month = json.loads(s["notebook_month"] or "{}")
        except ValueError:
            month = {}
        this = datetime.now().strftime("%Y-%m")
        return {"key": s["gemini_key"] or "", "model": s["gemini_model"] or "",
                "month_photos": month.get("photos", 0) if month.get("month") == this else 0, "this_month": this}

    def _public(st: dict) -> dict:
        k = st["key"]
        return {"ready": bool(k), "has_key": bool(k), "key_end": k[-4:] if len(k) >= 8 else "",
                "model": st["model"], "default_model": DEFAULT_MODEL, "month_photos": st["month_photos"]}

    @r.get("/notebook/status")
    def status(_: dict = Depends(staff_dep), conn: sqlite3.Connection = Depends(get_db)):
        return {"ready": bool(_state(conn)["key"])}

    @r.get("/notebook/settings")
    def get_notebook_settings(_: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        return _public(_state(conn))

    @r.put("/notebook/settings")
    def put_notebook_settings(p: NotebookSettingsIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        values = {}
        if p.remove_key:
            values["gemini_key"] = ""
        elif p.key is not None:
            k = p.key.strip()
            if not re.fullmatch(r"[A-Za-z0-9_\-.]{20,200}", k):
                raise HTTPException(status_code=400, detail="This doesn't look like a Gemini key. Copy the whole key from Google AI Studio (it usually starts with AIza).")
            values["gemini_key"] = k
        if p.model is not None:
            m = p.model.strip()
            if m and not re.fullmatch(r"[A-Za-z0-9_\-.]{3,80}", m):
                raise HTTPException(status_code=400, detail="Model name can have only letters, digits, dots and dashes")
            values["gemini_model"] = m
        if values:
            put_settings(conn, values)
            what = "Removed the Gemini key" if p.remove_key else ("Saved the Gemini key" if "gemini_key" in values else "Changed the Gemini model")
            log(conn, admin, what, "Notebook photo to list")
        return _public(_state(conn))

    @r.post("/notebook/read")
    def read_photos(files: List[UploadFile] = File(...), _: dict = Depends(staff_dep), conn: sqlite3.Connection = Depends(get_db)):
        st = _state(conn)
        if not st["key"]:
            raise HTTPException(status_code=400, detail="Photo reading is not set up yet. The admin can turn it on in Settings → Notebook photo to list.")
        if not files:
            raise HTTPException(status_code=400, detail="Choose a photo of the notebook page")
        if len(files) > MAX_PHOTOS:
            raise HTTPException(status_code=400, detail=f"Up to {MAX_PHOTOS} photos at a time, please")
        photos = []
        for f in files:
            data = f.file.read(MAX_PHOTO_BYTES + 1)
            if len(data) > MAX_PHOTO_BYTES:
                raise HTTPException(status_code=400, detail="A photo is too large (more than 12 MB)")
            mime = "image/png" if data[:8].startswith(b"\x89PNG") else "image/webp" if data[8:12] == b"WEBP" else "image/jpeg"
            if not (data[:3] == b"\xff\xd8\xff" or mime != "image/jpeg"):
                raise HTTPException(status_code=400, detail="Please choose a photo (JPG or PNG)")
            photos.append((data, mime))
        items, read = [], 0
        try:
            for data, mime in photos:
                items.extend(to_lines(call_gemini(st["key"], st["model"] or DEFAULT_MODEL, data, mime)))
                read += 1
        finally:
            if read:  # count what Google read (and billed), even if a later photo failed
                put_settings(conn, {"notebook_month": json.dumps({"month": st["this_month"], "photos": st["month_photos"] + read})})
                conn.commit()
        return {"text": as_text(items), "items": len(items), "photos": read}

    return r
