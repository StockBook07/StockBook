import sys
from pathlib import Path
from urllib.parse import quote

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins  # noqa: E402


def test_every_batch_of_a_medicine_matches(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        first = "0108901234567890172703311 0AB12".replace(" ", "")  # QR on batch AB12
        assert c.get(f"/api/barcodes/{quote(first, safe='')}", headers=e).status_code == 404
        r = c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "2", "category": "Ethical", "barcode": first}, headers=e)
        assert r.status_code == 200

        # Next batch, a different serial number, the printed form, a web link, and the plain box barcode: same medicine
        for code in ["01089012345678901728013110ZX99\x1d21SER0001", "(01)08901234567890(17)281231(10)QQ1",
                     "https://id.gs1.org/01/08901234567890/10/XY7?17=290101", "8901234567890"]:
            found = c.get(f"/api/barcodes/{quote(code, safe='')}", headers=e)
            assert found.status_code == 200, code
            assert found.json()["medicine_name"] == "Dolo 650"

        # Another product is still new
        assert c.get("/api/barcodes/8909999999999", headers=e).status_code == 404

        # A brand's own QR link (not GS1) is remembered as it is, slashes and all
        link = "https://brand.example.com/v/AB12CD34"
        assert c.get(f"/api/barcodes/{quote(link, safe='')}", headers=e).status_code == 404
        c.post("/api/logs", json={"medicine_name": "Pan 40", "quantity": "1", "category": "Ethical", "barcode": link}, headers=e)
        assert c.get(f"/api/barcodes/{quote(link, safe='')}", headers=e).json()["medicine_name"] == "Pan 40"
