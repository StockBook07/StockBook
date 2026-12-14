"""Packing, MRP and manufacturer of medicines from Tally's stock items, safely.

How values move:
- Every sync stores what Tally says about each stock item in `tally_items` (one row per Tally company and item).
  Nothing in `medicines` changes because of that, except:
- Normal sync (mode 1) keeps **Tally-managed** values fresh: a medicine Tally itself created, or a field whose
  current value is the one Tally gave last time (`tally_<field>`). A value typed in Stockbook differs from
  `tally_<field>`, so it is a manual override and is never touched by a normal sync.
- Filling the other ~16,000 medicines is a **bulk run**: preview first (old value, new value, source, action), the
  admin can leave rows out, then apply (after a checked backup), in batches, resumable; and roll back field by field.
  Modes: fill = only empty fields; refresh = empty + Tally-managed fields, differences shown as conflicts;
  full = every selected field, admin only, typed confirmation.
- A medicine is matched to a Tally item by the Tally item's GUID once linked, else by exactly one medicine with the
  same letters and digits. Two or more candidates -> a review item, never a guess.
- Invalid, future-dated or per-tablet MRPs are never applied; a missing Tally value never blanks a Stockbook value.
- Batch MRPs (purchase bills) are separate (`purchase_lines`) and are never changed here.
"""
import csv
import io
import json
import re
import threading
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

FIELDS = ("mrp", "pack", "company")
MODES = ("fill", "refresh", "full")
COMPANY_FROM = ("auto", "field", "group", "category", "mapping", "off")
BATCH = 400
PAUSE = 0.05
STALE_MINUTES = 3  # an "applying" run whose worker stopped (server restart) can be continued after this

# Groups / categories that describe a kind of medicine, not who makes it
GENERIC_GROUP = re.compile(
    r"tab|cap|syr|syp|inj|oint|drop|cream|gel|powder|lotion|liquid|medicine|general|ethical|generic|otc|surgical|"
    r"cosmetic|fmcg|misc|other|sundr|item|goods|stock|primary|product|homeo|ayur|unani|vet|baby|food|diet|"
    r"suppl|device|consum|antibio|vitamin|antacid|analges|pain|cough|cold|diabet|cardiac|derma|ortho|gyn|"
    r"ent\b|eye|ear|nasal|spray|sachet|vial|ampoule|bottle|strip|schedule|h1\b|narcotic|^[a-z]$", re.I)

_deps: dict = {}
_locks: dict = {}


def setup(**deps):
    """search_key, clean_pack, clean_mrp, clean_company, log_activity, now (iso), new_settings_get/put."""
    _deps.update(deps)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


SCHEMA = """
CREATE TABLE IF NOT EXISTS tally_items (
    company TEXT NOT NULL DEFAULT '',
    ikey TEXT NOT NULL,                 -- 'g:<GUID>' or 'n:<letters and digits of the name>'
    guid TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    name_key TEXT NOT NULL,
    grp TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    pack TEXT NOT NULL DEFAULT '',
    pack_src TEXT NOT NULL DEFAULT '',
    mrp TEXT NOT NULL DEFAULT '',
    mrp_from TEXT NOT NULL DEFAULT '',
    mrp_unit TEXT NOT NULL DEFAULT '',
    mrp_issue TEXT NOT NULL DEFAULT '',
    mrp_raw TEXT NOT NULL DEFAULT '',
    maker TEXT NOT NULL DEFAULT '',
    custom TEXT NOT NULL DEFAULT '{}',  -- the shop's own Tally fields (UDF), small
    seen_at TEXT NOT NULL,
    PRIMARY KEY (company, ikey)
);
CREATE INDEX IF NOT EXISTS idx_tally_items_key ON tally_items(name_key);
CREATE TABLE IF NOT EXISTS tally_item_map (
    company TEXT NOT NULL DEFAULT '',
    guid TEXT NOT NULL,
    medicine_id TEXT NOT NULL,
    tally_name TEXT NOT NULL DEFAULT '',
    linked_at TEXT NOT NULL,
    how TEXT NOT NULL DEFAULT '',       -- 'name' (one medicine with the same name) / 'admin'
    PRIMARY KEY (company, guid)
);
CREATE INDEX IF NOT EXISTS idx_tally_map_med ON tally_item_map(medicine_id);
CREATE TABLE IF NOT EXISTS tally_review (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,                 -- 'ambiguous' / 'renamed'
    company TEXT NOT NULL DEFAULT '',
    ikey TEXT NOT NULL,
    tally_name TEXT NOT NULL,
    medicine_id TEXT,
    detail TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    resolved_at TEXT,
    resolved_by TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tally_review_open ON tally_review(kind, company, ikey) WHERE status = 'open';
CREATE TABLE IF NOT EXISTS tally_company_map (
    kind TEXT NOT NULL,                 -- 'group' / 'category'
    value TEXT NOT NULL,
    company TEXT NOT NULL DEFAULT '',   -- '' = not a manufacturer
    PRIMARY KEY (kind, value)
);
CREATE TABLE IF NOT EXISTS tally_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mode TEXT NOT NULL,
    fields TEXT NOT NULL,
    status TEXT NOT NULL,               -- preview / applying / applied / rolled_back / cancelled
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    counts TEXT NOT NULL DEFAULT '{}',
    applied_at TEXT,
    applied_by TEXT NOT NULL DEFAULT '',
    backup TEXT NOT NULL DEFAULT '',
    progress TEXT NOT NULL DEFAULT '',
    heartbeat TEXT,
    rolled_back_at TEXT,
    result TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS tally_run_rows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    medicine_id TEXT,
    med_name TEXT NOT NULL DEFAULT '',
    tally_name TEXT NOT NULL DEFAULT '',
    field TEXT NOT NULL,
    old TEXT NOT NULL DEFAULT '',
    new TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,               -- update / conflict / keep / invalid / ambiguous
    note TEXT NOT NULL DEFAULT '',
    excluded INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT '',     -- '' waiting, applied, changed (skipped: edited after preview), error, rolled_back, kept
    old_tally TEXT NOT NULL DEFAULT '',
    old_src TEXT NOT NULL DEFAULT '',
    mrp_hist_id INTEGER,
    error TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_tally_run_rows ON tally_run_rows(run_id, action);
"""


def migrate(conn):
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(medicines)")}
    if "from_tally" not in cols:  # 1 = this medicine was created by a Tally sync (its details are Tally's to fill)
        conn.execute("ALTER TABLE medicines ADD COLUMN from_tally INTEGER NOT NULL DEFAULT 0")
    for f in FIELDS:  # where the current value came from, when Tally gave it (tally-field, tally-units, group, ...)
        if f"{f}_src" not in cols:
            conn.execute(f"ALTER TABLE medicines ADD COLUMN {f}_src TEXT NOT NULL DEFAULT ''")
        if f"tally_{f}" not in cols:
            conn.execute(f"ALTER TABLE medicines ADD COLUMN tally_{f} TEXT NOT NULL DEFAULT ''")


# ---------- settings ----------
DEFAULTS = {"tally_company_from": "auto", "tally_pack_field": "", "tally_maker_field": "", "tally_last_details": ""}


def settings(conn) -> dict:
    found = {r[0]: r[1] for r in conn.execute(
        f"SELECT key, value FROM settings WHERE key IN ({','.join('?' * len(DEFAULTS))})", list(DEFAULTS))}
    out = {k: found.get(k, v) for k, v in DEFAULTS.items()}
    if out["tally_company_from"] not in COMPANY_FROM:
        out["tally_company_from"] = "auto"
    return out


def put_settings(conn, values: dict):
    for k, v in values.items():
        conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                     (k, "" if v is None else str(v)))


# ---------- what Tally says ----------
def _not_maker_names(conn) -> set:
    """Names that are never a manufacturer: suppliers (distributors) and the shop's Tally companies."""
    out = {r[0].strip().lower() for r in conn.execute("SELECT name FROM suppliers")}
    for r in conn.execute("SELECT value FROM settings WHERE key IN ('tally_company', 'shop_name')"):
        out |= {c.strip().lower() for c in re.split(r"[;\n]", r[0] or "") if c.strip()}
    try:
        for r in conn.execute("SELECT DISTINCT company FROM tally_items WHERE company != ''"):
            out.add(r[0].strip().lower())
    except Exception:
        pass
    return out


def maker_names(conn) -> dict:
    """{'group': {value: company}, 'category': {...}} from the admin's manufacturer mapping ('' = not one)."""
    out = {"group": {}, "category": {}}
    for r in conn.execute("SELECT kind, value, company FROM tally_company_map"):
        out.setdefault(r[0], {})[r[1]] = r[2]
    return out


def company_of(row: dict, mode: str, mapping: dict, blocked: set, maker_field: str = "") -> tuple:
    """(company, source) for one Tally item under the chosen mode; ("", "") when not verified."""
    clean = _deps["clean_company"]
    if mode == "off":
        return "", ""
    custom = row.get("custom") or {}
    if isinstance(custom, str):
        try:
            custom = json.loads(custom or "{}")
        except ValueError:
            custom = {}
    cands = []
    if mode in ("auto", "field"):
        if maker_field and custom.get(maker_field.upper()):
            cands.append((custom[maker_field.upper()], "tally-custom"))
        if row.get("maker"):
            cands.append((row["maker"], "tally-field"))
    if mode in ("auto", "mapping", "group", "category"):
        for kind, val in (("group", row.get("grp", "")), ("category", row.get("category", ""))):
            if val and val in mapping.get(kind, {}):
                if mapping[kind][val]:
                    cands.append((mapping[kind][val], "mapping"))
    if mode in ("group", "category"):
        val = row.get("grp" if mode == "group" else "category", "")
        if val and val not in mapping.get(mode, {}) and not GENERIC_GROUP.search(val):
            cands.append((val, mode))
    for v, src in cands:
        v = clean(v)
        if v and v.lower() not in blocked:
            return v, src
    return "", ""


def save_items(conn, details: list, company: str) -> int:
    """Remember what Tally says about each stock item (no medicine is changed here)."""
    if not details:
        return 0
    sk = _deps["search_key"]
    now = _now()
    rows = []
    for name, grp, d in details:
        key = sk(name)
        if not key:
            continue
        m = d.get("mrp") or {}
        if isinstance(m, str):  # older parser shape
            m = {"mrp": m, "from": "", "unit": "", "issue": "", "raw": m}
        guid = d.get("guid", "")
        rows.append((company or "", f"g:{guid}" if guid else f"n:{key}", guid, name, key, grp or "", d.get("category", ""),
                     _deps["clean_pack"](d.get("pack", "")), d.get("pack_src", ""), m.get("mrp", ""), m.get("from", ""),
                     m.get("unit", ""), m.get("issue", ""), m.get("raw", ""), d.get("maker", "") or d.get("company", ""),
                     json.dumps(d.get("custom") or {}, ensure_ascii=False)[:2000], now))
    conn.executemany(
        "INSERT INTO tally_items (company, ikey, guid, name, name_key, grp, category, pack, pack_src, mrp, mrp_from, mrp_unit, "
        "mrp_issue, mrp_raw, maker, custom, seen_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(company, ikey) DO UPDATE SET guid=excluded.guid, name=excluded.name, name_key=excluded.name_key, "
        "grp=excluded.grp, category=excluded.category, pack=excluded.pack, pack_src=excluded.pack_src, mrp=excluded.mrp, "
        "mrp_from=excluded.mrp_from, mrp_unit=excluded.mrp_unit, mrp_issue=excluded.mrp_issue, mrp_raw=excluded.mrp_raw, "
        "maker=excluded.maker, custom=excluded.custom, seen_at=excluded.seen_at", rows)
    return len(rows)


# ---------- matching ----------
class Matcher:
    """Which Stockbook medicine a Tally item is. GUID link first; else the one medicine with the same letters
    and digits; two or more -> ambiguous (never guessed). Medicine ids never change."""
    def __init__(self, conn):
        sk = _deps["search_key"]
        self.by_key: dict = {}
        self.meds: dict = {}
        for r in conn.execute("SELECT id, name, mrp, pack, company, tally_mrp, tally_pack, tally_company, "
                              "mrp_src, pack_src, company_src, from_tally FROM medicines"):
            d = dict(r)
            self.meds[d["id"]] = d
            self.by_key.setdefault(sk(d["name"]), []).append(d["id"])
        self.links = {(r[0], r[1]): r[2] for r in conn.execute("SELECT company, guid, medicine_id FROM tally_item_map")}

    def find(self, company: str, guid: str, name_key: str) -> tuple:
        """(medicine_id or None, how, candidates): how = guid / name / ambiguous / none / renamed."""
        if guid and (company, guid) in self.links and self.links[(company, guid)] in self.meds:
            mid = self.links[(company, guid)]
            sk = _deps["search_key"]
            how = "guid" if sk(self.meds[mid]["name"]) == name_key else "renamed"
            return mid, how, [mid]
        cands = self.by_key.get(name_key, [])
        if len(cands) == 1:
            return cands[0], "name", cands
        if len(cands) > 1:
            return None, "ambiguous", cands
        return None, "none", []


def _review(conn, kind: str, company: str, ikey: str, tally_name: str, medicine_id: Optional[str], detail: str):
    conn.execute("INSERT OR IGNORE INTO tally_review (kind, company, ikey, tally_name, medicine_id, detail, created_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)", (kind, company, ikey, tally_name, medicine_id, detail[:500], _now()))


def renamed_names(conn, details: list, company: str) -> set:
    """Letters-and-digits keys of Tally names whose item (same GUID) is already linked to a medicine with
    another name: these are not new medicines."""
    sk = _deps["search_key"]
    links = {r[0]: r[1] for r in conn.execute("SELECT guid, medicine_id FROM tally_item_map WHERE company = ?", (company or "",))}
    if not links:
        return set()
    names = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM medicines")}
    out = set()
    for name, _g, d in details or []:
        mid = links.get(d.get("guid", ""))
        if mid and mid in names and sk(names[mid]) != sk(name):
            out.add(sk(name))
    return out


# ---------- normal sync (mode 1) ----------
def _valid(field: str, it: dict) -> tuple:
    """(value, source, problem) Tally gives for one field of one item."""
    if field == "mrp":
        if it["mrp_issue"]:
            return "", "", it["mrp_issue"]
        return (_deps["clean_mrp"](it["mrp"]), "tally-mrp", "") if it["mrp"] else ("", "", "")
    if field == "pack":
        return (it["pack"], it["pack_src"] or "tally", "") if it["pack"] else ("", "", "")
    return "", "", ""


def _managed(m: dict, field: str) -> bool:
    """Tally looks after this value: Tally gave the current value, or Tally made the medicine and it is empty."""
    cur, last = m[field], m[f"tally_{field}"]
    if last and cur == last:
        return True
    return bool(m["from_tally"]) and not cur


def _set(conn, m: dict, field: str, value: str, source: str, who: str = "Tally") -> Optional[int]:
    """Write one value; an MRP change is added to the medicine's MRP history. Returns that history row id."""
    hist = None
    if field == "mrp" and value != m["mrp"]:
        cur = conn.execute("INSERT INTO medicine_mrps (medicine_id, mrp, set_at, by_name, source) VALUES (?, ?, ?, ?, 'Tally')",
                           (m["id"], value, _now(), who))
        hist = cur.lastrowid
    conn.execute(f"UPDATE medicines SET {field} = ?, tally_{field} = ?, {field}_src = ? WHERE id = ?",
                 (value, value, source, m["id"]))
    m[field], m[f"tally_{field}"], m[f"{field}_src"] = value, value, source
    return hist


def normal_sync(conn, details: list, company: str, gentle_rest: Optional[Callable] = None) -> dict:
    """Mode 1, every sync: store Tally's item details; refresh only Tally-managed values; link GUIDs;
    open review items for names that match more than one medicine or for renamed Tally items."""
    out = {"details_items": 0, "matched": 0, "mrp_set": 0, "pack_set": 0, "company_set": 0, "manual_kept": 0,
           "waiting_fill": 0, "ambiguous": 0, "renamed": 0, "invalid_mrp": 0}
    if not details:
        return out
    company = company or ""
    out["details_items"] = save_items(conn, details, company)
    st = settings(conn)
    mapping, blocked = maker_names(conn), _not_maker_names(conn)
    sk = _deps["search_key"]
    match = Matcher(conn)
    now = _now()
    changed = 0
    seen = set()
    for name, grp, d in details:
        key = sk(name)
        if not key:
            continue
        guid = d.get("guid", "")
        ikey = f"g:{guid}" if guid else f"n:{key}"
        if ikey in seen:
            continue
        seen.add(ikey)
        mid, how, cands = match.find(company, guid, key)
        if how == "ambiguous":
            out["ambiguous"] += 1
            _review(conn, "ambiguous", company, ikey, name, None, json.dumps(cands[:10]))
            continue
        if mid is None:
            continue
        out["matched"] += 1
        if how == "renamed":
            out["renamed"] += 1
            _review(conn, "renamed", company, ikey, name, mid, f"Stockbook name: {match.meds[mid]['name']}")
        if guid and how == "name":
            conn.execute("INSERT OR IGNORE INTO tally_item_map (company, guid, medicine_id, tally_name, linked_at, how) "
                         "VALUES (?, ?, ?, ?, ?, 'name')", (company, guid, mid, name, now))
            match.links[(company, guid)] = mid
        it = conn.execute("SELECT * FROM tally_items WHERE company = ? AND ikey = ?", (company, ikey)).fetchone()
        if it is None:
            continue
        it = dict(it)
        m = match.meds[mid]
        if it["mrp_issue"] and it["mrp_issue"] != "" and not it["mrp_issue"].startswith("only a future"):
            out["invalid_mrp"] += 1
        did = False
        for field in FIELDS:
            if field == "company":
                val, src = company_of(it, st["tally_company_from"], mapping, blocked, st["tally_maker_field"])
            else:
                val, src, _p = _valid(field, it)
                if field == "pack" and st["tally_pack_field"]:
                    custom = json.loads(it["custom"] or "{}")
                    if custom.get(st["tally_pack_field"].upper()):
                        val, src = _deps["clean_pack"](custom[st["tally_pack_field"].upper()]), "tally-custom"
            if not val:
                continue
            if _managed(m, field):
                if val != m[field]:
                    _set(conn, m, field, val, src)
                    out[f"{field}_set"] += 1
                    did = True
                elif m[f"tally_{field}"] != val:
                    _set(conn, m, field, val, src)
            elif not m[field]:
                out["waiting_fill"] += 1   # filled only by a bulk run the admin previews and approves
            elif m[field] != val:
                out["manual_kept"] += 1
        if did:
            changed += 1
            if gentle_rest and changed % 300 == 0:
                gentle_rest()
    put_settings(conn, {"tally_last_details": json.dumps(dict(out, at=now))})
    if out["mrp_set"] or out["pack_set"] or out["company_set"]:
        _deps["log_activity"](conn, None, "Tally updated item details",
                              f"MRP {out['mrp_set']}, packing {out['pack_set']}, company {out['company_set']} "
                              f"(only values that came from Tally; changes made in Stockbook are kept)")
    return out


# ---------- bulk runs: preview ----------
def _blank_counts() -> dict:
    c = {k: 0 for k in ("tally_items", "stockbook_medicines", "matched", "new", "ambiguous", "unchanged_records",
                        "invalid", "conflicts", "manual_kept")}
    for f in FIELDS:
        c[f"missing_{f}"] = 0
        c[f"valid_{f}"] = 0
        c[f"update_{f}"] = 0
    return c


def preview(conn, mode: str, fields: list, by: str) -> dict:
    """A dry run: what a bulk run would change, row by row. Nothing in `medicines` changes."""
    if mode not in MODES:
        raise ValueError("Unknown mode")
    fields = [f for f in FIELDS if f in (fields or [])]
    if not fields:
        raise ValueError("Choose at least one of MRP, packing, company")
    st = settings(conn)
    mapping, blocked = maker_names(conn), _not_maker_names(conn)
    match = Matcher(conn)
    counts = _blank_counts()
    counts["stockbook_medicines"] = len(match.meds)
    cur = conn.execute("INSERT INTO tally_runs (mode, fields, status, created_at, created_by) VALUES (?, ?, 'preview', ?, ?)",
                       (mode, ",".join(fields), _now(), by))
    run_id = cur.lastrowid
    proposals: dict = {}   # (medicine id, field) -> {values: {value: (src, tally_name)}}
    problems = []
    matched = set()
    for it in conn.execute("SELECT * FROM tally_items ORDER BY company, name"):
        it = dict(it)
        counts["tally_items"] += 1
        mid, how, cands = match.find(it["company"], it["guid"], it["name_key"])
        if how == "ambiguous":
            counts["ambiguous"] += 1
            names = ", ".join(match.meds[c]["name"] for c in cands[:5])
            problems.append((None, "", it["name"], "-", "", "", "", "ambiguous", f"Matches {len(cands)} medicines: {names}"))
            continue
        if mid is None:
            counts["new"] += 1
            continue
        matched.add(mid)
        for field in fields:
            if field == "company":
                val, src = company_of(it, st["tally_company_from"], mapping, blocked, st["tally_maker_field"])
                issue = ""
            else:
                val, src, issue = _valid(field, it)
                if field == "pack" and st["tally_pack_field"]:
                    custom = json.loads(it["custom"] or "{}")
                    if custom.get(st["tally_pack_field"].upper()):
                        val, src = _deps["clean_pack"](custom[st["tally_pack_field"].upper()]), "tally-custom"
            m = match.meds[mid]
            if issue and not issue.startswith("only a future"):
                counts["invalid"] += 1
                problems.append((mid, m["name"], it["name"], field, m[field], it["mrp_raw"], "tally-mrp", "invalid",
                                 f"Not used: {issue}"))
                continue
            if not val:
                continue
            counts[f"valid_{field}"] += 1
            p = proposals.setdefault((mid, field), {})
            p.setdefault(val, (src, it["name"]))
    counts["matched"] = len(matched)
    for mid in matched:
        m = match.meds[mid]
        for f in fields:
            if not m[f]:
                counts[f"missing_{f}"] += 1
    rows = []
    unchanged = set(matched)
    for (mid, field), vals in proposals.items():
        m = match.meds[mid]
        old = m[field]
        if len(vals) > 1:  # two Tally companies say different things
            note = "Tally companies differ: " + " / ".join(vals)
            rows.append((mid, m["name"], next(iter(vals.values()))[1], field, old, "", "", "invalid", note))
            counts["invalid"] += 1
            continue
        (new, (src, tname)), = vals.items()
        if new == old:
            continue
        unchanged.discard(mid)
        if not old:
            action, note = "update", "Empty in Stockbook"
        elif mode == "fill":
            action, note = "keep", "Stockbook already has a value (fill mode never overwrites)"
            counts["manual_kept"] += 1
        elif mode == "refresh":
            if m[f"tally_{field}"] and old == m[f"tally_{field}"]:
                action, note = "update", "Value came from Tally before"
            else:
                action, note = "conflict", "Typed in Stockbook or older value: not changed unless you include it"
                counts["conflicts"] += 1
        else:
            action, note = "update", "Full refresh: replaces the Stockbook value"
        if action == "update":
            counts[f"update_{field}"] += 1
        rows.append((mid, m["name"], tname, field, old, new, src, action, note))
    counts["unchanged_records"] = len(unchanged)
    all_rows = rows + problems
    conn.executemany(
        "INSERT INTO tally_run_rows (run_id, medicine_id, med_name, tally_name, field, old, new, source, action, note, excluded) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(run_id, *r, 0 if r[7] == "update" else 1) for r in all_rows])
    conn.execute("UPDATE tally_runs SET counts = ? WHERE id = ?", (json.dumps(counts), run_id))
    return run(conn, run_id)


def run(conn, run_id: int) -> dict:
    r = conn.execute("SELECT * FROM tally_runs WHERE id = ?", (run_id,)).fetchone()
    if not r:
        raise KeyError(run_id)
    out = dict(r)
    out["counts"] = json.loads(out["counts"] or "{}")
    out["result"] = json.loads(out["result"] or "{}")
    out["fields"] = [f for f in out["fields"].split(",") if f]
    out["actions"] = {a: n for a, n in conn.execute(
        "SELECT action, COUNT(*) FROM tally_run_rows WHERE run_id = ? GROUP BY action", (run_id,))}
    out["chosen"] = conn.execute("SELECT COUNT(*) FROM tally_run_rows WHERE run_id = ? AND excluded = 0 "
                                 "AND action IN ('update', 'conflict')", (run_id,)).fetchone()[0]
    out["states"] = {s or "waiting": n for s, n in conn.execute(
        "SELECT state, COUNT(*) FROM tally_run_rows WHERE run_id = ? AND excluded = 0 AND action IN ('update', 'conflict') "
        "GROUP BY state", (run_id,))}
    return out


def rows_of(conn, run_id: int, action: str = "", field: str = "", q: str = "", limit: int = 100, offset: int = 0) -> dict:
    where, params = ["run_id = ?"], [run_id]
    if action:
        where.append("action = ?")
        params.append(action)
    if field:
        where.append("field = ?")
        params.append(field)
    if q:
        where.append("(med_name LIKE ? OR tally_name LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    w = " AND ".join(where)
    total = conn.execute(f"SELECT COUNT(*) FROM tally_run_rows WHERE {w}", params).fetchone()[0]
    items = [dict(r) for r in conn.execute(f"SELECT * FROM tally_run_rows WHERE {w} ORDER BY med_name, field LIMIT ? OFFSET ?",
                                           params + [min(max(limit, 1), 500), max(offset, 0)])]
    return {"total": total, "rows": items}


def choose(conn, run_id: int, row_ids: list = None, field: str = "", action: str = "", include: bool = True) -> int:
    """Leave rows out of (or put them back into) a previewed run. Invalid / ambiguous rows can't be included."""
    r = conn.execute("SELECT status FROM tally_runs WHERE id = ?", (run_id,)).fetchone()
    if not r or r[0] != "preview":
        raise ValueError("This run can no longer be changed")
    where, params = ["run_id = ?", "action IN ('update', 'conflict')"], [run_id]
    if row_ids:
        where.append(f"id IN ({','.join('?' * len(row_ids))})")
        params += [int(x) for x in row_ids]
    if field:
        where.append("field = ?")
        params.append(field)
    if action:
        where.append("action = ?")
        params.append(action)
    cur = conn.execute(f"UPDATE tally_run_rows SET excluded = ? WHERE {' AND '.join(where)}", [0 if include else 1] + params)
    return cur.rowcount


def report_csv(conn, run_id: int) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Medicine (Stockbook)", "Tally item", "Field", "Old value", "Proposed value", "Source", "Action",
                "Included", "Result", "Note"])
    for r in conn.execute("SELECT * FROM tally_run_rows WHERE run_id = ? ORDER BY med_name, field", (run_id,)):
        w.writerow([r["med_name"], r["tally_name"], r["field"], r["old"], r["new"], r["source"], r["action"],
                    "no" if r["excluded"] else "yes", r["state"] or "", r["note"] + (f" {r['error']}" if r["error"] else "")])
    return buf.getvalue()


# ---------- bulk runs: apply, rollback ----------
def lock_for(shop) -> threading.Lock:
    return _locks.setdefault(shop, threading.Lock())


def check_can_apply(conn, run_id: int, confirm: str = "") -> dict:
    r = run(conn, run_id)
    if r["status"] == "applying":
        hb = r["heartbeat"] or r["applied_at"] or ""
        try:
            stale = datetime.now(timezone.utc) - datetime.fromisoformat(hb) > timedelta(minutes=STALE_MINUTES)
        except ValueError:
            stale = True
        if not stale:
            raise ValueError("This run is being applied right now")
    elif r["status"] != "preview":
        raise ValueError("This run was already applied or cancelled. Make a new preview.")
    other = conn.execute("SELECT id FROM tally_runs WHERE status = 'applying' AND id != ?", (run_id,)).fetchone()
    if other:
        raise ValueError(f"Another update (run {other[0]}) is still being applied")
    if r["mode"] == "full" and confirm.strip().upper() != "REFRESH":
        raise ValueError('A full refresh needs the word REFRESH typed to confirm')
    age = datetime.now(timezone.utc) - datetime.fromisoformat(r["created_at"])
    if r["status"] == "preview" and age > timedelta(hours=24):
        raise ValueError("This preview is more than a day old. Make a new preview.")
    return r


def apply_rows(conn_factory: Callable, run_id: int, by: str):
    """Apply the chosen rows in batches, each batch saved by itself (an interruption loses nothing and the run can
    be continued). A row is skipped when the medicine's value changed after the preview."""
    total = 0
    while True:
        with conn_factory() as conn:
            batch = conn.execute(
                "SELECT * FROM tally_run_rows WHERE run_id = ? AND excluded = 0 AND action IN ('update', 'conflict') "
                "AND state = '' ORDER BY id LIMIT ?", (run_id, BATCH)).fetchall()
            if not batch:
                break
            for row in batch:
                try:
                    m = conn.execute("SELECT id, mrp, pack, company, tally_mrp, tally_pack, tally_company, mrp_src, pack_src, "
                                     "company_src FROM medicines WHERE id = ?", (row["medicine_id"],)).fetchone()
                    if not m:
                        conn.execute("UPDATE tally_run_rows SET state = 'error', error = 'medicine was deleted' WHERE id = ?", (row["id"],))
                        continue
                    m = dict(m)
                    f = row["field"]
                    if m[f] != row["old"]:
                        conn.execute("UPDATE tally_run_rows SET state = 'changed' WHERE id = ?", (row["id"],))
                        continue
                    old_tally, old_src = m[f"tally_{f}"], m[f"{f}_src"]
                    hist = _set(conn, m, f, row["new"], row["source"] or "tally", who="Tally (bulk)")
                    conn.execute("UPDATE tally_run_rows SET state = 'applied', old_tally = ?, old_src = ?, mrp_hist_id = ? "
                                 "WHERE id = ?", (old_tally, old_src, hist, row["id"]))
                    total += 1
                except Exception as e:  # one bad row never stops the others
                    conn.execute("UPDATE tally_run_rows SET state = 'error', error = ? WHERE id = ?", (str(e)[:200], row["id"]))
            # These changes are undone with this run's own Roll back (field by field), not row by row in Activity
            conn.execute("DELETE FROM undo_rows WHERE activity_id IS NULL")
            done = conn.execute("SELECT COUNT(*) FROM tally_run_rows WHERE run_id = ? AND excluded = 0 "
                                "AND action IN ('update', 'conflict') AND state != ''", (run_id,)).fetchone()[0]
            conn.execute("UPDATE tally_runs SET heartbeat = ?, progress = ? WHERE id = ?", (_now(), str(done), run_id))
        time.sleep(PAUSE)
    with conn_factory() as conn:
        st = {s: n for s, n in conn.execute("SELECT state, COUNT(*) FROM tally_run_rows WHERE run_id = ? AND excluded = 0 "
                                            "AND action IN ('update', 'conflict') GROUP BY state", (run_id,))}
        conn.execute("UPDATE tally_runs SET status = 'applied', heartbeat = ?, result = ? WHERE id = ?",
                     (_now(), json.dumps(st), run_id))
        _deps["log_activity"](conn, {"name": by}, "Tally bulk update applied",
                              f"Run {run_id}: {st.get('applied', 0)} values changed, {st.get('changed', 0)} skipped "
                              f"(edited after the preview), {st.get('error', 0)} failed. Settings → Tally → Roll back undoes it.")


def rollback(conn, run_id: int, by: str, fields: Optional[list] = None) -> dict:
    """Put back the old values this run changed. A value changed again after the run (by a person or a later
    sync) is kept: only values still equal to what the run wrote go back. MRP history rows it added go away."""
    r = run(conn, run_id)
    if r["status"] not in ("applied", "rolled_back"):
        raise ValueError("Only an applied update can be rolled back")
    fields = [f for f in FIELDS if f in (fields or FIELDS)]
    back = kept = 0
    for row in conn.execute(f"SELECT * FROM tally_run_rows WHERE run_id = ? AND state = 'applied' AND field IN "
                            f"({','.join('?' * len(fields))})", [run_id] + fields).fetchall():
        f = row["field"]
        m = conn.execute(f"SELECT {f} FROM medicines WHERE id = ?", (row["medicine_id"],)).fetchone()
        if not m or m[0] != row["new"]:
            conn.execute("UPDATE tally_run_rows SET state = 'kept' WHERE id = ?", (row["id"],))
            kept += 1
            continue
        conn.execute(f"UPDATE medicines SET {f} = ?, tally_{f} = ?, {f}_src = ? WHERE id = ?",
                     (row["old"], row["old_tally"], row["old_src"], row["medicine_id"]))
        if row["mrp_hist_id"]:
            conn.execute("DELETE FROM medicine_mrps WHERE id = ?", (row["mrp_hist_id"],))
        conn.execute("UPDATE tally_run_rows SET state = 'rolled_back' WHERE id = ?", (row["id"],))
        back += 1
    left = conn.execute("SELECT COUNT(*) FROM tally_run_rows WHERE run_id = ? AND state = 'applied'", (run_id,)).fetchone()[0]
    conn.execute("UPDATE tally_runs SET status = ?, rolled_back_at = ? WHERE id = ?",
                 ("applied" if left else "rolled_back", _now(), run_id))
    conn.execute("DELETE FROM undo_rows WHERE activity_id IS NULL")
    _deps["log_activity"](conn, {"name": by}, "Tally bulk update rolled back",
                          f"Run {run_id} ({', '.join(fields)}): {back} values put back, {kept} kept (changed again after the run)")
    conn.execute("DELETE FROM undo_rows WHERE activity_id IS NULL")
    return {"rolled_back": back, "kept": kept, "run": run(conn, run_id)}


def retry_failed(conn, run_id: int) -> int:
    r = run(conn, run_id)
    if r["status"] != "applied":
        raise ValueError("Only an applied run has failed rows to try again")
    n = conn.execute("UPDATE tally_run_rows SET state = '', error = '' WHERE run_id = ? AND state = 'error'", (run_id,)).rowcount
    if n:
        conn.execute("UPDATE tally_runs SET status = 'applying', heartbeat = ? WHERE id = ?", (_now(), run_id))
    return n


# ---------- review, manufacturer mapping, dashboard ----------
def review_items(conn, status: str = "open") -> list:
    out = []
    for r in conn.execute("SELECT * FROM tally_review WHERE status = ? ORDER BY id DESC LIMIT 500", (status,)):
        d = dict(r)
        if d["kind"] == "ambiguous":
            try:
                ids = json.loads(d["detail"] or "[]")
            except ValueError:
                ids = []
            d["candidates"] = [dict(x) for x in conn.execute(
                f"SELECT id, name, company, pack, mrp FROM medicines WHERE id IN ({','.join('?' * len(ids)) or 'NULL'})", ids)]
        out.append(d)
    return out


def resolve_review(conn, review_id: int, action: str, by: str, medicine_id: str = "") -> dict:
    r = conn.execute("SELECT * FROM tally_review WHERE id = ? AND status = 'open'", (review_id,)).fetchone()
    if not r:
        raise KeyError(review_id)
    r = dict(r)
    it = conn.execute("SELECT guid FROM tally_items WHERE company = ? AND ikey = ?", (r["company"], r["ikey"])).fetchone()
    guid = it[0] if it else ""
    if action == "link":
        if not medicine_id or not conn.execute("SELECT 1 FROM medicines WHERE id = ?", (medicine_id,)).fetchone():
            raise ValueError("Choose the medicine")
        if not guid:
            raise ValueError("This Tally item has no Tally id; it can't be linked. Rename one of the medicines instead.")
        conn.execute("INSERT INTO tally_item_map (company, guid, medicine_id, tally_name, linked_at, how) VALUES (?, ?, ?, ?, ?, 'admin') "
                     "ON CONFLICT(company, guid) DO UPDATE SET medicine_id = excluded.medicine_id, how = 'admin'",
                     (r["company"], guid, medicine_id, r["tally_name"], _now()))
    elif action == "rename":
        if r["kind"] != "renamed" or not r["medicine_id"]:
            raise ValueError("Only a renamed Tally item can be renamed here")
        conn.execute("UPDATE medicines SET name = ? WHERE id = ?", (r["tally_name"], r["medicine_id"]))
    elif action != "ignore":
        raise ValueError("Unknown action")
    conn.execute("UPDATE tally_review SET status = ?, resolved_at = ?, resolved_by = ? WHERE id = ?",
                 ("done" if action != "ignore" else "ignored", _now(), by, review_id))
    return r


def company_choices(conn) -> dict:
    """Stock groups and categories Tally uses, with how many items, and what each means as a manufacturer."""
    mapping = maker_names(conn)
    out = {}
    for kind, col in (("group", "grp"), ("category", "category")):
        out[kind] = [{"value": v, "items": n, "company": mapping[kind].get(v), "mapped": v in mapping[kind],
                      "looks_generic": bool(GENERIC_GROUP.search(v))}
                     for v, n in conn.execute(f"SELECT {col}, COUNT(*) FROM tally_items WHERE {col} != '' GROUP BY {col} "
                                              "ORDER BY COUNT(*) DESC LIMIT 300")]
    return out


def set_company_map(conn, kind: str, value: str, company: Optional[str]):
    if kind not in ("group", "category") or not value:
        raise ValueError("Unknown group or category")
    if company is None:
        conn.execute("DELETE FROM tally_company_map WHERE kind = ? AND value = ?", (kind, value))
    else:
        conn.execute("INSERT INTO tally_company_map (kind, value, company) VALUES (?, ?, ?) "
                     "ON CONFLICT(kind, value) DO UPDATE SET company = excluded.company",
                     (kind, value, _deps["clean_company"](company)))


def dashboard(conn) -> dict:
    c = conn.execute(
        "SELECT COUNT(*), SUM(in_tally = 1), "
        "SUM(in_tally = 1 AND mrp != ''), SUM(in_tally = 1 AND pack != ''), SUM(in_tally = 1 AND company != ''), "
        "SUM(in_tally = 1 AND mrp = ''), SUM(in_tally = 1 AND pack = ''), SUM(in_tally = 1 AND company = ''), "
        "SUM(tally_mrp != '' AND mrp != tally_mrp) + SUM(tally_pack != '' AND pack != tally_pack) "
        "+ SUM(tally_company != '' AND company != tally_company) FROM medicines").fetchone()
    last = settings(conn)["tally_last_details"]
    try:
        last = json.loads(last) if last else None
    except ValueError:
        last = None
    runs = [run(conn, r[0]) for r in conn.execute("SELECT id FROM tally_runs ORDER BY id DESC LIMIT 5")]
    for r in runs:
        r["can_roll_back"] = r["status"] == "applied" and r["states"].get("applied", 0) > 0
    return {"medicines": c[0] or 0, "in_tally": c[1] or 0,
            "with": {"mrp": c[2] or 0, "pack": c[3] or 0, "company": c[4] or 0},
            "missing": {"mrp": c[5] or 0, "pack": c[6] or 0, "company": c[7] or 0},
            "manual_overrides": c[8] or 0,
            "tally_items": conn.execute("SELECT COUNT(*) FROM tally_items").fetchone()[0],
            "review_open": conn.execute("SELECT COUNT(*) FROM tally_review WHERE status = 'open'").fetchone()[0],
            "last_sync": last, "runs": runs}


# ---------- field discovery (read-only, a small sample) ----------
DISCOVER_FIELDS = [
    ("Stock item name", r"^NAME$|^STOCKITEM@NAME$"),
    ("Tally item id (GUID)", r"^GUID$"),
    ("Master id", r"^MASTERID$"),
    ("Base unit", r"^BASEUNITS$"),
    ("Alternate unit", r"^ADDITIONALUNITS$"),
    ("Unit conversion", r"^CONVERSION$|^DENOMINATOR$"),
    ("Packing (Tally field)", r"PACK"),
    ("Description", r"^DESCRIPTION$|^NARRATION$"),
    ("MRP", r"MRPRATE$|(^|_)MRP$"),
    ("MRP applicable from", r"MRPDETAILS/FROMDATE$"),
    ("Batch number", r"BATCHNAME$"),
    ("Batch MRP", r"BATCH.*MRP|MRP.*BATCH"),
    ("Expiry date", r"EXPIRY"),
    ("Manufacturer", r"MANUF|MFG|MFR|MAKER|MARKET"),
    ("Stock group", r"^PARENT$"),
    ("Stock category", r"^CATEGORY$"),
    ("Barcode / part number", r"BARCODE|PARTNO|PARTNUMBER|^ALIAS|MAILINGNAME"),
    ("Current stock", r"CLOSINGBALANCE$"),
    ("Last purchase rate", r"LASTPURC.*(RATE|PRICE|COST)|PURCHASERATE|STANDARDCOST"),
    ("Last purchase date", r"LASTPURC.*DATE"),
    ("HSN code", r"HSN"),
    ("GST rate", r"GSTRATE|IGSTRATE|TAXRATE|RATEOFTAX"),
]


def discover(xml_bytes: bytes, max_items: int = 30) -> dict:
    """Read a small sample of stock items as Tally sent them and say which fields are there, with a short,
    shortened example of each. The sample itself is not kept. Nothing is guessed: a field not seen is
    reported as not found."""
    import xml.etree.ElementTree as ET
    from tally_import import iter_elements
    items = 0
    seen: Counter = Counter()
    examples: dict = {}
    custom: Counter = Counter()
    errors = []
    try:
        for el in iter_elements(io.BytesIO(xml_bytes), {"STOCKITEM"}, limit=50 * 1024 * 1024):
            items += 1
            if items > max_items:
                break
            here = set()
            stack = [(el, "")]
            while stack:
                node, path = stack.pop()
                for ch in node:
                    tag = ch.tag.replace(".LIST", "")
                    p = f"{path}/{tag}" if path else tag
                    if len(ch):
                        stack.append((ch, p))
                    elif (ch.text or "").strip():
                        here.add(p)
                        examples.setdefault(p, (ch.text or "").strip()[:40])
            if el.get("NAME"):
                here.add("STOCKITEM@NAME")
                examples.setdefault("STOCKITEM@NAME", el.get("NAME")[:40])
            seen.update(here)
            custom.update(p for p in here if "UDF_" in p)
    except Exception as e:
        errors.append(str(e)[:200])
    fields = []
    for label, pat in DISCOVER_FIELDS:
        rx = re.compile(pat, re.I)
        hits = sorted((p for p in seen if rx.search(p.split("/")[-1]) or rx.search(p)), key=lambda p: -seen[p])
        fields.append({"field": label, "found": bool(hits), "tags": [{"tag": p, "items": seen[p], "example": examples[p]}
                                                                     for p in hits[:4]]})
    return {"at": _now(), "items_read": min(items, max_items), "fields": fields,
            "custom_fields": [{"tag": p, "items": n, "example": examples[p]} for p, n in custom.most_common(40)],
            "all_tags": len(seen), "errors": errors,
            "note": "A field not found here may still exist in Tally under another name, or be empty in these items."}
