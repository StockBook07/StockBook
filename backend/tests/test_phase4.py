import sqlite3
import sys
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_categories_photos_sync import make_app, logins, seen  # noqa: E402


def _act(c, a, action):
    return next(x for x in c.get("/api/activity", headers=a).json() if x["action"] == action)


def test_rates_and_schemes(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    import rates
    assert rates.parse_scheme("10+1") == (10, 1) and rates.parse_scheme("10%") is None
    assert rates.effective_rate(110, "10+1") == 100 and rates.effective_rate(50, "") == 50
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        ram = c.post("/api/suppliers", json={"name": "Ramesh Pharma"}, headers=a).json()["id"]
        gup = c.post("/api/suppliers", json={"name": "Gupta Medicos"}, headers=a).json()["id"]
        dolo = c.post("/api/logs", json={"medicine_name": "Dolo 650", "quantity": "1", "category": "ethical"}, headers=e).json()["id"]
        board = {l["id"]: l for l in c.get("/api/logs", headers=a).json()}
        assert board[dolo]["rates"] is None

        # From a Tally bill: 10 + 1 free (Tally's quantity: 11) at ₹33 -> ₹30 a strip
        today = date.today().strftime("%Y-%m-%d")
        db = sqlite3.connect(str(tmp_path / "stockbook.db"))
        db.execute("INSERT INTO purchase_lines (bill_key, line, date, party, item, item_key, qty, free_qty, rate, amount)"
                   " VALUES ('b1', 0, ?, 'RAMESH PHARMA', 'DOLO-650 TAB', 'dolo650tab', 11, 1, 33, 330)", (today,))
        db.execute("INSERT INTO purchase_lines (bill_key, line, date, party, item, item_key, qty, free_qty, rate, amount)"
                   " VALUES ('b2', 0, '2020-01-01', 'RAMESH PHARMA', 'Dolo 650', 'dolo650', 10, 0, 1, 10)")  # too old
        db.execute("INSERT INTO purchase_lines (bill_key, line, date, party, item, item_key, qty, free_qty, rate, amount)"
                   " VALUES ('b3', 0, ?, 'RAMESH PHARMA', 'Dolo 650', 'dolo650', 11, 1, 33, 330)", (today,))
        db.commit()
        db.close()
        r = c.get("/api/rates", params={"name": "Dolo 650"}, headers=a).json()
        assert [(x["supplier"], x["rate"], x["scheme"], x["effective"], x["source"]) for x in r["rates"]] == \
            [("Ramesh Pharma", 33, "10+1", 30, "tally")]

        # Typed by hand: Gupta ₹31 flat is dearer than Ramesh's ₹30 with the scheme
        assert c.post("/api/rates", json={"medicine_name": "Dolo 650", "supplier_id": gup, "rate": 31, "scheme": "ten"}, headers=a).status_code == 400
        assert c.post("/api/rates", json={"medicine_name": "Dolo 650", "supplier_id": gup, "rate": 0}, headers=a).status_code == 400
        assert c.post("/api/rates", json={"medicine_name": "Dolo 650", "supplier_id": gup, "rate": 31}, headers=e).status_code == 403
        r = c.post("/api/rates", json={"medicine_name": "Dolo 650", "supplier_id": gup, "rate": 31}, headers=a).json()
        assert [x["supplier"] for x in r["rates"]] == ["Ramesh Pharma", "Gupta Medicos"] and r["best"]["effective"] == 30
        # A new quote with a scheme replaces the old one and is now cheapest (31 x 5/6 = 25.83)
        r = c.post("/api/rates", json={"medicine_name": "Dolo 650", "supplier_id": gup, "rate": 31, "scheme": "5 + 1"}, headers=a).json()
        assert r["best"]["supplier"] == "Gupta Medicos" and r["best"]["effective"] == 25.83 and r["best"]["scheme"] == "5+1"
        assert len(r["rates"]) == 2

        # The board shows the cheapest; employees never see rates
        board = {l["id"]: l for l in c.get("/api/logs", headers=a).json()}
        assert board[dolo]["rates"]["best"]["supplier_id"] == gup and board[dolo]["rates"]["count"] == 2
        assert all("rates" not in l for l in c.get("/api/logs", headers=e).json())
        assert c.get("/api/rates", params={"name": "Dolo 650"}, headers=e).status_code == 403

        # Delete the typed one; undo brings it back
        rid = r["best"]["id"]
        r = c.delete(f"/api/rates/{rid}", headers=a).json()
        assert [x["supplier"] for x in r["rates"]] == ["Ramesh Pharma"]
        assert c.post(f"/api/activity/{_act(c, a, 'Deleted a supplier rate')['id']}/undo", headers=a).json()["ok"]
        assert len(c.get("/api/rates", params={"name": "Dolo 650"}, headers=a).json()["rates"]) == 2


def test_supplier_link(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _m = logins(c)
        ram = c.post("/api/suppliers", json={"name": "Ramesh Pharma"}, headers=a).json()["id"]
        kis = c.post("/api/suppliers", json={"name": "Kishoram"}, headers=a).json()["id"]
        c.put("/api/daily", json={"shop_name": "Shree Medical"}, headers=a)
        med = c.post("/api/medicines", json={"name": "Dolo 650", "default_supplier_id": ram}, headers=a).json()
        dolo = c.post("/api/logs", json={"medicine_id": med["id"], "medicine_name": "Dolo 650", "quantity": "1", "order_qty": "10 strips", "category": "ethical"}, headers=e).json()["id"]
        pan = c.post("/api/logs", json={"medicine_name": "Azee 500", "quantity": "Nil", "category": "generic"}, headers=e).json()["id"]

        assert c.get(f"/api/supplier-links/{ram}", headers=a).json()["token"] is None
        assert c.post(f"/api/supplier-links/{ram}", json={}, headers=e).status_code == 403
        tok = c.post(f"/api/supplier-links/{ram}", json={}, headers=a).json()["token"]
        assert len(tok) >= 20 and c.post(f"/api/supplier-links/{ram}", json={}, headers=a).json()["token"] == tok

        # The supplier opens it with no login: their own list first, nothing about other suppliers
        c.cookies.clear()
        page = c.get(f"/api/link/{tok}").json()
        assert page["shop"] == "Shree Medical" and page["supplier"] == "Ramesh Pharma"
        assert [(x["name"], x["your_list"], x["required"]) for x in page["items"]] == [("Dolo 650", True, "10 strips"), ("Azee 500", False, "")]
        assert "Kishoram" not in str(page)
        assert c.put(f"/api/link/{tok}/offer", json={"log_id": pan, "on": True}).json()["mine"]
        assert c.get(f"/api/supplier-links/{ram}", headers=a).json()["opened_at"]
        board = {l["id"]: l for l in c.get("/api/logs", headers=a).json()}
        assert board[pan]["offers"] == [{"id": ram, "name": "Ramesh Pharma"}]

        # Ordered items leave the page and can't be ticked
        c.put(f"/api/logs/{dolo}/order", json={"supplier_id": ram}, headers=a)
        assert [x["name"] for x in c.get(f"/api/link/{tok}").json()["items"]] == ["Azee 500"]
        assert c.put(f"/api/link/{tok}/offer", json={"log_id": dolo, "on": True}).status_code == 404

        # A new link: the old address stops working; turning it off stops the new one
        new = c.post(f"/api/supplier-links/{ram}", json={"renew": True}, headers=a).json()["token"]
        assert new != tok and c.get(f"/api/link/{tok}").status_code == 404
        assert c.get(f"/api/link/{new}").status_code == 200
        c.delete(f"/api/supplier-links/{ram}", headers=a)
        assert c.get(f"/api/link/{new}").status_code == 404
        # Guessing links is blocked after a few tries
        codes = [c.get(f"/api/link/guess{i}").status_code for i in range(10)]
        assert codes[-1] == 429
        assert kis


def test_credit_book(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, m = logins(c)
        assert c.post("/api/credit/customers", json={"name": "  "}, headers=e).status_code == 400
        sk = c.post("/api/credit/customers", json={"name": "Sunita  Kumari", "phone": "+91 98765-43210"}, headers=e).json()
        assert sk["name"] == "Sunita Kumari" and sk["phone"] == "9876543210" and sk["balance"] == 0
        assert c.post("/api/credit/customers", json={"name": "sunita kumari", "phone": "9876543210"}, headers=a).status_code == 409
        rk = c.post("/api/credit/customers", json={"name": "Ramesh"}, headers=a).json()

        assert c.post("/api/credit/entries", json={"customer_id": sk["id"], "kind": "gave", "amount": 0}, headers=e).status_code == 400
        assert c.post("/api/credit/entries", json={"customer_id": sk["id"], "kind": "lent", "amount": 5}, headers=e).status_code == 400
        x = c.post("/api/credit/entries", json={"customer_id": sk["id"], "kind": "gave", "amount": 1250.5, "note": "BP medicines"}, headers=e).json()
        assert x["balance"] == 1250.5 and x["history"][0]["by_name"] == "Ravi"
        x = c.post("/api/credit/entries", json={"customer_id": sk["id"], "kind": "got", "amount": 250.5}, headers=e).json()
        assert x["balance"] == 1000 and len(x["history"]) == 2
        c.post("/api/credit/entries", json={"customer_id": rk["id"], "kind": "gave", "amount": 300}, headers=a)

        book = c.get("/api/credit", headers=e).json()
        assert book["total_due"] == 1300 and book["owing"] == 2
        assert [p["name"] for p in book["customers"]] == ["Sunita Kumari", "Ramesh"]

        # Staff delete only their own fresh entry; others ask the admin
        own = x["history"][0]["id"]
        assert c.delete(f"/api/credit/entries/{own}", headers=m).status_code == 403
        assert c.delete(f"/api/credit/entries/{own}", headers=e).json()["balance"] == 1250.5
        # Undo from Activity puts it back
        assert c.post(f"/api/activity/{_act(c, a, 'Credit book: deleted entry')['id']}/undo", headers=a).json()["ok"]
        assert c.get(f"/api/credit/customers/{sk['id']}", headers=e).json()["balance"] == 1000

        # Only the admin removes a customer (with their entries)
        assert c.delete(f"/api/credit/customers/{rk['id']}", headers=e).status_code == 403
        assert c.delete(f"/api/credit/customers/{rk['id']}", headers=a).status_code == 409  # an older app copy doesn't show what goes
        now = c.get(f"/api/credit/customers/{rk['id']}", headers=a).json()
        assert c.delete(f"/api/credit/customers/{rk['id']}", headers={**a, **seen(balance=now["balance"], entries=now["entries"])}).json()["ok"]
        assert c.get("/api/credit", headers=a).json()["total_due"] == 1000
        assert "₹300 was due" in _act(c, a, "Credit book: removed customer")["details"]

        assert c.post(f"/api/credit/customers/{sk['id']}/reminded", headers=e).json()["reminded_at"]
        assert c.patch(f"/api/credit/customers/{sk['id']}", json={"note": "Pays on the 1st"}, headers=e).json()["note"] == "Pays on the 1st"

    import credit
    assert credit.money(1234567.5) == "12,34,567.50" and credit.money(500) == "500"
