"""Tell systemd the display process is alive.

WatchdogSec restarts the service when these notices stop. A manual run has no
NOTIFY_SOCKET, so the calls do nothing there.
"""

import os
import socket


def notify(message: str) -> None:
    address = os.environ.get("NOTIFY_SOCKET")
    if not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect(address)
            sock.sendall(message.encode())
    except OSError:
        return


def watchdog() -> None:
    notify("WATCHDOG=1")
