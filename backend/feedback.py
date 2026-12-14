"""Feedback from shops to the owner of Stockbook (seen in Stockbook Master).

Anyone logged in to a shop can send a review ("what I like"), an idea, or a problem. It is kept in
accounts.db (shared by all shops). Master reads them, marks them done, and can put a review (when the
sender allowed it) on the public /features page and the brochure PDF.
"""
from datetime import datetime, timezone
from typing import Optional

import shops

SCHEMA = """
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL,
    shop_name TEXT NOT NULL DEFAULT '',
    user_name TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'review',   -- review / idea / problem
    name TEXT NOT NULL DEFAULT '',          -- name to show with a review
    city TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    public INTEGER NOT NULL DEFAULT 0,      -- 1 = the sender allows it on the Stockbook page
    status TEXT NOT NULL DEFAULT 'new',     -- new / done / shown (put on the page)
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_feedback_shop ON feedback(shop_id, created_at);
"""

KINDS = ("review", "idea", "problem")
STATUSES = ("new", "done", "shown")
PER_SHOP_PER_DAY = 10


def configure():
    with shops.accounts() as conn:
        conn.executescript(SCHEMA)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean(value: str, size: int) -> str:
    return " ".join((value or "").split())[:size]


def sent_today(shop_id: int) -> int:
    day = datetime.now(timezone.utc).date().isoformat()
    with shops.accounts() as conn:
        return conn.execute("SELECT COUNT(*) FROM feedback WHERE shop_id = ? AND created_at >= ?",
                            (int(shop_id), day)).fetchone()[0]


def add(shop_id: int, shop_name: str, user_name: str, kind: str, text: str,
        name: str = "", city: str = "", public: bool = False) -> dict:
    kind = kind if kind in KINDS else "review"
    row = {
        "shop_id": int(shop_id), "shop_name": _clean(shop_name, 80), "user_name": _clean(user_name, 60),
        "kind": kind, "name": _clean(name, 60), "city": _clean(city, 40),
        "text": (text or "").strip()[:800], "public": 1 if (public and kind == "review") else 0,
        "status": "new", "created_at": _now(),
    }
    with shops.accounts() as conn:
        cur = conn.execute(
            "INSERT INTO feedback (shop_id, shop_name, user_name, kind, name, city, text, public, status, created_at) "
            "VALUES (:shop_id, :shop_name, :user_name, :kind, :name, :city, :text, :public, :status, :created_at)", row)
        row["id"] = cur.lastrowid
    return row


def list_all(limit: int = 300) -> list:
    with shops.accounts() as conn:
        rows = conn.execute("SELECT * FROM feedback ORDER BY (status = 'new') DESC, id DESC LIMIT ?", (limit,)).fetchall()
    return [{**dict(r), "public": bool(r["public"])} for r in rows]


def count_new() -> int:
    with shops.accounts() as conn:
        return conn.execute("SELECT COUNT(*) FROM feedback WHERE status = 'new'").fetchone()[0]


def get(fid: int) -> Optional[dict]:
    with shops.accounts() as conn:
        r = conn.execute("SELECT * FROM feedback WHERE id = ?", (int(fid),)).fetchone()
    return dict(r) if r else None


def set_status(fid: int, status: str) -> bool:
    if status not in STATUSES:
        return False
    with shops.accounts() as conn:
        return conn.execute("UPDATE feedback SET status = ? WHERE id = ?", (status, int(fid))).rowcount > 0


def remove(fid: int) -> bool:
    with shops.accounts() as conn:
        return conn.execute("DELETE FROM feedback WHERE id = ?", (int(fid),)).rowcount > 0


def forget_shop(shop_id: int):
    with shops.accounts() as conn:
        conn.execute("DELETE FROM feedback WHERE shop_id = ?", (int(shop_id),))
