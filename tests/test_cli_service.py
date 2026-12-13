"""systemctl restarts used by the CLI."""

import unittest
from unittest.mock import Mock, patch

from cli.service import restart_display_services


class TestRestartDisplayServices(unittest.TestCase):
    def test_success(self):
        with patch("cli.service.subprocess.run", return_value=Mock(returncode=0)) as run:
            self.assertTrue(restart_display_services())
        self.assertEqual(run.call_count, 3)

    def test_non_root_asks_sudo_to_prompt(self):
        with (
            patch("cli.service.os.geteuid", return_value=1000),
            patch("cli.service.subprocess.run", return_value=Mock(returncode=0)) as run,
        ):
            self.assertTrue(restart_display_services())
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(
            commands,
            [
                ["sudo", "systemctl", "restart", "mbta_display.service"],
                ["sudo", "systemctl", "restart", "mbta_web.service"],
                ["sudo", "systemctl", "restart", "mbta_monitor.service"],
            ],
        )
        self.assertFalse(run.call_args_list[0].kwargs["capture_output"])

    def test_root_restarts_without_sudo(self):
        with (
            patch("cli.service.os.geteuid", return_value=0),
            patch("cli.service.subprocess.run", return_value=Mock(returncode=0)) as run,
        ):
            self.assertTrue(restart_display_services())
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual(
            commands,
            [
                ["systemctl", "restart", "mbta_display.service"],
                ["systemctl", "restart", "mbta_web.service"],
                ["systemctl", "restart", "mbta_monitor.service"],
            ],
        )
        self.assertTrue(run.call_args_list[0].kwargs["capture_output"])

    def test_nonzero_return_code(self):
        failed = Mock(returncode=1, stderr="denied", stdout="")
        with patch("cli.service.subprocess.run", return_value=failed):
            self.assertFalse(restart_display_services())

    def test_systemctl_missing(self):
        with patch("cli.service.subprocess.run", side_effect=FileNotFoundError):
            self.assertFalse(restart_display_services())

    def test_permission_denied(self):
        with patch("cli.service.subprocess.run", side_effect=PermissionError):
            self.assertFalse(restart_display_services())
