"""Wi-Fi recovery decision logic and per-connection history.

This module exists to make one guarantee: **an Internet outage on a network
that has worked before never deletes that network's saved profile.**

It is split into two small, side-effect-light pieces so it can be unit tested
without NetworkManager, the network, or a Raspberry Pi:

  - `decide_recovery()`  a pure function that maps observations to an action.
  - `WifiHistory`        a tiny JSON file remembering, per NetworkManager
                         connection name, when we first saw it and when it
                         last reached the Internet.

monitoring/health_monitor.py gathers the observations (gateway ping, Internet
probes, NM connection name) and performs the chosen action.
"""

import json
import logging
import os
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Dict, Optional

from config.constants import (
    WIFI_HISTORY_WRITE_INTERVAL_SECONDS,
    WIFI_PROFILE_MIN_OBSERVED_HOURS,
)

logger = logging.getLogger(__name__)

DEFAULT_HISTORY_FILE = "logs/wifi_history.json"


class Recovery(Enum):
    """What the health monitor should do once the system has been unhealthy
    long enough that a reboot would normally be issued."""

    # Do nothing this cycle and keep polling. Used for upstream (ISP) outages
    # and MBTA quiet hours, where a reboot cannot help.
    WAIT = "wait"
    # Reboot, leaving the saved Wi-Fi profile untouched.
    REBOOT = "reboot"
    # Delete the active Wi-Fi profile, then reboot so the helper's captive
    # portal opens. Only for networks that have never worked.
    DELETE_PROFILE_AND_REBOOT = "delete_profile_and_reboot"


def decide_recovery(
    *,
    quiet_hours: bool,
    internet_ok: bool,
    gateway_ok: Optional[bool],
    profile_expendable: bool,
    helper_installed: bool,
    ap_mode: bool = False,
) -> Recovery:
    """Decide how to recover from a sustained unhealthy state.

    Args:
        ap_mode: wlan0 is currently an access point (the helper's setup portal
            is up), so there is no client link to repair and rebooting would
            only restart the portal.
        quiet_hours: Inside MBTA quiet hours (12-6 AM ET), when no data is
            expected and rebooting is pointless.
        internet_ok: At least one public (non-MBTA) probe succeeded.
        gateway_ok: True if the router answered a ping, False if it did not
            (or there is no default route), None if the check could not run.
        profile_expendable: The active Wi-Fi profile has never reached the
            Internet despite being observed for long enough
            (`WifiHistory.profile_expendable`).
        helper_installed: headless_wifi_helper is installed, so deleting the
            profile leaves a way to re-enter credentials.

    Rules, in order:
      0. Setup portal (AP) is up   -> WAIT. Rebooting only restarts the portal
                                      and interrupts whoever is configuring it.
      1. Quiet hours               -> WAIT.
      2. Internet works            -> REBOOT. The Wi-Fi link is fine, so this is
                                      an MBTA-side or local-service problem.
      3. Router up, Internet down  -> upstream outage. WAIT, unless the network
                                      has never worked (captive portal, wrong
                                      upstream) and the helper can take over,
                                      in which case DELETE_PROFILE_AND_REBOOT.
      4. Router down or unknown    -> REBOOT. A local fault; never delete the
                                      profile because we cannot tell why.
    """
    if ap_mode:
        return Recovery.WAIT
    if quiet_hours:
        return Recovery.WAIT
    if internet_ok:
        return Recovery.REBOOT
    if gateway_ok is True:
        if profile_expendable and helper_installed:
            return Recovery.DELETE_PROFILE_AND_REBOOT
        return Recovery.WAIT
    return Recovery.REBOOT


class WifiHistory:
    """Per-connection record of when a Wi-Fi profile was first seen and when
    it last reached the Internet, persisted as JSON.

    A missing, empty or corrupt file simply means "no history", which makes
    every profile non-expendable. Failing safe in that direction is the whole
    point, so read/write errors are logged and swallowed.
    """

    def __init__(
        self,
        path: str = DEFAULT_HISTORY_FILE,
        min_observed_hours: float = WIFI_PROFILE_MIN_OBSERVED_HOURS,
        write_interval_seconds: float = WIFI_HISTORY_WRITE_INTERVAL_SECONDS,
    ):
        self.path = path
        self.min_observed = timedelta(hours=min_observed_hours)
        self.write_interval = timedelta(seconds=write_interval_seconds)
        self._lock = threading.Lock()
        self._last_record: Optional[datetime] = None

    # -- persistence -------------------------------------------------------

    def _load(self) -> Dict[str, dict]:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except Exception as e:
            logger.warning("Ignoring unreadable Wi-Fi history %s: %s", self.path, e)
            return {}

    def _save(self, data: Dict[str, dict]) -> None:
        directory = os.path.dirname(self.path) or "."
        try:
            os.makedirs(directory, exist_ok=True)
            # Write-then-rename so a power cut mid-write can't corrupt history.
            fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp_path, self.path)
        except Exception as e:
            logger.warning("Could not save Wi-Fi history %s: %s", self.path, e)

    @staticmethod
    def _parse(value: Optional[str]) -> Optional[datetime]:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(value)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None

    @staticmethod
    def _now(now: Optional[datetime]) -> datetime:
        return now or datetime.now(timezone.utc)

    # -- recording ---------------------------------------------------------

    def observe(self, connection_name: str, now: Optional[datetime] = None) -> None:
        """Remember that we have seen this connection (sets first_seen once)."""
        now = self._now(now)
        with self._lock:
            data = self._load()
            entry = data.setdefault(connection_name, {})
            if not self._parse(entry.get("first_seen")):
                entry["first_seen"] = now.isoformat()
                self._save(data)

    def record_due(self, now: Optional[datetime] = None) -> bool:
        """True if enough time has passed since the last record_internet_ok."""
        now = self._now(now)
        with self._lock:
            return self._last_record is None or now - self._last_record >= self.write_interval

    def record_internet_ok(self, connection_name: str, now: Optional[datetime] = None) -> None:
        """Remember that this connection just reached the Internet."""
        now = self._now(now)
        with self._lock:
            data = self._load()
            entry = data.setdefault(connection_name, {})
            entry.setdefault("first_seen", now.isoformat())
            entry["last_internet_ok"] = now.isoformat()
            self._save(data)
            self._last_record = now

    # -- queries -----------------------------------------------------------

    def profile_expendable(self, connection_name: str, now: Optional[datetime] = None) -> bool:
        """True only if the connection has NEVER reached the Internet and we
        have been observing it for at least `min_observed_hours`.

        Unknown connections, never-observed connections and any parse problem
        all return False.
        """
        now = self._now(now)
        with self._lock:
            entry = self._load().get(connection_name)
        if not isinstance(entry, dict):
            return False
        # Any value here, even an unparsable one, means "it has worked once".
        if entry.get("last_internet_ok"):
            return False
        first_seen = self._parse(entry.get("first_seen"))
        if first_seen is None:
            return False
        return now - first_seen >= self.min_observed
