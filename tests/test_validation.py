"""Settings and vehicle payload validation."""

import math
import unittest

from config.constants import BRIGHTNESS_MAX, BRIGHTNESS_MIN, DEFAULT_BRIGHTNESS
from config.validation import (
    DEFAULT_SETTINGS,
    validate_brightness,
    validate_color,
    validate_settings,
    validate_time,
    validate_vehicle_data,
)


class TestValidateColor(unittest.TestCase):
    def test_valid_color_is_kept(self):
        self.assertEqual(validate_color([1, 2, 3], [0, 0, 0]), [1, 2, 3])

    def test_wrong_length_uses_the_default(self):
        self.assertEqual(validate_color([1, 2], [9, 9, 9]), [9, 9, 9])

    def test_out_of_range_is_clamped(self):
        self.assertEqual(validate_color([300, -1, 10], [0, 0, 0]), [255, 0, 10])

    def test_non_int_uses_the_default(self):
        self.assertEqual(validate_color(["red", 0, 0], [1, 2, 3]), [1, 2, 3])


class TestValidateTime(unittest.TestCase):
    def test_valid_bounds(self):
        self.assertEqual(validate_time("00:00", "22:00"), "00:00")
        self.assertEqual(validate_time("23:59", "22:00"), "23:59")

    def test_invalid_values_use_the_default(self):
        for value in ("24:00", "7:00", "junk", None, 700):
            self.assertEqual(validate_time(value, "22:00"), "22:00")


class TestValidateBrightness(unittest.TestCase):
    def test_clamps_to_the_user_scale(self):
        self.assertEqual(validate_brightness(-0.2), BRIGHTNESS_MIN)
        self.assertEqual(validate_brightness(1.5), BRIGHTNESS_MAX)
        self.assertEqual(validate_brightness(0.25), 0.25)

    def test_nan_uses_the_default(self):
        self.assertEqual(validate_brightness(math.nan), DEFAULT_BRIGHTNESS)
        self.assertFalse(math.isnan(validate_brightness(math.nan, 0.2)))
        self.assertEqual(validate_brightness(math.nan, 0.2), 0.2)

    def test_strings_use_the_default(self):
        self.assertEqual(validate_brightness("bright"), DEFAULT_BRIGHTNESS)
        self.assertEqual(validate_brightness(None), DEFAULT_BRIGHTNESS)


class TestValidateVehicleData(unittest.TestCase):
    def test_missing_id_is_rejected(self):
        for payload in (None, [], {}, {"attributes": {}}):
            with self.assertRaises(ValueError):
                validate_vehicle_data(payload)

    def test_id_is_returned_unchanged(self):
        payload = {"id": "R-1", "attributes": {}}
        self.assertIs(validate_vehicle_data(payload), payload)


class TestValidateSettings(unittest.TestCase):
    def test_bad_route_mode_and_power_fall_back(self):
        validated = validate_settings(
            {
                "route": "Purple",
                "display_mode": "disco",
                "power_switch": "maybe",
            }
        )
        self.assertEqual(validated["route"], DEFAULT_SETTINGS["route"])
        self.assertEqual(validated["display_mode"], DEFAULT_SETTINGS["display_mode"])
        self.assertEqual(validated["power_switch"], DEFAULT_SETTINGS["power_switch"])

    def test_partial_dict_keeps_other_defaults(self):
        validated = validate_settings({"brightness": 0.4})
        self.assertEqual(validated["brightness"], 0.4)
        self.assertEqual(validated["route"], DEFAULT_SETTINGS["route"])
        self.assertEqual(validated["bedtime_start"], DEFAULT_SETTINGS["bedtime_start"])

    def test_missing_route_stays_quiet(self):
        with self.assertNoLogs("config.validation", level="WARNING"):
            validated = validate_settings({})
        self.assertEqual(validated["route"], DEFAULT_SETTINGS["route"])
