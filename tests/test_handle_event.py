"""SSE event handling without a live stream or a Pi."""

import json
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from config.constants import MAX_CONSECUTIVE_ERRORS
from display.controller.led_controller import create_pixels
from stream.mbta_stream import MBTAStream

from tests.fakes import FakePixels


def event(event_type, data):
    if not isinstance(data, str):
        data = json.dumps(data)
    return SimpleNamespace(event=event_type, data=data)


def vehicle(stop_id="70093"):
    return {
        "id": "R-1",
        "type": "vehicle",
        "attributes": {"current_status": "STOPPED_AT", "direction_id": 0},
        "relationships": {"stop": {"data": {"id": stop_id}}},
    }


class TestHandleEvent(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.previous = os.getcwd()
        os.chdir(self.temp_dir)
        with open(".env", "w") as handle:
            handle.write(
                "ROUTE=Red\nDISPLAY_MODE=vehicles\nPOWER_SWITCH=on\n"
                "BRIGHTNESS=1.0\nBEDTIME_START=22:00\nBEDTIME_END=06:00\n"
            )
        self.patches = [
            patch("monitoring.metrics.threading.Thread.start", lambda self: None),
            patch("stream.mbta_stream.NetworkMonitor"),
            patch(
                "display.controller.led_controller.create_pixels",
                side_effect=lambda count, brightness: FakePixels(count),
            ),
            patch("config.bedtime.BedtimeManager.is_bedtime", return_value=False),
        ]
        for item in self.patches:
            item.start()
        self.stream = MBTAStream("Red")

    def tearDown(self):
        self.stream.metrics._should_run = False
        for item in reversed(self.patches):
            item.stop()
        os.chdir(self.previous)
        shutil.rmtree(self.temp_dir)

    def test_add_update_and_remove_a_vehicle(self):
        self.stream.handle_event(event("add", vehicle()))
        self.assertEqual(self.stream.led_controller.pixels[0], (255, 0, 0))

        moved = vehicle("70061")
        moved["attributes"]["current_status"] = "IN_TRANSIT_TO"
        self.stream.handle_event(event("update", moved))
        self.assertEqual(self.stream.led_controller.pixels[0], (0, 0, 0))

        self.stream.handle_event(event("remove", {"id": "R-1", "type": "vehicle"}))
        self.assertNotIn("R-1", self.stream.mode_manager.known_vehicles)

    def test_reset_replaces_the_board(self):
        self.stream.handle_event(event("add", vehicle()))
        self.stream.handle_event(event("reset", []))
        mode = self.stream.mode_manager.current_mode
        self.assertEqual(mode.led_colors[0], (0, 0, 0))
        self.assertEqual(mode.vehicle_positions, {})
        # An empty reset clears the mode and returns before a new frame is pushed.
        self.assertEqual(self.stream.led_controller.pixels[0], (255, 0, 0))

        self.stream.handle_event(event("reset", [vehicle()]))
        self.assertIn("R-1", self.stream.mode_manager.known_vehicles)
        self.assertEqual(self.stream.led_controller.pixels[0], (255, 0, 0))

    def test_stop_data_does_not_light_an_led(self):
        self.stream.handle_event(event("add", {"id": "70093", "type": "stop"}))
        self.assertEqual(self.stream.led_controller.pixels[0], (0, 0, 0))
        self.stream.handle_event(event("remove", {"id": "70093", "type": "stop"}))
        self.assertEqual(self.stream.mode_manager.known_vehicles, {})

    def test_invalid_reset_json_uses_the_rest_fallback(self):
        with patch("stream.mbta_stream.fetch_route_vehicles", return_value={"data": []}) as fetch:
            self.stream.handle_event(event("reset", "{"))
        fetch.assert_called_once()

    def test_json_errors_are_suppressed_then_reset(self):
        for _ in range(MAX_CONSECUTIVE_ERRORS + 1):
            self.stream.handle_event(event("update", "{"))
        self.assertGreater(self.stream.consecutive_json_errors, MAX_CONSECUTIVE_ERRORS)
        self.stream.handle_event(event("add", vehicle()))
        self.assertEqual(self.stream.consecutive_json_errors, 0)

    def test_empty_and_missing_events_are_ignored(self):
        self.stream.handle_event(None)
        self.stream.handle_event(SimpleNamespace(event="", data=""))
        self.stream.handle_event(event("add", "   "))
        self.assertEqual(self.stream.mode_manager.known_vehicles, {})

    def test_create_pixels_is_the_hardware_factory(self):
        self.assertTrue(callable(create_pixels))
