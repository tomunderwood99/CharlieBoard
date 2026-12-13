"""Settings file writes and reload decisions."""

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from config.settings import SettingsManager, _render_env_text


class TestRenderEnvText(unittest.TestCase):
    def test_updates_known_keys_and_keeps_the_rest(self):
        existing = "# keep me\nCUSTOM_KEY=hello\nROUTE=Red\nROUTE=Blue\n"
        rendered = _render_env_text(existing, {"route": "Orange", "brightness": 0.5})
        self.assertIn("# keep me\n", rendered)
        self.assertIn("CUSTOM_KEY=hello\n", rendered)
        self.assertEqual(rendered.count("ROUTE="), 1)
        self.assertIn("ROUTE=Orange\n", rendered)
        self.assertIn("BRIGHTNESS=0.5\n", rendered)


class TestSaveSettings(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.env_path = os.path.join(self.temp_dir, ".env")
        with open(self.env_path, "w") as handle:
            handle.write("# keep me\n")
            handle.write("CUSTOM_KEY=hello\n")
            handle.write("ROUTE=Red\n")
            handle.write("BRIGHTNESS=1.0\n")
        self.manager = SettingsManager(env_file=self.env_path)

    def tearDown(self):
        shutil.rmtree(self.temp_dir)

    def test_comment_and_custom_key_survive_a_brightness_change(self):
        self.assertTrue(self.manager.patch_settings({"brightness": 0.5}))
        with open(self.env_path) as handle:
            text = handle.read()
        self.assertIn("# keep me\n", text)
        self.assertIn("CUSTOM_KEY=hello\n", text)
        self.assertIn("BRIGHTNESS=0.5\n", text)
        self.assertEqual(self.manager.load_settings()["brightness"], 0.5)
        self.assertEqual(self.manager.load_settings()["route"], "Red")

    def test_failed_replace_leaves_the_original_file(self):
        with open(self.env_path) as handle:
            original = handle.read()
        with patch("config.settings.os.replace", side_effect=OSError("disk full")):
            self.assertFalse(self.manager.patch_settings({"brightness": 0.25}))
        with open(self.env_path) as handle:
            self.assertEqual(handle.read(), original)


class TestCheckAndReload(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.env_path = os.path.join(self.temp_dir, ".env")

    def tearDown(self):
        shutil.rmtree(self.temp_dir)

    def _write(self, brightness):
        with open(self.env_path, "w") as handle:
            handle.write(f"ROUTE=Red\nBRIGHTNESS={brightness}\n")

    def test_missing_file_returns_none_and_logs_once(self):
        missing = os.path.join(self.temp_dir, "no-such.env")
        manager = SettingsManager(env_file=missing)
        with self.assertLogs("config.settings", level="ERROR") as logs:
            self.assertIsNone(manager.check_and_reload())
        self.assertTrue(any("missing" in line.lower() for line in logs.output))
        with self.assertNoLogs("config.settings", level="ERROR"):
            self.assertIsNone(manager.check_and_reload())

    def test_unchanged_file_returns_none(self):
        self._write("1.0")
        manager = SettingsManager(env_file=self.env_path)
        manager.load_settings()
        self.assertIsNone(manager.check_and_reload())

    def test_newer_mtime_returns_the_new_settings(self):
        self._write("1.0")
        manager = SettingsManager(env_file=self.env_path)
        manager.load_settings()
        self._write("0.2")
        # The rewrite can land in the same mtime second as the first write.
        later = os.path.getmtime(self.env_path) + 1
        os.utime(self.env_path, (later, later))
        settings = manager.check_and_reload()
        self.assertIsNotNone(settings)
        self.assertEqual(settings["brightness"], 0.2)
        self.assertIsNone(manager.check_and_reload())


class TestLoadSettings(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.env_path = os.path.join(self.temp_dir, ".env")

    def tearDown(self):
        shutil.rmtree(self.temp_dir)

    def _manager(self, text):
        with open(self.env_path, "w") as handle:
            handle.write(text)
        return SettingsManager(env_file=self.env_path)

    def test_invalid_values_fall_back(self):
        manager = self._manager("ROUTE=Nope\nBRIGHTNESS=nope\nSTOPPED_COLOR=not-json\n")
        settings = manager.load_settings()
        self.assertEqual(settings["route"], "Red")
        self.assertEqual(settings["brightness"], 1.0)
        self.assertEqual(settings["stopped_color"], [255, 0, 0])

    def test_api_key_none_string(self):
        manager = self._manager("MBTA_API_KEY=None\n")
        self.assertIsNone(manager.load_settings()["mbta_api_key"])

    def test_debugger_json_and_comma_list(self):
        json_manager = self._manager('DEBUGGER=["alpha", "beta"]\n')
        self.assertEqual(json_manager.load_settings()["debugger"], ["alpha", "beta"])
        comma_manager = self._manager("DEBUGGER=alpha, beta\n")
        self.assertEqual(comma_manager.load_settings()["debugger"], ["alpha", "beta"])

    def test_save_load_round_trip(self):
        manager = self._manager("ROUTE=Red\nBRIGHTNESS=1.0\n# keep\n")
        self.assertTrue(
            manager.save_settings({"route": "Blue", "brightness": 0.3}, preserve_keys=[])
        )
        reloaded = SettingsManager(env_file=self.env_path).load_settings()
        self.assertEqual(reloaded["route"], "Blue")
        self.assertEqual(reloaded["brightness"], 0.3)
