"""Health status for the writer and the website reader."""

import json
import os
import shutil
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from config.constants import METRICS_FILE_MAX_AGE_SECONDS
from monitoring.metrics import SystemMetrics


class TestMetrics(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.previous = os.getcwd()
        os.chdir(self.temp_dir)
        os.makedirs("logs", exist_ok=True)
        self.thread = patch("monitoring.metrics.threading.Thread.start", lambda self: None)
        self.thread.start()

    def tearDown(self):
        self.thread.stop()
        os.chdir(self.previous)
        shutil.rmtree(self.temp_dir)

    def _writer(self):
        metrics = SystemMetrics(metrics_file="logs/metrics.json", is_writer=True)
        metrics._should_run = False
        return metrics

    def test_writer_health_inside_and_outside_quiet_hours(self):
        metrics = self._writer()
        now = datetime.now()
        metrics._last_api_success = now
        with patch("monitoring.metrics.is_mbta_quiet_hours", return_value=True):
            quiet = metrics.get_health_status()
        self.assertTrue(quiet["is_quiet_hours"])
        self.assertTrue(quiet["healthy"])

        metrics._last_led_update = None
        with patch("monitoring.metrics.is_mbta_quiet_hours", return_value=False):
            daytime = metrics.get_health_status()
        self.assertFalse(daytime["healthy"])
        self.assertFalse(daytime["led_healthy"])

        metrics._last_led_update = now
        with patch("monitoring.metrics.is_mbta_quiet_hours", return_value=False):
            fresh = metrics.get_health_status()
        self.assertTrue(fresh["api_healthy"])
        self.assertTrue(fresh["led_healthy"])

    def test_reader_uses_a_fresh_file_and_rejects_a_stale_one(self):
        path = os.path.join(self.temp_dir, "logs", "metrics.json")
        payload = {"health": {"healthy": True, "api_healthy": True}}
        with open(path, "w") as handle:
            json.dump(payload, handle)
        reader = SystemMetrics(metrics_file=path, is_writer=False)
        self.assertTrue(reader.get_health_status()["healthy"])

        stale = time.time() - METRICS_FILE_MAX_AGE_SECONDS - 5
        os.utime(path, (stale, stale))
        rejected = reader.get_health_status()
        self.assertFalse(rejected["healthy"])
        self.assertIn("not be running", rejected["note"])

    def test_periodic_save_writes_json(self):
        metrics = self._writer()
        metrics._last_api_success = datetime.now() - timedelta(seconds=1)
        metrics._should_run = True
        sleeps = {"count": 0}

        def stop(_seconds):
            sleeps["count"] += 1
            if sleeps["count"] >= 2:
                metrics._should_run = False

        with patch("monitoring.metrics.time.sleep", side_effect=stop):
            metrics._periodic_save()
        with open(metrics.metrics_file) as handle:
            saved = json.load(handle)
        self.assertIn("health", saved)
        self.assertIn("performance", saved)
