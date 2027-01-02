"""Data export (Prompt 4, Batch 4.6): open files, complete, safe to open, no secrets."""
import csv
import importlib.util
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import export_data
from tests.test_categories_photos_sync import make_app, logins

spec = importlib.util.spec_from_file_location("check_export", Path(__file__).resolve().parents[2] / "tools" / "check_export.py")
check_export = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_export)


@pytest.fixture()
def shop(tmp_path, monkeypatch):
    server = make_app(tmp_path, monkeypatch)
    with TestClient(server.app) as c:
        a, e, _ = logins(c)
        with server.open_db() as conn:
            conn.execute("INSERT INTO suppliers (id, name, phone) VALUES ('s1', '=HYPERLINK(\"http://x\")', '9811111111')")
            conn.execute("INSERT INTO medicines (id, name, company, default_supplier_id, mrp) VALUES ('m1', 'DOLO \"650\", ₹', 'हिंदी', 's1', '-5')")
            conn.execute("INSERT INTO medicine_suppliers (medicine_id, supplier_id) VALUES ('m1', 's1'), ('m1', 'deleted-one')")
            conn.execute("INSERT INTO credit_customers (id, name, phone, note, created_at) VALUES "
                         "('c1', 'Ramesh 98765 43210', '9876543210', 'call +91-9876543210 or 09876543210, bill 1234567890', '2027-01-01T00:00:00+00:00')")
            conn.execute("INSERT INTO credit_entries (id, customer_id, kind, amount, note, date, created_at) VALUES "
                         "('e1', 'c1', 'gave', 1250.5, '@SUM(A1)', '2027-01-01', '2027-01-01T00:00:00+00:00'),"
                         "('e2', 'c1', 'got', 50, 'two\nlines', '2027-01-01', '2027-01-01T00:00:00+00:00')")
            conn.execute("INSERT INTO h1_register (id, date, patient, address, doctor, medicine_name, quantity, batch, bill_no, created_at, added_by_name) "
                         "VALUES ('h1', '2027-01-01', 'Sita', '12 Secret Street', 'Dr. A', 'X', '1', '', '', '2027-01-01T00:00:00+00:00', 'O')")
            conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('tally_push_key', 'TOPSECRETKEY')")
        yield c, a, e, server, tmp_path


def _get(c, a, tmp_path, **body):
    r = c.post("/api/export/data", json=body, headers=a)
    assert r.status_code == 200, r.text
    path = tmp_path / "export.zip"
    path.write_bytes(r.content)
    return path, zipfile.ZipFile(io.BytesIO(r.content)), r


def test_every_table_and_column_is_exported_or_left_out_for_a_reason(shop):
    *_, server, _ = shop
    listed = {t: set(cols) for t, _, cols in export_data.FILES.values()}
    with server.open_db() as conn:
        for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
            if t in export_data.LEFT_OUT:
                assert t not in listed
                continue
            for col in export_data._columns(conn, t):
                assert (col in listed.get(t, ())) != (f"{t}.{col}" in export_data.LEFT_OUT), f"{t}.{col}"
        for t, cols in listed.items():
            assert cols <= export_data._columns(conn, t), t


def test_the_export_is_complete_and_checks_itself(shop):
    c, a, _, server, tmp = shop
    path, z, r = _get(c, a, tmp)
    assert r.headers["cache-control"] == "no-store" and "stockbook-data-" in r.headers["content-disposition"]
    assert check_export.check(str(path)) == []
    m = json.loads(z.read("manifest.json"))
    assert m["schema_version"] == "1.0" and m["currency"] == "INR" and m["app_build"] == server.BUILD_ID
    files = {f["file"]: f for f in m["files"]}
    assert files["credit_entries.csv"]["records"] == 2 and files["credit_entries.csv"]["identified_by"] == ["id"]
    assert all(col["about"] and col["kind"] in m["column_kinds"] for f in m["files"] for col in f["columns"])
    links = {x["column"]: x for x in files["medicine_suppliers.csv"]["relationships"]}
    assert links["supplier_id"]["points_to"] == "suppliers.csv" and links["supplier_id"]["rows_whose_record_was_deleted"] == 1
    med = check_export.read(z, "medicines.csv")[-1]
    assert (med["name"], med["company"], med["mrp"]) == ('DOLO "650", ₹', "हिंदी", "-5")
    assert [x["amount"] for x in check_export.read(z, "credit_entries.csv")] == ["1250.5", "50"]
    assert check_export.read(z, "credit_entries.csv")[1]["note"] == "two\nlines"


def test_excel_runs_nothing(shop):
    c, a, _, _, tmp = shop
    _, z, _ = _get(c, a, tmp)
    numbers = {(f["file"], i) for f in json.loads(z.read("manifest.json"))["files"] for i, col in enumerate(f["columns"])
               if col["kind"] in ("number", "money", "yes_no")}
    for n in z.namelist():
        if n.endswith(".csv"):
            for r in csv.reader(io.StringIO(z.read(n).decode("utf-8-sig"), newline="")):
                for i, cell in enumerate(r):
                    assert (n, i) in numbers or not cell.lstrip().startswith(("=", "+", "-", "@")), (n, cell)
    assert check_export.read(z, "suppliers.csv")[-1]["name"] == '=HYPERLINK("http://x")'  # and it can be got back


@pytest.mark.parametrize("text", ["=1", "+1", "-1", "@a", "\t=1", "\r=1", "\n=1", "  =1", "'a", "''=1", "＝1", " \u00a0-1"])
def test_protected_text_comes_back_as_it_was(text):
    safe = export_data.safe_text(text)
    assert safe == "'" + text and check_export.original(safe) == text
    assert export_data.safe_text("PAN-D 1=2") == "PAN-D 1=2"


def test_phone_numbers_only_when_asked_with_the_password(shop):
    c, a, _, server, tmp = shop
    _, z, _ = _get(c, a, tmp)
    everything = b"".join(z.read(n) for n in z.namelist())
    assert b"43210" not in everything and b"Secret Street" not in everything
    cust = check_export.read(z, "credit_customers.csv")[0]
    assert cust["phone"] == "" and cust["name"] == "Ramesh [phone hidden]"
    assert cust["note"] == "call [phone hidden] or [phone hidden], bill 1234567890"
    assert b"9811111111" in everything  # a firm's number is not a customer's
    assert json.loads(z.read("manifest.json"))["customer_phone_numbers_and_addresses"] == "left out"

    assert c.post("/api/export/data", json={"customer_phones": True}, headers=a).status_code == 403
    assert c.post("/api/export/data", json={"customer_phones": True, "admin_password": "wrong"}, headers=a).status_code == 403
    path, z, _ = _get(c, a, tmp, customer_phones=True, admin_password=server.os.environ["ADMIN_PASSWORD"])
    cust = check_export.read(z, "credit_customers.csv")[0]
    assert cust["phone"] == "9876543210" and cust["name"] == "Ramesh 98765 43210"
    assert check_export.read(z, "h1_register.csv")[0]["address"] == "12 Secret Street" and check_export.check(str(path)) == []
    with server.open_db() as conn:
        noted = [r[0] for r in conn.execute("SELECT action FROM activity WHERE action LIKE 'Exported%' ORDER BY at")]
        assert noted == ["Exported the shop's data", "Exported the shop's data with customers' phone numbers"]  # the refused ones made nothing
        assert set(noted) <= set(server.SECURITY_ACTIONS)
        conn.execute("DELETE FROM activity")
        assert conn.execute("SELECT count(*) FROM activity WHERE action LIKE 'Exported%'").fetchone()[0] == 2  # kept


def test_no_secrets_and_only_the_owner(shop):
    c, a, e, server, tmp = shop
    _, z, _ = _get(c, a, tmp, customer_phones=True, admin_password=server.os.environ["ADMIN_PASSWORD"])
    everything = b"".join(z.read(n) for n in z.namelist())
    with server.open_db() as conn:
        for h in conn.execute("SELECT password_hash FROM users"):
            assert h[0].encode() not in everything
        secrets = [r[0] for r in conn.execute("SELECT value FROM settings WHERE length(value) > 10 AND (key LIKE '%key%' OR key LIKE '%password%' OR key LIKE '%secret%')")]
    assert "TOPSECRETKEY" in secrets and not [s for s in secrets if s.encode() in everything]
    c.cookies.clear()
    assert c.post("/api/export/data", json={}, headers=e).status_code == 403
    assert c.post("/api/export/data", json={}).status_code == 401


def test_a_changed_export_is_noticed(shop):
    c, a, _, _, tmp = shop
    path, z, _ = _get(c, a, tmp)
    changed = tmp / "changed.zip"
    with zipfile.ZipFile(changed, "w") as out:
        for n in z.namelist():
            out.writestr(n, z.read(n).replace(b"1250.5", b"12500.5"))
    assert check_export.check(str(changed)) == ["credit_entries.csv: was changed"]


def test_one_export_at_a_time_and_each_shop_gets_its_own(shop):
    c, a, _, server, tmp = shop
    with server._data_export_making:
        assert c.post("/api/export/data", json={}, headers=a).status_code == 429
    sid = server.shops.create("Other", "Owner", "9876500000", "o@example.com")
    with server.shops.use(sid):
        server.shops.folder(sid).mkdir(parents=True, exist_ok=True)
        server.init_db()
        with server.open_db() as conn:
            conn.execute("INSERT INTO medicines (id, name) VALUES ('other', 'OTHERMYCIN')")
    _, z, _ = _get(c, a, tmp)
    assert b"OTHERMYCIN" not in z.read("medicines.csv")
