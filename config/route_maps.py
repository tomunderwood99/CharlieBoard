"""Resolve a route to its station maps, or fail with a clear error.

Selectable routes live in VALID_ROUTES only after both map tables have an
entry. Green-All is the planned combined Green board; it stays out of both
tables until its maps are filled in. See the commented placeholders in
config/station_led_maps.py and config/station_id_maps.py.
"""

from .station_id_maps import station_id_maps
from .station_led_maps import station_led_maps


class MissingRouteMapsError(Exception):
    """The route has no station LED map or no station ID map."""


def require_route_maps(line: str) -> None:
    """Raise MissingRouteMapsError if ``line`` is missing from either map table.

    Args:
        line: Route name, such as ``"Red"`` or ``"Green-B"``.

    Raises:
        MissingRouteMapsError: ``line`` is not in ``station_led_maps`` or
            ``station_id_maps``. The message names which table is missing so
            a future route (Green-All) fails clearly instead of a bare KeyError.
    """
    missing = []
    if line not in station_led_maps:
        missing.append("station_led_maps")
    if line not in station_id_maps:
        missing.append("station_id_maps")
    if missing:
        raise MissingRouteMapsError(
            f"Route {line!r} has no station maps implemented "
            f"({', '.join(missing)}). Add the maps before selecting this route."
        )
