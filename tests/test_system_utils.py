"""Uptime formatting and patched system probes."""

import unittest
from unittest.mock import mock_open, patch

from monitoring.system_utils import format_uptime, get_cpu_temperature, get_memory_usage


class TestFormatUptime(unittest.TestCase):
    def test_bounds(self):
        self.assertEqual(format_uptime(0), "Unknown")
        self.assertEqual(format_uptime(-5), "Unknown")
        self.assertEqual(format_uptime(59), "0m 59s")
        self.assertEqual(format_uptime(3600), "1h 0m")
        self.assertEqual(format_uptime(90061), "1d 1h 1m")


class TestSystemProbes(unittest.TestCase):
    def test_memory_usage_parses_free(self):
        output = (
            "              total        used        free\n"
            "Mem:           1000         400         600\n"
        )
        with patch("monitoring.system_utils.subprocess.run") as run:
            run.return_value.stdout = output
            usage = get_memory_usage()
        self.assertEqual(usage["total_mb"], 1000)
        self.assertEqual(usage["used_mb"], 400)
        self.assertEqual(usage["percent_used"], 40.0)

    def test_memory_usage_failure_returns_none(self):
        with patch("monitoring.system_utils.subprocess.run", side_effect=OSError("no free")):
            self.assertIsNone(get_memory_usage())

    def test_cpu_temperature(self):
        with patch("builtins.open", mock_open(read_data="45123\n")):
            self.assertEqual(get_cpu_temperature(), 45.1)

    def test_cpu_temperature_missing_returns_none(self):
        with patch("builtins.open", side_effect=FileNotFoundError):
            self.assertIsNone(get_cpu_temperature())
