"""Flask routes with the metrics and settings objects swapped out."""

import unittest
from unittest.mock import patch

from web_interface.app import create_app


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
        self.metrics = _Metrics()
        self.settings = _Settings()
        self.app = create_app(settings_manager=self.settings, metrics=self.metrics)
        self.client = self.app.test_client()

    def test_health_status_codes(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        unhealthy = create_app(
            settings_manager=_Settings(), metrics=_Metrics(health={"healthy": False})
        )
        self.assertEqual(unhealthy.test_client().get("/health").status_code, 503)
        exploding = create_app(settings_manager=_Settings(), metrics=_Metrics(explode=True))
        self.assertEqual(exploding.test_client().get("/health").status_code, 500)

    def test_metrics_and_system_status(self):
        metrics = self.client.get("/metrics")
        status = self.client.get("/system_status")
        self.assertEqual(metrics.status_code, 200)
        self.assertIn(b"api_latency", metrics.data)
        self.assertEqual(status.status_code, 200)
        self.assertIn(b"overall_healthy", status.data)

    def test_get_settings_masks_the_api_key(self):
        response = self.client.get("/get_settings")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["MBTA_API_KEY"], "********")

    def test_save_preserves_a_masked_or_short_key(self):
        with patch("web_interface.app.notify_settings_changed"):
            masked = self.client.post("/save_settings", json={"MBTA_API_KEY": "********"})
            self.assertEqual(masked.status_code, 200)
            self.assertEqual(self.settings.saved["mbta_api_key"], "k" * 40)

            short = self.client.post("/save_settings", json={"MBTA_API_KEY": "abc"})
            self.assertEqual(short.status_code, 200)
            self.assertEqual(self.settings.saved["mbta_api_key"], "k" * 40)

    def test_save_failure_returns_500(self):
        manager = _Settings(save_ok=False)
        client = create_app(settings_manager=manager, metrics=_Metrics()).test_client()
        with patch("web_interface.app.notify_settings_changed") as notify:
            response = client.post("/save_settings", json={"BRIGHTNESS": 0.5})
        self.assertEqual(response.status_code, 500)
        notify.assert_not_called()
