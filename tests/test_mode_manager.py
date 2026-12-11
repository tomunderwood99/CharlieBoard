"""ModeManager with an in-memory strip."""

import unittest
from unittest.mock import patch

from config.bedtime import BedtimeManager
from config.constants import BRIGHTNESS_MULTIPLIER
from display.controller.led_controller import LEDController
from display.mode_manager import ModeManager
from display.modes.occupancy_mode import OccupancyMode
from display.modes.speed_mode import SpeedMode
from display.modes.vehicle_mode import VehicleMode

from tests.fakes import FakePixels

STATION_MAPS = {"outbound": {"Alpha": 0}, "inbound": {"Alpha": 1}}
STATION_IDS = {"stop-a": "Alpha"}


def settings(**overrides):
    base = {
        "route": "Red",
        "display_mode": "vehicles",
        "power_switch": "on",
        "brightness": 1.0,
        "bedtime_start": "22:00",
        "bedtime_end": "06:00",
        "stopped_color": [255, 0, 0],
        "incoming_color": [0, 255, 0],
        "transit_color": [0, 0, 255],
        "min_speed_color": [0, 10, 0],
        "max_speed_color": [0, 0, 10],
        "null_speed_color": [10, 0, 0],
        "min_occupancy_color": [0, 0, 0],
        "max_occupancy_color": [100, 0, 0],
        "null_occupancy_color": [0, 0, 9],
    }
    base.update(overrides)
    return base


def vehicle(status="STOPPED_AT"):
    return {
        "id": "A",
        "attributes": {"current_status": status, "direction_id": 0},
        "relationships": {"stop": {"data": {"id": "stop-a"}}},
    }


class TestModeManager(unittest.TestCase):
    def setUp(self):
        self.bedtime = patch.object(BedtimeManager, "is_bedtime", return_value=False)
        self.bedtime.start()
        self.pixels = FakePixels(5)
        self.leds = LEDController(
            led_count=2, color_key_count=3, power_state="on", pixels=self.pixels
        )
        self.manager = ModeManager(self.leds, STATION_MAPS, STATION_IDS, settings())
        self.manager.register_mode("vehicles", VehicleMode)
        self.manager.register_mode("occupancy", OccupancyMode)
        self.manager.register_mode("speed", SpeedMode)
        self.manager.switch_mode("vehicles")

    def tearDown(self):
        self.bedtime.stop()

    def test_switch_mode_reprocesses_known_vehicles(self):
        self.manager.process_vehicle(vehicle("STOPPED_AT"))
        self.assertEqual(self.pixels[0], (255, 0, 0))
        self.manager.switch_mode("occupancy")
        # No carriages, so the reprocessed vehicle uses the null occupancy color.
        self.assertEqual(self.pixels[0], (0, 0, 9))
        self.assertIn("A", self.manager.known_vehicles)

    def test_update_settings_changes_mode_power_bedtime_and_brightness(self):
        self.manager.process_vehicle(vehicle())
        updated = settings(display_mode="speed", power_switch="off", brightness=0.5)
        updated["bedtime_start"] = "00:00"
        updated["bedtime_end"] = "00:01"
        self.manager.update_settings(updated)
        self.assertEqual(self.manager.current_mode_name, "speed")
        self.assertFalse(self.leds.user_power_state)
        self.assertEqual(self.leds.bedtime_manager.bedtime_start.hour, 0)
        self.assertAlmostEqual(self.pixels.brightness, 0.5 * BRIGHTNESS_MULTIPLIER)

    def test_remove_vehicle_and_clear_all(self):
        self.manager.process_vehicle(vehicle())
        self.manager.remove_vehicle(vehicle())
        self.assertNotIn("A", self.manager.known_vehicles)
        self.assertEqual(self.pixels[0], (0, 0, 0))

        self.manager.process_vehicle(vehicle())
        self.manager.clear_all_vehicles()
        self.assertEqual(self.manager.known_vehicles, {})

    def test_speed_enrichment_colors_a_stopped_train(self):
        self.manager.switch_mode("speed")
        payload = vehicle("STOPPED_AT")
        self.manager.process_vehicle(payload)
        self.assertEqual(payload["attributes"]["_display_speed_mph"], 0.0)
        self.assertEqual(self.pixels[0], (0, 10, 0))
