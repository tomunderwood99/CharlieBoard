"""LEDController behavior against an in-memory strip."""

import unittest
from unittest.mock import patch

from config.bedtime import BedtimeManager
from config.constants import (
    BRIGHTNESS_MULTIPLIER,
    NETWORK_DISCONNECTED_COLOR,
    NETWORK_RECONNECTING_COLOR,
)
from display.controller.led_controller import LEDController

from tests.fakes import FakePixels


def controller(pixels, power="on", **kwargs):
    return LEDController(
        led_count=2,
        color_key_count=3,
        brightness=1.0,
        power_state=power,
        pixels=pixels,
        **kwargs,
    )


class TestLedController(unittest.TestCase):
    def _awake(self):
        return patch.object(BedtimeManager, "is_bedtime", return_value=False)

    def test_power_and_bedtime_control_the_display(self):
        pixels = FakePixels(5)
        with self._awake():
            on = controller(pixels, power="on")
            self.assertTrue(on.is_display_on())
            off = controller(FakePixels(5), power="off")
            self.assertFalse(off.is_display_on())
        asleep = controller(FakePixels(5), power="on")
        with patch.object(BedtimeManager, "is_bedtime", return_value=True):
            self.assertFalse(asleep.is_display_on())

    def test_network_status_overrides_the_stations(self):
        pixels = FakePixels(5)
        with self._awake():
            board = controller(pixels)
            board.update_display([(1, 2, 3), (4, 5, 6)], [(7, 8, 9)] * 3)
            board.set_network_status("disconnected")
            self.assertEqual(pixels[0], NETWORK_DISCONNECTED_COLOR)
            board.set_network_status("reconnecting")
            self.assertEqual(pixels[0], NETWORK_RECONNECTING_COLOR)
            self.assertNotEqual(pixels[0], (1, 2, 3))

    def test_color_key_sits_at_the_end_of_the_strip(self):
        pixels = FakePixels(5)
        with self._awake():
            board = controller(pixels)
            board.update_display(
                [(1, 2, 3), (4, 5, 6)],
                [(7, 8, 9), (10, 11, 12), (13, 14, 15)],
            )
        self.assertEqual(pixels[0], (1, 2, 3))
        self.assertEqual(pixels[1], (4, 5, 6))
        self.assertEqual(pixels[-1], (7, 8, 9))
        self.assertEqual(pixels[-2], (10, 11, 12))
        self.assertEqual(pixels[-3], (13, 14, 15))

    def test_clear_station_leds_keeps_the_key(self):
        pixels = FakePixels(5)
        with self._awake():
            board = controller(pixels)
            board.update_display(
                [(1, 2, 3), (4, 5, 6)],
                [(7, 8, 9), (10, 11, 12), (13, 14, 15)],
            )
            board.clear_station_leds()
        self.assertEqual(pixels[0], (0, 0, 0))
        self.assertEqual(pixels[1], (0, 0, 0))
        self.assertEqual(pixels[-1], (7, 8, 9))
        self.assertEqual(pixels[-2], (10, 11, 12))
        self.assertEqual(pixels[-3], (13, 14, 15))

    def test_brightness_is_scaled(self):
        pixels = FakePixels(5)
        with self._awake():
            controller(pixels, power="on")
        self.assertEqual(pixels.brightness, BRIGHTNESS_MULTIPLIER)
