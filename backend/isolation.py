"""Restore / test copy mode (STOCKBOOK_ISOLATED=1).

A copy of Stockbook opened from a backup must never act as the real shop: no emails, no Gmail
backups, no Tally pulls, no Gemini, no updates, no messages to HQ. In this mode every background
job is off and the process refuses any network connection that is not to this computer itself.
"""
import ipaddress
import os
import socket

ON = os.environ.get("STOCKBOOK_ISOLATED") == "1"
MESSAGE = "This is a restore / test copy of Stockbook: it does not connect to the internet"


class Blocked(ConnectionRefusedError):
    pass


def _local(address) -> bool:
    host = address[0] if isinstance(address, tuple) else address
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return False


def install():
    if not ON:
        return
    os.environ["STOCKBOOK_NO_BACKGROUND"] = "1"
    if getattr(socket.socket, "_sb_isolated", False):
        return
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and not _local(address):
            raise Blocked(MESSAGE)
        return real_connect(self, address)

    def connect_ex(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and not _local(address):
            raise Blocked(MESSAGE)
        return real_connect_ex(self, address)

    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex
    socket.socket._sb_isolated = True
