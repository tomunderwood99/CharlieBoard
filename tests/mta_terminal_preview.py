#!/usr/bin/env python3
"""Live terminal preview of the Flushing (7) board — no LEDs / GPIO required.

Fetches the public MTA numbered-lines GTFS-Realtime feed, runs the same
station + LED mapping as CharlieBoard, and prints a readable ASCII board
you can run on a Mac or a Pi before the PCB arrives.

Examples:
  python3 tests/mta_terminal_preview.py
  python3 tests/mta_terminal_preview.py --once
  python3 tests/mta_terminal_preview.py --interval 10

Deps (no NeoPixel / RPi.GPIO needed):
  pip install requests gtfs-realtime-bindings protobuf
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

# Project root on sys.path when run as a script
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import requests
from google.transit import gtfs_realtime_pb2

from config.station_id_maps import station_id_maps
from config.station_led_maps import station_led_maps
from main.mta_feed import (
    MTA_GTFS7_FEED_URL,
    MTA_POLL_INTERVAL_SECONDS,
    extract_vehicles_from_feed,
)

STATUS_GLYPH = {
    'STOPPED_AT': '●',
    'INCOMING_AT': '◐',
    'IN_TRANSIT_TO': '○',
}

STATUS_LABEL = {
    'STOPPED_AT': 'stopped',
    'INCOMING_AT': 'approaching',
    'IN_TRANSIT_TO': 'in transit',
}


def short_name(station: str, width: int = 18) -> str:
    if len(station) <= width:
        return station
    return station[: width - 1] + '…'


def led_position(vehicle: dict, outbound: dict, inbound: dict, id_map: dict) -> Optional[int]:
    """Same mapping as display.modes.base_mode.DisplayModeBase.get_vehicle_led_position."""
    attrs = vehicle.get('attributes') or {}
    stop_data = vehicle.get('relationships', {}).get('stop', {}).get('data')
    if not stop_data:
        return None
    station = id_map.get(stop_data.get('id'))
    if not station:
        return None
    direction = int(attrs.get('direction_id', 0))
    return (outbound if direction == 0 else inbound).get(station)


def fetch_vehicles() -> Tuple[Dict[str, dict], float, int]:
    """Return (vehicles, latency_ms, raw_bytes)."""
    start = time.time()
    response = requests.get(MTA_GTFS7_FEED_URL, timeout=30)
    response.raise_for_status()
    latency_ms = (time.time() - start) * 1000

    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(response.content)
    return extract_vehicles_from_feed(feed), latency_ms, len(response.content)


def build_led_slots(
    vehicles: Dict[str, dict],
    outbound: dict,
    inbound: dict,
    id_map: dict,
) -> List[Optional[dict]]:
    """One slot per LED index 0–43; last writer wins if two trains share a stop."""
    slots: List[Optional[dict]] = [None] * 44
    for vehicle in vehicles.values():
        idx = led_position(vehicle, outbound, inbound, id_map)
        if idx is None or not (0 <= idx < 44):
            continue
        status = vehicle['attributes'].get('current_status', 'IN_TRANSIT_TO')
        stop_id = vehicle['relationships']['stop']['data']['id']
        station = id_map.get(stop_id, '?')
        slots[idx] = {
            'id': vehicle['id'],
            'status': status,
            'station': station,
            'direction': int(vehicle['attributes'].get('direction_id', 0)),
            'led': idx,
        }
    return slots


def render_track(
    title: str,
    order: List[Tuple[str, int]],
    slots: List[Optional[dict]],
) -> List[str]:
    """Render one direction as a horizontal LED strip + station labels."""
    lines: List[str] = [title, '']

    glyphs = []
    for _station, led in order:
        cell = slots[led]
        glyphs.append(STATUS_GLYPH.get(cell['status'], '?') if cell else '·')
    lines.append('  ' + ' '.join(glyphs))
    lines.append('  ' + ' '.join(f'{led:2d}' if i % 2 == 0 else '  ' for i, (_s, led) in enumerate(order)))
    lines.append('')

    for station, led in order:
        cell = slots[led]
        if cell:
            glyph = STATUS_GLYPH.get(cell['status'], '?')
            label = STATUS_LABEL.get(cell['status'], cell['status'])
            trip = cell['id']
            if len(trip) > 28:
                trip = trip[:25] + '…'
            lines.append(f'  [{led:02d}] {glyph} {short_name(station):18}  {label:12}  {trip}')
        else:
            lines.append(f'  [{led:02d}] · {short_name(station):18}')

    return lines


def render_board(vehicles: Dict[str, dict], latency_ms: float, raw_bytes: int) -> str:
    id_map = station_id_maps['7']()
    outbound, inbound = station_led_maps['7']()
    slots = build_led_slots(vehicles, outbound, inbound, id_map)

    # Preserve daisy-chain order (not alphabetical)
    flush_bound = sorted(outbound.items(), key=lambda kv: kv[1])
    manh_bound = sorted(inbound.items(), key=lambda kv: kv[1])

    lit = sum(1 for s in slots if s is not None)
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    out: List[str] = [
        '=' * 72,
        f'  CharlieBoard MTA preview — Flushing (7 / 7X)  @ {now}',
        f'  feed={MTA_GTFS7_FEED_URL}',
        f'  vehicles={len(vehicles)}  lit_leds={lit}/44  '
        f'latency={latency_ms:.0f}ms  bytes={raw_bytes}',
        '=' * 72,
        '',
        '  Legend:  ● stopped   ◐ approaching   ○ in transit   · empty',
        '',
    ]

    out.extend(render_track(
        '  → Flushing-bound (marker 1 / N)  LEDs 0–21',
        flush_bound,
        slots,
    ))
    out.append('')
    out.extend(render_track(
        '  → Manhattan-bound (marker 0 / S)  LEDs 22–43',
        manh_bound,
        slots,
    ))
    out.append('')
    out.append('=' * 72)
    return '\n'.join(out)


def clear_screen() -> None:
    # Works in most macOS / Linux / Pi terminals
    sys.stdout.write('\033[2J\033[H')
    sys.stdout.flush()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description='Terminal preview of the Flushing (7) CharlieBoard (no LEDs required).',
    )
    parser.add_argument(
        '--once',
        action='store_true',
        help='Fetch and print once, then exit (default: poll until Ctrl+C)',
    )
    parser.add_argument(
        '--interval',
        type=float,
        default=MTA_POLL_INTERVAL_SECONDS,
        help=f'Seconds between polls (default: {MTA_POLL_INTERVAL_SECONDS})',
    )
    parser.add_argument(
        '--no-clear',
        action='store_true',
        help='Do not clear the terminal between polls',
    )
    args = parser.parse_args(argv)

    try:
        while True:
            try:
                vehicles, latency_ms, raw_bytes = fetch_vehicles()
                board = render_board(vehicles, latency_ms, raw_bytes)
            except requests.RequestException as e:
                board = f'Feed request failed: {e}\nURL: {MTA_GTFS7_FEED_URL}\n'
            except Exception as e:
                board = f'Error: {type(e).__name__}: {e}\n'

            if not args.no_clear and not args.once:
                clear_screen()
            print(board)

            if args.once:
                return 0
            time.sleep(max(1.0, args.interval))
    except KeyboardInterrupt:
        print('\nStopped.')
        return 0


if __name__ == '__main__':
    sys.exit(main())
