"""Return items have a Company box (saved with the item, remembered for the medicine), and the
Company boxes have their own memory of company names."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_company_on_return_items_and_memory(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        assert c.get("/api/companies", headers=e).json() == []
        med = c.post("/api/medicines", json={"name": "LUMACIP GLO TAB", "company": "Sun Pharma"}, headers=a).json()
        known = c.post("/api/medicines", json={"name": "TINT BLOK"}, headers=a).json()

        # Return list: company saved (tidied, first letter capital) and filled into a medicine that had none
        r = c.post("/api/returns", json={"medicine_id": known["id"], "medicine_name": "TINT BLOK", "company": "  ajanta   pharma ",
                                         "quantity": "1", "mrp": "5"}, headers=e).json()
        assert r["company"] == "Ajanta pharma"
        assert [m for m in c.get("/api/medicines", headers=a).json() if m["id"] == known["id"]][0]["company"] == "Ajanta pharma"
        assert c.put(f"/api/returns/{r['id']}", json={"company": "cipla"}, headers=e).json()["company"] == "Cipla"
        # ... but a medicine's own company isn't overwritten
        c.post("/api/returns", json={"medicine_id": med["id"], "medicine_name": "LUMACIP GLO TAB", "company": "Other", "quantity": "1"}, headers=e)
        assert [m for m in c.get("/api/medicines", headers=a).json() if m["id"] == med["id"]][0]["company"] == "Sun Pharma"

        # Unsorted items keep the company, also through Save to a supplier's list (new medicine gets it)
        p = c.post("/api/returns/pool", json={"medicine_name": "YUGARD CREAM", "company": "glenmark", "quantity": "1", "mrp": "9"}, headers=e).json()
        assert p["company"] == "Glenmark"
        assert c.put(f"/api/returns/pool/{p['id']}", json={"company": "Glenmark Pharma"}, headers=e).json()["company"] == "Glenmark Pharma"
        c.post("/api/returns/pool/assign", json={"ids": [p["id"]], "supplier_name": "HIND PHARMA"}, headers=a)
        c.post("/api/returns/pool/save", headers=a)
        saved = [x for x in c.get("/api/returns", headers=a).json() if x["medicine_name"] == "YUGARD CREAM"][0]
        assert saved["company"] == "Glenmark Pharma"
        assert [m for m in c.get("/api/medicines", headers=a).json() if m["name"] == "YUGARD CREAM"][0]["company"] == "Glenmark Pharma"

        # The memory: every company, most used first (Sun Pharma: medicine + typed on a return... once each)
        names = c.get("/api/companies", headers=e).json()
        assert set(names) == {"Sun Pharma", "Ajanta pharma", "Cipla", "Other", "Glenmark Pharma"}
        assert names[0] == "Glenmark Pharma"  # medicine + return item
        # × removes a suggestion until it's typed again
        assert c.post("/api/companies/hide", json={"company": "other"}, headers=e).json()["ok"]
        assert "Other" not in c.get("/api/companies", headers=e).json()
