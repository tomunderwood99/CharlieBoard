"""Parse NYCT GTFS-Realtime vehicle positions into CharlieBoard vehicle dicts.

The display layer expects MBTA-shaped vehicle objects:
  id, attributes.current_status, attributes.direction_id,
  relationships.stop.data.id (parent stop id without N/S suffix).
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

# GTFS-RT VehicleStopStatus enum values
_STATUS_INCOMING_AT = 0
_STATUS_STOPPED_AT = 1
_STATUS_IN_TRANSIT_TO = 2

_STATUS_NAMES = {
    _STATUS_INCOMING_AT: 'INCOMING_AT',
    _STATUS_STOPPED_AT: 'STOPPED_AT',
    _STATUS_IN_TRANSIT_TO: 'IN_TRANSIT_TO',
}

# Routes that light the Flushing (7) board
FLUSHING_ROUTE_IDS = frozenset({'7', '7X'})

# Poll interval for the public gtfs-7 feed (seconds)
MTA_POLL_INTERVAL_SECONDS = 15

# Numbered lines feed (1–7 + shuttle). The old standalone gtfs-7 object was
# removed; keep %2F encoded — a literal slash often returns 403.
MTA_GTFS7_FEED_URL = (
    'https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs'
)


def parse_stop_id(stop_id: str) -> Tuple[Optional[str], Optional[int]]:
    """Split an NYCT stop_id into parent station id and direction_id.

    Directional stops end in N (Flushing-bound → direction_id 0 / marker 1)
    or S (Manhattan-bound → direction_id 1 / marker 0).

    Returns:
        (parent_stop_id, direction_id) or (None, None) if the suffix is missing.
    """
    if not stop_id or len(stop_id) < 2:
        return None, None
    suffix = stop_id[-1].upper()
    parent = stop_id[:-1]
    if suffix == 'N':
        return parent, 0
    if suffix == 'S':
        return parent, 1
    return None, None


def status_name(current_status: int) -> str:
    """Map GTFS-RT VehicleStopStatus enum to CharlieBoard status string."""
    return _STATUS_NAMES.get(current_status, 'IN_TRANSIT_TO')


def vehicle_dict_from_position(
    vehicle_id: str,
    stop_id: str,
    current_status: int,
) -> Optional[Dict[str, Any]]:
    """Build a CharlieBoard vehicle dict from GTFS-RT VehiclePosition fields.

    Args:
        vehicle_id: Stable id for the train (trip_id or entity id)
        stop_id: NYCT stop_id with N/S suffix
        current_status: GTFS-RT VehicleStopStatus enum value

    Returns:
        Vehicle dict, or None if stop_id cannot be parsed.
    """
    parent, direction_id = parse_stop_id(stop_id)
    if parent is None or direction_id is None:
        return None

    return {
        'id': vehicle_id,
        'type': 'vehicle',
        'attributes': {
            'current_status': status_name(current_status),
            'direction_id': direction_id,
        },
        'relationships': {
            'stop': {
                'data': {
                    'id': parent,
                }
            }
        },
    }


def extract_vehicles_from_feed(feed) -> Dict[str, Dict[str, Any]]:
    """Decode a FeedMessage into a vehicle_id → vehicle dict map.

    Only entities with a VehiclePosition for route 7 or 7X and a stop_id
    are included. TripUpdate-only entities are skipped.
    """
    vehicles: Dict[str, Dict[str, Any]] = {}

    for entity in feed.entity:
        if not entity.HasField('vehicle'):
            continue

        vp = entity.vehicle
        trip = vp.trip if vp.HasField('trip') else None
        if trip is None:
            continue

        route_id = trip.route_id if trip.HasField('route_id') else ''
        if route_id not in FLUSHING_ROUTE_IDS:
            continue

        if not vp.HasField('stop_id') or not vp.stop_id:
            continue

        # Prefer trip_id for a stable identity across polls; fall back to entity id
        vehicle_id = trip.trip_id if trip.HasField('trip_id') and trip.trip_id else entity.id
        if not vehicle_id:
            continue

        current_status = vp.current_status if vp.HasField('current_status') else _STATUS_IN_TRANSIT_TO
        vehicle = vehicle_dict_from_position(vehicle_id, vp.stop_id, current_status)
        if vehicle is not None:
            vehicles[vehicle_id] = vehicle

    return vehicles
