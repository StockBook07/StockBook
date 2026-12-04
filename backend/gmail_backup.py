"""Daily backup into the owner's Gmail.

The backup zip is put straight into a Gmail label (folder) "Stockbook Backup" over IMAP,
with the Gmail address and an app password, so nothing lands in the inbox.
Only the newest backup is kept there: older ones go to Gmail's Trash
(Gmail empties Trash after 30 days, so a bad night can still be undone).
"""
import imaplib
import re
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

LABEL = "Stockbook Backup"
SUBJECT = "Stockbook backup"
MAX_ATTACHMENT = 18 * 1024 * 1024  # Gmail takes messages up to 25 MB; base64 makes the file 1/3 bigger


def _quote(name: str) -> str:
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _ok(res, what: str):
    typ, data = res
    if typ != "OK":
        detail = b" ".join(d for d in data if isinstance(d, bytes)).decode(errors="replace")
        raise RuntimeError(f"{what}: {detail or typ}")
    return data


def _trash_folder(imap) -> str:
    """Gmail's Trash folder (its name depends on the language / country, e.g. [Google Mail]/Trash)."""
    typ, data = imap.list()
    for line in data or []:
        text = line.decode(errors="replace") if isinstance(line, bytes) else str(line)
        if "\\Trash" in text:
            m = re.search(r'"([^"]+)"\s*$', text) or re.search(r"\s(\S+)\s*$", text)
            if m:
                return m.group(1)
    return "[Gmail]/Trash"


def upload(user: str, password: str, data: bytes, filename: str, body: str, keep: int = 1) -> dict:
    """Puts the backup into the 'Stockbook Backup' label and moves older backups there to Trash."""
    imap = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=120)
    try:
        try:
            imap.login(user, password)
        except imaplib.IMAP4.error as e:
            raise RuntimeError("Gmail did not accept the login. Use the Gmail address and a 16-letter app password "
                               f"(not the normal password). ({e})")
        imap.create(_quote(LABEL))  # "already exists" is fine
        msg = EmailMessage()
        msg["Subject"] = f"{SUBJECT} {time.strftime('%d %b %Y %H:%M')}"
        msg["From"] = msg["To"] = user
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain="stockbook")
        msg["X-Stockbook-Backup"] = "1"
        msg.set_content(body)
        msg.add_attachment(data, maintype="application", subtype="zip", filename=filename)
        _ok(imap.append(_quote(LABEL), "(\\Seen)", imaplib.Time2Internaldate(time.time()), msg.as_bytes()),
            "Saving to Gmail failed")
        # Keep only the newest backup(s); older ones go to Trash
        _ok(imap.select(_quote(LABEL)), "Opening the Stockbook Backup label failed")
        found = _ok(imap.uid("SEARCH", None, "SUBJECT", _quote(SUBJECT)), "Searching old backups failed")
        uids = sorted(int(u) for u in (found[0] or b"").split())
        old = uids[:-keep] if keep > 0 else uids
        if old:
            ids = ",".join(str(u) for u in old)
            imap.uid("COPY", ids, _quote(_trash_folder(imap)))
            imap.uid("STORE", ids, "+FLAGS", "(\\Deleted)")
            imap.expunge()
        imap.close()
        return {"removed": len(old)}
    finally:
        try:
            imap.logout()
        except Exception:
            pass
