"""Station maps agree with the routes a board is allowed to select."""
import os
import sys
import unittest

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from config.route_maps import MissingRouteMapsError, require_route_maps
from config.station_id_maps import station_id_maps
from config.station_led_maps import station_led_maps
from config.validation import VALID_ROUTES, validate_settings

# LED names that cannot light because no stop id maps to them.
# Green-B still has three closed stops on the printed strip. Amory Street
# replaced them in the ID map and has no LED yet; remapping is a separate
# decision because the physical indices stay fixed. Remove a name from this
# set when that station is renamed or remapped.
KNOWN_LED_NAMES_WITHOUT_IDS = {
    "Green-B": {"Pleasant Street", "St. Paul Street", "Boston University West"},
}


class TestStationMaps(unittest.TestCase):
    def test_every_valid_route_has_both_maps(self):
        for route in VALID_ROUTES:
            self.assertIn(route, station_led_maps, route)
            self.assertIn(route, station_id_maps, route)
            require_route_maps(route)
            outbound, inbound = station_led_maps[route]()
            self.assertIsInstance(outbound, dict)
            self.assertIsInstance(inbound, dict)
            self.assertIsInstance(station_id_maps[route](), dict)

    def test_led_names_exist_in_id_map(self):
        for route in VALID_ROUTES:
            outbound, inbound = station_led_maps[route]()
            led_names = set(outbound) | set(inbound)
            id_names = set(station_id_maps[route]().values())
            missing = led_names - id_names
            self.assertEqual(
                missing,
                KNOWN_LED_NAMES_WITHOUT_IDS.get(route, set()),
                route,
            )

    def test_orange_uses_massachusetts_avenue(self):
        outbound, inbound = station_led_maps["Orange"]()
        self.assertEqual(outbound["Massachusetts Avenue"], 6)
        self.assertEqual(inbound["Massachusetts Avenue"], 33)
        self.assertNotIn("Massachusetts Ave", outbound)
        self.assertNotIn("Massachusetts Ave", inbound)

    def test_missing_route_names_the_gap(self):
        with self.assertRaises(MissingRouteMapsError) as ctx:
            require_route_maps("Not-A-Route")
        message = str(ctx.exception)
        self.assertIn("Not-A-Route", message)
        self.assertIn("station_led_maps", message)
        self.assertIn("station_id_maps", message)


class TestUnselectableRoute(unittest.TestCase):
    def test_green_all_falls_back_until_it_is_selectable(self):
        # Drop this fallback expectation once Green-All is back in VALID_ROUTES.
        with self.assertLogs("config.validation", level="WARNING") as logs:
            settings = validate_settings({"route": "Green-All"})
        self.assertEqual(settings["route"], "Red")
        self.assertTrue(any("Green-All" in line for line in logs.output))

    def test_unknown_route_falls_back(self):
        with self.assertLogs("config.validation", level="WARNING"):
            settings = validate_settings({"route": "Purple"})
        self.assertEqual(settings["route"], "Red")

    def test_missing_route_stays_quiet(self):
        with self.assertNoLogs("config.validation", level="WARNING"):
            settings = validate_settings({})
        self.assertEqual(settings["route"], "Red")

    def test_known_route_is_kept(self):
        with self.assertNoLogs("config.validation", level="WARNING"):
            settings = validate_settings({"route": "Orange"})
        self.assertEqual(settings["route"], "Orange")
