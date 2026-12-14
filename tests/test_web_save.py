"""Web save reports failure instead of success."""

import unittest
from unittest.mock import patch

from web_interface.app import create_app


class _FailingManager:
    def check_and_reload(self):
        return None

    def load_settings(self):
        return {"mbta_api_key": "existing-key"}

    def save_settings(self, settings):
        return False

    def force_reload(self):
        raise AssertionError("force_reload should not run after a failed save")


class _Metrics:
    def get_health_status(self):
        return {"healthy": True}

    def get_performance_metrics(self):
        return {}


class TestSaveSettingsFailure(unittest.TestCase):
    def test_failed_save_returns_500_and_does_not_signal(self):
        client = create_app(settings_manager=_FailingManager(), metrics=_Metrics()).test_client()
        with patch("web_interface.app.notify_settings_changed") as notify:
            response = client.post("/save_settings", json={"BRIGHTNESS": 0.5})
        self.assertEqual(response.status_code, 500)
        self.assertIn(b"Failed to save settings", response.data)
        notify.assert_not_called()
