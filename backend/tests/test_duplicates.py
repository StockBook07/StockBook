"""Find duplicates (same letters and digits) and merge them, keeping suppliers, entries and barcodes; undo."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402
from test_tally_agent import xml  # noqa: E402


def test_find_and_merge_duplicates(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        k = {"X-Stockbook-Key": c.get("/api/keys", headers=a).json()["tally_push_key"]["key"]}
        s = {n: c.post("/api/suppliers", json={"name": n}, headers=a).json()["id"] for n in ("HPT", "JAI")}
        good = c.post("/api/medicines", json={"name": "ARIP-MT 2", "default_supplier_id": s["HPT"]}, headers=a).json()
        dup = c.post("/api/medicines", json={"name": "ARIP MT 2", "default_supplier_id": s["JAI"]}, headers=a).json()
        dup2 = c.post("/api/medicines", json={"name": "arip mt-2"}, headers=a).json()
        c.post("/api/medicines", json={"name": "DOLO 650", "company": "MICRO"}, headers=a)
        c.post("/api/medicines", json={"name": "DOLO-650", "company": "OTHER"}, headers=a)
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
