"""Vehicle LED tracking: shared stations and updates that lose their stop."""

import unittest

from config.constants import LED_OFF
from display.modes.occupancy_mode import OccupancyMode
from display.modes.rainbow_mode import RainbowMode
from display.modes.speed_mode import SpeedMode
from display.modes.vehicle_mode import VehicleMode
from display.speed_estimator import line_max_speed_mph

STATION_MAPS = {
    "outbound": {"Alpha": 0, "Beta": 1},
    "inbound": {"Alpha": 2, "Beta": 3},
}
STATION_IDS = {"stop-a": "Alpha", "stop-b": "Beta"}
SETTINGS = {
    "stopped_color": [255, 0, 0],
    "incoming_color": [0, 255, 0],
    "transit_color": [0, 0, 255],
}
STOPPED = (255, 0, 0)
INCOMING = (0, 255, 0)


def vehicle(vehicle_id, stop_id, status="STOPPED_AT", direction=0):
    data = {
        "id": vehicle_id,
        "attributes": {"current_status": status, "direction_id": direction},
    }
    if stop_id is not None:
        data["relationships"] = {"stop": {"data": {"id": stop_id}}}
    return data


class TestSharedLed(unittest.TestCase):
    def setUp(self):
        self.mode = VehicleMode(4, STATION_MAPS, STATION_IDS, SETTINGS)

    def test_departure_keeps_the_other_train_lit(self):
        self.mode.process_vehicle(vehicle("A", "stop-a", "STOPPED_AT"))
        self.mode.process_vehicle(vehicle("B", "stop-a", "INCOMING_AT"))
        self.assertEqual(self.mode.led_colors[0], INCOMING)

        self.mode.process_vehicle(vehicle("A", "stop-b", "STOPPED_AT"))

        self.assertEqual(self.mode.led_colors[0], INCOMING)
        self.assertEqual(self.mode.led_colors[1], STOPPED)
        self.assertEqual(self.mode.vehicle_positions["A"], 1)
        self.assertEqual(self.mode.vehicle_positions["B"], 0)

    def test_clear_keeps_the_other_train_lit(self):
        self.mode.process_vehicle(vehicle("A", "stop-a", "STOPPED_AT"))
        self.mode.process_vehicle(vehicle("B", "stop-a", "INCOMING_AT"))

        self.mode.clear_vehicle(vehicle("B", "stop-a"))

        self.assertEqual(self.mode.led_colors[0], STOPPED)
        self.assertNotIn("B", self.mode.vehicle_positions)
        self.assertEqual(self.mode.vehicle_positions["A"], 0)

    def test_lost_stop_does_not_blank_the_other_train(self):
        self.mode.process_vehicle(vehicle("A", "stop-a", "STOPPED_AT"))
        self.mode.process_vehicle(vehicle("B", "stop-a", "INCOMING_AT"))

        self.mode.process_vehicle(vehicle("A", None))

        self.assertIsNone(self.mode.vehicle_positions["A"])
        self.assertEqual(self.mode.led_colors[0], INCOMING)
        self.assertEqual(self.mode.vehicle_positions["B"], 0)

    def test_lost_stop_clears_a_solo_train(self):
        self.mode.process_vehicle(vehicle("A", "stop-a", "STOPPED_AT"))

        self.mode.process_vehicle(vehicle("A", None))

        self.assertIsNone(self.mode.vehicle_positions["A"])
        self.assertEqual(self.mode.led_colors[0], LED_OFF)

    def test_next_update_after_a_lost_stop_does_not_use_the_old_index(self):
        self.mode.process_vehicle(vehicle("A", "stop-a", "STOPPED_AT"))
        self.mode.process_vehicle(vehicle("A", None))
        self.mode.process_vehicle(vehicle("B", "stop-a", "INCOMING_AT"))

        self.mode.process_vehicle(vehicle("A", "stop-b", "STOPPED_AT"))

        self.assertEqual(self.mode.led_colors[0], INCOMING)
        self.assertEqual(self.mode.led_colors[1], STOPPED)
        self.assertEqual(self.mode.vehicle_positions["A"], 1)


class TestVehicleStatus(unittest.TestCase):
    def setUp(self):
        self.mode = VehicleMode(4, STATION_MAPS, STATION_IDS, SETTINGS)

    def test_status_colors(self):
        cases = {
            "STOPPED_AT": (255, 0, 0),
            "INCOMING_AT": (0, 255, 0),
            "IN_TRANSIT_TO": (0, 0, 255),
            "WHATEVER": LED_OFF,
        }
        for status, color in cases.items():
            payload = vehicle("A", "stop-a", status)
            self.assertEqual(self.mode.set_vehicle_led_color(payload, 0), color)


class TestPositionLookup(unittest.TestCase):
    def setUp(self):
        self.mode = VehicleMode(4, STATION_MAPS, STATION_IDS, SETTINGS)

    def test_direction_selects_the_side(self):
        outbound = self.mode.get_vehicle_led_position(vehicle("A", "stop-a", direction=0))
        inbound = self.mode.get_vehicle_led_position(vehicle("A", "stop-a", direction=1))
        self.assertEqual(outbound, 0)
        self.assertEqual(inbound, 2)

    def test_unknown_stop_and_missing_relationships(self):
        self.assertIsNone(self.mode.get_vehicle_led_position(vehicle("A", "missing")))
        self.assertIsNone(self.mode.get_vehicle_led_position(vehicle("A", None)))

    def test_clear_vehicle_and_clear_display(self):
        self.mode.process_vehicle(vehicle("A", "stop-a"))
        self.mode.clear_vehicle(vehicle("A", "stop-a"))
        self.assertNotIn("A", self.mode.vehicle_positions)
        self.assertEqual(self.mode.led_colors[0], LED_OFF)

        self.mode.process_vehicle(vehicle("A", "stop-a"))
        self.mode.clear_display()
        self.assertEqual(self.mode.vehicle_positions, {})
        self.assertEqual(self.mode.tracked_vehicles, {})
        self.assertEqual(self.mode.led_colors, [LED_OFF] * 4)


class TestOccupancyMode(unittest.TestCase):
    def setUp(self):
        settings = {
            "min_occupancy_color": [0, 0, 0],
            "max_occupancy_color": [100, 0, 0],
            "null_occupancy_color": [0, 0, 9],
        }
        self.mode = OccupancyMode(1, STATION_MAPS, STATION_IDS, settings)

    def _payload(self, carriages):
        return {"id": "A", "attributes": {"carriages": carriages}}

    def test_no_carriages_or_all_missing_percentages_use_the_null_color(self):
        null = (0, 0, 9)
        self.assertEqual(self.mode.set_vehicle_led_color(self._payload([]), 0), null)
        missing = self._payload([{"occupancy_percentage": None}])
        self.assertEqual(self.mode.set_vehicle_led_color(missing, 0), null)

    def test_partial_none_percentages_average_the_rest(self):
        payload = self._payload([{"occupancy_percentage": None}, {"occupancy_percentage": 50}])
        self.assertEqual(self.mode.set_vehicle_led_color(payload, 0), (50, 0, 0))

    def test_full_occupancy_is_the_max_color(self):
        payload = self._payload([{"occupancy_percentage": 100}])
        self.assertEqual(self.mode.set_vehicle_led_color(payload, 0), (100, 0, 0))


class TestSpeedMode(unittest.TestCase):
    def setUp(self):
        settings = {
            "route": "Red",
            "min_speed_color": [0, 10, 0],
            "max_speed_color": [0, 0, 10],
            "null_speed_color": [10, 0, 0],
        }
        self.mode = SpeedMode(1, STATION_MAPS, STATION_IDS, settings)

    def test_null_zero_and_moving(self):
        self.assertEqual(self.mode.set_vehicle_led_color(self._speed(None), 0), (10, 0, 0))
        self.assertEqual(self.mode.set_vehicle_led_color(self._speed(0), 0), (0, 10, 0))
        moving = self.mode.set_vehicle_led_color(self._speed(line_max_speed_mph("Red")), 0)
        self.assertEqual(moving, (0, 0, 10))

    def _speed(self, speed):
        return {"id": "A", "attributes": {"_display_speed_mph": speed}}


class TestRainbowMode(unittest.TestCase):
    def test_wheel_boundaries(self):
        mode = RainbowMode(4, STATION_MAPS, STATION_IDS, SETTINGS)
        self.assertEqual(mode.wheel(0), (0, 255, 0))
        self.assertEqual(mode.wheel(84), (252, 3, 0))
        self.assertEqual(mode.wheel(85), (255, 0, 0))
        self.assertEqual(mode.wheel(169), (3, 0, 252))
        self.assertEqual(mode.wheel(170), (0, 0, 255))
        self.assertEqual(mode.wheel(255), (0, 255, 0))

    def test_vehicles_do_not_set_colors(self):
        mode = RainbowMode(4, STATION_MAPS, STATION_IDS, SETTINGS)
        before = list(mode.led_colors)
        mode.process_vehicle(vehicle("A", "stop-a", "STOPPED_AT"))
        self.assertEqual(mode.led_colors, before)
        self.assertIsNone(mode.set_vehicle_led_color(vehicle("A", "stop-a"), 0))
