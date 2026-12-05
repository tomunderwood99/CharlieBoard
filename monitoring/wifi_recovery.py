"""Wi-Fi recovery decision logic.

This module exists to make one guarantee: **CharlieBoard never deletes a saved
Wi-Fi profile.** The only things it can decide are to wait, bounce the
interface, or reboot. The captive-portal side (headless_wifi_helper) owns the
access point and the credentials; it keeps retrying saved networks while the
portal is up.

`decide_recovery()`, `should_bounce_wifi()` and `reboot_allowed()` are pure
functions that map observations to an action, so they can be unit tested
without NetworkManager, the network, or a Raspberry Pi.

monitoring/health_monitor.py gathers the observations (gateway ping, Internet
probes, whether the setup portal is up) and performs the chosen action.
"""

from enum import Enum
from typing import Iterable, Optional


class Recovery(Enum):
    """What the health monitor should do once the system has been unhealthy
    long enough that a reboot would normally be issued."""

    # Do nothing this cycle and keep polling. Used for upstream (ISP) outages,
    # the setup portal being up, and MBTA quiet hours, where a reboot cannot
    # help.
    WAIT = "wait"
    # Reboot, leaving the saved Wi-Fi profile untouched.
    REBOOT = "reboot"


def decide_recovery(
    *,
    quiet_hours: bool,
    internet_ok: bool,
    gateway_ok: Optional[bool],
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

    Rules, in order:
      0. Setup portal (AP) is up   -> WAIT. Rebooting only restarts the portal
                                      and interrupts whoever is configuring it.
      1. Quiet hours               -> WAIT.
      2. Internet works            -> REBOOT. The Wi-Fi link is fine, so this is
                                      an MBTA-side or local-service problem.
      3. Router up, Internet down  -> WAIT. Upstream (ISP / neighborhood)
                                      outage; a reboot cannot fix it.
      4. Router down or unknown    -> REBOOT. A local fault.
    """
    if ap_mode:
        return Recovery.WAIT
    if quiet_hours:
        return Recovery.WAIT
    if internet_ok:
        return Recovery.REBOOT
    if gateway_ok is True:
        return Recovery.WAIT
    return Recovery.REBOOT


def should_bounce_wifi(
    *,
    ap_mode: bool,
    internet_ok: bool,
    gateway_ok: Optional[bool],
    unhealthy_seconds: float,
    seconds_since_last_bounce: Optional[float],
    unhealthy_threshold_seconds: float,
    upstream_wait_seconds: float,
    local_fault_cooldown_seconds: float,
) -> bool:
    """Decide whether to bounce wlan0 while we are NOT rebooting.

    Used in the situations where `decide_recovery()` (or quiet hours) chose to
    wait. A bounce (`nmcli device disconnect/connect`) is much cheaper than a
    reboot and never deletes a saved profile.

    Rules, in order:
      0. Setup portal (AP) is up      -> no. Bouncing would tear it down.
      1. Internet works               -> no. The link is fine.
      2. Router answers, Internet not -> only after `upstream_wait_seconds` of
                                         being unhealthy, then at that same
                                         interval. Usually an ISP outage that a
                                         bounce cannot fix, but a stale
                                         association looks identical.
      3. Router silent or unknown     -> a local fault. Bounce once unhealthy
                                         past `unhealthy_threshold_seconds`,
                                         then every
                                         `local_fault_cooldown_seconds`. This
                                         is what repairs the link overnight,
                                         when reboots are deferred.

    Args:
        seconds_since_last_bounce: None if we have not bounced during this
            outage.
    """
    if ap_mode or internet_ok:
        return False
    if gateway_ok is True:
        wait, cooldown = upstream_wait_seconds, upstream_wait_seconds
    else:
        wait, cooldown = unhealthy_threshold_seconds, local_fault_cooldown_seconds
    if unhealthy_seconds < wait:
        return False
    return seconds_since_last_bounce is None or seconds_since_last_bounce >= cooldown


def reboot_allowed(
    reboot_timestamps: Iterable[float],
    *,
    now: float,
    max_reboots: int,
    window_seconds: float,
) -> bool:
    """True if another reboot fits within the rate limit.

    Args:
        reboot_timestamps: Unix times of previous health-monitor reboots.
        now: Current Unix time.
        max_reboots: Reboots permitted within `window_seconds`.
        window_seconds: Length of the sliding window.

    Timestamps in the future (clock jumped, e.g. a Pi without an RTC booted
    before NTP sync) are ignored rather than blocking reboots indefinitely.
    """
    recent = [t for t in reboot_timestamps if now - window_seconds < t <= now]
    return len(recent) < max_reboots
