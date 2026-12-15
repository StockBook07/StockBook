"""Merging two suppliers that are really the same (old + '(NEW)' Tally ledger)."""
import sys
import importlib
from pathlib import Path

from fastapi.testclient import TestClient


def test_merge_suppliers(tmp_path, monkeypatch):
    monkeypatch.setenv("STOCKBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ADMIN_USERNAME", "papa")
    monkeypatch.setenv("ADMIN_PASSWORD", "pw1234")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import server
    server = importlib.reload(server)

    with TestClient(server.app) as c:
        a = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "papa", "password": "pw1234"}).json()["token"]}
        c.post("/api/users", json={"username": "ravi", "name": "Ravi", "password": "p12345"}, headers=a)
        e = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "ravi", "password": "p12345"}).json()["token"]}
        c.post("/api/medicines/import/paste", json={"text": "\n".join([
            "name,company,supplier",
            "AVAS 40,,HIND PHARMACEUTICAL TRADERS",
            "AVAS 40,,Hind Pharmaceutical Traders (NEW)",
            "AVAS 40,,JAI SHREE MEDICOS",
            "OLD ONLY,,HIND PHARMACEUTICAL TRADERS",
            "NEW ONLY,,Hind Pharmaceutical Traders (NEW)",
        ])}, headers=a)
        sups = {s["name"]: s["id"] for s in c.get("/api/suppliers", headers=a).json()}
        old, new, jai = sups["HIND PHARMACEUTICAL TRADERS"], sups["Hind Pharmaceutical Traders (NEW)"], sups["JAI SHREE MEDICOS"]

        avas = c.post("/api/logs", json={"medicine_name": "AVAS 40", "quantity": "1"}, headers=a).json()
        # A new note goes to the default list only; the admin adds it to the other two
        assert len(avas["suppliers"]) == 1 and len(avas["alt_suppliers"]) == 2
        for sid in (old, new, jai):
            if sid not in [s["id"] for s in avas["suppliers"]]:
                avas = c.post(f"/api/logs/{avas['id']}/suppliers", json={"supplier_id": sid}, headers=a).json()
        assert len(avas["suppliers"]) == 3
        c.put(f"/api/logs/{avas['id']}/order", json={"supplier_id": old}, headers=a)
        only_old = c.post("/api/logs", json={"medicine_name": "OLD ONLY", "quantity": "2"}, headers=a).json()

        # Only admins can merge; same supplier / unknown supplier refused
        assert c.post(f"/api/suppliers/{old}/merge", json={"into_id": new}, headers=e).status_code == 403
        assert c.post(f"/api/suppliers/{old}/merge", json={"into_id": old}, headers=a).status_code == 400
        assert c.post(f"/api/suppliers/{old}/merge", json={"into_id": "nope"}, headers=a).status_code == 404

        r = c.post(f"/api/suppliers/{old}/merge", json={"into_id": new}, headers=a).json()
        assert r["kept"] == "Hind Pharmaceutical Traders (NEW)" and r["removed"] == "HIND PHARMACEUTICAL TRADERS"
        assert r["items_moved"] == 2

        names = sorted(s["name"] for s in c.get("/api/suppliers", headers=a).json())
        assert names == ["Hind Pharmaceutical Traders (NEW)", "JAI SHREE MEDICOS"]
        meds = {m["name"]: m for m in c.get("/api/medicines", headers=a).json()}
        assert meds["OLD ONLY"]["default_supplier_name"] == "Hind Pharmaceutical Traders (NEW)"
        avas_med = meds["AVAS 40"]
        assert {avas_med["default_supplier_name"], *avas_med["other_suppliers"]} == {"Hind Pharmaceutical Traders (NEW)", "JAI SHREE MEDICOS"}

        logs = {l["id"]: l for l in c.get("/api/logs", headers=a).json()}
        # No duplicate list, and the "ordered" tick follows the merge
        assert [s["id"] for s in logs[avas["id"]]["suppliers"]] == [new, jai] or \
               sorted(s["id"] for s in logs[avas["id"]]["suppliers"]) == sorted([new, jai])
        assert logs[avas["id"]]["ordered_supplier_id"] == new
        assert [s["id"] for s in logs[only_old["id"]]["suppliers"]] == [new]
        text = c.get("/api/logs/export/text", params={"supplier_id": new}, headers=a).json()["text"]
        assert "AVAS 40" not in text and "OLD ONLY" in text  # already ordered: not sent on WhatsApp again
