"""Stockbook Tally audit, server log part. READ ONLY: only asks journalctl, writes nothing.
The app logs only refused or failed requests, so this shows which uploads failed, and when.
Addresses are replaced by "computer 1, 2, ..."; message texts are not printed."""
import collections
import json
import re
import subprocess

SINCE = "2026-12-01"


def main():
    p = subprocess.Popen(["journalctl", "-u", "stockbook.service", "--since", SINCE, "--no-pager", "-q", "-o", "short-iso"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")
    first = last = ""
    who, hits = {}, collections.Counter()
    for line in p.stdout:
        stamp = line[:19]
        first = first or stamp
        last = stamp
        m = re.search(r'(\d+\.\d+\.\d+\.\d+|[0-9a-f:]{6,}):\d+ - "(GET|POST) (/api/tally/[a-z-]+)[^"]*" (\d{3})', line)
        if m:
            pc = who.setdefault(m.group(1), "computer %d" % (len(who) + 1))
            hits[(stamp[:10], pc, m.group(2) + " " + m.group(3), int(m.group(4)))] += 1
            continue
        m = re.search(r" - stockbook - (ERROR|WARNING|INFO) - (?=.*Tally)", line)
        if m:
            hits[(stamp[:10], "server", "log line about Tally: " + m.group(1), 0)] += 1
        elif re.search(r"Started stockbook\.service|Started .*[Ss]tockbook", line):
            hits[(stamp[:10], "server", "app started", 0)] += 1
        elif "Out of memory" in line or "oom-kill" in line:
            hits[(stamp[:10], "server", "out of memory", 0)] += 1
    p.wait()
    print(json.dumps({"k": "log_range", "first": first, "last": last}))
    for (day, pc, what, code), n in sorted(hits.items()):
        print(json.dumps({"k": "log", "day": day, "who": pc, "what": what, "code": code, "n": n}))
    print(json.dumps({"k": "log_end"}))


main()
