"""Network monitor reconnect loop, with the background thread left unstarted."""

import unittest
from unittest.mock import Mock, patch

from monitoring.network_monitor import NetworkMonitor, _network_manager_active


class TestNetworkMonitor(unittest.TestCase):
    def _monitor(self, max_retries=2):
        with patch("monitoring.network_monitor.threading.Thread.start", lambda self: None):
            return NetworkMonitor(
                on_disconnect=lambda: self.disconnected.append(True),
                on_reconnect=lambda: self.reconnected.append(True),
                max_retries=max_retries,
                check_interval=0,
            )

    def setUp(self):
        self.disconnected = []
        self.reconnected = []

    def _run(self, monitor, checks, reconnect):
        pending = iter(checks)

        def check():
            if not monitor._is_connected and monitor._retry_count >= monitor.max_retries:
                monitor._should_run = False
                return False
            try:
                return next(pending)
            except StopIteration:
                monitor._should_run = False
                return monitor._is_connected

        monitor._check_connection = check
        monitor._attempt_reconnect = lambda: reconnect
        with patch("monitoring.network_monitor.time.sleep"):
            monitor._monitor_connection()

    def test_loss_then_successful_retry(self):
        monitor = self._monitor()
        self._run(monitor, [False], True)
        self.assertEqual(self.disconnected, [True])
        self.assertEqual(self.reconnected, [True])
        self.assertTrue(monitor.is_connected())

    def test_retries_exhausted(self):
        monitor = self._monitor(max_retries=2)
        self._run(monitor, [False], False)
        self.assertEqual(len(self.disconnected), 1)
        self.assertEqual(self.reconnected, [])
        self.assertFalse(monitor.is_connected())

    def test_a_later_check_reports_the_link_restored(self):
        monitor = self._monitor()
        monitor._is_connected = False
        self._run(monitor, [True], False)
        self.assertEqual(self.reconnected, [True])
        self.assertEqual(self.disconnected, [])
        status = monitor.get_status()
        self.assertTrue(status["connected"])
        self.assertEqual(status["retry_count"], 0)
        self.assertIn("last_connected", status)

    def test_cleanup_stops_the_loop(self):
        monitor = self._monitor()
        monitor._monitor_thread = Mock()
        monitor._monitor_thread.is_alive.return_value = False
        monitor.cleanup()
        self.assertFalse(monitor._should_run)


class TestReconnectBackends(unittest.TestCase):
    def _monitor(self):
        with patch("monitoring.network_monitor.threading.Thread.start", lambda self: None):
            return NetworkMonitor(max_retries=1, check_interval=0)

    def test_network_manager_detection(self):
        with patch("monitoring.network_monitor.subprocess.run", return_value=Mock(returncode=0)):
            self.assertTrue(_network_manager_active())
        with patch("monitoring.network_monitor.subprocess.run", return_value=Mock(returncode=3)):
            self.assertFalse(_network_manager_active())
        with patch("monitoring.network_monitor.subprocess.run", side_effect=OSError):
            self.assertFalse(_network_manager_active())

    def test_nmcli_bounce(self):
        monitor = self._monitor()
        ok = Mock(returncode=0, stderr="")
        with (
            patch("monitoring.network_monitor.subprocess.run", return_value=ok),
            patch("monitoring.network_monitor.time.sleep"),
            patch("monitoring.network_monitor.enable_wifi_autoconnect"),
        ):
            self.assertTrue(monitor._bounce_wifi_via_nmcli())
        failed = Mock(returncode=1, stderr="no")
        with (
            patch("monitoring.network_monitor.subprocess.run", return_value=failed),
            patch("monitoring.network_monitor.time.sleep"),
            patch("monitoring.network_monitor.enable_wifi_autoconnect"),
        ):
            self.assertFalse(monitor._bounce_wifi_via_nmcli())
        with (
            patch("monitoring.network_monitor.subprocess.run", side_effect=FileNotFoundError),
            patch("monitoring.network_monitor.time.sleep"),
            patch("monitoring.network_monitor.enable_wifi_autoconnect"),
        ):
            self.assertFalse(monitor._bounce_wifi_via_nmcli())
        self.assertFalse(monitor._uses_network_manager)

    def test_ip_link_bounce(self):
        monitor = self._monitor()
        with (
            patch("monitoring.network_monitor.subprocess.run"),
            patch("monitoring.network_monitor.time.sleep"),
        ):
            self.assertTrue(monitor._bounce_wifi_via_ip_link())
        with (
            patch("monitoring.network_monitor.subprocess.run", side_effect=OSError("ip")),
            patch("monitoring.network_monitor.time.sleep"),
        ):
            self.assertFalse(monitor._bounce_wifi_via_ip_link())

    def test_attempt_reconnect_skips_a_portal_and_an_upstream_outage(self):
        monitor = self._monitor()
        with patch("monitoring.network_monitor.setup_portal_active", return_value=True):
            self.assertFalse(monitor._attempt_reconnect())
        with (
            patch("monitoring.network_monitor.setup_portal_active", return_value=False),
            patch("monitoring.network_monitor.gateway_reachable", return_value=True),
        ):
            self.assertFalse(monitor._attempt_reconnect())

    def test_attempt_reconnect_uses_the_detected_backend(self):
        monitor = self._monitor()
        with (
            patch("monitoring.network_monitor.setup_portal_active", return_value=False),
            patch("monitoring.network_monitor.gateway_reachable", return_value=False),
            patch("monitoring.network_monitor._network_manager_active", return_value=False),
            patch.object(monitor, "_bounce_wifi_via_ip_link", return_value=True),
            patch.object(monitor, "_check_connection", return_value=True),
        ):
            self.assertTrue(monitor._attempt_reconnect())
        monitor._uses_network_manager = None
        with (
            patch("monitoring.network_monitor.setup_portal_active", return_value=False),
            patch("monitoring.network_monitor.gateway_reachable", return_value=False),
            patch("monitoring.network_monitor._network_manager_active", return_value=True),
            patch.object(monitor, "_bounce_wifi_via_nmcli", return_value=False),
        ):
            self.assertFalse(monitor._attempt_reconnect())
