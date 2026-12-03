"""Medicine names never keep "#": old ones are cleaned once, new ones are cleaned on the way in."""
import sys
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def _med(conn, name, supplier=None, company=""):
    mid = str(uuid.uuid4())
    conn.execute("INSERT INTO medicines (id, name, company, default_supplier_id) VALUES (?, ?, ?, ?)",
                 (mid, name, company, supplier))
    return mid


def test_hash_removed_and_duplicates_joined(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        with server.open_db() as conn:
            s1, s2 = str(uuid.uuid4()), str(uuid.uuid4())
            conn.execute("INSERT INTO suppliers (id, name) VALUES (?, 'ALPHA'), (?, 'BETA')", (s1, s2))
            keep = _med(conn, "DOLO 650")
            old = _med(conn, "##DOLO 650", supplier=s1, company="MICRO")
            alone = _med(conn, "# CROCIN  #ADV")
            conn.execute("INSERT INTO medicine_suppliers (medicine_id, supplier_id, bills, last_date) VALUES (?, ?, 3, '2024-01-01')", (keep, s2))
            conn.execute("INSERT INTO medicine_suppliers (medicine_id, supplier_id, bills, last_date) VALUES (?, ?, 2, '2025-05-05')", (old, s2))
            conn.execute("INSERT INTO medicine_suppliers (medicine_id, supplier_id, bills, last_date) VALUES (?, ?, 4, '2023-03-03')", (old, s1))
            conn.execute("INSERT INTO logs (id, medicine_id, medicine_name, date, created_at, added_by_id, added_by_name, status) "
                         "VALUES ('L1', ?, '##DOLO 650', '2025-01-01', '2025-01-01', 'x', 'X', 'pending')", (old,))
            conn.execute("INSERT INTO barcodes (code, medicine_id, medicine_name, created_at) VALUES ('890', ?, '##DOLO 650', '2025')", (old,))
        server.init_db()
        with server.open_db() as conn:
            names = sorted(r[0] for r in conn.execute("SELECT name FROM medicines"))
            assert names == ["CROCIN ADV", "DOLO 650"]
            assert conn.execute("SELECT id FROM medicines WHERE name = 'CROCIN ADV'").fetchone()[0] == alone
            m = conn.execute("SELECT * FROM medicines WHERE id = ?", (keep,)).fetchone()
            assert m["default_supplier_id"] == s1 and m["company"] == "MICRO"
            ms = {r["supplier_id"]: (r["bills"], r["last_date"]) for r in
                  conn.execute("SELECT * FROM medicine_suppliers WHERE medicine_id = ?", (keep,))}
            assert ms == {s2: (5, "2025-05-05"), s1: (4, "2023-03-03")}
            assert not conn.execute("SELECT 1 FROM medicine_suppliers WHERE medicine_id = ?", (old,)).fetchone()
            assert tuple(conn.execute("SELECT medicine_id, medicine_name FROM logs WHERE id = 'L1'").fetchone()) == (keep, "DOLO 650")
            assert tuple(conn.execute("SELECT medicine_id, medicine_name FROM barcodes WHERE code = '890'").fetchone()) == (keep, "DOLO 650")
        # Running again changes nothing
        server.init_db()
        acts = [x["details"] for x in c.get("/api/activity", headers=a).json() if x["action"] == "Removed # from medicine names"]
        assert acts == ["1 renamed, 1 joined with the same medicine without #"]

        # New names are cleaned too
        r = c.post("/api/medicines", json={"name": "##PAN 40"}, headers=a)
        assert r.status_code in (200, 201) and r.json()["name"] == "PAN 40"
        r = c.post("/api/logs", json={"medicine_name": "#DOLO 650", "quantity": "2", "category": "ethical"}, headers=e)
        assert r.status_code in (200, 201), r.text
        assert r.json()["medicine_name"] == "DOLO 650"
        with server.open_db() as conn:
            assert conn.execute("SELECT COUNT(*) FROM medicines WHERE name = 'DOLO 650' COLLATE NOCASE").fetchone()[0] == 1


def test_tally_names_with_hash_match_existing(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    from tally_import import clean_med_name, parse_tally_stream
    import io
    assert clean_med_name("  ##AB  #C ") == "AB C"
    xml = (b"<ENVELOPE><STOCKITEM NAME=\"##DOLO 650\"><PARENT>Tab</PARENT></STOCKITEM>"
           b"<VOUCHER><VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME><DATE>20250101</DATE><PARTYLEDGERNAME>ALPHA</PARTYLEDGERNAME>"
           b"<ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>#DOLO 650</STOCKITEMNAME></ALLINVENTORYENTRIES.LIST></VOUCHER></ENVELOPE>")
    bills, items = parse_tally_stream(io.BytesIO(xml))
    assert [n for n, _ in items] == ["DOLO 650"]
    assert all("#" not in i for b in bills for i in b.items)
