# CharlieBoard Review: Plan of Attack

This is the working checklist for getting CharlieBoard interview-ready. It merges two reviews of the repo:

- an in-editor code review (dead code, bad practices, test gaps, data-map consistency), and
- an external review (`CharlieBoard_Review.md`: bugs, CI, packaging, deployment, root access).

Every item marked **[verified]** was re-checked against the current code before being added here. Items marked **[unverified]** came from the external review and need a quick confirmation before fixing (usually because they need real hardware).

Work top to bottom. Phases are ordered by interview impact: correctness first (nothing embarrassing if someone runs it), then tests/CI (visible engineering signal), then docs, packaging, and hardening.

---

## Decisions to confirm before starting

These change the shape of the work. Defaults are what this plan assumes.

1. **Green-All route.** Default: remove it as a selectable option everywhere (setup script, `VALID_ROUTES`, docs) until real maps exist. Alternative: build the combined map.
2. **Green-B station names.** The LED map uses stops that no longer exist (see 1.2). Default: fix names in the ID/LED maps only; do not change physical LED indices, since those are fixed by the printed PCB/strip.
3. **Minimum Python.** Default: 3.10+ (the code already requires it, see 3.1).
4. **How far to go on root hardening.** Default: implement Phase 6 steps A-C (deployment-only changes) and document steps D-E as future work.

---

## Phase 0: Quick wins (about 1 hour, no behavior change)

Safe, mechanical cleanups. Do these first so later diffs are small.

- [x] Delete `get_ascii_art()` and its call in `runtime/status_check.py`. [verified: returns `""`]
- [x] Delete the stale `rainbow_mode` lines in `web_interface/app.py` (`index()` and its except branch). `rainbow_mode` is not a setting; `display_mode` replaced it. [verified]
- [x] Remove stale comments: "station tracking removed" in `config/settings.py` and `web_interface/app.py`; "python-decouple" in `web_interface/app.py`. [verified]
- [x] Remove unused imports and variables. [verified by reading; confirm with `ruff` once added]
  - `typing.Dict`, `Any` in `main/mbta_stream.py`
  - `List`, `load_dotenv` in `monitoring/metrics.py`
  - `timedelta` in `monitoring/network_monitor.py`
  - `station_id_maps` in `web_interface/app.py`
  - `is_vehicle_data` and `health_status` locals in `main/mbta_stream.py`
  - `performance_metrics` local in `web_interface/app.py` and `runtime/status_check.py`
  - unused `event_count` parameter of `handle_event`
- [x] Delete the dead health-log block at the end of `MBTAStream.run()` (`if event_count % HEALTH_LOG_FREQUENCY == 0: health_status = ...`). It sits outside the `for event` loop so it never runs, and its result is unused anyway. Remove the block and the `HEALTH_LOG_FREQUENCY` constant rather than moving it into the loop. [verified]
- [x] Move `import glob` in `cleanup_old_error_files()` to module level. [verified]
- [x] Use `LED_GPIO_PIN` instead of hardcoded `board.D18` in `display/controller/led_controller.py` and `runtime/startup.py`. [verified: constant exists and is unused]
- [x] Replace bare `except:` with `except Exception:` in `runtime/status_check.py` (about 5 places). [verified]
- [x] Remove f-strings that have no placeholders in `runtime/status_check.py`.
- [x] Remove `pytz` from `requirements.txt` and `setup.py` (code uses stdlib `zoneinfo`). [verified]
- [x] Remove the stray personal note from the top of `requirements.txt` ("In my applications, I use setup.py...").
- [x] Remove `.gitignore` entries for files that do not exist (`preview_wifi_interface.py`, `wifi_config_preview.html`); add explicit ignores for `.env.bak`, `.venv/`, `.pytest_cache/`, `.DS_Store`, `logs/`.
- [x] Remove empty `__init__.py` files from non-package folders: `docs/`, `deployment/`, `deployment/systemd/`, `web_interface/static/`, `web_interface/templates/`.
- [x] Fix `tests/red_test.py` comments that say "pin 28" while the code uses GPIO18 (it moves in Phase 2; fix the text when moving).

Exit criteria: app still starts; `python -m pyflakes` (or `ruff check`) is clean on the touched files.

**Status: done.** `pyflakes` went from 13 warnings to 0 on the touched code; the existing 31 unit tests pass; the Flask routes (`/`, `/get_settings`, `/system_status`) return 200, and the edited hardware modules import and construct correctly with `board`/`neopixel` stubbed.
Note: the "Rainbow Mode" debug toggle in `web_interface/templates/index.html` (`rainbow-mode-btn`) was intentionally left alone; it is a UI feature, not dead settings code.

---

## Phase 1: Correctness bugs (highest priority)

Each fix gets a regression test in Phase 3 (listed in brackets).

### 1.0 ISP/neighborhood outage deletes the saved Wi-Fi profile [verified in code, reported on a live Pi] (TOP PRIORITY)
Observed on a running Pi: when Wi-Fi goes out neighborhood-wide, the Pi forgets the home network, and even a manual reboot lands in the helper's captive portal. This is the code working as written, not a one-off:
- Router stays up, so `wlan0` stays associated; ISP is down, so MBTA data goes stale and `/health` fails.
- After `UNHEALTHY_REBOOT_THRESHOLD_MINUTES` (5 min) or 30 failed checks, outside quiet hours (12-6 AM ET), `SystemHealthService.run` calls `_force_portal_recovery_if_blackholed()` then `shutdown -r now`.
- `_force_portal_recovery_if_blackholed` deletes the active NetworkManager profile when the helper unit is installed, `wlan0` has an active connection, and none of the public probe URLs respond. An ISP outage satisfies all three, so `nmcli connection delete id <SSID>` runs.
- Next boot has no saved network, so `wifi_configurator.service` opens the portal. Rebooting again does not help because the profile is already gone.
- Compounding: the reboot cannot fix an ISP outage; `health_monitor.py` calls `shutdown -r now` directly so the `startup.py` reboot-loop counter does not protect it; `network_monitor._check_connection` only probes MBTA with a 200 check (see 1.9).

Fix, in order:
- [x] **Immediate:** stop deleting the profile. Done: `_force_portal_recovery_if_blackholed` is removed.
- [x] **Proper:** ~~make deletion conditional on the network having never worked~~ **Simplified: CharlieBoard never deletes a Wi-Fi profile.** An earlier iteration added `WifiHistory` / `logs/wifi_history.json` / a 24 h observation rule to allow deleting never-worked networks. It was removed as over-engineered: a wrong password never reaches that code path anyway (no association means no gateway, so the decision is REBOOT), and the helper already handles it (portal after the boot wait, same-SSID save replaces the profile). `Recovery` now has two outcomes, `WAIT` and `REBOOT`.
- [x] **No pointless reboots:** done (router up + Internet down => `Recovery.WAIT`; `network_monitor` also skips the Wi-Fi bounce). Original note: probe the default gateway (e.g. `ip route` + ping/ARP). If the gateway answers but the internet does not, treat it as an upstream outage: defer the reboot, keep showing the network-status LEDs, keep polling. Only reboot for local faults (gateway unreachable, services hung).
- [x] Share one reachability helper (`internet_reachable()`, `gateway_reachable()`) between `health_monitor.py` and `network_monitor.py` (also resolves 1.9). Done: `monitoring/connectivity.py`; `NetworkMonitor._check_connection` now uses `internet_reachable()` instead of probing MBTA.
- [x] Put the decision in a pure function, e.g. `decide_recovery(quiet_hours, internet_ok, gateway_ok, ap_mode) -> {WAIT, REBOOT}`, so it can be unit tested without NetworkManager.
- [ ] Route health-monitor reboots through the same reboot-loop counter as `startup.py` (or let systemd own it per Phase 6B). **Deferred, optional backstop:** the root cause of the observed 150-reboot loop is fixed, so this only guards against some future unknown reboot loop. Fold into Phase 6B (systemd owns restarts) or implement as a small cap (e.g. at most N health-monitor reboots per hour, then WAIT).
- [x] Update the docs that describe this behavior (also the comment in `setup_mbta_controller.sh`): `network_monitor.py` module docstring and `QUICK_START_GUIDE.md` ("If WiFi is lost while CharlieBoard is running...").
- [x] Diagnose on the Pi first. Done: the log showed ~150 deletions of the helper's own `Hotspot` profile (a reboot loop while serving the portal), not of the home profile; `nmcli connection show` now lists the home profile `wifi-portal-f67e...` intact (see field evidence below).

**Helper repo findings (`tomunderwood99/headless_wifi_helper`, read-only review) [verified from source]:**
- The helper never deletes the user's home profile. It only deletes the legacy `wifi-configurator-user`, the same-SSID profile when re-saving, and its own `Hotspot`. The deletion of the home network comes from CharlieBoard (above).
- **Second failure mode: stuck in portal mode with the profile intact.** `wifi_configurator.py` waits only 30 s (`INITIAL_WIFI_CLIENT_WAIT_SECONDS`) for `wlan0` to join as a client, then starts the AP and blocks in `app.run()` until `/reboot` is pressed. There is no retry of saved profiles. After a neighborhood power cut the Pi typically boots before the router, so it lands in portal mode and stays there even when Wi-Fi returns.
- `ap_manager._prepare_interface_for_hotspot` runs `nmcli device disconnect wlan0`, which blocks device autoconnect, and nothing re-enables it, so NetworkManager will not rejoin on its own while the portal runs.
- The unit is `Type=oneshot`, `Before=network-online.target`, `TimeoutStartSec=0`, `Restart=no`: while the portal runs, `network-online.target` is never reached, so CharlieBoard services (`After=network-online.target`) never start.
- Portal-saved profiles use id `wifi-portal-<sha256[:24]>`. That is the profile CharlieBoard's health monitor deletes on the next ISP outage, which makes the "re-enter Wi-Fi every outage" loop.

Helper-side changes (separate repo/PR):
- [x] If any saved Wi-Fi profile exists, do not show the portal after 30 s. Done in the helper (commits `0456d4e`, `5803c82`): defaults are now 180 s wait with active retries every 30 s, then portal retries every 120 s while idle (`SAVED_PROFILE_WAIT_SECONDS`, `PORTAL_RETRY_INTERVAL_SECONDS`). Original note: Wait much longer (e.g. 5-10 min) first, and while the AP is up with no clients, periodically tear it down and retry saved profiles (`nmcli connection up` / `device connect`), then re-enter the portal if still unreachable.
- [x] On AP teardown (and on portal exit), run `nmcli device set wlan0 autoconnect yes` and `nmcli device connect wlan0`. Done: autoconnect is re-enabled on every teardown/exit and before each retry; the explicit `device connect` is covered by `try_connect_saved_profiles` (`connection up` per saved profile).
- [x] Set `connection.autoconnect-retries 0` (retry indefinitely; confirm in `man nm-settings-nmcli`) on portal-created profiles. Done, and also applied to already-saved profiles at helper startup. Verified on the Pi (`nmcli -g connection.autoconnect-retries connection show wifi-portal-...` returns `0`).
- [x] Rework the unit so a long portal wait does not hold up everything. **Decided not to change the ordering** (it works for this deployment, and CharlieBoard has not been verified to start offline). The block is instead bounded by the retry loop, and CharlieBoard's monitors treat `systemctl is-active wifi_configurator.service` (`activating`/`active`) as "setup in progress" and do nothing meanwhile.
- [x] Add tests for the decision logic (saved profile exists vs not, timeout, retry loop) with `nmcli` mocked. Done in the helper (`tests/`, CI workflow added).

CharlieBoard-side change tied to this:
- [x] ~~Change `mbta_display.service` / `mbta_monitor.service` from waiting on `network-online.target` to `Wants=` it.~~ **Decided against:** the current ordering has worked in practice and nothing in the Wi-Fi fix requires it. Revisit only if you want LEDs/status to appear while the setup portal is up (needs a check that the app starts cleanly with no network first).
- [x] [test: table-driven `decide_recovery` cases] Done in `tests/test_wifi_recovery.py` (decision table, parsers, AP-mode and helper-running checks, and `SystemHealthService._choose_recovery` regressions for the ISP-outage and setup-portal scenarios).

**Field evidence (Pi `blueline`, `logs/system_health.log`):** ~150 `Deleted NM connection 'Hotspot'` entries, one every ~7 minutes from 2026-11-05 05:19 to 20:27. The deleted profile was the helper's own setup hotspot, not the user's home network. So the confirmed failure is a **reboot loop while the Pi is serving the captive portal** (health monitor sees "no Internet" on the hotspot, deletes it, reboots, helper recreates the portal). That log does not show the home profile being deleted; check `nmcli connection show` in portal mode and older rotated logs (`system_health.log.*`) before assuming it was. Fixed: `decide_recovery(ap_mode=True)` always WAITs, the health monitor skips probes for AP connections, and `NetworkMonitor` no longer bounces wlan0 while the portal is up (the bounce would drop the AP).

**1.0 status: code complete on both repos; real-Pi acceptance tests pending.** CharlieBoard side done and unit tested (56 tests in the suite); helper side implemented, reviewed against the spec and running on the Pi. Deployed to the Pi on `blueline`: `autoconnect-retries` is `0`. After the simplification (no profile deletion, no `wifi_history.json`) the Pi needs `git pull` and a restart of `mbta_monitor.service`; the old `logs/wifi_history.json` is now unused and can be deleted.

Remaining for 1.0:
- [ ] **Pi acceptance tests** (helper change request section 5): (1) power-cut: router off, reboot the Pi, plug the router back in after ~2 min, expect it to join with no portal; (2) late recovery: router back after the portal appears, expect the AP to disappear and the Pi to join within ~3 min; (3) portal stays up while a phone is connected; (4) `grep "Recovery decision" logs/system_health.log` shows only `wait`/`reboot`, never a profile deletion and no `Deleted NM connection` entries.
- [x] **Helper repo cleanup (done by the user in the helper repo):** commit `5803c82` changed the defaults to 180/120 but left stale values behind, so the helper's own CI fails: `tests/test_boot_flow.py::test_defaults` asserts `SAVED_PROFILE_WAIT_SECONDS == 300`. Also update: the unit file comments (`Default 300` and `=300` example lines), `README.md` (config table rows for both variables, the "Portal retry interval ... (300 s)" row, and "default 5 min" in the boot table) and the `wifi_configurator.py` module docstring ("default 5 min").
### 1.1 Green-All crashes the board [verified]
`Green-All` is a valid route and setup option 4, but `station_led_maps` / `station_id_maps` have no entry for it, so `MBTAStream.__init__` raises `KeyError`. `startup.py` treats that as a crash, reboots the Pi, and after 5 reboots enters safe mode.
- Remove the option from `deployment/quick_start/setup_mbta_controller.sh` (line ~369/381), `VALID_ROUTES` in `config/validation.py`, and `docs/cli.md`.
- Add a guard in `MBTAStream.__init__`: if the route has no maps, log a clear error and exit with a distinct message instead of a bare `KeyError`.
- [test: every route in `VALID_ROUTES` has both maps]

### 1.2 Station names do not match between the two map files [verified, not in external review]
The chain is `stop_id -> name (station_id_maps) -> LED index (station_led_maps)`. A name that exists in one file but not the other silently never lights. Found by cross-checking the files:
- **Orange:** LED map has `Massachusetts Ave`; ID map has `Massachusetts Avenue`. That station can never light.
- **Green-B:** LED map has `Pleasant Street`, `Boston University West`, `St. Paul Street` (no stop IDs map to them; these stops were closed/consolidated). The ID map has `Amory Street` but the LED map does not.
- Orange ID map has four names with no LED (`Oak Grove Busway`, `Wellington Station Busway`, and two `North Station - ...` bus stops). These are probably intentional (bus stops) but should be explicit.
- Decide per station whether to rename (Orange) or remap (Green-B), keeping physical LED indices fixed.
- [test: for each line, every LED-map station name exists in the ID-map values; allow-list for intentional extras]

### 1.3 Trains sharing an LED blank each other [verified by reading `base_mode.process_vehicle`]
When a vehicle moves, its old LED is set to off unconditionally. If two trains are at the same station/direction, one leaving darkens the other's LED.
- Recompute the old LED from the remaining vehicles still tracked at that index (or keep a per-LED reference list and render from it).
- [test: two vehicles at one position, one departs, LED stays lit with the other's color]

### 1.4 Stale position after a vehicle loses stop data [verified]
In `process_vehicle`, if the new update has no resolvable LED, the old LED is cleared but `vehicle_positions[vehicle_id]` still points at the old index. Set it to `None` (or remove it) in that case.
- [test: vehicle with stop, then update without stop; position cleared]

### 1.5 Saving settings wipes unknown `.env` content, and is not atomic [verified]
`SettingsManager.save_settings` rewrites the file from known keys only, so comments and custom keys are lost on every save. The write is also a plain `open(..., 'w')`, which can leave a truncated file after a power cut on the SD card.
- Preserve unknown lines/keys (read existing file, update known keys in place, append new ones).
- Write to a temp file in the same directory, `fsync`, then `os.replace`.
- [test: comment and custom key survive a CLI brightness change; failed write leaves original intact]

### 1.6 `initialize_state` has no timeout [verified]
The only `requests.get` without `timeout=`. A stalled connection blocks the main loop until the health monitor reboots the Pi. Add a timeout constant (e.g. `API_REQUEST_TIMEOUT_SECONDS`). Also reuse `_process_single_vehicle` instead of duplicating its logic. Consider a `(connect, read)` timeout tuple.

### 1.7 Web save reports success on failure [verified]
`/save_settings` ignores the boolean returned by `save_settings()` and always replies "Settings saved!". Return HTTP 500 with a message on `False`.
- [test: Flask test client with a failing manager returns 500]

### 1.8 Settings reload loop when `.env` is missing [verified, new]
`check_and_reload()` returns defaults (not `None`) when the file is missing or on any exception. `run()` treats any non-`None` result as a change, so it re-applies settings and calls `initialize_state()` (a REST call) on **every SSE event**. Return `None` on error (and log once), and only refresh state when the route or mode actually changed rather than on any settings change (also fixes the "full REST refresh on brightness change" issue).

### 1.9 Network monitor can bounce Wi-Fi when only MBTA is down [verified, new]
`NetworkMonitor._check_connection` probes only `https://api-v3.mbta.com/` and requires status 200. An MBTA outage or a non-200 response is treated as "Wi-Fi down" and triggers `nmcli`/`ip link` bounces. `health_monitor.py` already has a better approach (public probe URLs, any 2xx/3xx). Share one `internet_reachable()` helper between both modules.

### 1.10 Process supervisor can deadlock on full pipes [verified by reading, needs runtime confirmation]
`runtime/startup.py` launches children with `stdout=PIPE, stderr=PIPE` but reads at most one line per process per second in `monitor_output`. A chatty child can fill the 64KB pipe buffer and block. Also `log_detailed_error` calls `process.communicate()` on a process that may still be running. Either redirect child output to log files or drain pipes in reader threads. This largely disappears if Phase 6 replaces the supervisor with systemd.

---

## Phase 2: Test infrastructure and CI

### 2.1 Make `pytest` run cleanly from a fresh clone [verified]
Currently collection fails on hardware/network scripts.
- Create `scripts/` (or `tools/`) and move `tests/red_test.py`, `tests/keepalive_test.py`, `tests/speed_from_position_test.py` there. Add a short `scripts/README.md` describing each (they are useful experiments, worth keeping). `keepalive_test.py` needs `httpx`; document it in the script header rather than adding it to runtime dependencies.
- Replace the `sys.path.insert` boilerplate in tests with a root `conftest.py` or, better, `pip install -e .[dev]`.

### 2.2 Add `pyproject.toml`
- Project metadata, `requires-python = ">=3.10"`, dependencies, `[project.optional-dependencies] dev = [pytest, pytest-cov, ruff]`, console script `charlieboard = "cli.main:main"`.
- `[tool.pytest.ini_options]` (testpaths, markers), `[tool.ruff]` (line length, select `E,F,W,I,B,UP`).
- Single source of truth for dependencies; make `requirements.txt` either generated or a thin `-e .` wrapper. Keep Pi-only packages (`rpi-ws281x`, `RPi.GPIO`, `adafruit-*`) in a `pi` extra so CI and laptops can install the rest.

### 2.3 GitHub Actions CI
- `.github/workflows/ci.yml`: matrix Python 3.10-3.13, `pip install -e .[dev]`, `ruff check`, `ruff format --check`, `pytest --cov`.
- Add a status badge to the README.
- Optional: `.pre-commit-config.yaml` with ruff.

### 2.4 Hardware abstraction so the display path is testable
`led_controller.py` imports `board` and `neopixel` at module level, so nothing that touches it runs off-device.
- Lazy-import hardware inside a factory (`create_pixels(total_leds, brightness)`), or accept an injected `pixels` object in `LEDController.__init__`.
- Add `tests/fakes.py` with a `FakePixels` (records `fill`, `__setitem__`, `show`, `brightness`).
- This unlocks tests for `LEDController`, `ModeManager`, and `MBTAStream`.

---

## Phase 3: Tests to write

Target: meaningful coverage of every pure-logic module, plus integration tests with the fake LED backend. Existing: speed estimator and CLI settings (keep).

Regression tests for Phase 1 fixes are called out in each item above. Additional test files:

- [ ] `tests/test_station_maps.py`: every `VALID_ROUTES` entry (except removed Green-All) has both maps; LED-map names are a subset of ID-map values (with explicit allow-list); no duplicate LED indices within a direction; LED indices are contiguous and fit within the line's strip length.
- [ ] `tests/test_validation.py`: `validate_color` (valid, wrong length, out of range, non-int), `validate_time` (`00:00`, `23:59`, `24:00`, `7:00`, junk), `validate_brightness` (clamp, NaN, strings), `validate_vehicle_data` (missing id), `validate_settings` (bad route/mode/power fall back; partial dict).
- [ ] `tests/test_bedtime.py`: `BedtimeManager.is_bedtime` for same-day and midnight-crossing windows and exact boundaries (start inclusive, end exclusive); invalid input falls back to defaults; `is_mbta_quiet_hours` with patched clock, including DST edges (America/New_York). Make `now` injectable to avoid heavy patching.
- [ ] `tests/test_color_utils.py`: `interpolate_color` at 0, midpoint, max, over max, `max_value=0`, negative values.
- [ ] `tests/test_display_modes.py`: `VehicleMode` statuses and unknown status; `OccupancyMode` (no carriages, partial `None` percentages, 100%); `SpeedMode` null vs zero vs moving (partly covered); `RainbowMode.wheel` boundaries (0, 84, 85, 169, 170, 255) and that vehicles do not set colors; `DisplayModeBase` position lookup (valid stop, unknown stop, missing relationships, direction 0/1), `clear_vehicle`, `clear_display`, plus the Phase 1.3/1.4 regressions.
- [ ] `tests/test_settings_manager.py`: load with missing/invalid values; JSON color parse failure falls back; API key `'None'` handling; `DEBUGGER` JSON vs comma fallback; save/load round-trip; unknown keys preserved; atomic write; `check_and_reload` mtime logic and the missing-file case (1.8); `patch_settings` route preservation (exists partly).
- [ ] `tests/test_mode_manager.py` (uses `FakePixels`): `switch_mode` reprocesses known vehicles; `update_settings` handles mode change, power, bedtime, brightness; `remove_vehicle`; `clear_all_vehicles`; speed enrichment.
- [ ] `tests/test_led_controller.py` (uses `FakePixels`): `is_display_on` with power and bedtime; network status overrides display; color key placement at the end of the strip; `clear_station_leds` keeps the key; brightness scaling by `BRIGHTNESS_MULTIPLIER`.
- [ ] `tests/test_handle_event.py` (uses stubs): `reset`/`add`/`update`/`remove` for vehicle and stop data; invalid JSON on `reset` triggers REST fallback; error-suppression counters; recovery resets counters; empty/None events. Prefer refactoring `handle_event` first (Phase 7) so the pieces can be tested directly.
- [ ] `tests/test_web_app.py`: Flask test client for `/health` (200/503/500), `/metrics`, `/system_status`, `/get_settings` (API key masked), `/save_settings` (masked key preserved, short key preserved, failure returns 500).
- [ ] `tests/test_metrics.py`: health status in/out of quiet hours; reader vs writer behavior; stale shared file rejected; periodic save writes valid JSON (use a temp dir).
- [ ] `tests/test_system_utils.py`: `format_uptime` (0, negative, 59, 3600, 90061); `get_memory_usage` / `get_cpu_temperature` with patched `subprocess`/`open`.
- [ ] Extend `tests/test_cli_settings.py`: `cmd_show` output; `cmd_set_bedtime` (start only, end only, neither, invalid time); `cmd_set_color` (names with dashes, invalid name, invalid value); `cmd_set_brightness` (out of range, non-numeric); `cmd_set_route` with `restart_display_services` mocked; `cli.main` argument parsing via `main([...])`.
- [ ] `tests/test_cli_service.py`: `restart_display_services` with `subprocess.run` mocked for success, non-zero return code, `FileNotFoundError`, `PermissionError`.
- [ ] `tests/test_startup.py`: reboot counter increment/expiry/reset using a temp file; safe-mode threshold; `check_process_health`. (Patch the hardware import.)
- [ ] `tests/test_network_monitor.py` / `tests/test_health_monitor.py`: reconnect state machine with mocked `_check_connection`; `should_reboot` thresholds and quiet-hours deferral; `_active_wifi_connection_name` parsing including escaped colons; table-driven `decide_recovery` cases from Phase 1.0 (ISP outage never deletes the saved profile).

Coverage goal: 80%+ on `config/`, `display/`, `cli/`, `monitoring/`; no hard requirement on `runtime/` beyond the unit-testable helpers.

---

## Phase 4: Documentation fixes

- [ ] **Python version.** README badge, `setup_mbta_controller.sh` (line ~274), `docs/complete_setup_guide.md`, and `setup.py`/`pyproject` all say 3.7+; the code needs 3.10+ (`Dict[str, Any] | None` in `config/settings.py`, `zoneinfo` in `config/bedtime.py`). Make them all agree. [verified]
- [ ] **Old project name.** About 30 references to `mbta_led_controller` remain in `setup.py`, `deployment/systemd/*.service` (display, monitor, daily_reboot), `setup_mbta_controller.sh`, `QUICK_START_GUIDE.md`, `FAQ.md`, `cli.md`, `hardware_assembly_guide.md`, and `operations_and_troubleshooting.md`. The README tells users to clone to `~/CharlieBoard`, so `cd ~/mbta_led_controller` fails. Decide on the canonical install path and package name and replace everywhere. [verified: 10 files]
- [ ] Update the module docstrings that still say "MBTA LED Controller" where the project is now CharlieBoard (cosmetic, but visible in an interview).
- [ ] Add a short **Architecture** section to the README (process diagram: `startup.py` -> web app + `mbta_stream.py`; data flow SSE -> `ModeManager` -> `DisplayMode` -> `LEDController`; settings via `.env` + mtime polling; health via shared `metrics.json`). This is the conversation-starter piece.
- [ ] Add a **Security notes** section: web UI is unauthenticated on `0.0.0.0:8000`, intended for trusted home LANs; `.env` holds the API key.
- [ ] Add a short **Development** section: `pip install -e .[dev]`, `pytest`, `ruff`, how the fake LED backend works.
- [ ] Add `CHANGELOG.md` and tag a first release (`v0.1.0`).
- [ ] Add a note in `docs/transit_system_adaptation_guide.md` / README that station maps must be kept consistent and point to `test_station_maps.py`.

---

## Phase 5: Packaging and deployment

- [ ] `find_packages()` currently installs `tests`, `docs`, `deployment`, and `main` as top-level packages. Restrict with `include=[...]` (or `exclude`) and consider renaming `main/` (clashes conceptually with `__main__`; e.g. `charlieboard/` package with submodules). If renaming, do it as its own commit with a global import update. [verified in `setup.py`]
- [ ] Add `package_data`/`MANIFEST.in` (or `[tool.setuptools.package-data]`) so `web_interface/templates/index.html` ships in a non-editable install. [unverified]
- [ ] Pin or bound dependency versions (upper bounds or a lock file for the Pi). Resolve duplication between `setup.py` and `requirements.txt`.
- [ ] Verify the PyPI `board` package is not shadowing Adafruit's `board` from Blinka; Blinka already provides it. Remove the `board` pip dependency if confirmed on a Pi. [unverified, needs Pi]
- [ ] Stop `setup_mbta_controller.sh` from `sed`-editing tracked files in `deployment/systemd/`. Ship `*.service.in` templates and generate units into `/etc/systemd/system/` at install time so the working tree stays clean and `git pull` never conflicts.
- [ ] Add `.env.example` documenting every supported key, and make setup `chmod 600 .env`.
- [ ] Replace the Flask dev server (`app.run`) with a production server (e.g. `waitress`) or at least note why the dev server is acceptable.

---

## Phase 6: Root access and process model

Today root enters in three ways; only the LED driver strictly needs it (GPIO18 PWM/DMA via `/dev/mem`). Both systemd units use `User=root` and `startup.py` launches the children, so everything inherits root. [unverified on hardware; none of this has been run against real GPIO]

Steps A-C are deployment-only and removable root exposure; D-E are larger.

- **A. Run non-LED processes unprivileged.** Create a `charlieboard` user; give the web app and health monitor their own units; add `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ReadWritePaths=logs .env`. Only the LED process stays root.
- **B. Let systemd do recovery.** `Restart=always`, `StartLimitBurst` + `StartLimitAction=reboot` (replaces the home-grown reboot counter and safe-mode loop), `WatchdogSec` (catches a stalled SSE stream), `RuntimeWatchdogSec` for the hardware watchdog. A route change can simply exit the controller so `Restart=always` picks up the new route (removes the `systemctl restart` call in `cli/service.py`). This would delete much of `runtime/startup.py` and resolves 1.10.
- **C. Narrow remaining privileges.** polkit rule for `nmcli`; sudoers drop-in or polkit rule limited to the `mbta_*` units.
- **D. (Future) Split LED output into a small privileged daemon** fed pixel frames over a Unix socket; also enables off-device testing.
- **E. (Future) WS2812B over SPI** (no `/dev/mem`, and the portable path to Pi 5). Needs a hardware change since current PCBs use GPIO18.

Interview note: even if only A-C ship, being able to articulate D-E and the tradeoffs is the valuable part.

---

## Phase 7: Structural refactors (after tests exist)

Do these only once Phase 3 tests protect the behavior.

- [ ] **Split `MBTAStream.handle_event` (~150 lines).** Extract `_parse_event`, `_handle_reset`, `_handle_upsert`, `_handle_remove`, and a single `_record_error(counter, category, ...)` helper to replace the duplicated JSON/data-structure error branches. Keep the REST fallback on truncated `reset`.
- [ ] **Add a lock around LED writes.** The health-check thread (`_monitor_and_maintain`) and the stream thread both write to the strip, and the health thread reads private fields (`_last_colors`, `_last_color_key`). Add `LEDController.restore()` (public) and protect pixel writes with a `threading.Lock`.
- [ ] **De-duplicate mode settings handling.** `SpeedMode` and `OccupancyMode` copy `settings.get(key, DEFAULT_SETTINGS[key])` in both `__init__` and `update_settings`. Use a small `_load_colors()` helper (or read from `self.settings` via properties). `VehicleMode`/`RainbowMode` `update_settings` overrides that only set `self.settings` are redundant with the base class and can be deleted.
- [ ] **Station maps as data.** Convert the `*_line_map()` functions to module-level dict constants (or JSON/YAML data files) and factor the shared Green trunk (Kenmore through North Station) into one dict merged per branch. Keep `station_id_maps[line]` as dicts, not callables, and update `MBTAStream` accordingly.
- [ ] **Reduce `except Exception` blocks (about 45).** Catch specific exceptions where the failure mode is known; keep broad catches only at thread/loop boundaries and always log with `exc_info=True`.
- [ ] **Single source of truth for current settings in metrics/status.** `metrics._get_current_display_mode` and `runtime/status_check.py` re-parse `.env` by hand. Use `SettingsManager` (or have the writer publish `display_mode` in `metrics.json`).
- [ ] **Flask app factory.** Replace module-level `settings_manager` and `metrics` globals with `create_app()` so tests can inject fakes (needed for `test_web_app.py` to be clean).
- [ ] Add return type hints and tighten `Dict` to `Dict[str, Any]` or `TypedDict` for settings and vehicle data; optionally run `mypy` in CI later.

---

## Phase 8: Repo hygiene

- [ ] `.git` is roughly 150 MB, mostly KiCad/Gerber files. Move large hardware artifacts to Git LFS or GitHub Releases; keep source files (`.kicad_*`) and a manifest. (History rewrite is optional and risky; a forward-looking LFS move is enough.)
- [ ] Normalize hardware naming: `RedLine_8x10.zip` vs `orange_line_1May2026.zip`, folder `KICAD Files` (space and caps), per-line BOM/position file names.
- [ ] Remove vendored `RP_Silicon_KiCad-main` and `.history` folders if they are not needed, or document their origin/license.
- [ ] `hardware/project bom.txt` duplicates `docs/bill_of_materials.md`; keep one.
- [ ] Add `CONTRIBUTING.md` (short) and a `LICENSE` file check (the code declares MIT in `setup.py`).

---

## Suggested execution order and milestones

1. **Milestone 1 (cleanup + bugs):** Phase 1.0 first (the Wi-Fi profile deletion, at least the immediate disable, since it is hurting a live Pi), then Phase 0, then Phase 1.1-1.7. Commit per item.
2. **Milestone 2 (credibility):** Phase 2, then the Phase 3 regression tests for Milestone 1 fixes, then the pure-logic test files.
3. **Milestone 3 (accuracy):** Phase 4 docs, Phase 5 packaging/deployment.
4. **Milestone 4 (depth):** Phase 1.8-1.10, Phase 3 integration tests, Phase 7 refactors, Phase 6 A-C.
5. **Milestone 5 (polish):** Phase 8, release tag, CHANGELOG.

Suggested branch/commit style: one branch per milestone, one focused commit per checklist item, so the history itself reads well in an interview.

---

## Interview talking points this work unlocks

- A real production-style bug hunt: found data inconsistencies between two lookup tables and added a test that makes the class of bug impossible.
- Hardware abstraction for testability (fake LED backend) instead of mocking everywhere.
- Fault-tolerance design: reboot-loop protection, safe mode, health monitoring, and an honest discussion of replacing it with systemd watchdogs.
- Security trade-offs: privilege separation, why the LED driver needs root, and the SPI path as the clean long-term answer.
- Streaming data handling: SSE quirks (truncated `reset` events, keep-alive comments not exposed by `sseclient`) and how the health model accounts for quiet hours.
