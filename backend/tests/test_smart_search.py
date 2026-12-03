"""Medicines are found however the name is typed (spaces, dashes, brackets, capitals)."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_search_ignores_spaces_dashes_and_case(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    assert server.search_key("ARIP-MT 2 (TAB)") == "aripmt2tab"
    assert server.search_words("Arip Mt-2") == ["arip", "mt", "2"]
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        for n in ("ARIP MT 20 TAB", "ARIP-MT (TAB)", "ARIP-MT 2 (TAB)", "ARIP-MT 10", "DOLO 650", "PAN-D CAP"):
            c.post("/api/medicines", json={"name": n}, headers=a)

        names = lambda r: [m["name"] for m in r.json()]  # noqa: E731
        got = names(c.get("/api/medicines/suggest", params={"q": "Arip Mt 2"}, headers=e))
        assert got[0] == "ARIP-MT 2 (TAB)" and "ARIP MT 20 TAB" in got and "ARIP-MT 10" not in got
        assert set(names(c.get("/api/medicines/suggest", params={"q": "arip mt"}, headers=e))) == {
            "ARIP MT 20 TAB", "ARIP-MT (TAB)", "ARIP-MT 2 (TAB)", "ARIP-MT 10"}
        assert names(c.get("/api/medicines/suggest", params={"q": "aripmt2"}, headers=e))[0] == "ARIP-MT 2 (TAB)"
        assert names(c.get("/api/medicines/suggest", params={"q": "pand"}, headers=e)) == ["PAN-D CAP"]
        assert names(c.get("/api/medicines/suggest", params={"q": "  -- "}, headers=e)) == []
        # Medicine database search too
        assert set(names(c.get("/api/medicines", params={"q": "ARIP-mt"}, headers=a))) >= {"ARIP MT 20 TAB", "ARIP-MT 10"}
