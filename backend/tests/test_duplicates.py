"""Find duplicates (same letters and digits) and merge them, keeping suppliers, entries and barcodes; undo."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402
from test_tally_agent import bill, xml  # noqa: E402


def raw_medicine(server, name, supplier_id=None, company=""):
    """Put a medicine in directly (the Add button refuses a name that is already there)."""
    mid = server.new_id()
    with server.open_db() as conn:
        conn.execute("INSERT INTO medicines (id, name, company, default_supplier_id) VALUES (?, ?, ?, ?)", (mid, name, company, supplier_id))
        if supplier_id:
            server._link_supplier(conn, mid, supplier_id)
    return {"id": mid, "name": name}


def test_find_and_merge_duplicates(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        k = {"X-Stockbook-Key": c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]}
        s = {n: c.post("/api/suppliers", json={"name": n}, headers=a).json()["id"] for n in ("HPT", "JAI")}
        good = c.post("/api/medicines", json={"name": "ARIP-MT 2", "default_supplier_id": s["HPT"]}, headers=a).json()
        dup = raw_medicine(server, "ARIP MT 2", s["JAI"])
        dup2 = raw_medicine(server, "arip mt-2")
        c.post("/api/medicines", json={"name": "DOLO 650", "company": "MICRO"}, headers=a)
        c.post("/api/medicines", json={"name": "DOLO-650", "company": "OTHER"}, headers=a)  # other company: allowed
        c.post("/api/medicines", json={"name": "PAN 40"}, headers=a)
        log = c.post("/api/logs", json={"medicine_id": dup["id"], "medicine_name": "ARIP MT 2", "quantity": "1", "category": "ethical"}, headers=a).json()

        d = c.get("/api/medicines/duplicates", headers=a).json()
        assert d["total"] == 2
        arip = [g for g in d["groups"] if g["key"] == "aripmt2"][0]
        assert len(arip["medicines"]) == 3 and not arip["different_companies"]
        dolo = [g for g in d["groups"] if g["key"] == "dolo650"][0]
        assert dolo["different_companies"]

        r = c.post("/api/medicines/merge", json={"groups": [{"keep_id": good["id"], "merge_ids": [dup["id"], dup2["id"]]}]}, headers=a).json()
        assert r["merged"] == 2
        meds = {m["name"]: m for m in c.get("/api/medicines", headers=a).json()}
        assert "ARIP MT 2" not in meds and "arip mt-2" not in meds
        assert meds["ARIP-MT 2"]["default_supplier_name"] == "HPT" and meds["ARIP-MT 2"]["other_suppliers"] == ["JAI"]
        assert [l for l in c.get("/api/logs", headers=a).json() if l["id"] == log["id"]][0]["medicine_id"] == good["id"]
        assert c.get("/api/medicines/duplicates", headers=a).json()["total"] == 1
        # Tally still has the old spelling: not added again
        c.post("/api/tally/push", content=xml(b'<STOCKITEM NAME="ARIP MT 2"><PARENT>X</PARENT></STOCKITEM>'), headers=k)
        assert "ARIP MT 2" not in {m["name"] for m in c.get("/api/medicines", headers=a).json()}
        dl = c.get("/api/medicines/deleted", headers=a).json()["batches"][0]
        assert dl["merged"] and dl["count"] == 2

        # Undo: everything back as it was
        assert c.post("/api/medicines/undo-delete", json={"undo_token": r["undo_token"]}, headers=a).json() == {"restored": 2}
        meds = {m["name"]: m for m in c.get("/api/medicines", headers=a).json()}
        assert meds["ARIP MT 2"]["default_supplier_name"] == "JAI" and meds["ARIP-MT 2"]["other_suppliers"] == []
        assert "arip mt-2" in meds
        assert [l for l in c.get("/api/logs", headers=a).json() if l["id"] == log["id"]][0]["medicine_id"] == dup["id"]


def test_no_new_duplicates_and_automatic_merge(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        k = {"X-Stockbook-Key": c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]}
        hpt = c.post("/api/suppliers", json={"name": "HPT"}, headers=a).json()["id"]
        keep = c.post("/api/medicines", json={"name": "ARIP-MT 2", "default_supplier_id": hpt}, headers=a).json()
        # Adding the same name written another way is refused
        r = c.post("/api/medicines", json={"name": "arip mt 2"}, headers=a)
        assert r.status_code == 409 and "ARIP-MT 2" in r.json()["detail"]
        # Tally item / bill written another way: no new medicine, the bill counts for the one there
        c.post("/api/tally/push", content=xml(b'<STOCKITEM NAME="ARIP MT-2"><PARENT>X</PARENT></STOCKITEM>'), headers=k)
        c.post("/api/tally/push", content=xml(bill("g1", "20261201", 5, "JAI", "ARIP MT 2")), headers=k)
        meds = {m["name"]: m for m in c.get("/api/medicines", headers=a).json()}
        assert set(meds) == {"ARIP-MT 2"} and meds["ARIP-MT 2"]["other_suppliers"] == ["JAI"]

        # Old duplicates: merged automatically once (same letters and digits, no other company)
        d1 = raw_medicine(server, "Arip Mt 2")
        raw_medicine(server, "DOLO 650", company="MICRO")
        raw_medicine(server, "DOLO-650", company="OTHER")           # different companies: left alone
        raw_medicine(server, "STROMAXX 500"); raw_medicine(server, "STROMAXX-500 (TAB)")  # only similar
        server._auto_dedupe_once()
        names = sorted(m["name"] for m in c.get("/api/medicines", headers=a).json())
        assert names == ["ARIP-MT 2", "DOLO 650", "DOLO-650", "STROMAXX 500", "STROMAXX-500 (TAB)"]
        server._auto_dedupe_once()  # only once
        d = c.get("/api/medicines/duplicates", headers=a).json()
        assert d["exact"] == 1 and d["similar_total"] == 1
        sim = [g for g in d["groups"] if g["similar"]][0]
        assert sorted(m["name"] for m in sim["medicines"]) == ["STROMAXX 500", "STROMAXX-500 (TAB)"]
        # One "Bring back" undoes the automatic merge
        batch = c.get("/api/medicines/deleted", headers=a).json()["batches"][0]
        assert batch["count"] == 1
        assert d1["id"] and keep["id"]

