"""Color interpolation used by speed and occupancy modes."""

import unittest

from display.modes.color_utils import interpolate_color

MIN_COLOR = [0, 0, 0]
MAX_COLOR = [100, 50, 0]


class TestInterpolateColor(unittest.TestCase):
    def test_zero_is_the_min_color(self):
        self.assertEqual(interpolate_color(0, 10, MIN_COLOR, MAX_COLOR), (0, 0, 0))

    def test_midpoint(self):
        self.assertEqual(interpolate_color(5, 10, MIN_COLOR, MAX_COLOR), (50, 25, 0))

    def test_max_and_over_max_cap_at_the_max_color(self):
        expected = (100, 50, 0)
        self.assertEqual(interpolate_color(10, 10, MIN_COLOR, MAX_COLOR), expected)
        self.assertEqual(interpolate_color(25, 10, MIN_COLOR, MAX_COLOR), expected)

    def test_zero_max_value_stays_at_the_min_color(self):
        self.assertEqual(interpolate_color(5, 0, MIN_COLOR, MAX_COLOR), (0, 0, 0))

    def test_negative_value_moves_past_the_min_color(self):
        self.assertEqual(interpolate_color(-5, 10, MIN_COLOR, MAX_COLOR), (-50, -25, 0))
