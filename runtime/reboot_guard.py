"""Reboot after repeated service failures, without looping forever.

systemd resets its start limit when the Pi boots, so a crash that survives a
reboot would otherwise reboot again without end. This guard records automatic
reboots in logs/reboot_counter.json and stops rebooting after MAX_REBOOTS
within REBOOT_WINDOW_HOURS.
"""

import logging
import os
import subprocess
import sys

script_dir = os.path.dirname(os.path.abspath(__file__))
project_dir = os.path.dirname(script_dir)
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from config.constants import MAX_REBOOTS  # noqa: E402

from runtime.startup import get_reboot_count, increment_reboot_count  # noqa: E402

logger = logging.getLogger(__name__)


def allow_automatic_reboot() -> bool:
    """Record this failure and return whether another automatic reboot is allowed."""
    if get_reboot_count() >= MAX_REBOOTS:
        logger.error(
            "Automatic reboot limit reached (%s). Leaving the failed service stopped.",
            MAX_REBOOTS,
        )
        return False
    increment_reboot_count()
    return True


def main() -> int:
    os.chdir(project_dir)
    if not allow_automatic_reboot():
        return 0
    subprocess.run(["shutdown", "-r", "now"], check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
