"""Vehicle LED tracking: shared stations and updates that lose their stop."""
import os
import sys
import unittest

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from config.constants import LED_OFF
from display.modes.vehicle_mode import VehicleMode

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
