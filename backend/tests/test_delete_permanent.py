"""Deleted medicines stay deleted (Tally sync / imports don't add them back) and can be brought back any time."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402
from test_tally_agent import bill, xml  # noqa: E402

from test_duplicates import raw_medicine  # noqa: E402


def test_deleted_medicines_stay_deleted_and_undo(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        k = {"X-Stockbook-Key": c.post("/api/keys/tally_push_key/show", headers=a, json={"admin_password": "pw1234"}).json()["key"]}
        sup = c.post("/api/suppliers", json={"name": "HPT"}, headers=a).json()["id"]
        keep = c.post("/api/medicines", json={"name": "ARIP-MT 2"}, headers=a).json()
        dup = raw_medicine(server, "ARIP MT 2", sup)
        other = c.post("/api/medicines", json={"name": "DOLO 650"}, headers=a).json()
        names = lambda: sorted(m["name"] for m in c.get("/api/medicines", headers=a).json())  # noqa: E731

        r = c.post("/api/medicines/bulk-delete", json={"ids": [dup["id"]]}, headers=a).json()
        r2 = c.delete(f"/api/medicines/{other['id']}", headers=a).json()
        assert names() == ["ARIP-MT 2"]

        # Tally sends the stock items and a bill with the deleted names again: not added back.
        # The bill for "ARIP MT 2" counts for "ARIP-MT 2" (same letters and digits).
        items = (b'<STOCKITEM NAME="ARIP MT 2"><PARENT>X</PARENT></STOCKITEM>'
                 b'<STOCKITEM NAME="DOLO 650"><PARENT>X</PARENT></STOCKITEM>')
        c.post("/api/tally/push", content=xml(items, bill("g1", "20260101", 5, "HPT", "ARIP MT 2"),
                                              bill("g2", "20260101", 6, "HPT", "DOLO 650")), headers=k)
        assert names() == ["ARIP-MT 2"]
        assert [m for m in c.get("/api/medicines", headers=a).json()][0]["default_supplier_name"] == "HPT"
        # A pasted import doesn't bring them back either
        c.post("/api/medicines/import/paste", json={"text": "DOLO 650, Micro, HPT"}, headers=a)
        assert names() == ["ARIP-MT 2"]

        # Recently deleted lists both deletes; undo works (also after a restart: kept in the database)
        dl = c.get("/api/medicines/deleted", headers=a).json()
        assert dl["total"] == 2 and {b["batch"] for b in dl["batches"]} == {r["undo_token"], r2["undo_token"]}
    with TestClient(server.app) as c:
        a, _, _ = logins(c)
        assert c.post("/api/medicines/undo-delete", json={"undo_token": r["undo_token"]}, headers=a).json() == {"restored": 1}
        back = [m for m in c.get("/api/medicines", headers=a).json() if m["name"] == "ARIP MT 2"][0]
        assert back["default_supplier_id"] == sup
        assert c.post("/api/medicines/undo-delete", json={"undo_token": r["undo_token"]}, headers=a).status_code == 404
        # Adding a deleted medicine by hand means it's wanted again
        c.post("/api/medicines", json={"name": "DOLO 650"}, headers=a)
        assert c.get("/api/medicines/deleted", headers=a).json()["total"] == 0
