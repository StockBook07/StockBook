"""About 16,000 synthetic medicines (like a real shop): a normal sync, a preview, an approved bulk run and a
roll back, with time and memory measured. Nothing here is real shop data or a real Tally."""
import json
import os
import random
import sys
import time
import tracemalloc
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402
from test_tally_details import item, xml, key_of, preview, apply  # noqa: E402

N = int(os.environ.get("STOCKBOOK_SCALE_N", "16000"))


def _timed(label, out, fn):
    tracemalloc.start()
    t = time.perf_counter()
    r = fn()
    out[label] = {"seconds": round(time.perf_counter() - t, 2),
                  "peak_mb": round(tracemalloc.get_traced_memory()[1] / 1024 / 1024, 1)}
    tracemalloc.stop()
    return r


def test_sixteen_thousand_medicines(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    rnd = random.Random(7)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        k = key_of(c, a)
        # The shop's existing medicines: most empty, some with values typed in Stockbook
        with server.open_db() as conn:
            rows = []
            for i in range(N):
                mrp = f"{rnd.randint(10, 500)}.00" if i % 10 == 0 else ""   # 10% have their own MRP
                pack = "10 TAB" if i % 7 == 0 else ""
                rows.append((f"m{i:05d}", f"SYNTH MED {i:05d} {'TAB' if i % 3 else 'SYP'}", "", mrp, pack))
            conn.executemany("INSERT INTO medicines (id, name, company, mrp, pack) VALUES (?, ?, ?, ?, ?)", rows)
            conn.execute("DELETE FROM undo_rows")
        names = [r[1] for r in rows]
        items = []
        for i, n in enumerate(names):
            if i % 50 == 0:
                mrp = [("20991231", "99")]                     # only a future MRP
            elif i % 41 == 0:
                mrp = [("20250101", f"{rnd.randint(1, 9)}.50/Tab")]  # per tablet: never used
            elif i % 13 == 0:
                mrp = []                                      # Tally has no MRP
            else:
                mrp = [("20240101", f"{rnd.randint(10, 400)}"), ("20250401", f"{rnd.randint(10, 400)}")]
            base = "Strip of 10 Tab" if i % 3 else ("100 ML" if i % 2 else "Nos")
            items.append(item(n, group="Sun Pharma" if i % 4 else "Tablets", base=base, mrp=mrp, guid=f"G{i:05d}"))
        for j in range(200):  # new items, only in Tally
            items.append(item(f"SYNTH NEW {j:04d}", base="Strip of 15 Tab", mrp=[("20250101", "25")], guid=f"N{j:04d}"))
        body = xml(*items)
        res = {"medicines": N, "tally_items": len(items), "upload_mb": round(len(body) / 1024 / 1024, 1)}

        r = _timed("normal_sync", res, lambda: c.post("/api/tally/push", content=body, headers=k))
        assert r.status_code == 200, r.text
        r = r.json()
        assert r["details_items"] == len(items) and r["matched"] == len(items) and r["new_medicines"] == 200
        assert r["mrp_set"] == 200 and r["pack_set"] == 200      # only the medicines Tally created
        with server.open_db() as conn:
            assert conn.execute("SELECT COUNT(*) FROM medicines WHERE id LIKE 'm%' AND mrp_src != ''").fetchone()[0] == 0

        # A second sync, unchanged
        _timed("normal_sync_again", res, lambda: c.post("/api/tally/push", content=body, headers=k))

        p = _timed("preview_fill", res, lambda: preview(c, a, "fill", ["mrp", "pack"]))
        cn = p["counts"]
        res["preview_counts"] = {k2: cn[k2] for k2 in ("matched", "update_mrp", "update_pack", "invalid", "manual_kept")}
        assert cn["matched"] == len(items) and cn["invalid"] > 0 and cn["update_mrp"] > 10000

        with server.open_db() as conn:
            before = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT id, mrp, pack FROM medicines WHERE id LIKE 'm%'")}
        r = _timed("apply_fill", res, lambda: apply(c, a, p["id"]))
        assert r.status_code == 200, r.text
        run = c.get(f"/api/tally/runs/{p['id']}", headers=a).json()
        assert run["status"] == "applied" and run["states"] == {"applied": p["chosen"]}
        with server.open_db() as conn:
            after = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT id, mrp, pack FROM medicines WHERE id LIKE 'm%'")}
            assert len(after) == N                                   # nothing deleted, ids unchanged
            for mid, (mrp, pack) in before.items():                 # no value typed in Stockbook was replaced
                if mrp:
                    assert after[mid][0] == mrp
                if pack:
                    assert after[mid][1] == pack
            res["undo_rows_left"] = conn.execute("SELECT COUNT(*) FROM undo_rows WHERE activity_id IS NULL").fetchone()[0]

        rb = _timed("rollback", res, lambda: c.post(f"/api/tally/runs/{p['id']}/rollback", json={}, headers=a).json())
        assert rb["rolled_back"] == p["chosen"]
        with server.open_db() as conn:
            back = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT id, mrp, pack FROM medicines WHERE id LIKE 'm%'")}
            assert back == before
            res["db_mb"] = round(Path(server.DB_PATH).stat().st_size / 1024 / 1024, 1) if hasattr(server, "DB_PATH") else None
        print("\nSCALE RESULTS " + json.dumps(res))
        out = os.environ.get("STOCKBOOK_SCALE_OUT")
        if out:
            Path(out).write_text(json.dumps(res, indent=2))
        # Generous limits for a slow CI computer; the measured numbers are reported in docs/TALLY_ENRICHMENT.md
        assert res["normal_sync"]["seconds"] < 300 and res["apply_fill"]["seconds"] < 300
