"""The initial vehicle fetch cannot wait forever."""
import os
import sys
import unittest
from unittest.mock import Mock, patch

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from config.constants import API_REQUEST_TIMEOUT_SECONDS
from main.mbta_api import fetch_route_vehicles


class TestFetchRouteVehicles(unittest.TestCase):
    @patch('main.mbta_api.requests.get')
    def test_passes_the_connect_and_read_timeout(self, get):
        response = Mock()
        response.json.return_value = {'data': []}
        get.return_value = response

        body = fetch_route_vehicles('Red', 'test-key', API_REQUEST_TIMEOUT_SECONDS)

        self.assertEqual(body, {'data': []})
        self.assertEqual(
            get.call_args.kwargs['timeout'],
            API_REQUEST_TIMEOUT_SECONDS,
        )
        self.assertEqual(get.call_args.kwargs['timeout'], (3.05, 10))
        self.assertEqual(get.call_args.kwargs['params']['filter[route]'], 'Red')
        self.assertEqual(get.call_args.kwargs['headers']['x-api-key'], 'test-key')
        response.raise_for_status.assert_called_once()
