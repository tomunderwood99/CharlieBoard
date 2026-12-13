"""Tests for CharlieBoard CLI color parsing and settings patching."""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from cli.colors import format_color, parse_color
from cli.main import main
from cli.settings_cmd import (
    cmd_set_bedtime,
    cmd_set_brightness,
    cmd_set_color,
    cmd_set_route,
    cmd_show,
)
from config.settings import SettingsManager
from config.validation import DEFAULT_SETTINGS


class TestParseColor(unittest.TestCase):
    def test_hex_with_hash(self):
        self.assertEqual(parse_color("#ff0000"), [255, 0, 0])

    def test_hex_without_hash(self):
        self.assertEqual(parse_color("00ff00"), [0, 255, 0])

    def test_comma_separated(self):
        self.assertEqual(parse_color("255,128,0"), [255, 128, 0])

    def test_space_separated(self):
        self.assertEqual(parse_color("10 20 30"), [10, 20, 30])

    def test_invalid_component_count(self):
        with self.assertRaises(ValueError):
            parse_color("255,0")

    def test_out_of_range(self):
        with self.assertRaises(ValueError):
            parse_color("256,0,0")

    def test_non_integer(self):
        with self.assertRaises(ValueError):
            parse_color("red,0,0")


class TestFormatColor(unittest.TestCase):
    def test_format(self):
        self.assertEqual(format_color([255, 0, 0]), "rgb(255, 0, 0)")


class TestPatchSettings(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.env_path = os.path.join(self.temp_dir, ".env")
        with open(self.env_path, "w") as f:
            f.write("ROUTE=Red\n")
            f.write("DISPLAY_MODE=vehicles\n")
            f.write("POWER_SWITCH=off\n")
            f.write("BEDTIME_START=22:00\n")
            f.write("BEDTIME_END=07:00\n")
            f.write("BRIGHTNESS=1.0\n")
            f.write("STOPPED_COLOR=[255,0,0]\n")
            f.write("INCOMING_COLOR=[255,75,75]\n")
            f.write("TRANSIT_COLOR=[150,150,150]\n")
            f.write("MIN_SPEED_COLOR=[0,255,0]\n")
            f.write("MAX_SPEED_COLOR=[255,0,0]\n")
            f.write("NULL_SPEED_COLOR=[0,0,255]\n")
            f.write("MIN_OCCUPANCY_COLOR=[0,255,0]\n")
            f.write("MAX_OCCUPANCY_COLOR=[255,0,0]\n")
            f.write("NULL_OCCUPANCY_COLOR=[0,0,255]\n")
        self.manager = SettingsManager(env_file=self.env_path)

    def test_patch_power_preserves_route(self):
        self.assertTrue(self.manager.patch_settings({"power_switch": "on"}))
        settings = self.manager.load_settings()
        self.assertEqual(settings["power_switch"], "on")
        self.assertEqual(settings["route"], "Red")

    def test_patch_route_changes_route(self):
        self.assertTrue(self.manager.patch_settings({"route": "Orange"}, preserve_route=False))
        settings = self.manager.load_settings()
        self.assertEqual(settings["route"], "Orange")

    def test_patch_bedtime_partial(self):
        self.assertTrue(self.manager.patch_settings({"bedtime_start": "23:30"}))
        settings = self.manager.load_settings()
        self.assertEqual(settings["bedtime_start"], "23:30")
        self.assertEqual(settings["bedtime_end"], "07:00")

    def test_patch_invalid_time_falls_back(self):
        self.assertTrue(self.manager.patch_settings({"bedtime_start": "invalid"}))
        settings = self.manager.load_settings()
        self.assertEqual(settings["bedtime_start"], DEFAULT_SETTINGS["bedtime_start"])

    def test_patch_brightness(self):
        self.assertTrue(self.manager.patch_settings({"brightness": 0.25}))
        settings = self.manager.load_settings()
        self.assertEqual(settings["brightness"], 0.25)


class TestCliCommands(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.env_path = os.path.join(self.temp_dir, ".env")
        with open(self.env_path, "w") as handle:
            handle.write("ROUTE=Red\nDISPLAY_MODE=vehicles\nPOWER_SWITCH=off\n")
            handle.write("BEDTIME_START=22:00\nBEDTIME_END=07:00\nBRIGHTNESS=1.0\n")
        self.manager = SettingsManager(env_file=self.env_path)

    def test_show_prints_the_route(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(cmd_show(self.manager), 0)
        self.assertIn("Route:        Red", output.getvalue())

    def test_set_bedtime_partial_and_invalid(self):
        self.assertEqual(cmd_set_bedtime(self.manager, None, None), 1)
        self.assertEqual(cmd_set_bedtime(self.manager, "23:15", None), 0)
        self.assertEqual(self.manager.load_settings()["bedtime_start"], "23:15")
        self.assertEqual(self.manager.load_settings()["bedtime_end"], "07:00")
        self.assertEqual(cmd_set_bedtime(self.manager, None, "05:45"), 0)
        self.assertEqual(self.manager.load_settings()["bedtime_end"], "05:45")
        self.assertEqual(cmd_set_bedtime(self.manager, "nope", None), 0)
        self.assertEqual(
            self.manager.load_settings()["bedtime_start"],
            DEFAULT_SETTINGS["bedtime_start"],
        )

    def test_set_color_names_and_values(self):
        self.assertEqual(cmd_set_color(self.manager, "max-speed", "1,2,3"), 0)
        self.assertEqual(self.manager.load_settings()["max_speed_color"], [1, 2, 3])
        error = io.StringIO()
        with redirect_stderr(error):
            self.assertEqual(cmd_set_color(self.manager, "not-a-color", "1,2,3"), 1)
            self.assertEqual(cmd_set_color(self.manager, "stopped", "nope"), 1)
        self.assertIn("Unknown color", error.getvalue())

    def test_set_brightness_clamps_and_rejects_text(self):
        self.assertEqual(cmd_set_brightness(self.manager, "2"), 0)
        self.assertEqual(self.manager.load_settings()["brightness"], 1.0)
        error = io.StringIO()
        with redirect_stderr(error):
            self.assertEqual(cmd_set_brightness(self.manager, "bright"), 1)
        self.assertIn("Invalid brightness", error.getvalue())

    def test_set_route_restarts_services(self):
        with patch("cli.settings_cmd.restart_display_services", return_value=True) as restart:
            self.assertEqual(cmd_set_route(self.manager, "Blue"), 0)
        restart.assert_called_once()
        self.assertEqual(self.manager.load_settings()["route"], "Blue")

    def test_main_parses_show_set_and_reboot(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["--env", self.env_path, "show"]), 0)
        self.assertIn("Route:        Red", output.getvalue())
        with patch("cli.main.restart_display_services", return_value=True):
            self.assertEqual(main(["reboot"]), 0)
        self.assertEqual(main(["--env", self.env_path, "set", "power", "on"]), 0)
        self.assertEqual(self.manager.load_settings()["power_switch"], "on")
