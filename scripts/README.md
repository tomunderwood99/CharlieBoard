# Scripts

These are hand-run experiments and hardware checks. They are not part of the unit-test suite.

Run them from the repository root after `pip install -e ".[pi]"` on a Raspberry Pi, or `pip install -e ".[dev]"` on a laptop for the scripts that do not touch GPIO.

## red_test.py

Lights every LED on GPIO 18 red, then turns them off on Ctrl+C. Edit `LED_COUNT` to match the strip (station LEDs plus the 3 color-key LEDs). Requires the Pi extra and root for GPIO.

```bash
sudo -E venv/bin/python scripts/red_test.py
```

## keepalive_test.py

Connects to the MBTA SSE stream and times keep-alive comments. It uses raw `httpx` streaming because `sseclient` hides those comment lines. `httpx` is not a CharlieBoard dependency:

```bash
pip install httpx
python scripts/keepalive_test.py
```

The default route does not exist, so the stream should contain keep-alives rather than vehicle events. Needs `MBTA_API_KEY`.

## speed_from_position_test.py

Polls `GET /vehicles` and estimates speed from successive latitude and longitude samples. This is an experiment: Green Line vehicles already report speed, and the other lines usually do not. Needs `MBTA_API_KEY`.

```bash
python scripts/speed_from_position_test.py --route Red --interval 5 --duration 120
```
