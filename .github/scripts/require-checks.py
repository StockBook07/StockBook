"""Refuse a release when the required checks did not pass on that exact commit.

Usage: python require-checks.py <owner/repo> <commit sha>
Needs GH_TOKEN in the environment (the workflow's own token, read-only "checks" permission).
"""
import json
import subprocess
import sys

REQUIRED = ["Backend tests", "Python 3.9 start", "Frontend build and tests", "Secret scan"]


def main(repo: str, sha: str) -> int:
    out = subprocess.run(["gh", "api", "--paginate", f"repos/{repo}/commits/{sha}/check-runs?per_page=100",
                          "--jq", ".check_runs[] | {name, status, conclusion, completed_at}"],
                         capture_output=True, text=True, check=True).stdout
    runs = [json.loads(line) for line in out.splitlines() if line.strip()]
    latest = {}
    for r in runs:  # a re-run counts: keep the newest result per check
        if r["name"] not in latest or (r["completed_at"] or "") > (latest[r["name"]]["completed_at"] or ""):
            latest[r["name"]] = r
    bad = []
    for name in REQUIRED:
        r = latest.get(name)
        state = "missing" if not r else (r["conclusion"] or r["status"])
        print(f"{name}: {state}")
        if state != "success":
            bad.append(f"{name} ({state})")
    if bad:
        print("::error::Not released: these required checks did not pass on " + sha[:7] + ": " + ", ".join(bad))
        return 1
    print("All required checks passed on " + sha[:7])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
