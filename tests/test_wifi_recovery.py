#!/usr/bin/env python3
"""Unit tests for Wi-Fi recovery logic (no NetworkManager, network or Pi needed).

The headline regression: an ISP / neighborhood outage must make the health
monitor wait, not reboot, and a Pi serving the setup portal must never be
rebooted. CharlieBoard never deletes Wi-Fi profiles.
"""

from __future__ import annotations

import contextlib
import os
import sys
import tempfile
import unittest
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
from monitoring.wifi_recovery import Recovery, decide_recovery


def decide(**overrides):
    """decide_recovery with an 'ISP outage' baseline."""
    params = dict(
        quiet_hours=False,
        internet_ok=False,
        gateway_ok=True,
        ap_mode=False,
    )
    params.update(overrides)
    return decide_recovery(**params)


class DecideRecoveryTests(unittest.TestCase):
    def test_isp_outage_waits(self):
        self.assertIs(decide(), Recovery.WAIT)

    def test_gateway_down_reboots(self):
        self.assertIs(decide(gateway_ok=False), Recovery.REBOOT)

    def test_unknown_gateway_reboots(self):
        self.assertIs(decide(gateway_ok=None), Recovery.REBOOT)

    def test_internet_ok_means_local_fault_so_reboot(self):
        self.assertIs(decide(internet_ok=True, gateway_ok=None), Recovery.REBOOT)
        self.assertIs(decide(internet_ok=True, gateway_ok=True), Recovery.REBOOT)

    def test_quiet_hours_always_wait(self):
        for gateway_ok in (True, False, None):
            with self.subTest(gateway_ok=gateway_ok):
                self.assertIs(decide(quiet_hours=True, gateway_ok=gateway_ok), Recovery.WAIT)

    def test_setup_portal_up_always_waits(self):
        # Regression: a Pi serving the helper's own hotspot used to be rebooted
        # every ~7 minutes because that "connection" has no Internet.
        for internet in (True, False):
            for gateway in (True, False, None):
                with self.subTest(internet=internet, gateway=gateway):
                    self.assertIs(
                        decide(ap_mode=True, internet_ok=internet, gateway_ok=gateway),
                        Recovery.WAIT,
                    )

    def test_only_two_outcomes_exist(self):
        """CharlieBoard can wait or reboot; there is no way to delete a profile."""
        self.assertEqual({r.value for r in Recovery}, {"wait", "reboot"})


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
        self.service = self.hm.SystemHealthService()

    def _choose(self, *, internet, gateway, name="HomeWifi", quiet=False,
                helper_running=False):
        hm = self.hm
        with mock.patch.object(hm, "internet_reachable", return_value=internet), \
             mock.patch.object(hm, "gateway_reachable", return_value=gateway), \
             mock.patch.object(hm, "active_wifi_connection_name", return_value=name), \
             mock.patch.object(hm, "connection_is_ap", side_effect=lambda n: n == "Hotspot"), \
             mock.patch.object(hm, "helper_portal_running", return_value=helper_running), \
             mock.patch.object(hm, "is_mbta_quiet_hours", return_value=quiet):
            return self.service._choose_recovery()

    def test_isp_outage_waits(self):
        self.assertIs(self._choose(internet=False, gateway=True), Recovery.WAIT)

    def test_serving_setup_portal_waits_and_skips_probes(self):
        # Exact scenario from the field: active connection is 'Hotspot', no
        # Internet. The old code deleted it and rebooted every ~7 minutes.
        self.assertIs(self._choose(internet=False, gateway=False, name="Hotspot"), Recovery.WAIT)

        # And the probes are not even run while the portal is up.
        hm = self.hm
        with mock.patch.object(hm, "active_wifi_connection_name", return_value="Hotspot"), \
             mock.patch.object(hm, "internet_reachable") as inet, \
             mock.patch.object(hm, "gateway_reachable") as gw, \
             mock.patch.object(hm, "is_mbta_quiet_hours", return_value=False):
            self.assertIs(self.service._choose_recovery(), Recovery.WAIT)
            inet.assert_not_called()
            gw.assert_not_called()

    def test_helper_retry_window_with_no_connection_waits(self):
        # The helper takes its AP down to retry saved networks, so for a while
        # wlan0 has no active connection at all. Its service is still running.
        action = self._choose(internet=False, gateway=False, name=None, helper_running=True)
        self.assertIs(action, Recovery.WAIT)

    def test_no_connection_and_helper_not_running_still_reboots(self):
        action = self._choose(internet=False, gateway=False, name=None, helper_running=False)
        self.assertIs(action, Recovery.REBOOT)

    def test_router_down_reboots(self):
        self.assertIs(self._choose(internet=False, gateway=False), Recovery.REBOOT)

    def test_internet_ok_reboots(self):
        self.assertIs(self._choose(internet=True, gateway=None), Recovery.REBOOT)

    def test_probe_exception_falls_back_to_plain_reboot(self):
        with mock.patch.object(self.hm, "internet_reachable", side_effect=RuntimeError("boom")):
            action = self.service._choose_recovery()
        self.assertIs(action, Recovery.REBOOT)


if __name__ == "__main__":
    unittest.main()
