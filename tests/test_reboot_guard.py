"""Automatic reboot stops after the configured limit."""

import json
import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

from config.constants import MAX_REBOOTS
from runtime import reboot_guard, startup


class TestRebootGuard(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.counter = os.path.join(self.temp_dir, "reboot_counter.json")
        self.patch = patch.object(startup, "REBOOT_COUNTER_FILE", self.counter)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def test_allows_reboots_until_the_limit(self):
        for _ in range(MAX_REBOOTS):
            self.assertTrue(reboot_guard.allow_automatic_reboot())
        self.assertFalse(reboot_guard.allow_automatic_reboot())
        with open(self.counter) as handle:
            self.assertEqual(json.load(handle)["count"], MAX_REBOOTS)

    def test_limit_does_not_increment_past_the_cap(self):
        with open(self.counter, "w") as handle:
            json.dump(
                {"count": MAX_REBOOTS, "last_reboot_time": datetime.now().isoformat()},
                handle,
            )
        self.assertFalse(reboot_guard.allow_automatic_reboot())
        self.assertEqual(startup.get_reboot_count(), MAX_REBOOTS)
