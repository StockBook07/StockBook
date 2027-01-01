"""Notebook photo to list (a paid-plan feature): photos of the shop's shortage notebook come back as a list
(one item per line) that the team checks in the "Paste list" screen before adding.

How it works (only the Stockbook owner sees this):
- The owner's server is the "HQ". Only it holds the Google Gemini key, and only it talks to Google.
- The owner adds each paying shop there with a plan (photos per month) and gets a plan code for the shop.
- A shop's server saves that plan code and sends its photos to the HQ, which checks the plan, reads the photos
  and counts them. Shops never see Google or Gemini, and never pay anyone but the owner.
- The owner's own shop (on the HQ) reads photos directly, with no limit.
"""
import base64
import entry_times
import json
import os
import secrets
import re
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel

import shops

DEFAULT_MODEL = "gemini-flash-latest"
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_PHOTOS = 10            # photos in one go
MAX_PHOTO_BYTES = 12 * 1024 * 1024
KEYS = ["gemini_key", "gemini_model", "notebook_month", "plan_code", "plan_info", "hq_plans", "hq_last_error"]
HQ_URL = os.environ.get("STOCKBOOK_HQ_URL", "https://stockbook07.duckdns.org").rstrip("/")
CODE_TRIES = "plan-code"   # wrong plan codes count like wrong passwords
DEFAULT_PLANS = [{"id": "basic", "name": "Basic", "photos": 300}, {"id": "pro", "name": "Pro", "photos": 1000}]
GENERIC_FAIL = "Photo reading isn't working right now. Please try again in a while."

SCHEMA = """
CREATE TABLE IF NOT EXISTS hq_shops (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    plan TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    month TEXT NOT NULL DEFAULT '',
    used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    last_used TEXT NOT NULL DEFAULT ''
);
"""


def migrate(conn: sqlite3.Connection):
    conn.executescript(SCHEMA)


def new_code() -> str:
    abc = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(abc) for _ in range(10))
    return f"SB-{raw[:5]}-{raw[5:]}"


def hq_call(path: str, payload: dict, timeout: int = 180) -> dict:
    """A shop's server asks the Stockbook HQ (the owner's server). Raises HTTPException with a simple message."""
    req = urllib.request.Request(HQ_URL + "/api" + path, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read()).get("detail") or GENERIC_FAIL
        except Exception:
            detail = GENERIC_FAIL
        raise HTTPException(status_code=e.code if 400 <= e.code < 500 else 502, detail=detail)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise HTTPException(status_code=502, detail="Couldn't connect to Stockbook. Check the internet and try again.")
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
    plan_code: Optional[str] = None
    remove_code: bool = False
    key: Optional[str] = None       # owner (HQ) only
    model: Optional[str] = None
    remove_key: bool = False


class PlanIn(BaseModel):
    id: str = ""
    name: str
    photos: int


class ShopIn(BaseModel):
    name: str
    phone: str = ""
    plan: str


class ShopPatch(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    plan: Optional[str] = None
    active: Optional[bool] = None
    new_code: bool = False


class PhotoIn(BaseModel):
    data: str
    mime: str = "image/jpeg"


class HqReadIn(BaseModel):
    code: str
    photos: List[PhotoIn]


class HqPlanIn(BaseModel):
    code: str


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


def _photo_mime(data: bytes) -> Optional[str]:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8].startswith(b"\x89PNG"):
        return "image/png"
    if data[8:12] == b"WEBP":
        return "image/webp"
    return None


def make_router(d) -> APIRouter:
    r = APIRouter()
    get_db, user_dep, admin_dep, log, get_settings, put_settings = (
        d["get_db"], d["get_current_user"], d["require_admin"], d["log_activity"], d["get_settings"], d["put_settings"])
    client_address, login_check, login_failed = d["client_address"], d["login_check"], d["login_failed"]
    hq_host = urllib.parse.urlsplit(HQ_URL).hostname or ""

    def staff_dep(user: dict = Depends(user_dep)) -> dict:
        if user.get("role") not in ("admin", "employee"):
            raise HTTPException(status_code=403, detail="Not allowed")
        return user

    def _json(v, default):
        try:
            return json.loads(v) if v else default
        except ValueError:
            return default

    def _state(conn) -> dict:
        s = get_settings(conn, KEYS)
        this = entry_times.shop_now().strftime("%Y-%m")
        month = _json(s["notebook_month"], {})
        return {"key": s["gemini_key"] or "", "model": s["gemini_model"] or "", "this_month": this,
                "month_photos": month.get("photos", 0) if month.get("month") == this else 0,
                "plan_code": s["plan_code"] or "", "plan_info": _json(s["plan_info"], {}),
                "plans": _json(s["hq_plans"], None) or DEFAULT_PLANS, "last_error": s["hq_last_error"] or ""}

    def _is_hq(st: dict, request: Request) -> bool:
        host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(":")[0].lower()
        if shops.current() != shops.MAIN:
            return False  # other shops on this server buy a plan from the owner like any other shop
        return bool(st["key"]) or (bool(hq_host) and host == hq_host.lower())

    def _plan(st: dict, pid: str) -> Optional[dict]:
        return next((p for p in st["plans"] if p["id"] == pid), None)

    def _shop_view(st: dict, row) -> dict:
        plan = _plan(st, row["plan"]) or {"name": row["plan"], "photos": 0}
        used = row["used"] if row["month"] == st["this_month"] else 0
        return {"code": row["code"], "name": row["name"], "phone": row["phone"], "plan": row["plan"], "plan_name": plan["name"],
                "photos": plan["photos"], "used": used, "active": bool(row["active"]), "created_at": row["created_at"],
                "last_used": row["last_used"]}

    def _count_own(conn, st: dict, n: int):
        put_settings(conn, {"notebook_month": json.dumps({"month": st["this_month"], "photos": st["month_photos"] + n})})

    def _read_direct(st: dict, photos) -> List[dict]:
        items = []
        for data, mime in photos:
            items.extend(to_lines(call_gemini(st["key"], st["model"] or DEFAULT_MODEL, data, mime)))
        return items

    def _view(conn, st: dict, request: Request) -> dict:
        hq = _is_hq(st, request)
        info = st["plan_info"] if st["plan_code"] else {}
        out = {"is_hq": hq, "has_code": bool(st["plan_code"]), "code_end": st["plan_code"][-5:] if st["plan_code"] else "",
               "plan": info or None, "ready": bool(st["key"]) or bool(st["plan_code"] and info.get("photos", 0) > 0 and info.get("active", True))}
        if hq:
            out["owner"] = {
                "has_key": bool(st["key"]), "key_end": st["key"][-4:] if len(st["key"]) >= 8 else "", "model": st["model"],
                "default_model": DEFAULT_MODEL, "month_photos": st["month_photos"], "plans": st["plans"], "last_error": st["last_error"],
                "shops": [_shop_view(st, x) for x in conn.execute("SELECT * FROM hq_shops ORDER BY created_at DESC")],
            }
        return out

    def _refresh_plan(conn, st: dict) -> dict:
        """Ask the HQ what this shop's plan is (kept so the button shows without asking every time)."""
        info = hq_call("/hq/plan", {"code": st["plan_code"]}, timeout=20)
        put_settings(conn, {"plan_info": json.dumps(info)})
        st["plan_info"] = info
        return info

    # ----- every shop -----
    @r.get("/notebook/status")
    def status(_: dict = Depends(staff_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        st = _state(conn)
        info = st["plan_info"]
        return {"ready": bool(st["key"]) or bool(st["plan_code"] and info.get("photos", 0) > 0 and info.get("active", True))}

    @r.get("/notebook/settings")
    def get_notebook_settings(request: Request, _: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        st = _state(conn)
        if st["plan_code"] and not st["key"]:
            try:
                _refresh_plan(conn, st)
            except HTTPException:
                pass  # offline: show what we knew
        return _view(conn, st, request)

    @r.put("/notebook/settings")
    def put_notebook_settings(p: NotebookSettingsIn, request: Request, admin: dict = Depends(admin_dep),
                              conn: sqlite3.Connection = Depends(get_db, scope="function")):
        st = _state(conn)
        if p.remove_code:
            put_settings(conn, {"plan_code": "", "plan_info": ""})
            log(conn, admin, "Removed the plan code", "Notebook photo to list")
        elif p.plan_code is not None:
            code = p.plan_code.strip().upper()
            if not re.fullmatch(r"SB-[A-Z0-9]{5}-[A-Z0-9]{5}", code):
                raise HTTPException(status_code=400, detail="Type the plan code like SB-AB12C-DE34F")
            info = hq_call("/hq/plan", {"code": code}, timeout=20)
            put_settings(conn, {"plan_code": code, "plan_info": json.dumps(info)})
            log(conn, admin, "Saved the plan code", f"{info.get('plan_name', '')} plan")
        if p.key is not None or p.model is not None or p.remove_key:
            if not _is_hq(st, request):
                raise HTTPException(status_code=403, detail="Not allowed")
            values = {}
            if p.remove_key:
                values["gemini_key"] = ""
            elif p.key is not None:
                k = p.key.strip()
                if not re.fullmatch(r"[A-Za-z0-9_\-.]{20,200}", k):
                    raise HTTPException(status_code=400, detail="This doesn't look like a Gemini key. Copy the whole key from Google AI Studio (it usually starts with AIza).")
                values["gemini_key"], values["hq_last_error"] = k, ""
            if p.model is not None:
                m = p.model.strip()
                if m and not re.fullmatch(r"[A-Za-z0-9_\-.]{3,80}", m):
                    raise HTTPException(status_code=400, detail="Model name can have only letters, digits, dots and dashes")
                values["gemini_model"] = m
            put_settings(conn, values)
            log(conn, admin, "Removed the Gemini key" if p.remove_key else ("Saved the Gemini key" if "gemini_key" in values else "Changed the Gemini model"),
                "Notebook photo to list")
        return _view(conn, _state(conn), request)

    @r.post("/notebook/read")
    def read_photos(files: List[UploadFile] = File(...), _: dict = Depends(staff_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        st = _state(conn)
        if not st["key"] and not st["plan_code"]:
            raise HTTPException(status_code=403, detail="Notebook photo is part of Stockbook's paid plans. Ask Stockbook for a plan code.")
        if not files:
            raise HTTPException(status_code=400, detail="Choose a photo of the notebook page")
        if len(files) > MAX_PHOTOS:
            raise HTTPException(status_code=400, detail=f"Up to {MAX_PHOTOS} photos at a time, please")
        photos = []
        for f in files:
            data = f.file.read(MAX_PHOTO_BYTES + 1)
            if len(data) > MAX_PHOTO_BYTES:
                raise HTTPException(status_code=400, detail="A photo is too large (more than 12 MB)")
            mime = _photo_mime(data)
            if not mime:
                raise HTTPException(status_code=400, detail="Please choose a photo (JPG or PNG)")
            photos.append((data, mime))
        if st["key"]:  # the owner's own shop: read here, no limit
            items, read = [], 0
            try:
                for data, mime in photos:
                    items.extend(_read_direct(st, [(data, mime)]))
                    read += 1
            finally:
                if read:
                    _count_own(conn, st, read)
                    conn.commit()
            return {"text": as_text(items), "items": len(items), "photos": read}
        res = hq_call("/hq/read", {"code": st["plan_code"],
                                   "photos": [{"data": base64.b64encode(x).decode(), "mime": m} for x, m in photos]})
        info = dict(st["plan_info"], used=res.get("used", 0), photos=res.get("limit", st["plan_info"].get("photos", 0)))
        put_settings(conn, {"plan_info": json.dumps(info)})
        return {"text": res.get("text", ""), "items": res.get("items", 0), "photos": res.get("photos", 0)}

    # ----- the Stockbook HQ (owner's server): asked by shops with their plan code -----
    def _shop_by_code(conn, code: str, request: Request):
        address = client_address(request)
        login_check(address, CODE_TRIES)
        row = conn.execute("SELECT * FROM hq_shops WHERE code = ?", ((code or "").strip().upper()[:20],)).fetchone()
        if not row:
            login_failed(address, CODE_TRIES)
            raise HTTPException(status_code=404, detail="This plan code isn't right. Check it, or ask Stockbook for your code.")
        return row

    @r.post("/hq/plan")
    def hq_plan(p: HqPlanIn, request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
        st = _state(conn)
        v = _shop_view(st, _shop_by_code(conn, p.code, request))
        return {"shop": v["name"], "plan_name": v["plan_name"], "photos": v["photos"], "used": v["used"], "active": v["active"]}

    @r.post("/hq/read")
    def hq_read(p: HqReadIn, request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
        st = _state(conn)
        row = _shop_by_code(conn, p.code, request)
        v = _shop_view(st, row)
        if not v["active"]:
            raise HTTPException(status_code=403, detail="Your Stockbook plan is paused. Please contact Stockbook.")
        if v["photos"] <= 0:
            raise HTTPException(status_code=403, detail="Notebook photo is not part of your plan. Ask Stockbook to move you to a paid plan.")
        if not st["key"]:
            raise HTTPException(status_code=503, detail=GENERIC_FAIL)
        if not p.photos or len(p.photos) > MAX_PHOTOS:
            raise HTTPException(status_code=400, detail=f"Send 1 to {MAX_PHOTOS} photos at a time")
        left = v["photos"] - v["used"]
        if len(p.photos) > left:
            raise HTTPException(status_code=403, detail=(f"This month's {v['photos']} photos are used up. Ask Stockbook to move you to a bigger plan."
                                                         if left <= 0 else f"Only {left} photo{'' if left == 1 else 's'} left in this month's plan."))
        photos = []
        for ph in p.photos:
            try:
                data = base64.b64decode(ph.data, validate=True)
            except Exception:
                raise HTTPException(status_code=400, detail="Please choose a photo (JPG or PNG)")
            mime = _photo_mime(data)
            if not mime or len(data) > MAX_PHOTO_BYTES:
                raise HTTPException(status_code=400, detail="Please choose a photo (JPG or PNG)")
            photos.append((data, mime))
        items, read, failed = [], 0, None
        try:
            for one in photos:
                items.extend(_read_direct(st, [one]))
                read += 1
        except HTTPException as e:
            failed = e
        if read:
            now = entry_times.shop_now().isoformat(timespec="minutes")
            conn.execute("UPDATE hq_shops SET used = ?, month = ?, last_used = ? WHERE code = ?",
                         (v["used"] + read, st["this_month"], now, row["code"]))
            conn.commit()
        if failed is not None:
            if failed.status_code == 400:  # a problem with the owner's key: tell the owner, not the shop
                put_settings(conn, {"hq_last_error": f"{entry_times.shop_now():%d %b %H:%M}: {failed.detail}"})
                conn.commit()
                raise HTTPException(status_code=503, detail=GENERIC_FAIL)
            raise failed
        return {"text": as_text(items), "items": len(items), "photos": read, "used": v["used"] + read, "limit": v["photos"]}

    # ----- owner tools on the HQ -----
    def _owner(request: Request, conn) -> dict:
        st = _state(conn)
        if not _is_hq(st, request):
            raise HTTPException(status_code=403, detail="Not allowed")
        return st

    @r.put("/hq/plans")
    def put_plans(plans: List[PlanIn], request: Request, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        _owner(request, conn)
        out, seen = [], set()
        for p in plans[:10]:
            name = _clean(p.name, 30)
            if not name:
                continue
            pid = re.sub(r"[^a-z0-9]+", "-", (p.id or name).lower()).strip("-")[:20] or "plan"
            if pid in seen:
                raise HTTPException(status_code=400, detail="Two plans have the same name")
            if not (0 <= p.photos <= 100000):
                raise HTTPException(status_code=400, detail="Photos a month must be between 0 and 100000")
            seen.add(pid)
            out.append({"id": pid, "name": name, "photos": int(p.photos)})
        if not out:
            raise HTTPException(status_code=400, detail="Keep at least one plan")
        put_settings(conn, {"hq_plans": json.dumps(out)})
        log(conn, admin, "Changed the plans", ", ".join(f"{p['name']} {p['photos']}" for p in out))
        return _view(conn, _state(conn), request)

    @r.post("/hq/shops")
    def add_shop(p: ShopIn, request: Request, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        st = _owner(request, conn)
        name = _clean(p.name, 60)
        if not name:
            raise HTTPException(status_code=400, detail="Type the shop's name")
        if not _plan(st, p.plan):
            raise HTTPException(status_code=400, detail="Choose a plan")
        code = new_code()
        conn.execute("INSERT INTO hq_shops (code, name, phone, plan, created_at) VALUES (?, ?, ?, ?, ?)",
                     (code, name, _clean(p.phone, 20), p.plan, entry_times.shop_now().isoformat(timespec="minutes")))
        log(conn, admin, "Added a shop to a plan", f"{name}: {_plan(st, p.plan)['name']}")
        return {"code": code, **_view(conn, _state(conn), request)}

    @r.patch("/hq/shops/{code}")
    def edit_shop(code: str, p: ShopPatch, request: Request, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        st = _owner(request, conn)
        row = conn.execute("SELECT * FROM hq_shops WHERE code = ?", (code,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Shop not found")
        if p.plan is not None and not _plan(st, p.plan):
            raise HTTPException(status_code=400, detail="Choose a plan")
        name = _clean(p.name, 60) if p.name is not None else row["name"]
        conn.execute("UPDATE hq_shops SET name = ?, phone = ?, plan = ?, active = ? WHERE code = ?",
                     (name or row["name"], _clean(p.phone, 20) if p.phone is not None else row["phone"], p.plan or row["plan"],
                      int(p.active) if p.active is not None else row["active"], code))
        new = code
        if p.new_code:
            new = new_code()
            conn.execute("UPDATE hq_shops SET code = ? WHERE code = ?", (new, code))
        log(conn, admin, "Changed a shop's plan", name or row["name"])
        return {"code": new, **_view(conn, _state(conn), request)}

    @r.delete("/hq/shops/{code}")
    def delete_shop(code: str, request: Request, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        _owner(request, conn)
        row = conn.execute("SELECT name FROM hq_shops WHERE code = ?", (code,)).fetchone()
        if row:
            conn.execute("DELETE FROM hq_shops WHERE code = ?", (code,))
            log(conn, admin, "Removed a shop from the plans", row["name"])
        return _view(conn, _state(conn), request)

    return r
