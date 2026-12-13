"""Bedtime windows and MBTA quiet hours."""

import unittest
from datetime import datetime, time
from zoneinfo import ZoneInfo

from config.bedtime import BedtimeManager, is_mbta_quiet_hours

EASTERN = ZoneInfo("America/New_York")


class TestBedtimeWindow(unittest.TestCase):
    def test_same_day_window_is_start_inclusive_and_end_exclusive(self):
        manager = BedtimeManager("02:00", "09:00")
        self.assertTrue(manager.is_bedtime(datetime(2026, 6, 1, 2, 0)))
        self.assertTrue(manager.is_bedtime(datetime(2026, 6, 1, 8, 59)))
        self.assertFalse(manager.is_bedtime(datetime(2026, 6, 1, 1, 59)))
        self.assertFalse(manager.is_bedtime(datetime(2026, 6, 1, 9, 0)))

    def test_midnight_crossing_window(self):
        manager = BedtimeManager("22:00", "06:00")
        self.assertTrue(manager.is_bedtime(datetime(2026, 6, 1, 22, 0)))
        self.assertTrue(manager.is_bedtime(datetime(2026, 6, 2, 0, 0)))
        self.assertTrue(manager.is_bedtime(datetime(2026, 6, 2, 5, 59)))
        self.assertFalse(manager.is_bedtime(datetime(2026, 6, 1, 21, 59)))
        self.assertFalse(manager.is_bedtime(datetime(2026, 6, 2, 6, 0)))

    def test_invalid_input_falls_back_to_defaults(self):
        manager = BedtimeManager("not-a-time", "also-bad")
        self.assertEqual(manager.bedtime_start, time(22, 0))
        self.assertEqual(manager.bedtime_end, time(6, 0))


class TestQuietHours(unittest.TestCase):
    def test_bounds_in_eastern_time(self):
        self.assertTrue(is_mbta_quiet_hours(datetime(2026, 6, 1, 0, 0, tzinfo=EASTERN)))
        self.assertTrue(is_mbta_quiet_hours(datetime(2026, 6, 1, 5, 59, tzinfo=EASTERN)))
        self.assertFalse(is_mbta_quiet_hours(datetime(2026, 6, 1, 6, 0, tzinfo=EASTERN)))
        self.assertFalse(is_mbta_quiet_hours(datetime(2026, 6, 1, 12, 0, tzinfo=EASTERN)))

    def test_spring_forward_and_fall_back(self):
        # 2026-03-08 02:00 EST becomes 03:00 EDT. 05:30 that morning is still quiet.
        spring_quiet = datetime(2026, 3, 8, 5, 30, tzinfo=EASTERN)
        spring_open = datetime(2026, 3, 8, 6, 0, tzinfo=EASTERN)
        self.assertTrue(is_mbta_quiet_hours(spring_quiet))
        self.assertFalse(is_mbta_quiet_hours(spring_open))

        # 2026-11-01 01:30 happens twice. Both folds are before 06:00 ET.
        fall_first = datetime(2026, 11, 1, 1, 30, tzinfo=EASTERN, fold=0)
        fall_second = datetime(2026, 11, 1, 1, 30, tzinfo=EASTERN, fold=1)
        fall_open = datetime(2026, 11, 1, 6, 0, tzinfo=EASTERN)
        self.assertTrue(is_mbta_quiet_hours(fall_first))
        self.assertTrue(is_mbta_quiet_hours(fall_second))
        self.assertFalse(is_mbta_quiet_hours(fall_open))
