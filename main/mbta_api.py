"""REST helpers for the MBTA v3 API.

Kept separate from mbta_stream so tests can call them without importing the
LED stack.
"""

import requests


def fetch_route_vehicles(line: str, api_key: str | None, timeout) -> dict:
    """GET the current vehicles for one route.

    Args:
        line: MBTA route filter, such as ``"Red"``.
        api_key: API key, or None to omit the header.
        timeout: Passed to ``requests.get``. A ``(connect, read)`` tuple
            bounds a stalled connection.

    Returns:
        Parsed JSON body.

    Raises:
        requests.exceptions.RequestException: The request failed or the
            status was not successful.
    """
    url = "https://api-v3.mbta.com/vehicles"
    headers = {"x-api-key": api_key} if api_key else {}
    params = {
        "filter[route]": line,
        "include": "trip,stop",
    }
    response = requests.get(url, headers=headers, params=params, timeout=timeout)
    response.raise_for_status()
    return response.json()
