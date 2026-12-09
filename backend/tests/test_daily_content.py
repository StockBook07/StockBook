import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_daily_content_and_shloka_line(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import daily
    c_json = daily.content()
    assert len(c_json["shlokas"]) >= 30 and len(c_json["tips"]) >= 30 and c_json["festivals"]
    line = daily.shloka_line()
    assert line.startswith("🙏") and "Bhagavad Gita" in line
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        # Open to everyone (login page): defaults
        d = c.get("/api/daily").json()
        assert d == {"shop_name": "", "shloka_in_messages": True, "festivals": None, "quote_style": "gita"}

        # Only the admin changes it
        assert c.put("/api/daily", json={"shop_name": "X"}, headers=e).status_code == 403
        d = c.put("/api/daily", json={"shop_name": "  Shree Medical  ", "festivals": [
            {"date": "10-02", "name": "Gandhi Jayanti", "greeting": "Truth & health", "theme": "national"},
            {"date": "2027-10-29", "name": "Diwali", "greeting": "Shubh Deepavali", "theme": "diwali"},
        ]}, headers=a).json()
        assert d["shop_name"] == "Shree Medical"
        assert [f["name"] for f in d["festivals"]] == ["Diwali", "Gandhi Jayanti"]  # dated first, then yearly
        bad = c.put("/api/daily", json={"festivals": [{"date": "29 Oct", "name": "Diwali"}]}, headers=a)
        assert bad.status_code == 400 and "Diwali" in bad.json()["detail"]
        assert c.put("/api/daily", json={"reset_festivals": True}, headers=a).json()["festivals"] is None

        # The WhatsApp order list ends with today's shloka line, unless switched off
        c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "2", "category": "Ayurvedic"}, headers=e)
        t = c.get("/api/logs/export/text", headers=a).json()["text"]
        assert "Dolo 650" in t and t.rstrip().endswith(line)
        c.put("/api/daily", json={"shloka_in_messages": False}, headers=a)
        assert c.get("/api/daily").json()["shloka_in_messages"] is False
        assert "Bhagavad Gita" not in c.get("/api/logs/export/text", headers=a).json()["text"]
        assert c.get("/api/logs/export/pdf", headers=a).content[:4] == b"%PDF"

        # Daily quote for every shop: a good thought for everyone (no religion), or nothing
        c.put("/api/daily", json={"shloka_in_messages": True}, headers=a)
        assert c.put("/api/daily", json={"quote_style": "x"}, headers=a).status_code == 400
        assert c.put("/api/daily", json={"quote_style": "thoughts"}, headers=e).status_code == 403
        assert c.put("/api/daily", json={"quote_style": "thoughts"}, headers=a).json()["quote_style"] == "thoughts"
        t = c.get("/api/logs/export/text", headers=a).json()["text"]
        assert "Bhagavad Gita" not in t and t.rstrip().endswith(daily.quote_line("thoughts"))
        assert c.get("/api/logs/export/pdf", headers=a).content[:4] == b"%PDF"
        c.put("/api/daily", json={"quote_style": "off"}, headers=a)
        t = c.get("/api/logs/export/text", headers=a).json()["text"]
        assert "Bhagavad Gita" not in t and "🌿" not in t

        act = c.get("/api/activity", headers=a).json()
        rows = act["items"] if isinstance(act, dict) else act
        assert any(x["action"] == "Changed daily quote & festivals" for x in rows)


def test_same_shloka_as_the_app():
    import daily
    from datetime import date
    # dayNumber in the app: day of year + year * 366  → 8 Dec 2026 = 342 + 741516
    assert daily.day_number(date(2026, 12, 8)) == 342 + 2026 * 366


def test_thoughts_are_plain_english():
    import daily
    th = daily.content()["thoughts"]
    assert len(th) >= 30
    for t in th:
        assert t["en"].isascii() and len(t["en"]) < 120
    assert daily.quote_line("off") == "" and daily.quote_line("gita").startswith("🙏")
