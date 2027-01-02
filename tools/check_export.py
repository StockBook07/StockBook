"""Checks a Stockbook data export without Stockbook: checksums, counts, columns, identifiers, relationships.
    python check_export.py stockbook-data-....zip        (Python 3.8 or newer, nothing to install)"""
import csv
import hashlib
import io
import json
import sys
import zipfile


def original(text: str) -> str:
    """The text as it is in Stockbook: one ' in front only protects Excel (see manifest.json, formula_protection)."""
    return text[1:] if text.startswith("'") else text


def read(z: zipfile.ZipFile, name: str) -> list:
    rows = list(csv.reader(io.StringIO(z.read(name).decode("utf-8-sig"), newline="")))
    return [dict(zip(rows[0], (original(c) for c in r))) for r in rows[1:]]


def check(path: str) -> list:
    """What is wrong with this export ([] = nothing)."""
    wrong = []
    with zipfile.ZipFile(path) as z:
        body = z.read("manifest.json")
        if z.read("manifest.sha256").split()[0].decode() != hashlib.sha256(body).hexdigest():
            wrong.append("manifest.json was changed")
        m = json.loads(body)
        if m["schema_version"].split(".")[0] != "1":
            return wrong + [f"this checker knows version 1, the export is {m['schema_version']}"]
        if hashlib.sha256(z.read("README.txt")).hexdigest() != m["readme_sha256"]:
            wrong.append("README.txt was changed")
        known = {f["file"] for f in m["files"]} | {"README.txt", "manifest.json", "manifest.sha256"}
        wrong += [f"{n}: not in the list of files" for n in z.namelist() if n not in known]
        data = {}
        for f in m["files"]:
            name = f["file"]
            if name not in z.namelist():
                wrong.append(f"{name}: missing")
                continue
            raw = z.read(name)
            if hashlib.sha256(raw).hexdigest() != f["sha256"] or len(raw) != f["bytes"]:
                wrong.append(f"{name}: was changed")
            head = next(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
            if head != [c["name"] for c in f["columns"]]:
                wrong.append(f"{name}: other columns than listed")
            data[name] = rows = read(z, name)
            if len(rows) != f["records"]:
                wrong.append(f"{name}: {len(rows)} records instead of {f['records']}")
            keys = [tuple(r.get(k) for k in f["identified_by"]) for r in rows]
            if f["identified_by"] and len(set(keys)) != len(keys):
                wrong.append(f"{name}: an identifier is there twice")
        for f in m["files"]:
            for link in f["relationships"]:
                if f["file"] in data and link["points_to"] in data:
                    there = {r[link["its_column"]] for r in data[link["points_to"]]}
                    lost = sum(1 for r in data[f["file"]] if r[link["column"]] and r[link["column"]] not in there)
                    if lost != link["rows_whose_record_was_deleted"]:
                        wrong.append(f"{f['file']}: {lost} rows point to nothing in {link['points_to']}")
        if sum(f["records"] for f in m["files"]) != m["records"]:
            wrong.append("the total number of records is not right")
    return wrong


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    found = check(sys.argv[1])
    print("\n".join(found) if found else "All fine: every file, count, identifier and relationship is as listed.")
    sys.exit(1 if found else 0)
