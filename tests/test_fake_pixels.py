"""LEDController accepts an in-memory strip and does not import GPIO libraries."""

import sys
import unittest
from unittest.mock import patch

from config.bedtime import BedtimeManager
from config.constants import BRIGHTNESS_MULTIPLIER
from display.controller.led_controller import LEDController

from tests.fakes import FakePixels


class TestFakePixels(unittest.TestCase):
    def test_controller_module_does_not_import_hardware(self):
        self.assertNotIn("board", sys.modules)
        self.assertNotIn("neopixel", sys.modules)

    def test_update_display_writes_stations_and_color_key(self):
        pixels = FakePixels(5)
        with patch.object(BedtimeManager, "is_bedtime", return_value=False):
            controller = LEDController(
                led_count=2,
                color_key_count=3,
                brightness=1.0,
                power_state="on",
                pixels=pixels,
            )
            controller.update_display(
                [(1, 2, 3), (4, 5, 6)],
                [(7, 8, 9), (10, 11, 12), (13, 14, 15)],
            )

        self.assertIs(controller.pixels, pixels)
        self.assertEqual(pixels.brightness, BRIGHTNESS_MULTIPLIER)
        self.assertEqual(pixels[0], (1, 2, 3))
        self.assertEqual(pixels[1], (4, 5, 6))
        self.assertEqual(pixels[-1], (7, 8, 9))
        self.assertEqual(pixels[-2], (10, 11, 12))
        self.assertEqual(pixels[-3], (13, 14, 15))
        self.assertGreaterEqual(pixels.show_count, 2)
