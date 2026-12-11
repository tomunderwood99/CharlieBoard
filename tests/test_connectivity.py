"""Reachability helpers with every probe mocked out."""

import unittest
from unittest import mock

from monitoring.connectivity import (
    active_wifi_connection_name,
    bounce_wifi,
    default_gateway,
    enable_wifi_autoconnect,
    gateway_reachable,
    internet_reachable,
    setup_portal_active,
    wlan0_in_ap_mode,
)


def _completed(returncode=0, stdout="", stderr=""):
    return mock.Mock(returncode=returncode, stdout=stdout, stderr=stderr)


class TestInternetReachable(unittest.TestCase):
    def test_first_success_stops_the_probes(self):
        ok = mock.Mock(status_code=204)
        with mock.patch("monitoring.connectivity.requests.get", return_value=ok) as get:
            self.assertTrue(internet_reachable())
        self.assertEqual(get.call_count, 1)

    def test_a_failed_probe_falls_through_to_the_next(self):
        ok = mock.Mock(status_code=200)

        def get(url, timeout):
            if "gstatic" in url:
                raise OSError("down")
            return ok

        with mock.patch("monitoring.connectivity.requests.get", side_effect=get):
            self.assertTrue(internet_reachable())

    def test_every_probe_failing_is_unreachable(self):
        bad = mock.Mock(status_code=500)
        with mock.patch("monitoring.connectivity.requests.get", return_value=bad):
            self.assertFalse(internet_reachable())


class TestGateway(unittest.TestCase):
    def test_default_gateway_parses_a_route(self):
        output = "default via 192.168.1.1 dev wlan0\n"
        with mock.patch(
            "monitoring.connectivity.subprocess.run", return_value=_completed(stdout=output)
        ):
            self.assertEqual(default_gateway(), "192.168.1.1")

    def test_default_gateway_failures(self):
        with mock.patch(
            "monitoring.connectivity.subprocess.run", return_value=_completed(returncode=1)
        ):
            self.assertIsNone(default_gateway())
        with mock.patch("monitoring.connectivity.subprocess.run", side_effect=OSError("no ip")):
            self.assertIsNone(default_gateway())

    def test_gateway_reachable(self):
        with mock.patch("monitoring.connectivity.default_gateway", return_value=None):
            self.assertFalse(gateway_reachable())
        with (
            mock.patch("monitoring.connectivity.default_gateway", return_value="192.168.1.1"),
            mock.patch("monitoring.connectivity.subprocess.run", return_value=_completed()),
        ):
            self.assertTrue(gateway_reachable())
        with (
            mock.patch("monitoring.connectivity.default_gateway", return_value="192.168.1.1"),
            mock.patch(
                "monitoring.connectivity.subprocess.run", return_value=_completed(returncode=1)
            ),
        ):
            self.assertFalse(gateway_reachable())
        with (
            mock.patch("monitoring.connectivity.default_gateway", return_value="192.168.1.1"),
            mock.patch("monitoring.connectivity.subprocess.run", side_effect=FileNotFoundError),
        ):
            self.assertIsNone(gateway_reachable())
        with (
            mock.patch("monitoring.connectivity.default_gateway", return_value="192.168.1.1"),
            mock.patch("monitoring.connectivity.subprocess.run", side_effect=OSError("ping")),
        ):
            self.assertIsNone(gateway_reachable())


class TestPortalAndBounce(unittest.TestCase):
    def test_wlan0_ap_mode_follows_the_active_profile(self):
        with mock.patch("monitoring.connectivity.active_wifi_connection_name", return_value=None):
            self.assertFalse(wlan0_in_ap_mode())
        with (
            mock.patch(
                "monitoring.connectivity.active_wifi_connection_name", return_value="Hotspot"
            ),
            mock.patch("monitoring.connectivity.connection_is_ap", return_value=True),
        ):
            self.assertTrue(wlan0_in_ap_mode())

    def test_setup_portal_is_either_the_helper_or_an_access_point(self):
        with (
            mock.patch("monitoring.connectivity.helper_portal_running", return_value=True),
            mock.patch("monitoring.connectivity.wlan0_in_ap_mode", return_value=False),
        ):
            self.assertTrue(setup_portal_active())
        with (
            mock.patch("monitoring.connectivity.helper_portal_running", return_value=False),
            mock.patch("monitoring.connectivity.wlan0_in_ap_mode", return_value=True),
        ):
            self.assertTrue(setup_portal_active())

    def test_bounce_succeeds_then_reenables_autoconnect(self):
        def run(cmd, **kwargs):
            action = cmd[2]
            if action == "connect":
                return _completed()
            return _completed()

        with (
            mock.patch("monitoring.connectivity.subprocess.run", side_effect=run) as run_mock,
            mock.patch("monitoring.connectivity.time.sleep"),
        ):
            self.assertTrue(bounce_wifi())
        actions = [call.args[0][2] for call in run_mock.call_args_list]
        self.assertEqual(actions, ["disconnect", "connect", "set"])

    def test_bounce_retries_then_reports_failure(self):
        def run(cmd, **kwargs):
            if cmd[2] == "connect":
                return _completed(returncode=1, stderr="no")
            return _completed()

        with (
            mock.patch("monitoring.connectivity.subprocess.run", side_effect=run),
            mock.patch("monitoring.connectivity.time.sleep"),
        ):
            self.assertFalse(bounce_wifi())

    def test_bounce_and_autoconnect_swallow_errors(self):
        with (
            mock.patch("monitoring.connectivity.subprocess.run", side_effect=OSError("nmcli")),
            mock.patch("monitoring.connectivity.time.sleep"),
        ):
            self.assertFalse(bounce_wifi())
            enable_wifi_autoconnect()

    def test_active_connection_lookup(self):
        listed = _completed(stdout="HomeWifi:wlan0\n")
        with mock.patch("monitoring.connectivity.subprocess.run", return_value=listed):
            self.assertEqual(active_wifi_connection_name(), "HomeWifi")
        with mock.patch(
            "monitoring.connectivity.subprocess.run", return_value=_completed(returncode=1)
        ):
            self.assertIsNone(active_wifi_connection_name())
        with mock.patch("monitoring.connectivity.subprocess.run", side_effect=FileNotFoundError):
            self.assertIsNone(active_wifi_connection_name())
        with mock.patch("monitoring.connectivity.subprocess.run", side_effect=OSError("nm")):
            self.assertIsNone(active_wifi_connection_name())
