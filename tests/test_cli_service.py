"""systemctl restarts used by the CLI."""

import unittest
from unittest.mock import Mock, patch

from cli.service import restart_display_services


class TestRestartDisplayServices(unittest.TestCase):
    def test_success(self):
        with patch("cli.service.subprocess.run", return_value=Mock(returncode=0)) as run:
            self.assertTrue(restart_display_services())
        self.assertEqual(run.call_count, 2)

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
