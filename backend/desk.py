"""Desk: a third kind of login (besides Admin and Employee) for the shop phone that visiting
(local) suppliers look at, instead of the shop's notebook.

- The admin makes a "Desk" account in Team accounts and logs in with it on the shop phone.
- When a supplier comes, the shop opens that supplier's page and presses Lock. The supplier then
  sees only today's medicines still to order (name, company, quantity required) and ticks what
  they can bring. Unlocking needs the Desk account's password (or the phone's own lock, in the app).
- A Desk login can use nothing else in Stockbook (the server refuses every other request), and a
  supplier never sees another supplier's ticks. The admin sees the ticks on the board ("Can bring").
- The admin keeps a short list of visiting suppliers (Settings) so they are one tap away on the Desk.
"""
import med_form
import secrets
import shops
import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

SCHEMA = """
CREATE TABLE IF NOT EXISTS desk_suppliers (
    supplier_id TEXT PRIMARY KEY,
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
DROP TABLE IF EXISTS counter_suppliers;
-- Supplier link: a secret web address for one supplier. They open it on their own phone (no login)
-- and tick what they can bring, like on the Desk. A new link makes the old one stop working.
CREATE TABLE IF NOT EXISTS supplier_links (
    token TEXT PRIMARY KEY,
    supplier_id TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    opened_at TEXT
);
"""

# A Desk login may only call these (everything else is refused in get_current_user)
DESK_PATHS = ("/api/desk/", "/api/auth/")
LINK_TRIES = "supplier-link"  # wrong link addresses count like wrong passwords (so links can't be guessed)


def migrate(conn: sqlite3.Connection):
    conn.executescript(SCHEMA)


def desk_allowed(path: str) -> bool:
    return path.startswith(DESK_PATHS)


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


def make_router(d) -> APIRouter:
    """d: what the main server shares (database, users, helpers)."""
    r = APIRouter()
    get_db, user_dep, admin_dep, log = d["get_db"], d["get_current_user"], d["require_admin"], d["log_activity"]

    def desk_dep(user: dict = Depends(user_dep)) -> dict:
        """The Desk login (an admin may also open it, e.g. to try it)."""
        if user.get("role") not in ("desk", "admin"):
            raise HTTPException(status_code=403, detail="Only for the Desk login")
        return user

    def _visiting(conn):
        return [{"id": x["id"], "name": x["name"]} for x in conn.execute(
            "SELECT s.id, s.name FROM desk_suppliers v JOIN suppliers s ON s.id = v.supplier_id ORDER BY s.name COLLATE NOCASE")]

    def _supplier(conn, supplier_id: str) -> dict:
        s = conn.execute("SELECT id, name FROM suppliers WHERE id = ?", (supplier_id or "",)).fetchone()
        if not s:
            raise HTTPException(status_code=404, detail="Supplier not found")
        return {"id": s["id"], "name": s["name"]}

    # ----- Admin: the visiting suppliers shown first on the Desk -----
    @r.get("/desk/setup")
    def desk_setup(_: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        return {"suppliers": _visiting(conn)}

    class VisitingIn(BaseModel):
        supplier_id: str

    @r.post("/desk/visiting")
    def add_visiting(payload: VisitingIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        s = _supplier(conn, payload.supplier_id)
        if not conn.execute("SELECT 1 FROM desk_suppliers WHERE supplier_id = ?", (s["id"],)).fetchone():
            conn.execute("INSERT INTO desk_suppliers (supplier_id, created_at) VALUES (?, ?)", (s["id"], _now()))
            log(conn, admin, "Desk: added a visiting supplier", s["name"])
        return {"suppliers": _visiting(conn)}

    @r.delete("/desk/visiting/{supplier_id}")
    def remove_visiting(supplier_id: str, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        conn.execute("DELETE FROM desk_suppliers WHERE supplier_id = ?", (supplier_id,))
        log(conn, admin, "Desk: removed a visiting supplier")
        return {"suppliers": _visiting(conn)}

    # ----- The Desk itself -----
    @r.get("/desk/suppliers")
    def desk_suppliers(_: dict = Depends(desk_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Visiting suppliers first; every supplier for the search box."""
        everyone = [{"id": x["id"], "name": x["name"]} for x in conn.execute("SELECT id, name FROM suppliers ORDER BY name COLLATE NOCASE")]
        return {"visiting": _visiting(conn), "all": everyone}

    @r.get("/desk/items")
    def desk_items(supplier_id: str, _: dict = Depends(desk_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Medicines still to order today: name, company and quantity required, and whether this
        supplier ticked it. Nothing about other suppliers or who noted it."""
        sup = _supplier(conn, supplier_id)
        d["carry_forward"](conn)
        mine = {x["log_id"] for x in conn.execute("SELECT log_id FROM log_offers WHERE supplier_id = ?", (sup["id"],))}
        items = [{"id": x["id"], "name": x["med_title"], "form": x["med_form"], "company": x["company"] or "", "required": x["order_qty"] or "",
                  "mine": x["id"] in mine}
                 for x in med_form.show(conn, conn.execute("SELECT id, medicine_name, company, order_qty FROM logs "
                                       "WHERE date = ? AND ordered_supplier_id IS NULL", (d["today"](),)).fetchall())]
        items.sort(key=lambda x: d["natural_key"](x["name"]))
        return {"name": sup["name"], "items": items}

    class OfferIn(BaseModel):
        supplier_id: str
        log_id: str
        on: bool = True

    @r.put("/desk/offer")
    def desk_offer(payload: OfferIn, _: dict = Depends(desk_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        sup = _supplier(conn, payload.supplier_id)
        if not conn.execute("SELECT 1 FROM logs WHERE id = ? AND date = ?", (payload.log_id, d["today"]())).fetchone():
            raise HTTPException(status_code=404, detail="This item is no longer on the list")
        if payload.on:
            conn.execute("INSERT OR IGNORE INTO log_offers (log_id, supplier_id, created_at) VALUES (?, ?, ?)",
                         (payload.log_id, sup["id"], _now()))
        else:
            conn.execute("DELETE FROM log_offers WHERE log_id = ? AND supplier_id = ?", (payload.log_id, sup["id"]))
        return {"ok": True, "mine": payload.on}

    class UnlockIn(BaseModel):
        password: str

    @r.post("/desk/unlock")
    def desk_unlock(payload: UnlockIn, request: Request, user: dict = Depends(desk_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Unlock the Desk screen: the password of the account logged in on it (wrong tries count
        like wrong logins, so it can't be guessed)."""
        address = d["client_address"](request)
        d["login_check"](address, user["username"])
        found = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not found or not d["verify_password"](payload.password, found["password_hash"]):
            d["login_failed"](address, user["username"])
            raise HTTPException(status_code=403, detail="Wrong password")
        d["login_ok"](address, user["username"])
        return {"ok": True}

    # ----- Supplier link: the supplier ticks on their own phone, no login -----
    def _link_info(conn, sid: str) -> dict:
        x = conn.execute("SELECT token, created_at, opened_at FROM supplier_links WHERE supplier_id = ?", (sid,)).fetchone()
        return dict(x) if x else {"token": None, "created_at": None, "opened_at": None}

    @r.get("/supplier-links/{supplier_id}")
    def get_link(supplier_id: str, _: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        _supplier(conn, supplier_id)
        return _link_info(conn, supplier_id)

    class LinkIn(BaseModel):
        renew: bool = False

    @r.post("/supplier-links/{supplier_id}")
    def make_link(supplier_id: str, payload: LinkIn, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """Makes the supplier's link (or a new one: the old address then stops working)."""
        s = _supplier(conn, supplier_id)
        have = _link_info(conn, s["id"])
        if have["token"] and not payload.renew:
            return have
        conn.execute("DELETE FROM supplier_links WHERE supplier_id = ?", (s["id"],))
        conn.execute("INSERT INTO supplier_links (token, supplier_id, created_at, created_by) VALUES (?, ?, ?, ?)",
                     (shops.tag(secrets.token_urlsafe(18)), s["id"], _now(), admin["name"]))
        log(conn, admin, "Supplier link: new link" if have["token"] else "Supplier link: made a link", s["name"])
        return _link_info(conn, s["id"])

    @r.delete("/supplier-links/{supplier_id}")
    def stop_link(supplier_id: str, admin: dict = Depends(admin_dep), conn: sqlite3.Connection = Depends(get_db, scope="function")):
        s = _supplier(conn, supplier_id)
        if conn.execute("DELETE FROM supplier_links WHERE supplier_id = ?", (s["id"],)).rowcount:
            log(conn, admin, "Supplier link: turned off", s["name"])
        return _link_info(conn, s["id"])

    def _by_token(conn, token: str, request: Request) -> dict:
        address = d["client_address"](request)
        d["login_check"](address, LINK_TRIES)
        x = conn.execute("SELECT s.id, s.name FROM supplier_links k JOIN suppliers s ON s.id = k.supplier_id WHERE k.token = ?",
                         ((token or "")[:64],)).fetchone()
        if not x:
            d["login_failed"](address, LINK_TRIES)
            raise HTTPException(status_code=404, detail="This link doesn't work any more. Ask the shop for a new one.")
        return {"id": x["id"], "name": x["name"]}

    @r.get("/link/{token}")
    def link_items(token: str, request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
        """What the shop still needs today (name, company, quantity), this supplier's own list first.
        Nothing about prices, other suppliers or who noted it."""
        sup = _by_token(conn, token, request)
        d["carry_forward"](conn)
        conn.execute("UPDATE supplier_links SET opened_at = ? WHERE supplier_id = ?", (_now(), sup["id"]))
        mine = {x["log_id"] for x in conn.execute("SELECT log_id FROM log_offers WHERE supplier_id = ?", (sup["id"],))}
        listed = {x["log_id"] for x in conn.execute("SELECT log_id FROM log_suppliers WHERE supplier_id = ?", (sup["id"],))}
        items = [{"id": x["id"], "name": x["med_title"], "form": x["med_form"], "company": x["company"] or "", "required": x["order_qty"] or "",
                  "mine": x["id"] in mine, "your_list": x["id"] in listed}
                 for x in med_form.show(conn, conn.execute("SELECT id, medicine_name, company, order_qty FROM logs "
                                       "WHERE date = ? AND ordered_supplier_id IS NULL", (d["today"](),)).fetchall())]
        items.sort(key=lambda x: (not x["your_list"], d["natural_key"](x["name"])))
        return {"shop": d["shop_name"](conn), "supplier": sup["name"], "date": d["today"](), "items": items}

    class LinkOfferIn(BaseModel):
        log_id: str
        on: bool = True

    @r.put("/link/{token}/offer")
    def link_offer(token: str, payload: LinkOfferIn, request: Request, conn: sqlite3.Connection = Depends(get_db, scope="function")):
        sup = _by_token(conn, token, request)
        if not conn.execute("SELECT 1 FROM logs WHERE id = ? AND date = ? AND ordered_supplier_id IS NULL",
                            (payload.log_id, d["today"]())).fetchone():
            raise HTTPException(status_code=404, detail="The shop doesn't need this item any more")
        if payload.on:
            conn.execute("INSERT OR IGNORE INTO log_offers (log_id, supplier_id, created_at) VALUES (?, ?, ?)",
                         (payload.log_id, sup["id"], _now()))
        else:
            conn.execute("DELETE FROM log_offers WHERE log_id = ? AND supplier_id = ?", (payload.log_id, sup["id"]))
        return {"ok": True, "mine": payload.on}

    return r
