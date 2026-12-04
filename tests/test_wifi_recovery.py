#!/usr/bin/env python3
"""Unit tests for Wi-Fi recovery logic (no NetworkManager, network or Pi needed).

The headline regression: an ISP / neighborhood outage on a network that has
worked before must never delete that network's saved profile.
"""

from __future__ import annotations

import contextlib
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

# Add project root to Python path
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from monitoring.connectivity import (
    connection_is_ap,
    parse_active_connection_name,
    parse_default_gateway,
    parse_wireless_mode,
)
from monitoring.wifi_recovery import Recovery, WifiHistory, decide_recovery

T0 = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def decide(**overrides):
    """decide_recovery with an 'ISP outage on a working network' baseline."""
    params = dict(
        quiet_hours=False,
        internet_ok=False,
        gateway_ok=True,
        profile_expendable=False,
        helper_installed=True,
        ap_mode=False,
    )
    params.update(overrides)
    return decide_recovery(**params)


class DecideRecoveryTests(unittest.TestCase):
    def test_isp_outage_on_working_network_waits_and_never_deletes(self):
        self.assertIs(decide(), Recovery.WAIT)

    def test_isp_outage_without_helper_waits(self):
        self.assertIs(decide(profile_expendable=True, helper_installed=False), Recovery.WAIT)

    def test_never_worked_network_with_helper_may_be_deleted(self):
        self.assertIs(
            decide(profile_expendable=True),
            Recovery.DELETE_PROFILE_AND_REBOOT,
        )

    def test_gateway_down_reboots_without_deleting(self):
        self.assertIs(decide(gateway_ok=False), Recovery.REBOOT)
        # Even a never-worked profile is kept when the router is unreachable.
        self.assertIs(decide(gateway_ok=False, profile_expendable=True), Recovery.REBOOT)

    def test_unknown_gateway_reboots_without_deleting(self):
        self.assertIs(decide(gateway_ok=None, profile_expendable=True), Recovery.REBOOT)

    def test_internet_ok_means_local_fault_so_reboot(self):
        self.assertIs(decide(internet_ok=True, gateway_ok=None), Recovery.REBOOT)
        self.assertIs(decide(internet_ok=True, profile_expendable=True), Recovery.REBOOT)

    def test_quiet_hours_always_wait(self):
        for gateway_ok in (True, False, None):
            for expendable in (True, False):
                with self.subTest(gateway_ok=gateway_ok, expendable=expendable):
                    self.assertIs(
                        decide(quiet_hours=True, gateway_ok=gateway_ok, profile_expendable=expendable),
                        Recovery.WAIT,
                    )

    def test_setup_portal_up_always_waits(self):
        # Regression: a Pi serving the helper's own hotspot used to be rebooted
        # every ~7 minutes because that "connection" has no Internet.
        for internet in (True, False):
            for gateway in (True, False, None):
                for expendable in (True, False):
                    with self.subTest(internet=internet, gateway=gateway, expendable=expendable):
                        self.assertIs(
                            decide(ap_mode=True, internet_ok=internet, gateway_ok=gateway,
                                   profile_expendable=expendable),
                            Recovery.WAIT,
                        )

    def test_deletion_only_in_one_cell_of_the_truth_table(self):
        """Exhaustively check that deletion is only ever chosen when the router
        is up, the Internet is down, the profile is expendable and the helper
        is installed (and it is not quiet hours)."""
        for quiet in (True, False):
            for internet in (True, False):
                for gateway in (True, False, None):
                    for expendable in (True, False):
                        for helper in (True, False):
                            for ap in (True, False):
                                action = decide_recovery(
                                    quiet_hours=quiet, internet_ok=internet,
                                    gateway_ok=gateway, profile_expendable=expendable,
                                    helper_installed=helper, ap_mode=ap,
                                )
                                allowed = (
                                    not quiet and not internet and gateway is True
                                    and expendable and helper and not ap
                                )
                                self.assertEqual(
                                    action is Recovery.DELETE_PROFILE_AND_REBOOT, allowed,
                                    (quiet, internet, gateway, expendable, helper, ap),
                                )


class WifiHistoryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = os.path.join(self._tmp.name, "logs", "wifi_history.json")
        self.history = WifiHistory(self.path, min_observed_hours=24, write_interval_seconds=600)

    def test_unknown_profile_is_not_expendable(self):
        self.assertFalse(self.history.profile_expendable("Home", now=T0))

    def test_newly_observed_profile_is_not_expendable_until_window_passes(self):
        self.history.observe("Home", now=T0)
        self.assertFalse(self.history.profile_expendable("Home", now=T0 + timedelta(hours=23, minutes=59)))
        self.assertTrue(self.history.profile_expendable("Home", now=T0 + timedelta(hours=24)))

    def test_profile_that_ever_reached_internet_is_never_expendable(self):
        self.history.observe("Home", now=T0)
        self.history.record_internet_ok("Home", now=T0 + timedelta(minutes=5))
        self.assertFalse(self.history.profile_expendable("Home", now=T0 + timedelta(days=365)))

    def test_observe_does_not_reset_first_seen(self):
        self.history.observe("Home", now=T0)
        self.history.observe("Home", now=T0 + timedelta(hours=30))
        self.assertTrue(self.history.profile_expendable("Home", now=T0 + timedelta(hours=30)))

    def test_history_is_tracked_per_connection(self):
        self.history.record_internet_ok("Home", now=T0)
        self.history.observe("Cafe", now=T0)
        later = T0 + timedelta(days=2)
        self.assertFalse(self.history.profile_expendable("Home", now=later))
        self.assertTrue(self.history.profile_expendable("Cafe", now=later))

    def test_history_persists_across_instances(self):
        self.history.record_internet_ok("Home", now=T0)
        reloaded = WifiHistory(self.path)
        self.assertFalse(reloaded.profile_expendable("Home", now=T0 + timedelta(days=30)))

    def test_corrupt_file_fails_safe(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as f:
            f.write("{not json")
        self.assertFalse(self.history.profile_expendable("Home", now=T0 + timedelta(days=30)))
        # And it recovers: a fresh observation starts a new clock.
        self.history.observe("Home", now=T0)
        self.assertFalse(self.history.profile_expendable("Home", now=T0 + timedelta(hours=1)))

    def test_unparsable_last_ok_still_counts_as_worked(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as f:
            f.write('{"Home": {"first_seen": "2020-01-01T00:00:00+00:00", "last_internet_ok": "garbage"}}')
        self.assertFalse(self.history.profile_expendable("Home", now=T0))

    def test_record_is_throttled(self):
        self.assertTrue(self.history.record_due(now=T0))
        self.history.record_internet_ok("Home", now=T0)
        self.assertFalse(self.history.record_due(now=T0 + timedelta(seconds=599)))
        self.assertTrue(self.history.record_due(now=T0 + timedelta(seconds=600)))


class HelperRunningTests(unittest.TestCase):
    def _run(self, stdout=None, exc=None):
        from monitoring.connectivity import helper_portal_running
        with mock.patch("monitoring.connectivity.subprocess.run",
                        side_effect=exc, return_value=mock.Mock(stdout=stdout)):
            return helper_portal_running()

    def test_states(self):
        self.assertTrue(self._run("activating\n"))
        self.assertTrue(self._run("active\n"))
        self.assertFalse(self._run("inactive\n"))
        self.assertFalse(self._run("failed\n"))
        self.assertFalse(self._run("unknown\n"))

    def test_systemctl_missing_is_not_running(self):
        self.assertFalse(self._run(exc=FileNotFoundError()))


class ParserTests(unittest.TestCase):
    def test_parse_default_gateway(self):
        out = "default via 192.168.1.1 proto dhcp src 192.168.1.50 metric 600\n"
        self.assertEqual(parse_default_gateway(out), "192.168.1.1")

    def test_parse_default_gateway_missing(self):
        self.assertIsNone(parse_default_gateway(""))
        self.assertIsNone(parse_default_gateway("192.168.1.0/24 dev wlan0 scope link\n"))
        self.assertIsNone(parse_default_gateway("default dev wlan0 scope link\n"))

    def test_parse_active_connection_name(self):
        out = "Wired connection 1:eth0\nHomeWifi:wlan0\nlo:lo\n"
        self.assertEqual(parse_active_connection_name(out), "HomeWifi")

    def test_parse_active_connection_name_unescapes_colons(self):
        self.assertEqual(parse_active_connection_name(r"My\:Net:wlan0" + "\n"), "My:Net")

    def test_parse_active_connection_name_none_when_not_on_wlan0(self):
        self.assertIsNone(parse_active_connection_name("Wired connection 1:eth0\n"))
        self.assertIsNone(parse_active_connection_name(""))


class ApModeTests(unittest.TestCase):
    def test_parse_wireless_mode_bare_and_keyed(self):
        self.assertEqual(parse_wireless_mode("ap\n"), "ap")
        self.assertEqual(parse_wireless_mode("802-11-wireless.mode:infrastructure\n"), "infrastructure")
        self.assertEqual(parse_wireless_mode("802-11-wireless.mode:AP"), "ap")
        self.assertIsNone(parse_wireless_mode(""))

    def test_helper_hotspot_is_recognised_by_name_without_nmcli(self):
        with mock.patch("monitoring.connectivity.subprocess.run", side_effect=AssertionError("must not shell out")):
            self.assertTrue(connection_is_ap("Hotspot"))

    def test_other_profile_checked_via_mode(self):
        def fake_run(cmd, **kw):
            return mock.Mock(returncode=0, stdout="ap\n" if cmd[-1] == "MyAP" else "infrastructure\n")
        with mock.patch("monitoring.connectivity.subprocess.run", side_effect=fake_run):
            self.assertTrue(connection_is_ap("MyAP"))
            self.assertFalse(connection_is_ap("HomeWifi"))

    def test_nmcli_failure_is_not_ap(self):
        with mock.patch("monitoring.connectivity.subprocess.run", side_effect=FileNotFoundError):
            self.assertFalse(connection_is_ap("HomeWifi"))


@contextlib.contextmanager
def _in_tempdir():
    """health_monitor creates ./logs and a log handler at import time."""
    old = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        try:
            yield tmp
        finally:
            os.chdir(old)


class HealthServiceRecoveryTests(unittest.TestCase):
    """End-to-end check of SystemHealthService._choose_recovery with the
    system probes mocked out."""

    @classmethod
    def setUpClass(cls):
        with _in_tempdir():
            from monitoring import health_monitor
        cls.hm = health_monitor

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.service = self.hm.SystemHealthService()
        self.service.wifi_history = WifiHistory(os.path.join(self._tmp.name, "h.json"))

    def _choose(self, *, internet, gateway, name="HomeWifi", helper=True, quiet=False,
                helper_running=False):
        hm = self.hm
        with mock.patch.object(hm, "internet_reachable", return_value=internet), \
             mock.patch.object(hm, "gateway_reachable", return_value=gateway), \
             mock.patch.object(hm, "active_wifi_connection_name", return_value=name), \
             mock.patch.object(hm, "connection_is_ap", side_effect=lambda n: n == "Hotspot"), \
             mock.patch.object(hm, "helper_portal_running", return_value=helper_running), \
             mock.patch.object(hm, "_wifi_helper_installed", return_value=helper), \
             mock.patch.object(hm, "is_mbta_quiet_hours", return_value=quiet):
            return self.service._choose_recovery()

    def test_isp_outage_on_a_network_that_worked_waits_and_keeps_profile(self):
        self.service.wifi_history.record_internet_ok("HomeWifi", now=T0)
        action, name = self._choose(internet=False, gateway=True)
        self.assertIs(action, Recovery.WAIT)
        self.assertIsNone(name)

    def test_upgrade_mid_outage_with_no_history_does_not_delete(self):
        # No history at all (e.g. first run of this version during an outage).
        action, name = self._choose(internet=False, gateway=True)
        self.assertIs(action, Recovery.WAIT)
        self.assertIsNone(name)

    def test_never_worked_network_past_window_is_deleted(self):
        self.service.wifi_history.observe("HomeWifi", now=datetime.now(timezone.utc) - timedelta(hours=25))
        action, name = self._choose(internet=False, gateway=True)
        self.assertIs(action, Recovery.DELETE_PROFILE_AND_REBOOT)
        self.assertEqual(name, "HomeWifi")

    def test_serving_setup_portal_waits_and_skips_probes(self):
        # Exact scenario from the field: active connection is 'Hotspot', no
        # Internet. The old code deleted it and rebooted every ~7 minutes.
        action, name = self._choose(internet=False, gateway=False, name="Hotspot")
        self.assertIs(action, Recovery.WAIT)
        self.assertIsNone(name)

        # And the probes are not even run while the portal is up.
        hm = self.hm
        with mock.patch.object(hm, "active_wifi_connection_name", return_value="Hotspot"), \
             mock.patch.object(hm, "internet_reachable") as inet, \
             mock.patch.object(hm, "gateway_reachable") as gw, \
             mock.patch.object(hm, "is_mbta_quiet_hours", return_value=False):
            self.assertIs(self.service._choose_recovery()[0], Recovery.WAIT)
            inet.assert_not_called()
            gw.assert_not_called()

    def test_helper_retry_window_with_no_connection_waits(self):
        # The helper takes its AP down to retry saved networks, so for a while
        # wlan0 has no active connection at all. Its service is still running.
        action, name = self._choose(internet=False, gateway=False, name=None, helper_running=True)
        self.assertIs(action, Recovery.WAIT)
        self.assertIsNone(name)

    def test_no_connection_and_helper_not_running_still_reboots(self):
        action, _ = self._choose(internet=False, gateway=False, name=None, helper_running=False)
        self.assertIs(action, Recovery.REBOOT)

    def test_hotspot_is_never_recorded_in_history(self):
        with mock.patch.object(self.hm, "active_wifi_connection_name", return_value="Hotspot"):
            self.service._record_wifi_history(internet_ok=True)
        self.assertFalse(os.path.exists(self.service.wifi_history.path))

    def test_router_down_reboots_and_keeps_profile(self):
        self.service.wifi_history.observe("HomeWifi", now=datetime.now(timezone.utc) - timedelta(days=5))
        action, name = self._choose(internet=False, gateway=False)
        self.assertIs(action, Recovery.REBOOT)
        self.assertIsNone(name)

    def test_internet_ok_reboots(self):
        action, _ = self._choose(internet=True, gateway=None)
        self.assertIs(action, Recovery.REBOOT)

    def test_probe_exception_falls_back_to_plain_reboot(self):
        with mock.patch.object(self.hm, "internet_reachable", side_effect=RuntimeError("boom")):
            action, name = self.service._choose_recovery()
        self.assertIs(action, Recovery.REBOOT)
        self.assertIsNone(name)

    def test_healthy_check_records_history(self):
        with mock.patch.object(self.hm, "active_wifi_connection_name", return_value="HomeWifi"):
            self.service._record_wifi_history(internet_ok=True)
        self.assertFalse(
            self.service.wifi_history.profile_expendable("HomeWifi", now=T0 + timedelta(days=999))
        )


if __name__ == "__main__":
    unittest.main()
