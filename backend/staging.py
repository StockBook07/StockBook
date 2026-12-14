"""Test server (staging) mode: STOCKBOOK_STAGING=1 in the service settings.

On a test server nothing may reach real people or real shops:
- emails (sign-up codes, alerts, reports) are not sent; they are written to staging-outbox.log in the data
  folder (readable only on the server), so a test shop can still be signed up;
- Gmail backups are off;
- the server never updates itself (it is moved to a new version by hand, with git, on the server);
- no phone app is copied or handed out;
- the Tally upload-script version it may hand out can be set for this server only (STOCKBOOK_AGENT_APPROVED),
  so a script version can be tried on the test server without approving it for real shops;
- every screen shows a STAGING / TEST band (from /api/health).
"""
import os
from datetime import datetime
from pathlib import Path

ON = os.environ.get("STOCKBOOK_STAGING") == "1"
LABEL = (os.environ.get("STOCKBOOK_STAGING_LABEL") or "STAGING / TEST — not a real shop").strip()[:80]


def agent_approved_override() -> str:
    """The Tally upload-script version this test server may hand out ('' = use Tally-Export/agent-release.json)."""
    return (os.environ.get("STOCKBOOK_AGENT_APPROVED") or "").strip()[:10] if ON else ""


def _outbox() -> Path:
    base = Path(os.environ.get("STOCKBOOK_DATA_DIR") or (Path(__file__).resolve().parent / "data"))
    return base / "staging-outbox.log"


def keep_email(to, subject: str, body: str) -> None:
    """Instead of sending: append the email to the outbox file (mode 600)."""
    path = _outbox()
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"----- {datetime.now():%Y-%m-%d %H:%M:%S}  to: {to}\nSubject: {subject}\n\n{body}\n\n")
    if new:
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
