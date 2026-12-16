"""Writes docs/API_ACCESS_INVENTORY.md: every API route with who may use it (read from the code).
Run: python tools_route_inventory.py   (tests/test_access_control.py checks the same list on every test run)"""
import os
import sys
from pathlib import Path

os.environ.setdefault("STOCKBOOK_NO_BACKGROUND", "1")
if not os.environ.get("STOCKBOOK_DATA_DIR"):
    import tempfile
    os.environ["STOCKBOOK_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tests"))
import server  # noqa: E402
from test_access_control import KEYED, OPEN, deps, routes  # noqa: E402

GUARD = [("require_master", "Stockbook Master"), ("require_owner", "Master (or owner's shop admin before Master)"),
         ("require_admin", "Shop admin"), ("get_current_user", "Any login of the shop")]


def who(path, r):
    if path in OPEN:
        return "Open on purpose"
    if path in KEYED:
        return "Tally key"
    d = deps(r)
    for k, label in GUARD:
        if k in d:
            return label
    return "Checks inside (key / link / login)"


rows = sorted((p, m, who(p, r)) for p, m, r in routes(server))
out = ["# API access inventory", "", "Made by `backend/tools_route_inventory.py` from the code. "
       "`tests/test_access_control.py` and `tests/test_access_more.py` check every route on each test run.", "",
       f"Routes: **{len({p for p, _, _ in rows})}** paths, **{len(rows)}** path + method pairs.", "",
       "| Method | Path | Who may use it |", "|---|---|---|"]
out += [f"| {m} | `{p}` | {w} |" for p, m, w in rows]
Path(__file__).resolve().parents[1].joinpath("docs", "API_ACCESS_INVENTORY.md").write_text("\n".join(out) + "\n")
print(len({p for p, _, _ in rows}), "paths", len(rows), "pairs")
