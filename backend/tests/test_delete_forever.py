from fastapi.testclient import TestClient

from tests.test_categories_photos_sync import make_app, logins


def test_activity_can_be_deleted_for_good(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        c.post("/api/logs", json={"medicine_name": "A", "quantity": "1", "category": "ethical"}, headers=e)
        c.post("/api/logs", json={"medicine_name": "B", "quantity": "1", "category": "ethical"}, headers=e)
        acts = c.get("/api/activity", headers=a).json()
        noted = [x["id"] for x in acts if x["action"] == "Noted item"]
        assert len(noted) == 2
        assert c.post("/api/activity/delete", json={"ids": noted}, headers=e).status_code == 403
        assert c.post("/api/activity/delete", json={"ids": noted}, headers=a).json() == {"deleted": 2, "kept": []}
        left = c.get("/api/activity", headers=a).json()
        assert not [x for x in left if x["id"] in noted]
        with server.open_db() as conn:
            marks = ",".join("?" * len(noted))
            assert conn.execute(f"SELECT COUNT(*) FROM undo_rows WHERE activity_id IN ({marks})", noted).fetchone()[0] == 0


def test_trash_items_can_be_deleted_for_good(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        l1 = c.post("/api/logs", json={"medicine_name": "GONE", "quantity": "1", "category": "ethical"}, headers=e).json()
        l2 = c.post("/api/logs", json={"medicine_name": "KEEP", "quantity": "1", "category": "ethical"}, headers=e).json()
        for l in (l1, l2):
            assert c.delete(f"/api/logs/{l['id']}", headers=a).status_code == 200
        assert {t["id"] for t in c.get("/api/trash", headers=a).json()} == {l1["id"], l2["id"]}
        assert c.post("/api/trash/delete", json={"ids": [l1["id"]]}, headers=e).status_code == 403
        assert c.post("/api/trash/delete", json={"ids": [l1["id"]]}, headers=a).json() == {"deleted": 1}
        assert [t["id"] for t in c.get("/api/trash", headers=a).json()] == [l2["id"]]
        # Undoing the delete can't bring it back any more
        acts = c.get("/api/activity", headers=a).json()
        deleted_gone = next(x for x in acts if x["action"].startswith("Deleted") and "GONE" in (x["details"] or ""))
        assert not deleted_gone["can_undo"]
        assert any(x["action"] == "Deleted forever from trash" for x in acts)
        with server.open_db() as conn:
            assert conn.execute("SELECT COUNT(*) FROM undo_rows WHERE tbl = 'logs' AND json_extract(data, '$.id') = ?", (l1["id"],)).fetchone()[0] == 0
        # the other one can still come back
        assert c.post(f"/api/trash/{l2['id']}/restore", headers=a).status_code == 200
