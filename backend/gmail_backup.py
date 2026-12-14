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
SYSTEM_LABEL = "Stockbook System Backup"  # the encrypted whole-server backup (owner only)
SUBJECT = "Stockbook backup"
SYSTEM_SUBJECT = "Stockbook system backup"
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


def upload(user: str, password: str, data: bytes, filename: str, body: str, keep: int = 1,
           label: str = LABEL, subject: str = "", subtype: str = "zip") -> dict:
    """Puts the backup into the 'Stockbook Backup' label and moves older backups there to Trash."""
    import staging
    if staging.ON:
        raise RuntimeError("Gmail backup is off on the test server (staging)")
    imap = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=120)
    try:
        try:
            imap.login(user, password)
        except imaplib.IMAP4.error:
            raise RuntimeError("Gmail did not accept the login. Use a 16-letter app password made while signed in to "
                               f"{user} — not the normal password (Settings → Team accounts → Gmail app password).")
        subject = subject or SUBJECT
        imap.create(_quote(label))  # "already exists" is fine
        msg = EmailMessage()
        msg["Subject"] = f"{subject} {time.strftime('%d %b %Y %H:%M')}"
        msg["From"] = msg["To"] = user
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain="stockbook")
        msg["X-Stockbook-Backup"] = "1"
        msg.set_content(body)
        msg.add_attachment(data, maintype="application", subtype=subtype, filename=filename)
        _ok(imap.append(_quote(label), "(\\Seen)", imaplib.Time2Internaldate(time.time()), msg.as_bytes()),
            "Saving to Gmail failed")
        # Keep only the newest backup(s); older ones go to Trash
        _ok(imap.select(_quote(label)), f"Opening the {label} label failed")
        found = _ok(imap.uid("SEARCH", None, "SUBJECT", _quote(subject)), "Searching old backups failed")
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


def check_login(user: str, password: str):
    """Only signs in to Gmail (for the Test button). Raises with a clear message when it fails."""
    import staging
    if staging.ON:
        raise RuntimeError("Gmail backup is off on the test server (staging)")
    imap = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=30)
    try:
        try:
            imap.login(user, password)
        except imaplib.IMAP4.error:
            raise RuntimeError("Gmail did not accept this address and app password. Make the app password while signed in "
                               f"to {user} (myaccount.google.com → Security → App passwords), copy all 16 letters, and try again.")
    finally:
        try:
            imap.logout()
        except Exception:
            pass
