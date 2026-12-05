"""Tell the display process (main/mbta_stream.py) that settings were saved.

The web interface and the display run as two separate processes (see
runtime/startup.py), so the web app cannot call into the display directly.
Instead the display writes its PID to a file and the web app sends it SIGUSR1
after saving. The display reacts by refreshing the board from the API and
restarting its stream (see MBTAStream._on_settings_signal).

Safety: a stale PID file could point at an unrelated process that reused the
PID, and SIGUSR1's default action is to terminate. So we only signal a PID
whose /proc cmdline really is mbta_stream.py, and do nothing where /proc or
SIGUSR1 are unavailable (e.g. macOS/Windows development).
"""

import logging
import os
import signal
from typing import Optional

logger = logging.getLogger(__name__)

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PID_FILE = os.path.join(_PROJECT_ROOT, 'logs', 'mbta_stream.pid')

# None on platforms without SIGUSR1 (Windows).
RELOAD_SIGNAL: Optional[int] = getattr(signal, 'SIGUSR1', None)

_STREAM_SCRIPT_NAME = 'mbta_stream.py'


def write_pid_file() -> None:
    """Record this process's PID so the web app can signal it."""
    try:
        os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
        with open(PID_FILE, 'w', encoding='utf-8') as f:
            f.write(str(os.getpid()))
    except OSError as e:
        logger.warning("Could not write %s: %s", PID_FILE, e)


def remove_pid_file() -> None:
    """Remove the PID file, but only if it still names this process."""
    try:
        with open(PID_FILE, 'r', encoding='utf-8') as f:
            if f.read().strip() != str(os.getpid()):
                return
        os.remove(PID_FILE)
    except OSError:
        pass


def _is_stream_process(pid: int) -> bool:
    """True if /proc says `pid` is running mbta_stream.py."""
    try:
        with open(f'/proc/{pid}/cmdline', 'rb') as f:
            cmdline = f.read().decode('utf-8', errors='replace')
    except OSError:
        return False
    return _STREAM_SCRIPT_NAME in cmdline


def notify_settings_changed() -> bool:
    """Ask the display process to apply saved settings now.

    Never raises. Returns True if a signal was sent. A False return is
    harmless: the display still picks the change up on its next stream event.
    """
    if RELOAD_SIGNAL is None:
        return False
    try:
        with open(PID_FILE, 'r', encoding='utf-8') as f:
            pid = int(f.read().strip())
        if not _is_stream_process(pid):
            logger.info("Display process %s not found; settings apply on its next event.", pid)
            return False
        os.kill(pid, RELOAD_SIGNAL)
        return True
    except (OSError, ValueError) as e:
        logger.info("Could not signal display process (%s); settings apply on its next event.", e)
        return False
