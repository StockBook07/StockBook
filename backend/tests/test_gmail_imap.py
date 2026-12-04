"""The Gmail backup talks IMAP correctly (against a fake Gmail)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gmail_backup  # noqa: E402


class FakeGmail:
    boxes = {}

    def __init__(self, host, port, timeout=None):
        assert (host, port) == ("imap.gmail.com", 993)
        self.calls = []
        FakeGmail.last = self
        self.sel = None

    def login(self, user, pw):
        if pw != "good":
            raise gmail_backup.imaplib.IMAP4.error("AUTHENTICATIONFAILED")

    def create(self, name):
        self.boxes.setdefault(name, {})
        return "OK", [b""]

    def append(self, box, flags, date, msg):
        uid = max(self.boxes[box], default=0) + 1
        self.boxes[box][uid] = msg
        return "OK", [b""]

    def select(self, box):
        self.sel = box
        return "OK", [b"1"]

    def list(self):
        return "OK", [b'(\\HasNoChildren \\Trash) "/" "[Google Mail]/Bin"']

    def uid(self, cmd, *args):
        self.calls.append((cmd,) + args)
        if cmd == "SEARCH":
            return "OK", [" ".join(str(u) for u in self.boxes[self.sel]).encode()]
        if cmd == "STORE":
            for u in args[0].split(","):
                self.boxes[self.sel].pop(int(u))
        return "OK", [b""]

    def expunge(self):
        return "OK", [b""]

    def close(self):
        return "OK", [b""]

    def logout(self):
        return "BYE", [b""]


def test_upload_keeps_only_newest(monkeypatch):
    monkeypatch.setattr(gmail_backup.imaplib, "IMAP4_SSL", FakeGmail)
    for day in range(3):
        r = gmail_backup.upload("shop@gmail.com", "good", b"PK\x03\x04data%d" % day, f"b{day}.zip", "body")
    box = FakeGmail.boxes['"Stockbook Backup"']
    assert list(box) == [3] and b"b2.zip" in box[3] and r == {"removed": 1}
    assert ("COPY", "2", '"[Google Mail]/Bin"') in FakeGmail.last.calls  # older one went to Trash
    try:
        gmail_backup.upload("shop@gmail.com", "bad", b"x", "b.zip", "body")
        raise AssertionError("should fail")
    except RuntimeError as e:
        assert "app password" in str(e)
