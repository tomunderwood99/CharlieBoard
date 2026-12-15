"""LEDController behavior against an in-memory strip."""

import threading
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


class TrackingPixels(FakePixels):
    """Record whether two strip writes are in progress at the same time."""

    def __init__(self, count):
        super().__init__(count)
        self._track = threading.Lock()
        self.active = 0
        self.overlap = False
        self.entered = threading.Event()
        self.release = threading.Event()
        self.block_next = False

    def _begin(self):
        with self._track:
            self.active += 1
            if self.active > 1:
                self.overlap = True
        if self.block_next:
            self.block_next = False
            self.entered.set()
            self.release.wait(2)

    def _end(self):
        with self._track:
            self.active -= 1

    def __setitem__(self, index, color):
        self._begin()
        try:
            super().__setitem__(index, color)
        finally:
            self._end()

    def fill(self, color):
        self._begin()
        try:
            super().fill(color)
        finally:
            self._end()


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

    def test_restore_redraws_the_last_frame(self):
        pixels = FakePixels(5)
        colors = [(1, 2, 3), (4, 5, 6)]
        color_key = [(7, 8, 9), (10, 11, 12), (13, 14, 15)]
        with self._awake():
            board = controller(pixels)
            board.update_display(colors, color_key)
            board.clear_display()
            self.assertEqual(pixels[0], (0, 0, 0))
            finished = threading.Event()

            def redraw():
                board.restore()
                finished.set()

            thread = threading.Thread(target=redraw)
            thread.start()
            # restore() calls update_display while holding the LED lock, so a
            # non-reentrant lock would stall here.
            self.assertTrue(finished.wait(1))
            thread.join(1)
        self.assertEqual(pixels[0], (1, 2, 3))
        self.assertEqual(pixels[1], (4, 5, 6))
        self.assertEqual(pixels[-1], (7, 8, 9))
        self.assertEqual(pixels[-2], (10, 11, 12))
        self.assertEqual(pixels[-3], (13, 14, 15))

    def test_led_writes_do_not_overlap(self):
        pixels = TrackingPixels(5)
        with self._awake():
            board = controller(pixels)
            pixels.block_next = True
            first = threading.Thread(
                target=lambda: board.update_display(
                    [(1, 2, 3), (4, 5, 6)],
                    [(7, 8, 9), (10, 11, 12), (13, 14, 15)],
                )
            )
            first.start()
            self.assertTrue(pixels.entered.wait(1))

            second_started = threading.Event()
            second_done = threading.Event()

            def clear():
                second_started.set()
                board.clear_display()
                second_done.set()

            second = threading.Thread(target=clear)
            second.start()
            self.assertTrue(second_started.wait(1))
            self.assertFalse(second_done.wait(0.1))
            pixels.release.set()
            first.join(1)
            second.join(1)
        self.assertFalse(pixels.overlap)
        self.assertTrue(second_done.is_set())
        self.assertEqual(pixels[0], (0, 0, 0))
