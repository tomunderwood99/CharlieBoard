"""Reboot-loop counter and process health checks."""

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from config.constants import MAX_REBOOTS, REBOOT_WINDOW_HOURS
from runtime import startup


class TestRebootCounter(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.counter = os.path.join(self.temp_dir, "reboot_counter.json")
        self.patch = patch.object(startup, "REBOOT_COUNTER_FILE", self.counter)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def test_increment_expire_and_reset(self):
        self.assertEqual(startup.get_reboot_count(), 0)
        self.assertEqual(startup.increment_reboot_count(), 1)
        self.assertEqual(startup.increment_reboot_count(), 2)

        with open(self.counter) as handle:
            data = json.load(handle)
        data["last_reboot_time"] = (
            datetime.now() - timedelta(hours=REBOOT_WINDOW_HOURS, seconds=1)
        ).isoformat()
        with open(self.counter, "w") as handle:
            json.dump(data, handle)
        self.assertEqual(startup.get_reboot_count(), 0)
        self.assertFalse(os.path.exists(self.counter))

        startup.increment_reboot_count()
        startup.reset_reboot_count()
        self.assertEqual(startup.get_reboot_count(), 0)

    def test_safe_mode_threshold(self):
        with open(self.counter, "w") as handle:
            json.dump(
                {"count": MAX_REBOOTS, "last_reboot_time": datetime.now().isoformat()},
                handle,
            )
        with (
            patch.object(startup, "safe_mode_wait") as safe_mode,
            patch.object(startup.time, "sleep"),
            patch.object(startup.subprocess, "run"),
        ):
            self.assertFalse(startup.system_reboot())
        safe_mode.assert_called_once()

    def test_blue_fallback_uses_a_stubbed_strip(self):
        pixels = Mock()
        board = Mock()
        neopixel = Mock()
        neopixel.NeoPixel.return_value = pixels
        neopixel.GRB = "GRB"
        with patch.dict("sys.modules", {"board": board, "neopixel": neopixel}):
            startup.set_leds_blue_fallback()
        pixels.fill.assert_called_once()
        pixels.show.assert_called_once()


class TestProcessHealth(unittest.TestCase):
    def test_running_exited_and_unresponsive(self):
        running = Mock()
        running.poll.return_value = None
        running.pid = 123
        with patch.object(startup.os, "kill"):
            healthy, detail = startup.check_process_health(running, "display")
        self.assertTrue(healthy)
        self.assertIsNone(detail)

        stopped = Mock()
        stopped.poll.return_value = 1
        healthy, detail = startup.check_process_health(stopped, "display")
        self.assertFalse(healthy)
        self.assertIn("stopped", detail)

        dead = Mock()
        dead.poll.return_value = None
        dead.pid = 5
        with patch.object(startup.os, "kill", side_effect=OSError):
            healthy, detail = startup.check_process_health(dead, "display")
        self.assertFalse(healthy)
        self.assertIn("not responding", detail)
