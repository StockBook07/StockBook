"""Made-up pharmacies for the load test. Nothing here is real data, and it never touches a real data folder.

    python make_shops.py FOLDER SHOPS        e.g. /tmp/load/1000 1000

Three sizes of shop are made once and copied: 70% small (1,000 medicines), 25% medium (5,000) and 5% large (16,000).
Writes FOLDER/logins.json with a login for every shop, for load.py."""
import json
import os
import random
import shutil
import sqlite3
import sys
import time
from pathlib import Path

base, count = Path(sys.argv[1]).resolve(), int(sys.argv[2])
if base.exists() and any(base.iterdir()):
    sys.exit(f"{base} is not empty")
base.mkdir(parents=True, exist_ok=True)
os.environ.update(STOCKBOOK_DATA_DIR=str(base), STOCKBOOK_NO_BACKGROUND="1", STOCKBOOK_ISOLATED="1", ADMIN_PASSWORD="load-Test-1")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
import server  # noqa: E402
import shops  # noqa: E402

SIZES = {"small": 1000, "medium": 5000, "large": 16000}
MIX = ["small"] * 14 + ["medium"] * 5 + ["large"]
r = random.Random(7)
A, B, C = ("AZ PAR DOL CEF MON TEL ROS PAN OME LEV MET GLI AMO CLA NOR CIP DIC IBU ACE RAB".split(),
           "ITH ACE OPA IXI TEL MIS UVA TOP PRA OCE FOR CLA XIC VUL FLO ROF LOF GES CLO EPR".split(),
           "RAL MOL CIN LUK SAR TIN ZOL RAZ TAM MIN PRI MOX CIL OXA NAC FEN ROL DIP".split())
KIND = "TAB CAP SYP INJ DROPS CREAM GEL".split()
now = server.entry_times.shop_now()


def fill(conn, n):
    conn.executemany("INSERT INTO suppliers (id, name) VALUES (?, ?)", [(f"s{i}", f"Agency {i:03d}") for i in range(60)])
    meds = {}
    while len(meds) < n:
        name = f"{r.choice(A)}{r.choice(B)}{r.choice(C)} {r.choice((5, 10, 20, 25, 40, 50, 100, 150, 250, 500, 650))} {r.choice(KIND)}"
        name += f" {r.choice('ABCDEFGHJKLMNPQRSTUVWXYZ')}{r.randrange(10)}" if name in meds or r.random() < .5 else ""
        meds.setdefault(name, f"m{len(meds)}")
    conn.executemany("INSERT INTO medicines (id, name, company, default_supplier_id, pack, mrp) VALUES (?, ?, ?, ?, '10 TAB', ?)",
                     [(i, name, f"Company {r.randrange(150)}", f"s{r.randrange(60)}", f"{r.randrange(500, 90000) / 100:.2f}") for name, i in meds.items()])
    some = r.sample(sorted(meds), min(n, 900))
    conn.executemany("INSERT INTO logs (id, medicine_id, medicine_name, quantity, supplier_id, date, created_at, added_by_id, added_by_name, status) VALUES (?, ?, ?, 'Nil', ?, ?, ?, 'u1', 'Load', 'assigned')",
                     [(f"l{k}", meds[m], m, f"s{r.randrange(60)}", (now - server.timedelta(days=k // 30)).strftime("%Y-%m-%d"), now.isoformat()) for k, m in enumerate(some)])
    conn.executemany("INSERT INTO returns (id, supplier_id, supplier_name, medicine_id, medicine_name, quantity, mrp, status, created_at, added_by_id, added_by_name) VALUES (?, 's1', 'Agency 001', ?, ?, '2', '20.00', ?, ?, 'u1', 'Load')",
                     [(f"r{k}", meds[m], m, "pending" if k < 100 else "returned", now.isoformat()) for k, m in enumerate(some[:250])])
    conn.executemany("INSERT INTO credit_customers (id, name, created_at) VALUES (?, ?, ?)", [(f"c{i}", f"Customer {i}", now.isoformat()) for i in range(40)])
    conn.executemany("INSERT INTO credit_entries (id, customer_id, kind, amount, date, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                     [(f"e{k}", f"c{k % 40}", "gave" if k % 3 else "got", 50 + k % 400, now.strftime("%Y-%m-%d"), now.isoformat()) for k in range(600)])


t = time.time()
server.on_startup()
made, logins = {}, []
for kind, n in SIZES.items():
    sid = shops.create(f"Template {kind}", "Load", "9999999999", "")
    with shops.use(sid):
        server.init_db()
        with server.open_db() as conn:
            conn.execute("INSERT INTO users (id, username, name, role, password_hash, created_at) VALUES ('u1', 'x', 'Load', 'admin', '-', ?)", (now.isoformat(),))
            fill(conn, n)
        with server.open_db() as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    made[kind] = (sid, shops.db_path(sid))
first = max(s for s, _ in made.values())
with shops.accounts() as acc:
    acc.executemany("INSERT INTO shops (id, name, owner_name, status, created_at) VALUES (?, ?, 'Load', 'active', ?)",
                    [(first + k, f"Made-up shop {k}", now.isoformat()) for k in range(1, count + 1)])
    acc.executemany("INSERT INTO logins (login, shop_id, user_id) VALUES (?, ?, 'u1')", [(f"load{k}", first + k) for k in range(1, count + 1)])
for k in range(1, count + 1):
    sid, kind = first + k, MIX[(k * 7) % len(MIX)]
    (base / "shops" / str(sid)).mkdir(parents=True)
    shutil.copyfile(made[kind][1], base / "shops" / str(sid) / "stockbook.db")
    conn = sqlite3.connect(base / "shops" / str(sid) / "stockbook.db")
    conn.execute("UPDATE users SET username = ?", (f"load{k}",))
    conn.commit()
    conn.close()
    server.shops.CURRENT.set(sid)
    logins.append({"shop": sid, "size": kind, "token": server.create_access_token("u1", "admin")})
server.shops.CURRENT.set(shops.MAIN)
for sid, _ in made.values():
    shops.delete(sid)
(base / "logins.json").write_text(json.dumps(logins))
print(json.dumps({"shops": count, "seconds": round(time.time() - t, 1),
                  "one shop's database, MB": {k: round(p.stat().st_size / 1e6, 2) for k, (_, p) in made.items()},
                  "all databases, MB": round(sum(f.stat().st_size for f in base.rglob("stockbook.db")) / 1e6)}))
