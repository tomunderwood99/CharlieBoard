# Changelog

## 0.1.0

First release of CharlieBoard, an LED display of live MBTA vehicles for a Raspberry Pi.

- Web UI and `charlieboard` CLI for route, mode, power, brightness, bedtime, and colors.
- Display modes for vehicle status, speed, occupancy, and a rainbow animation.
- Health monitoring and Wi-Fi recovery that wait out an upstream outage instead of rebooting.
- Off-hardware tests with an in-memory LED strip, and CI on Python 3.10 through 3.13.
- Install path `~/CharlieBoard`. The pip distribution name is `charlieboard`.
