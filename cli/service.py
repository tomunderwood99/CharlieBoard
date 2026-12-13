"""Systemd service control for CharlieBoard."""

import os
import subprocess
import sys

_DISPLAY_SERVICE = "mbta_display.service"
_WEB_SERVICE = "mbta_web.service"
_MONITOR_SERVICE = "mbta_monitor.service"


def restart_display_services() -> bool:
    """Restart display, web, and monitor services (used by `charlieboard reboot`).

    Returns:
        True if the services restarted successfully, False otherwise
    """
    commands = [
        ["systemctl", "restart", _DISPLAY_SERVICE],
        ["systemctl", "restart", _WEB_SERVICE],
        ["systemctl", "restart", _MONITOR_SERVICE],
    ]
    # A normal user cannot restart system services. sudo asks for the password
    # on the terminal. Already running as root, including under sudo, skips that.
    as_root = hasattr(os, "geteuid") and os.geteuid() == 0
    if not as_root:
        commands = [["sudo", *cmd] for cmd in commands]

    for cmd in commands:
        try:
            result = subprocess.run(
                cmd,
                check=False,
                capture_output=as_root,
                text=True,
            )
            if result.returncode != 0:
                stderr = (result.stderr or "").strip() or (result.stdout or "").strip()
                detail = f": {stderr}" if stderr else ""
                print(
                    f"Failed to run {' '.join(cmd)}{detail}",
                    file=sys.stderr,
                )
                print(
                    "Restart manually with: "
                    "sudo systemctl restart mbta_display.service "
                    "&& sudo systemctl restart mbta_web.service "
                    "&& sudo systemctl restart mbta_monitor.service",
                    file=sys.stderr,
                )
                return False
        except FileNotFoundError:
            print(
                "systemctl not found. Route was saved; restart services manually.",
                file=sys.stderr,
            )
            return False
        except PermissionError:
            print(
                "Permission denied restarting services. Try: "
                f"sudo systemctl restart {_DISPLAY_SERVICE}",
                file=sys.stderr,
            )
            return False

    print("Services restarted successfully.")
    return True
