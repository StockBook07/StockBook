"""The shop's name, and that the removed daily quote / festival greetings stay off everywhere."""
import io
import sys
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins  # noqa: E402

OFF = {"quote_style": "off", "shloka_in_messages": False, "festivals": []}


def test_shop_name_only_by_the_admin(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        assert c.put("/api/daily", json={"shop_name": "X"}, headers=e).status_code == 403
        assert c.put("/api/daily", json={"shop_name": "  Shree Medical  "}, headers=a).json()["shop_name"] == "Shree Medical"
        assert c.get("/api/daily", headers=a).json()["shop_name"] == "Shree Medical"
        act = c.get("/api/activity", headers=a).json()
        rows = act["items"] if isinstance(act, dict) else act
        assert any(x["action"] == "Changed shop name" for x in rows)


def test_no_quote_even_for_a_shop_that_had_it_on(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        conn = server.connect()  # what an older version saved
        server._put_settings(conn, {"quote_style": "gita", "shloka_in_messages": "1", "festivals": '[{"date": "12-27", "name": "Diwali"}]'})
        conn.commit()
        conn.close()
        # Apps not updated yet still ask, and are told it is off; they can't switch it on again
        c.put("/api/daily", json={"quote_style": "gita", "shloka_in_messages": True}, headers=a)
        d = c.get("/api/daily", headers=a).json()
        assert {k: d[k] for k in OFF} == OFF

        c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "2", "category": "Ayurvedic"}, headers=e)
        text = c.get("/api/logs/export/text", headers=a).json()["text"]
        assert "Dolo 650" in text and "Gita" not in text and "“" not in text
        assert c.get("/api/logs/export/pdf", headers=a).content[:4] == b"%PDF"

        r = c.post("/api/returns", json={"medicine_name": "Dolo 650", "quantity": "2", "supplier_name": "Ravi"}, headers=a)
        assert r.status_code == 200, r.text
        ids = {"ids": [r.json()["id"]]}
        word = zipfile.ZipFile(io.BytesIO(c.post("/api/returns/export/docx", json=ids, headers=a).content)).read("word/document.xml").decode()
        assert "Dolo 650" in word and "Gita" not in word
        assert c.post("/api/returns/export/pdf", json=ids, headers=a).content[:4] == b"%PDF"
