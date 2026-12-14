"""Shared network reachability helpers.

Used by both monitoring/health_monitor.py and monitoring/network_monitor.py so
the two agree on what "the network is down" means. The key distinction is:

  - gateway reachable, Internet not  -> upstream outage (ISP / neighborhood).
    Nothing on the Pi can fix this; bouncing Wi-Fi or rebooting only makes
    recovery slower.
  - gateway NOT reachable            -> local fault (bad link, hung driver,
    DHCP failure). A bounce or reboot may genuinely help.

None of the probes here talk to the MBTA API. If MBTA is down for its own
reasons that must never be classified as a Wi-Fi problem.

Importing this module has no side effects (no logging configuration, no
subprocess calls); everything happens inside the functions.
"""

import logging
import subprocess
import time

import requests
from config.constants import (
    GATEWAY_PING_COUNT,
    GATEWAY_PING_TIMEOUT_SECONDS,
    NETWORK_REQUEST_TIMEOUT_SECONDS,
)

logger = logging.getLogger(__name__)

# Wi-Fi interface monitored by both the health and network monitors. It is
# wlan0-specific because the headless_wifi_helper integration is too.
WIFI_IFACE = "wlan0"

# Public connectivity-check endpoints used to distinguish "MBTA is down" from
# "the whole Internet is unreachable from this Wi-Fi network". We accept any
# 2xx/3xx response; both URLs below are designed for this purpose and return
# tiny payloads (Google's `generate_204` and Firefox's portal-detection page).
# Crucially, NONE of these endpoints are MBTA.
INTERNET_PROBE_URLS = (
    "https://www.gstatic.com/generate_204",
    "https://detectportal.firefox.com/canonical.html",
)


def internet_reachable() -> bool:
    """Return True if at least one public connectivity-check probe succeeds.

    Any 2xx or 3xx counts; we deliberately do not care about response bodies.
    """
    for url in INTERNET_PROBE_URLS:
        try:
            resp = requests.get(url, timeout=NETWORK_REQUEST_TIMEOUT_SECONDS)
            if 200 <= resp.status_code < 400:
                return True
        except (requests.exceptions.RequestException, OSError):
            continue
    return False


def parse_default_gateway(route_output: str) -> str | None:
    """Extract the gateway IP from `ip route show default` output.

    Example line: ``default via 192.168.1.1 dev wlan0 proto dhcp metric 600``.
    Returns None if there is no default route with a ``via`` gateway.
    """
    for line in route_output.splitlines():
        tokens = line.split()
        if tokens and tokens[0] == "default" and "via" in tokens:
            idx = tokens.index("via")
            if idx + 1 < len(tokens):
                return tokens[idx + 1]
    return None


def default_gateway() -> str | None:
    """Return the IPv4 default gateway on the Wi-Fi interface, or None."""
    try:
        result = subprocess.run(
            ["ip", "-4", "route", "show", "default", "dev", WIFI_IFACE],
            capture_output=True,
            text=True,
            timeout=NETWORK_REQUEST_TIMEOUT_SECONDS,
        )
        if result.returncode != 0:
            return None
        return parse_default_gateway(result.stdout)
    except (OSError, subprocess.SubprocessError) as e:
        logger.debug("Could not determine default gateway: %s", e)
        return None


def gateway_reachable() -> bool | None:
    """Ping the default gateway on the Wi-Fi interface.

    Returns:
        True  - the gateway answered (the local link and router are fine).
        False - there is a gateway but it did not answer, or there is no
                default route at all (no DHCP lease / not associated).
        None  - we could not run the check (e.g. `ping` / `ip` not installed).
                Callers must treat None as "unknown", never as "reachable".
    """
    try:
        gateway = default_gateway()
        if gateway is None:
            return False
        result = subprocess.run(
            [
                "ping",
                "-c",
                str(GATEWAY_PING_COUNT),
                "-W",
                str(GATEWAY_PING_TIMEOUT_SECONDS),
                gateway,
            ],
            capture_output=True,
            text=True,
            timeout=GATEWAY_PING_COUNT * GATEWAY_PING_TIMEOUT_SECONDS
            + NETWORK_REQUEST_TIMEOUT_SECONDS,
        )
        return result.returncode == 0
    except FileNotFoundError:
        return None
    except (OSError, subprocess.SubprocessError) as e:
        logger.debug("Gateway ping failed: %s", e)
        return None


def parse_active_connection_name(nmcli_output: str) -> str | None:
    """Pick the NetworkManager connection NAME active on WIFI_IFACE.

    Expects the output of ``nmcli -t -f NAME,DEVICE connection show --active``.
    The NAME field can contain literal colons (rare for SSIDs but legal), so
    we rely on DEVICE being the trailing field: ``nmcli -t`` escapes embedded
    colons within a field with a backslash, so a real ``:wlan0`` suffix
    unambiguously separates the device from the (possibly colon-containing)
    name.
    """
    suffix = ":" + WIFI_IFACE
    for line in nmcli_output.splitlines():
        if line.endswith(suffix):
            # Unescape `\:` back to `:` in the NAME portion.
            name = line[: -len(suffix)].replace(r"\:", ":")
            return name or None
    return None


# NetworkManager connection name of the headless_wifi_helper's own setup
# access point. While it is active, wlan0 is *serving* Wi-Fi (the Pi is the
# router), not joined to one, so "no Internet" says nothing about the user's
# real network and rebooting would just kill the setup portal.
HELPER_AP_CONNECTION_NAME = "Hotspot"


def parse_wireless_mode(nmcli_output: str) -> str | None:
    """Parse the value of `802-11-wireless.mode` (infrastructure, ap, adhoc).

    Accepts both the bare value and the ``802-11-wireless.mode:ap`` form,
    since nmcli prints one or the other depending on flags/version.
    """
    for raw in nmcli_output.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("802-11-wireless.mode:"):
            line = line.split(":", 1)[1].strip()
        return line.lower() or None
    return None


def connection_is_ap(connection_name: str) -> bool:
    """True if this NM connection makes wlan0 an access point rather than a client.

    The helper's `Hotspot` profile is recognised by name even if nmcli cannot
    be queried; any other profile is checked via its wireless mode.
    """
    if connection_name == HELPER_AP_CONNECTION_NAME:
        return True
    try:
        result = subprocess.run(
            ["nmcli", "-t", "-f", "802-11-wireless.mode", "connection", "show", connection_name],
            capture_output=True,
            text=True,
            timeout=NETWORK_REQUEST_TIMEOUT_SECONDS,
        )
        if result.returncode != 0:
            return False
        return parse_wireless_mode(result.stdout) == "ap"
    except (OSError, subprocess.SubprocessError) as e:
        logger.debug("Could not read Wi-Fi mode for %s: %s", connection_name, e)
        return False


def wlan0_in_ap_mode() -> bool:
    """True if wlan0's active connection is an access point (setup portal up)."""
    name = active_wifi_connection_name()
    return bool(name) and connection_is_ap(name)


# systemd unit of headless_wifi_helper.
WIFI_HELPER_UNIT = "wifi_configurator.service"


def helper_portal_running() -> bool:
    """True while the helper's service is running (setup / recovery in progress).

    The helper is a oneshot unit, so systemd reports it as ``activating`` for
    as long as it runs and ``inactive`` once it has exited after Wi-Fi came up.
    This is more reliable than looking for the `Hotspot` connection: the helper
    periodically takes its AP down to retry saved networks, and during that
    window wlan0 has no active connection at all.
    """
    try:
        result = subprocess.run(
            ["systemctl", "is-active", WIFI_HELPER_UNIT],
            capture_output=True,
            text=True,
            timeout=NETWORK_REQUEST_TIMEOUT_SECONDS,
        )
        return result.stdout.strip() in ("activating", "active")
    except (OSError, subprocess.SubprocessError) as e:
        logger.debug("Could not query %s state: %s", WIFI_HELPER_UNIT, e)
        return False


def setup_portal_active() -> bool:
    """True if the helper is mid-setup: its service is running or wlan0 is an AP."""
    return helper_portal_running() or wlan0_in_ap_mode()


def bounce_wifi() -> bool:
    """Cycle wlan0 via NetworkManager (`device disconnect` then `connect`).

    Never deletes a profile. `device disconnect` blocks autoconnect until a
    `device connect`, so if the first connect fails we try once more rather
    than leaving the interface parked. Returns True if a connect succeeded;
    that does NOT imply Internet reachability.
    """
    try:
        subprocess.run(
            ["nmcli", "device", "disconnect", WIFI_IFACE],
            capture_output=True,
            text=True,
            timeout=NETWORK_REQUEST_TIMEOUT_SECONDS,
        )
        time.sleep(1)
        for _ in range(2):
            conn = subprocess.run(
                ["nmcli", "device", "connect", WIFI_IFACE],
                capture_output=True,
                text=True,
                timeout=NETWORK_REQUEST_TIMEOUT_SECONDS * 4,
            )
            if conn.returncode == 0:
                return True
            logger.warning("nmcli device connect %s failed: %s", WIFI_IFACE, conn.stderr.strip())
            time.sleep(2)
        return False
    except (OSError, subprocess.SubprocessError) as e:
        logger.warning("Wi-Fi bounce raised %s: %s", type(e).__name__, e)
        return False
    finally:
        # `device disconnect` blocks autoconnect until it is re-enabled. If the
        # router is off, every connect above fails, and without this NM would
        # not rejoin on its own when the router comes back.
        enable_wifi_autoconnect()


def enable_wifi_autoconnect() -> None:
    """Re-enable NetworkManager autoconnect on wlan0 (best effort, never raises)."""
    try:
        subprocess.run(
            ["nmcli", "device", "set", WIFI_IFACE, "autoconnect", "yes"],
            capture_output=True,
            text=True,
            timeout=NETWORK_REQUEST_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as e:
        logger.debug("Could not re-enable autoconnect on %s: %s", WIFI_IFACE, e)


def active_wifi_connection_name() -> str | None:
    """Return the active NetworkManager connection NAME on wlan0, or None."""
    try:
        result = subprocess.run(
            ["nmcli", "-t", "-f", "NAME,DEVICE", "connection", "show", "--active"],
            capture_output=True,
            text=True,
            timeout=NETWORK_REQUEST_TIMEOUT_SECONDS,
        )
        if result.returncode != 0:
            return None
        return parse_active_connection_name(result.stdout)
    except FileNotFoundError:
        return None
    except (OSError, subprocess.SubprocessError) as e:
        logger.debug("nmcli connection lookup failed: %s", e)
        return None
