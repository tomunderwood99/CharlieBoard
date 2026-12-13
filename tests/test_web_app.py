"""Flask routes with the metrics and settings objects swapped out."""

import unittest
from unittest.mock import patch

from web_interface.app import app


class _Metrics:
    def __init__(self, health=None, explode=False):
        self.health = health or {
            "healthy": True,
            "api_healthy": True,
            "led_healthy": True,
            "session_uptime_seconds": 60,
            "total_uptime_seconds": 120,
            "active_vehicles": 1,
            "display_mode": "vehicles",
        }
        self.explode = explode

    def get_health_status(self):
        if self.explode:
            raise RuntimeError("health failed")
        return self.health

    def get_performance_metrics(self):
        return {"api_latency": {"avg": 1}}


class _Settings:
    def __init__(self, current=None, save_ok=True):
        self.current = current or {"mbta_api_key": "k" * 40, "route": "Red", "brightness": 1.0}
        self.save_ok = save_ok
        self.saved = None

    def check_and_reload(self):
        return None

    def load_settings(self):
        return dict(self.current)

    def force_reload(self):
        return dict(self.current)

    def save_settings(self, settings):
        self.saved = settings
        return self.save_ok


class TestWebApp(unittest.TestCase):
    def setUp(self):
        from web_interface import app as app_module

        self.module = app_module
        self.original_metrics = app_module.metrics
        self.original_settings = app_module.settings_manager
        self.client = app.test_client()

    def tearDown(self):
        self.module.metrics = self.original_metrics
        self.module.settings_manager = self.original_settings

    def test_health_status_codes(self):
        self.module.metrics = _Metrics()
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.module.metrics = _Metrics(health={"healthy": False})
        self.assertEqual(self.client.get("/health").status_code, 503)
        self.module.metrics = _Metrics(explode=True)
        self.assertEqual(self.client.get("/health").status_code, 500)

    def test_metrics_and_system_status(self):
        self.module.metrics = _Metrics()
        metrics = self.client.get("/metrics")
        status = self.client.get("/system_status")
        self.assertEqual(metrics.status_code, 200)
        self.assertIn(b"api_latency", metrics.data)
        self.assertEqual(status.status_code, 200)
        self.assertIn(b"overall_healthy", status.data)

    def test_get_settings_masks_the_api_key(self):
        self.module.settings_manager = _Settings()
        response = self.client.get("/get_settings")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["MBTA_API_KEY"], "********")

    def test_save_preserves_a_masked_or_short_key(self):
        manager = _Settings()
        self.module.settings_manager = manager
        with patch("web_interface.app.notify_settings_changed"):
            masked = self.client.post("/save_settings", json={"MBTA_API_KEY": "********"})
            self.assertEqual(masked.status_code, 200)
            self.assertEqual(manager.saved["mbta_api_key"], "k" * 40)

            short = self.client.post("/save_settings", json={"MBTA_API_KEY": "abc"})
            self.assertEqual(short.status_code, 200)
            self.assertEqual(manager.saved["mbta_api_key"], "k" * 40)

    def test_save_failure_returns_500(self):
        self.module.settings_manager = _Settings(save_ok=False)
        with patch("web_interface.app.notify_settings_changed") as notify:
            response = self.client.post("/save_settings", json={"BRIGHTNESS": 0.5})
        self.assertEqual(response.status_code, 500)
        notify.assert_not_called()
