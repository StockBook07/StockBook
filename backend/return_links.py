"""QR code on an Item Return List: the supplier scans it and the same list opens on their phone, with no login.

Each printed / exported list keeps a copy of exactly what is on the paper (supplier, date, quantity, item, MRP).
The QR code holds a secret web address of that copy, so it can show nothing else, and later changes to the list
don't change it. The admin switches the QR code on for a list (off at first). A link ends by itself after
KEEP_DAYS, or when the admin presses Stop; the admin can extend it, and can always open the copy in the app."""
import io
import json
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from html import escape
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from reportlab.graphics.barcode.qr import QrCodeWidget

import shops

SCHEMA = """
CREATE TABLE IF NOT EXISTS return_links (
    token TEXT PRIMARY KEY,
    kind TEXT NOT NULL,                  -- pdf / docx / print: what the QR code opens
    supplier TEXT NOT NULL DEFAULT '',
    item_ids TEXT NOT NULL DEFAULT '[]', -- the return items it was made from (to find a list's links)
    copy TEXT NOT NULL DEFAULT '',       -- the list as printed (JSON); kept for the shop after the link ends
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    ends_at TEXT NOT NULL,
    opened_at TEXT,
    stopped_at TEXT
);
-- Return lists whose print / PDF / Word gets a QR code (a list that isn't here: no QR code, no link)
CREATE TABLE IF NOT EXISTS return_qr_lists (
    list_id TEXT PRIMARY KEY
);
"""
KEEP_DAYS = 7
EXTEND_DAYS = (7, 30)
TRIES = "return-list-link"  # wrong addresses count like wrong passwords (so links can't be guessed)
PATH = "/api/list/"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SAFE = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff"}


def migrate(conn: sqlite3.Connection):
    conn.executescript(SCHEMA)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def qr_rows(text: str) -> list:
    """The QR code as rows of True (black) / False."""
    qr = QrCodeWidget(text, barLevel="M").qr
    qr.make()
    n = qr.getModuleCount()
    return [[bool(qr.isDark(y, x)) for x in range(n)] for y in range(n)]


def qr_png(text: str, scale: int = 8, border: int = 2) -> bytes:
    from PIL import Image
    cells = qr_rows(text)
    n = len(cells) + 2 * border
    img = Image.new("1", (n, n), 1)
    for y, line in enumerate(cells):
        for x, dark in enumerate(line):
            if dark:
                img.putpixel((x + border, y + border), 0)
    out = io.BytesIO()
    img.resize((n * scale, n * scale), Image.NEAREST).save(out, "PNG")
    return out.getvalue()


def make(conn: sqlite3.Connection, kind: str, supplier: str, copy: dict, item_ids: list, by: str) -> str:
    """Keeps the copy and returns the link's secret. The same list again on the same day: the same link, while it works."""
    now = _now()
    text = json.dumps(copy, ensure_ascii=False, sort_keys=True)
    have = conn.execute("SELECT token FROM return_links WHERE kind = ? AND copy = ? AND stopped_at IS NULL AND ends_at > ?",
                        (kind, text, now.isoformat())).fetchone()
    if have:
        return have["token"]
    token = shops.tag(secrets.token_urlsafe(18))
    conn.execute("INSERT INTO return_links (token, kind, supplier, item_ids, copy, created_at, created_by, ends_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (token, kind, supplier, json.dumps(item_ids), text, now.isoformat(), by, (now + timedelta(days=KEEP_DAYS)).isoformat()))
    return token


def is_on(conn: sqlite3.Connection, list_id: Optional[str]) -> bool:
    return bool(list_id and conn.execute("SELECT 1 FROM return_qr_lists WHERE list_id = ?", (list_id,)).fetchone())


def shop_of_path(path: str) -> Optional[int]:
    """The link alone says which shop it is, whoever is logged in on the phone that opens it."""
    return (shops.shop_of_tag(path[len(PATH):]) or shops.MAIN) if path.startswith(PATH) else None


def _page(title: str, body: str, status: int = 200) -> Response:
    html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex"><title>{escape(title)}</title>
<style>body{{margin:0;background:#F5FAF9;color:#1A2E2C;font:16px/1.45 system-ui,sans-serif}}main{{max-width:34rem;margin:0 auto;padding:1.5rem 1rem 3rem}}
h1{{font-size:1.35rem;margin:0;overflow-wrap:anywhere}}p{{color:#5B6F6B;margin:.35rem 0 1rem}}
a{{display:block;text-align:center;text-decoration:none;font-weight:600;padding:.85rem;border-radius:.8rem;margin:.6rem 0;color:#fff}}
.pdf{{background:#B23A2E}}.docx{{background:#2B579A}}.xlsx{{background:#1D6F42}}
table{{width:100%;border-collapse:collapse;background:#fff;margin-top:1.2rem;font-size:.92rem}}
th,td{{border:1px solid #D9E6E3;padding:.45rem .55rem;text-align:left;overflow-wrap:anywhere}}th{{background:#EAF3F1}}
td:last-child,th:last-child{{text-align:right;white-space:nowrap}}.day{{background:#F6F6F4;font-weight:600;text-align:left}}</style></head><body><main>{body}</main></body></html>"""
    return Response(html, status_code=status, media_type="text/html; charset=utf-8", headers={
        **SAFE, "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})


def excel(copy: dict, days: list) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    book = Workbook()
    sheet = book.active
    sheet.title = "Return List"
    dated = any(day for day, _ in days)
    out = [["Date noted"] if dated else []]
    out[0] += ["Quantity", "Item Name", "MRP"]
    for day, group in days:
        for r in group:
            out.append(([day] if dated else []) + [r["quantity"], r["medicine_name"], r["mrp"]])
    for y, line in enumerate(out, 1):
        for x, value in enumerate(line, 1):
            c = sheet.cell(y, x)
            if y > 1 and x == len(line):
                try:
                    c.value, c.number_format = float(value), "0.00"
                    continue
                except ValueError:
                    pass
            c.value = value or ""
            if c.data_type == "f":
                c.data_type = "s"  # a name starting with "=" stays text, never a formula
            if y == 1:
                c.font = Font(bold=True)
    for letter, width in zip("ABCD", (18, 14, 44, 12) if dated else (14, 44, 12)):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A2"
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


class LinksOf(BaseModel):
    ids: Optional[List[str]] = None  # nothing: every QR code of the shop


class Extend(BaseModel):
    days: int = KEEP_DAYS


class Switch(BaseModel):
    on: bool


def make_router(d) -> APIRouter:
    """d: what the main server shares (database, users, how a PDF / Word file is made)."""
    r = APIRouter()
    get_db, admin_dep = d["get_db"], d["require_admin"]

    def _for_admin(x) -> dict:
        state = "stopped" if x["stopped_at"] else "on" if x["ends_at"] > _now().isoformat() else "ended"
        return {"id": x["token"], "kind": x["kind"], "supplier": x["supplier"], "state": state, "created_at": x["created_at"], "ends_at": x["ends_at"], "opened_at": x["opened_at"],
                "items": len(json.loads(x["item_ids"]))}

    @r.post("/returns/links")
    def links_of_list(payload: LinksOf, _: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        """The QR codes made from this list (or all of them), also ended ones, newest first."""
        ids = None if payload.ids is None else set(payload.ids)
        return [_for_admin(x) for x in conn.execute(
            "SELECT token, kind, supplier, item_ids, created_at, ends_at, opened_at, stopped_at FROM return_links ORDER BY created_at DESC, rowid DESC")
            if ids is None or ids & set(json.loads(x["item_ids"]))]

    def _found(conn, token: str):
        x = conn.execute("SELECT * FROM return_links WHERE token = ?", (token,)).fetchone()
        if not x:
            raise HTTPException(status_code=404, detail="Not found")
        return x

    @r.get("/returns/qr-lists")
    def lists_with_qr(_: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        return [x["list_id"] for x in conn.execute("SELECT list_id FROM return_qr_lists")]

    @r.put("/returns/qr-lists/{list_id}")
    def switch_qr(list_id: str, payload: Switch, _: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        """QR code on / off for the next print or export of this list. Codes already given out go on until they end."""
        if not payload.on:
            conn.execute("DELETE FROM return_qr_lists WHERE list_id = ?", (list_id,))
        elif not conn.execute("SELECT 1 FROM returns WHERE list_id = ?", (list_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Not found")
        else:
            conn.execute("INSERT OR IGNORE INTO return_qr_lists (list_id) VALUES (?)", (list_id,))
        return {"on": payload.on}

    @r.post("/returns/links/{token}/extend")
    def extend_link(token: str, payload: Extend, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        """More time for a QR code. One that ended or was stopped works again, from now."""
        if payload.days not in EXTEND_DAYS:
            raise HTTPException(status_code=400, detail="Choose 1 week or 1 month")
        x, now = _found(conn, token), _now()
        start = now if x["stopped_at"] else max(now, datetime.fromisoformat(x["ends_at"]))
        conn.execute("UPDATE return_links SET ends_at = ?, stopped_at = NULL WHERE token = ?",
                     ((start + timedelta(days=payload.days)).isoformat(), token))
        d["log_activity"](conn, admin, "Return list QR code: extended", x["supplier"])
        return _for_admin(_found(conn, token))

    @r.get("/returns/links/{token}/{kind}")
    def open_for_shop(token: str, kind: str, _: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        """The shop's own way in: any QR code's list, for as long as the shop likes."""
        if kind not in ("pdf", "docx", "xlsx"):
            raise HTTPException(status_code=404, detail="Not found")
        return _file(json.loads(_found(conn, token)["copy"]), kind)

    @r.delete("/returns/links/{token}")
    def stop_link(token: str, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        x = _found(conn, token)
        if not x["stopped_at"]:
            conn.execute("UPDATE return_links SET stopped_at = ? WHERE token = ?", (_now().isoformat(), token))
            d["log_activity"](conn, admin, "Return list QR code: stopped", x["supplier"])
        return _for_admin(_found(conn, token))

    def _open(conn, token: str, request: Request):
        """(kind, copy), or None when the link has ended or never was."""
        address = d["client_address"](request)
        d["login_check"](address, TRIES)
        x = conn.execute("SELECT * FROM return_links WHERE token = ?", (token[:64],)).fetchone()
        if not x:
            d["login_failed"](address, TRIES)
            return None
        now = _now().isoformat()
        if x["stopped_at"] or x["ends_at"] <= now:
            return None
        conn.execute("UPDATE return_links SET opened_at = ? WHERE token = ?", (now, x["token"]))
        return x["kind"], json.loads(x["copy"])

    def _ended() -> Response:
        return _page("Link ended", "<h1>This link doesn't work any more</h1><p>Ask the shop for a new list.</p>", 404)

    def _file(copy: dict, kind: str) -> Response:  # without the QR code: only the shop's own print / export has it
        args = (copy["title"], copy["subtitle"], copy["items"])
        if kind == "pdf":
            body, media, how = d["pdf"](*args, show_dates=copy["show_dates"]), "application/pdf", "inline"
        elif kind == "docx":
            body, media, how = d["docx"](*args, show_dates=copy["show_dates"]), DOCX, "attachment"
        else:
            body, media, how = excel(copy, d["days"](copy["items"], copy["show_dates"])), XLSX, "attachment"
        return Response(body, media_type=media, headers={**SAFE, "Content-Disposition": f'{how}; filename="{copy["name"]}.{kind}"'})

    @r.get("/list/{token}", include_in_schema=False)
    def open_list(token: str, request: Request, conn: sqlite3.Connection = Depends(get_db)):
        """What the QR code opens: the PDF, the Word file, or (a printed list) a page to choose."""
        found = _open(conn, token, request)
        if not found:
            return _ended()
        kind, copy = found
        if kind != "print":
            return _file(copy, kind)
        lines = ""
        for day, group in d["days"](copy["items"], copy["show_dates"]):
            if day:
                lines += f'<tr><td colspan="3" class="day">{escape(day)}</td></tr>'
            lines += "".join(f'<tr><td>{escape(i["quantity"] or "-")}</td><td>{escape(i["medicine_name"])}</td><td>{escape(i["mrp"] or "-")}</td></tr>'
                             for i in group)
        base = f"{PATH}{escape(token)}"
        return _page(copy["title"], f'<h1>{escape(copy["title"])}</h1><p>{escape(copy["subtitle"])}</p>'
                     f'<a class="pdf" href="{base}/pdf">Open PDF</a><a class="docx" href="{base}/docx">Open Word</a>'
                     f'<a class="xlsx" href="{base}/xlsx">Open Excel</a>'
                     f"<table><tr><th>Quantity</th><th>Item Name</th><th>MRP</th></tr>{lines}</table>")

    @r.get("/list/{token}/{kind}", include_in_schema=False)
    def open_list_as(token: str, kind: str, request: Request, conn: sqlite3.Connection = Depends(get_db)):
        if kind not in ("pdf", "docx", "xlsx"):
            raise HTTPException(status_code=404, detail="Not found")
        found = _open(conn, token, request)
        return _file(found[1], kind) if found else _ended()

    return r
