import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins, PNG  # noqa: E402


def test_see_and_delete_photos(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        add = lambda name: c.post("/api/logs", json={"medicine_name": name, "quantity": "1", "category": "Ayurvedic"}, headers=e).json()
        l1, l2, l3 = add("Photo One"), add("Photo Two"), add("Photo Three")
        for l in (l1, l2, l3):
            assert c.post(f"/api/logs/{l['id']}/photo", files={"file": ("a.png", PNG, "image/png")}, headers=e).status_code == 200
        (server.PHOTOS_DIR / "stray.png").write_bytes(PNG)  # a leftover not attached to any item
        c.delete(f"/api/logs/{l3['id']}", headers=a)  # in the trash: its photo is kept for now

        assert c.get("/api/system/photos", headers=e).status_code == 403
        ph = {p["medicine_name"] or p["file"]: p for p in c.get("/api/system/photos", headers=a).json()}
        assert ph["Photo One"]["where"] == "list" and ph["Photo One"]["added_by_name"]
        assert ph["Photo Three"]["where"] == "trash" and ph["stray.png"]["where"] == "none"
        assert c.get(f"/api/system/photos/{ph['Photo One']['file']}", headers=a).content == PNG
        assert c.get("/api/system/photos/..%2Fstockbook.db", headers=a).status_code == 404

        r = c.post("/api/system/photos/delete", json={"files": [ph["Photo One"]["file"], ph["Photo Three"]["file"], "stray.png"]}, headers=e)
        assert r.status_code == 403
        r = c.post("/api/system/photos/delete", json={"files": [ph["Photo One"]["file"], ph["Photo Three"]["file"], "stray.png"]}, headers=a).json()
        assert r["deleted"] == 3 and r["freed"] > 0
        left = c.get("/api/system/photos", headers=a).json()
        assert [p["medicine_name"] for p in left] == ["Photo Two"]
        # The items stay, only the photo goes
        logs = {l["medicine_name"]: l for l in c.get("/api/logs", headers=a).json()}
        assert logs["Photo One"]["photo"] is None and logs["Photo Two"]["photo"]
        # Activity says so, without an Undo (the file can't come back)
        act = c.get("/api/activity", headers=a).json()
        rows = act["items"] if isinstance(act, dict) else act
        assert any(x["action"] == "Deleted photos" for x in rows)

        # Delete photo from the photo viewer (the item's own button)
        assert c.delete(f"/api/logs/{l2['id']}/photo", headers=e).status_code == 200
        assert c.get("/api/system/photos", headers=a).json() == []
