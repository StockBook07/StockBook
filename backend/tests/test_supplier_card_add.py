"""'Add item' on a supplier's card: the item goes in that list and the supplier becomes the medicine's default."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_card_add_sets_default_and_keeps_old_as_also_from(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        janki = c.post("/api/suppliers", json={"name": "JANKI DAS"}, headers=a).json()["id"]
        hpt = c.post("/api/suppliers", json={"name": "HPT"}, headers=a).json()["id"]
        m = c.post("/api/medicines", json={"name": "DOLO 650", "default_supplier_id": janki}, headers=a).json()
        find = lambda q: c.get("/api/medicines", params={"q": q}, headers=a).json()[0]  # noqa: E731
        item = {"medicine_name": "DOLO 650", "medicine_id": m["id"], "quantity": "1", "category": "Ethical"}

        # Added on HPT's card: only in HPT's list, HPT is the default, JANKI DAS is "Also from"
        log = c.post("/api/logs", json={**item, "supplier_id": hpt}, headers=a).json()
        assert [s["id"] for s in log["suppliers"]] == [hpt] and log["learned"] is True
        assert [s["name"] for s in log["alt_suppliers"]] == ["JANKI DAS"]
        assert find("dolo")["default_supplier_id"] == hpt and find("dolo")["other_suppliers"] == ["JANKI DAS"]
        # The next ordinary note goes to HPT by itself
        assert [s["id"] for s in c.post("/api/logs", json=item, headers=a).json()["suppliers"]] == [hpt]
        # Added there again: nothing new to learn
        assert c.post("/api/logs", json={**item, "supplier_id": hpt}, headers=a).json()["learned"] is False

        # A name that isn't in the database is added to it with this supplier
        new = c.post("/api/logs", json={"medicine_name": "NEW SYRUP", "quantity": "", "supplier_id": hpt}, headers=a).json()
        assert [s["id"] for s in new["suppliers"]] == [hpt] and new["medicine_id"]
        assert find("new syrup")["default_supplier_id"] == hpt

        # An employee can't choose a supplier, and never sees one
        r = c.post("/api/logs", json={**item, "supplier_id": janki}, headers=e).json()
        assert "suppliers" not in r and "learned" not in r
        assert find("dolo")["default_supplier_id"] == hpt

        # A supplier deleted meanwhile: refused, nothing is noted
        before = len(c.get("/api/logs", headers=a).json())
        assert c.post("/api/logs", json={**item, "supplier_id": "gone"}, headers=a).status_code == 400
        assert len(c.get("/api/logs", headers=a).json()) == before


def test_move_here_keeps_old_default_as_also_from(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        janki = c.post("/api/suppliers", json={"name": "JANKI DAS"}, headers=a).json()["id"]
        hpt = c.post("/api/suppliers", json={"name": "HPT"}, headers=a).json()["id"]
        m = c.post("/api/medicines", json={"name": "DOLO 650", "default_supplier_id": janki}, headers=a).json()
        log = c.post("/api/logs", json={"medicine_name": "DOLO 650", "medicine_id": m["id"], "quantity": "1"}, headers=a).json()
        r = c.put(f"/api/logs/{log['id']}/assign", json={"supplier_id": hpt, "remember": True}, headers=a).json()
        assert [s["id"] for s in r["suppliers"]] == [hpt]
        got = c.get("/api/medicines", params={"q": "dolo"}, headers=a).json()[0]
        assert got["default_supplier_id"] == hpt and got["other_suppliers"] == ["JANKI DAS"]
