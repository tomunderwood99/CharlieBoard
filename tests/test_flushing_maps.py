"""Unit tests for Flushing (7) station maps and GTFS-RT vehicle adaptation."""
import unittest

from config.station_id_maps import station_id_maps
from config.station_led_maps import station_led_maps
from display.modes.base_mode import DisplayModeBase
from main.mta_feed import (
    parse_stop_id,
    status_name,
    vehicle_dict_from_position,
)


class _PassthroughMode(DisplayModeBase):
    """Minimal mode for LED position lookups in tests."""

    def set_vehicle_led_color(self, vehicle_data, led_position):
        return (255, 0, 0)

    def get_color_key(self):
        return []


class TestFlushingStationMaps(unittest.TestCase):
    def setUp(self):
        self.id_map = station_id_maps['7']()
        self.outbound, self.inbound = station_led_maps['7']()

    def test_twenty_two_parent_stop_ids(self):
        self.assertEqual(len(self.id_map), 22)

    def test_every_led_station_has_a_stop_id(self):
        id_stations = set(self.id_map.values())
        led_stations = set(self.outbound.keys()) | set(self.inbound.keys())
        self.assertEqual(id_stations, led_stations)
        self.assertEqual(led_stations, set(self.outbound.keys()))
        self.assertEqual(led_stations, set(self.inbound.keys()))

    def test_led_indexes_are_contiguous_0_to_43(self):
        outbound_idxs = sorted(self.outbound.values())
        inbound_idxs = sorted(self.inbound.values())
        self.assertEqual(outbound_idxs, list(range(0, 22)))
        self.assertEqual(inbound_idxs, list(range(22, 44)))
        all_idxs = sorted(list(self.outbound.values()) + list(self.inbound.values()))
        self.assertEqual(all_idxs, list(range(44)))

    def test_daisy_chain_endpoints(self):
        self.assertEqual(self.outbound['34 St-Hudson Yards'], 0)
        self.assertEqual(self.outbound['Flushing-Main St'], 21)
        self.assertEqual(self.inbound['Flushing-Main St'], 22)
        self.assertEqual(self.inbound['34 St-Hudson Yards'], 43)

    def test_known_parent_ids(self):
        self.assertEqual(self.id_map['726'], '34 St-Hudson Yards')
        self.assertEqual(self.id_map['701'], 'Flushing-Main St')
        self.assertEqual(self.id_map['718'], 'Queensboro Plaza')


class TestMtaFeedParsing(unittest.TestCase):
    def test_parse_stop_id_north_flushing_bound(self):
        parent, direction = parse_stop_id('726N')
        self.assertEqual(parent, '726')
        self.assertEqual(direction, 0)

    def test_parse_stop_id_south_manhattan_bound(self):
        parent, direction = parse_stop_id('701S')
        self.assertEqual(parent, '701')
        self.assertEqual(direction, 1)

    def test_parse_stop_id_invalid(self):
        self.assertEqual(parse_stop_id('726'), (None, None))
        self.assertEqual(parse_stop_id(''), (None, None))

    def test_status_names(self):
        self.assertEqual(status_name(0), 'INCOMING_AT')
        self.assertEqual(status_name(1), 'STOPPED_AT')
        self.assertEqual(status_name(2), 'IN_TRANSIT_TO')

    def test_vehicle_dict_shape(self):
        vehicle = vehicle_dict_from_position('trip-1', '726N', 1)
        self.assertIsNotNone(vehicle)
        self.assertEqual(vehicle['id'], 'trip-1')
        self.assertEqual(vehicle['attributes']['current_status'], 'STOPPED_AT')
        self.assertEqual(vehicle['attributes']['direction_id'], 0)
        self.assertEqual(vehicle['relationships']['stop']['data']['id'], '726')

    def test_hudson_yards_north_maps_to_led_0(self):
        id_map = station_id_maps['7']()
        outbound, inbound = station_led_maps['7']()
        mode = _PassthroughMode(
            led_count=44,
            station_maps={'outbound': outbound, 'inbound': inbound},
            station_id_map=id_map,
            settings={},
        )
        vehicle = vehicle_dict_from_position('t1', '726N', 1)
        self.assertEqual(mode.get_vehicle_led_position(vehicle), 0)

    def test_flushing_south_maps_to_led_22(self):
        id_map = station_id_maps['7']()
        outbound, inbound = station_led_maps['7']()
        mode = _PassthroughMode(
            led_count=44,
            station_maps={'outbound': outbound, 'inbound': inbound},
            station_id_map=id_map,
            settings={},
        )
        vehicle = vehicle_dict_from_position('t2', '701S', 0)
        self.assertEqual(mode.get_vehicle_led_position(vehicle), 22)

    def test_times_sq_south_maps_to_led_42(self):
        id_map = station_id_maps['7']()
        outbound, inbound = station_led_maps['7']()
        mode = _PassthroughMode(
            led_count=44,
            station_maps={'outbound': outbound, 'inbound': inbound},
            station_id_map=id_map,
            settings={},
        )
        vehicle = vehicle_dict_from_position('t3', '725S', 2)
        self.assertEqual(mode.get_vehicle_led_position(vehicle), 42)


if __name__ == '__main__':
    unittest.main()
