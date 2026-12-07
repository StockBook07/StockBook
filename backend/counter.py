"""Supplier screen: a shop tablet that shows today's shortage list to visiting (local) suppliers,
like the shop's notebook used to.

- The tablet is turned into the supplier screen by the admin (Settings). It then holds only a
  "supplier screen" key: it can show the list and save ticks, nothing else (no other page, no
  delete or edit, no supplier names). Leaving it needs the admin's password.
- Each visiting supplier has a 4-digit PIN (Settings). With it they see the medicines still to
  order today (name, company, quantity required) and tick the ones they can bring.
- A supplier never sees another supplier's ticks or any supplier name. The admin sees the ticks
  on the board ("Can bring: …") and decides whom to order from.
"""
import secrets
import sqlite3
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Optional

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

SCHEMA = """
CREATE TABLE IF NOT EXISTS counter_suppliers (
    supplier_id TEXT PRIMARY KEY,
    pin TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
-- "I can bring this": a visiting supplier's tick on a noted item
CREATE TABLE IF NOT EXISTS log_offers (
    log_id TEXT NOT NULL,
    supplier_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (log_id, supplier_id)
);
CREATE INDEX IF NOT EXISTS idx_log_offers_log ON log_offers(log_id);
"""

WRONG_PIN_LIMIT = 8          # wrong PINs from one place …
WRONG_PIN_WINDOW = 10 * 60   # … within 10 minutes locks the PIN pad for 10 minutes
_wrong = deque(maxlen=2000)
_lock = threading.Lock()


def migrate(conn: sqlite3.Connection):
    conn.executescript(SCHEMA)


def offers_for(conn: sqlite3.Connection, log_ids) -> dict:
    """log_id -> [{id, name}] of visiting suppliers who ticked "I can bring this" (admin only)."""
    out = {}
    ids = [i for i in log_ids if i]
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        for r in conn.execute(
            f"SELECT o.log_id, s.id, s.name FROM log_offers o JOIN suppliers s ON s.id = o.supplier_id "
            f"WHERE o.log_id IN ({','.join('?' * len(chunk))}) ORDER BY o.created_at", chunk):
            out.setdefault(r["log_id"], []).append({"id": r["id"], "name": r["name"]})
    return out


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_pin(conn: sqlite3.Connection) -> str:
    for _ in range(200):
        pin = f"{secrets.randbelow(9000) + 1000}"
        if not conn.execute("SELECT 1 FROM counter_suppliers WHERE pin = ?", (pin,)).fetchone():
            return pin
    raise HTTPException(status_code=400, detail="No free PIN left")


def make_router(d) -> APIRouter:
    """d: what the main server shares (database, users, settings, helpers)."""
    r = APIRouter()
    get_db, admin_dep, log = d["get_db"], d["require_admin"], d["log_activity"]
    secret, algorithm = d["jwt_secret"], d["jwt_algorithm"]
    get_settings, put_settings = d["get_settings"], d["put_settings"]

    def _version(conn) -> int:
        try:
            return int(get_settings(conn, ["counter_version"])["counter_version"] or 0)
        except ValueError:
            return 0

    def counter_dep(request: Request, conn: sqlite3.Connection = Depends(get_db)) -> bool:
        """Only a device the admin turned into the supplier screen (and not locked since)."""
        token = request.headers.get("X-Counter-Token", "")
        try:
            payload = jwt.decode(token, secret, algorithms=[algorithm]) if token else None
        except jwt.InvalidTokenError:
            payload = None
        if not payload or payload.get("type") != "counter":
            raise HTTPException(status_code=401, detail="This device is not the supplier screen")
        if payload.get("cv", 0) != _version(conn):
            raise HTTPException(status_code=401, detail="The supplier screen was switched off. The owner can set it up again in Settings.")
        return True

    def _address(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    def supplier_of(request: Request, conn: sqlite3.Connection) -> dict:
        """The visiting supplier whose PIN was typed (sent with every request)."""
        pin = (request.headers.get("X-Counter-Pin") or "").strip()
        where, now = _address(request), time.time()
        with _lock:
            recent = sum(1 for t, a in _wrong if a == where and now - t < WRONG_PIN_WINDOW)
        if recent >= WRONG_PIN_LIMIT:
            raise HTTPException(status_code=429, detail="Too many wrong PINs. Try again in 10 minutes.")
        s = conn.execute("SELECT s.id, s.name FROM counter_suppliers c JOIN suppliers s ON s.id = c.supplier_id WHERE c.pin = ?",
                         (pin,)).fetchone() if pin.isdigit() and len(pin) == 4 else None
        if not s:
            with _lock:
                _wrong.append((now, where))
            raise HTTPException(status_code=403, detail="Wrong PIN")
        return {"id": s["id"], "name": s["name"]}

    # ----- Admin: who may use the supplier screen, and which devices are one -----
    def _list(conn):
        return [{"supplier_id": x["supplier_id"], "name": x["name"], "pin": x["pin"]} for x in conn.execute(
            "SELECT c.supplier_id, c.pin, s.name FROM counter_suppliers c JOIN suppliers s ON s.id = c.supplier_id "
            "ORDER BY s.name COLLATE NOCASE")]

    @r.get("/counter/setup")
    def counter_setup(_: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        return {"suppliers": _list(conn)}

    class CounterSupplierIn(BaseModel):
        supplier_id: str

    @r.post("/counter/suppliers")
    def add_counter_supplier(payload: CounterSupplierIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        s = conn.execute("SELECT name FROM suppliers WHERE id = ?", (payload.supplier_id,)).fetchone()
        if not s:
            raise HTTPException(status_code=400, detail="Supplier not found")
        if not conn.execute("SELECT 1 FROM counter_suppliers WHERE supplier_id = ?", (payload.supplier_id,)).fetchone():
            conn.execute("INSERT INTO counter_suppliers (supplier_id, pin, created_at) VALUES (?, ?, ?)",
                         (payload.supplier_id, _new_pin(conn), _now()))
            log(conn, admin, "Supplier screen: added a visiting supplier", s["name"])
        return {"suppliers": _list(conn)}

    @r.post("/counter/suppliers/{supplier_id}/new-pin")
    def new_counter_pin(supplier_id: str, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        if not conn.execute("SELECT 1 FROM counter_suppliers WHERE supplier_id = ?", (supplier_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Not found")
        conn.execute("UPDATE counter_suppliers SET pin = ? WHERE supplier_id = ?", (_new_pin(conn), supplier_id))
        log(conn, admin, "Supplier screen: new PIN for a visiting supplier")
        return {"suppliers": _list(conn)}

    @r.delete("/counter/suppliers/{supplier_id}")
    def remove_counter_supplier(supplier_id: str, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        conn.execute("DELETE FROM counter_suppliers WHERE supplier_id = ?", (supplier_id,))
        log(conn, admin, "Supplier screen: removed a visiting supplier")
        return {"suppliers": _list(conn)}

    @r.post("/counter/device")
    def make_counter_device(response: Response, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        """Turn the device asking into the supplier screen. Its admin login is ended here, so the
        tablet holds only the supplier-screen key."""
        token = jwt.encode({"type": "counter", "cv": _version(conn), "n": secrets.token_hex(4)}, secret, algorithm=algorithm)
        response.delete_cookie("access_token", path="/")
        log(conn, admin, "Supplier screen: a device was made the supplier screen")
        return {"token": token}

    @r.post("/counter/lock-all")
    def lock_all_counters(admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db)):
        """Switch off every supplier screen (e.g. the tablet was lost); set one up again in Settings."""
        put_settings(conn, {"counter_version": str(_version(conn) + 1)})
        log(conn, admin, "Supplier screen: switched off on every device")
        return {"ok": True}

    # ----- The supplier screen itself -----
    @r.get("/counter/check")
    def counter_check(_: bool = Depends(counter_dep)):
        return {"ok": True}

    @r.post("/counter/open")
    def counter_open(request: Request, _: bool = Depends(counter_dep), conn: sqlite3.Connection = Depends(get_db)):
        return {"name": supplier_of(request, conn)["name"]}

    @r.get("/counter/items")
    def counter_items(request: Request, _: bool = Depends(counter_dep), conn: sqlite3.Connection = Depends(get_db)):
        """Medicines still to order today: name, company and quantity required, and whether this
        supplier ticked it. Nothing about suppliers or who noted it."""
        sup = supplier_of(request, conn)
        d["carry_forward"](conn)
        mine = {x["log_id"] for x in conn.execute("SELECT log_id FROM log_offers WHERE supplier_id = ?", (sup["id"],))}
        items = [{"id": x["id"], "name": x["medicine_name"], "company": x["company"] or "", "required": x["order_qty"] or "",
                  "mine": x["id"] in mine}
                 for x in conn.execute("SELECT id, medicine_name, company, order_qty FROM logs "
                                       "WHERE date = ? AND ordered_supplier_id IS NULL", (d["today"](),))]
        items.sort(key=lambda x: d["natural_key"](x["name"]))
        return {"name": sup["name"], "items": items}

    class OfferIn(BaseModel):
        log_id: str
        on: bool = True

    @r.put("/counter/offer")
    def counter_offer(payload: OfferIn, request: Request, _: bool = Depends(counter_dep), conn: sqlite3.Connection = Depends(get_db)):
        sup = supplier_of(request, conn)
        log_row = conn.execute("SELECT id FROM logs WHERE id = ? AND date = ?", (payload.log_id, d["today"]())).fetchone()
        if not log_row:
            raise HTTPException(status_code=404, detail="This item is no longer on the list")
        if payload.on:
            conn.execute("INSERT OR IGNORE INTO log_offers (log_id, supplier_id, created_at) VALUES (?, ?, ?)",
                         (payload.log_id, sup["id"], _now()))
        else:
            conn.execute("DELETE FROM log_offers WHERE log_id = ? AND supplier_id = ?", (payload.log_id, sup["id"]))
        return {"ok": True, "mine": payload.on}

    return r
