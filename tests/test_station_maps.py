"""Station maps agree with the routes a board is allowed to select."""

import unittest

from config.route_maps import MissingRouteMapsError, require_route_maps
from config.station_id_maps import station_id_maps
from config.station_led_maps import station_led_maps
from config.validation import VALID_ROUTES, validate_settings

# LED names that cannot light because no stop id maps to them.
# Empty while every LED-map name is a current station in the ID map.
KNOWN_LED_NAMES_WITHOUT_IDS = {}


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

    def test_indices_are_unique_and_cover_the_strip(self):
        # Red's outbound map skips 17-33 (the inbound trunk) and its inbound map
        # skips 34-38 (the outbound Braintree branch). Together they fill the strip.
        red_outbound_gap = set(range(17, 34))
        red_inbound_gap = set(range(34, 39))
        for route in sorted(VALID_ROUTES):
            outbound, inbound = station_led_maps[route]()
            sides = {"outbound": list(outbound.values()), "inbound": list(inbound.values())}
            for name, values in sides.items():
                self.assertEqual(len(values), len(set(values)), f"{route} {name} duplicate")
                self.assertTrue(all(isinstance(index, int) and index >= 0 for index in values))
                span = set(range(min(values), max(values) + 1))
                if route == "Red" and name == "outbound":
                    self.assertEqual(span - set(values), red_outbound_gap)
                elif route == "Red" and name == "inbound":
                    self.assertEqual(span - set(values), red_inbound_gap)
                else:
                    self.assertEqual(set(values), span, f"{route} {name}")
            combined = set(sides["outbound"]) | set(sides["inbound"])
            self.assertTrue(set(sides["outbound"]).isdisjoint(sides["inbound"]), route)
            self.assertEqual(combined, set(range(max(combined) + 1)), route)

    def test_known_route_is_kept(self):
        with self.assertNoLogs("config.validation", level="WARNING"):
            settings = validate_settings({"route": "Orange"})
        self.assertEqual(settings["route"], "Orange")
