"""Stockbook Tally audit, step 1 (on the laptop): reads StockBook's Tally records from the server. READ ONLY.

You type the passphrase of the server key yourself; it is not seen or saved by this program. The two small
programs it runs on the server (server_read.py, server_log_read.py) can only read. The answer is saved in
the results folder on this computer and is not sent anywhere else."""
import base64
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def settings():
    f = HERE / "audit-settings.txt"
    if not f.exists():
        raise SystemExit("STOPPED: audit-settings.txt is missing (it has host= and key= lines).")
    s = dict(l.strip().split("=", 1) for l in f.read_text(encoding="utf-8-sig").splitlines() if "=" in l)
    if not re.fullmatch(r"[a-z][a-z0-9_-]*@[A-Za-z0-9.-]+", s.get("host", "")):
        raise SystemExit("STOPPED: the host= line in audit-settings.txt is not right.")
    key = Path(s.get("key", "")).expanduser()
    if not key.is_file():
        raise SystemExit("STOPPED: the key file is not there: %s" % key)
    return s["host"], key


def part(name):
    code = base64.b64encode((HERE / name).read_bytes().replace(b"\r\n", b"\n")).decode()
    return 'python3 -I -B -c "$(echo %s | base64 -d)"' % code


def remote():
    return "cd /; sudo -u stockbook %s; sudo %s" % (part("server_read.py"), part("server_log_read.py"))


def check(text):
    """(records, problem)"""
    recs = []
    for line in text.splitlines():
        try:
            recs.append(json.loads(line))
        except ValueError:
            continue
    ends = [r for r in recs if r.get("k") == "end"]
    if len(ends) != 1:
        return recs, "The database part did not finish."
    if ends[0]["changes"] != 0:
        return recs, "The database part reported a change. Tell Claude."
    for kind, n in ends[0]["counts"].items():
        if sum(1 for r in recs if r.get("k") == kind) != n:
            return recs, "Some records did not arrive (%s)." % kind
    return recs, ""


def main():
    host, key = settings()
    print("Stockbook Tally audit, step 1 of 3.\nThis only READS from the Stockbook server. It changes nothing.\n"
          "Type the passphrase of the server key when asked. Nothing shows while you type.\n")
    r = subprocess.run(["ssh", "-i", str(key), "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none", "-o", "ControlMaster=no",
                        "-o", "ControlPath=none", "-o", "PreferredAuthentications=publickey", "-o", "StrictHostKeyChecking=yes",
                        "-o", "UpdateHostKeys=no", "-o", "ConnectTimeout=20", "-C", host, remote()], stdout=subprocess.PIPE)
    recs, problem = check(r.stdout.decode("utf-8", errors="replace"))
    if problem:
        print("\nSTOPPED: %s If the passphrase was mistyped, run this again." % problem)
        return 1
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    f = out / time.strftime("PRIVATE-stockbook-data-%Y-%m-%d-%H%M.jsonl")
    f.write_text("\n".join(json.dumps(x, ensure_ascii=True) for x in recs) + "\n", encoding="utf-8")
    counts = [x for x in recs if x.get("k") == "end"][0]["counts"]
    print("\nRead: " + ", ".join("%s %d" % kv for kv in counts.items()))
    if not any(x.get("k") == "log_end" for x in recs):
        print("The server log could not be read; everything else is there.")
    print("\nDONE. Saved in %s\nIt stays on this laptop: do not send it to anyone. Next: step 2 on the Tally computer." % f)
    return 0


if __name__ == "__main__":
    code = 1
    try:
        code = main()
    except SystemExit as e:
        print(e)
    if sys.stdin.isatty():
        input("\nPress Enter to close.")
    sys.exit(code)
