# Change request: `headless_wifi_helper` must not strand the Pi in portal mode

**Repo to change:** https://github.com/tomunderwood99/headless_wifi_helper (the one that installs `wifi_configurator.service`)
**Companion project:** CharlieBoard (a Raspberry Pi MBTA LED map). It is *not* in your workspace; everything you need to know about it is in the "Contract with CharlieBoard" section. **Do not edit CharlieBoard.**
**Verified against:** helper commit `d8c4024` ("Editing service to work with nginx"). Line numbers below are from that commit.

---

## 1. Problem

Users report that after a neighborhood-wide Wi-Fi/power outage, the Pi comes up in the **PiWifiSetup captive-portal** mode and stays there, and they must re-enter their Wi-Fi every time.

Two things were wrong. **One was in CharlieBoard and is already fixed there:** its health monitor treated "no Internet" as a Wi-Fi fault, rebooted the Pi, and could delete the active NetworkManager profile first. Field log from the affected Pi (`logs/system_health.log`): about 150 entries of `Deleted NM connection 'Hotspot'` and a reboot, one every ~7 minutes from 05:19 to 20:27 on one day. That is the helper's *own* AP profile, so the Pi was **trapped in a reboot loop while serving the portal**, restarting it under anyone trying to configure it. (The log does not show a home profile being deleted; whether the home profile was also lost on that Pi is unconfirmed.) CharlieBoard now never reboots, bounces Wi-Fi, or deletes anything while the helper's service is running or wlan0 is an AP.

**The second problem is in this repo and is what this task fixes:**

> **The helper gives up on saved Wi-Fi after 30 seconds, starts the AP, and then never tries the saved networks again.** After a power cut the Pi usually boots *before* the router. wlan0 cannot find the SSID within 30 s, so the portal opens, and it stays open forever even after the router comes back, because nothing retries the saved profile and nothing re-enables NetworkManager autoconnect.

### Root cause, step by step (all verified in source)

1. `wifi_configurator.py:33` `INITIAL_WIFI_CLIENT_WAIT_SECONDS = 30`. `main()` (line ~112) calls `connectivity.poll_until_wifi_station(timeout_seconds=30)` (line ~132). If wlan0 is not a connected STA after 30 s it goes straight to `ap_manager.setup_ap()` and `_run_portal()`. **It never checks whether any saved Wi-Fi profile exists**, so "router is just slow" and "no Wi-Fi was ever configured" are treated identically.
2. `network/ap_manager.py` `_prepare_interface_for_hotspot()` (line ~68) runs `nmcli device disconnect wlan0` (line ~82). That **blocks autoconnect on the device**. Nothing ever runs `nmcli device set wlan0 autoconnect yes` or `nmcli device connect wlan0` afterwards, so NetworkManager will not rejoin a saved network on its own while the portal is up. (And wlan0 is in AP mode anyway, so it is not scanning.)
3. `_run_portal()` (line ~76) calls Flask `app.run(...)` (line ~102), which blocks until the user presses **Reboot** in the portal. There is **no timer, no retry loop, and no exit path** other than `/reboot` or a crash.
4. `deployment/wifi_configurator.service` is `Type=oneshot`, `Before=network-online.target`, `TimeoutStartSec=0`, `Restart=no`. While the portal blocks, `network-online.target` is never reached, so every downstream service (including CharlieBoard's, which are `After=network-online.target`) never starts. The device is dead until a human intervenes.
5. `network/connectivity.py` `save_wifi_profile_for_reboot()` (line ~221) creates profiles without setting `connection.autoconnect-retries`. NM's default for that is the global default (typically **4**), after which NM stops auto-connecting that profile until something resets it. Combined with a slow router this makes a cold boot fail permanently.

### What the helper does correctly (do not change)

- It never deletes the user's home profile. It only deletes the legacy `wifi-configurator-user`, the *same-SSID* profile when re-saving, and its own `Hotspot`.
- `wifi_station_connected()` correctly ignores AP-mode profiles and USB/Ethernet connectivity.

---

## 2. Goals (behavior after this change)

| # | Scenario | Required behavior |
|---|----------|-------------------|
| A | Boot, **saved Wi-Fi profile exists**, router is up | Join it and exit 0 immediately (unchanged). |
| B | Boot, saved profile exists, **router not up yet** (power-cut case) | Do **not** open the portal for several minutes. Actively retry the saved profile(s) the whole time. If Wi-Fi comes up, exit 0 and never show a portal. |
| C | Boot, saved profile exists, router never comes back / wrong password | After the extended wait, open the portal (as today), **but keep retrying the saved profiles in the background**. If one connects, tear the AP down and exit 0 on its own, no human needed. |
| D | Boot, **no saved profile** (fresh device) | Same as today: short wait, then portal. Must not become slower. |
| E | User is actively using the portal | Never tear the AP down under them. Retries must pause while a client is using the portal. |
| F | User saved new credentials and is about to reboot | Never auto-retry/teardown; let `/reboot` run as today. |
| G | Any exit path from the portal | Leave NetworkManager in a state where it can autoconnect again (autoconnect re-enabled). |

---

## 3. Required changes

### 3.1 `network/connectivity.py`: add saved-profile helpers

Add (with docstrings, same `_run_nmcli` style as the rest of the file):

- `list_saved_wifi_profiles() -> list[SavedProfile]`
  Returns the NetworkManager Wi-Fi **client** profiles, excluding AP-mode ones and the helper's own `Hotspot` (`ap_manager.HOTSPOT_CONNECTION_NAME`). Suggested: `nmcli -t -f NAME,TYPE,AUTOCONNECT-PRIORITY connection show`, keep `TYPE == 802-11-wireless`, then confirm `802-11-wireless.mode != ap` per profile (reuse the logic already in `wifi_station_connected`; factor out a `_profile_mode(name)` helper). Use `_split_terse` for parsing (it already handles escaped colons). Sort by `autoconnect-priority` descending. **Do not rely on a specific profile-id prefix**: the user may have pre-existing profiles (e.g. from Raspberry Pi Imager) that are also valid saved networks.
  `SavedProfile` is a small frozen dataclass: `name: str`, `priority: int`.
- `has_saved_wifi_profiles() -> bool` convenience wrapper.
- `try_connect_saved_profiles(interface="wlan0", per_profile_timeout=30) -> bool`
  1. `nmcli radio wifi on` (ignore errors), `nmcli device set <iface> autoconnect yes`.
  2. `nmcli device wifi rescan ifname <iface>` (ignore errors; the AP may be down so scans can fail).
  3. For each saved profile in priority order: `nmcli connection up id <name> ifname <iface>` with a timeout. Stop at the first success.
  4. Return `wifi_station_connected(interface)`.
  Must never raise (catch `CalledProcessError`, `TimeoutExpired`, `FileNotFoundError`), and must never delete or modify any profile.
- `enable_autoconnect(interface="wlan0") -> None`: `nmcli device set <iface> autoconnect yes`, errors logged and ignored.

### 3.2 `network/connectivity.py`: `save_wifi_profile_for_reboot()`

Add `"connection.autoconnect-retries", "0"` to the `connection add` argument list (line ~258+). `0` means "retry forever" in NM (confirm with `man nm-settings-nmcli` on the target OS and note the result in the PR). Keep `connection.autoconnect yes` and `connection.autoconnect-priority 100`.

**Do NOT change the profile id scheme** (`wifi-portal-<sha256(ssid)[:24]>`). See the contract section.

Optionally (nice to have): on startup, if saved profiles exist with autoconnect-retries != 0, `nmcli connection modify <name> connection.autoconnect-retries 0` so devices already deployed get fixed without re-saving credentials. Only touch that one property; never change anything else on user profiles.

### 3.3 `network/ap_manager.py`

- In `teardown_ap()` (line ~295), after the hotspot is deleted, call `connectivity.enable_autoconnect()` (or inline `nmcli device set wlan0 autoconnect yes`) so the `device disconnect` in `_prepare_interface_for_hotspot` is undone. Best effort, no raising.
- Add `teardown_ap` idempotency if it is not already (it should be safe to call twice; it already guards on `state` flags, so keep that).
- Verify `setup_ap()` can be called again after a `teardown_ap()` in the same process (the new retry loop does exactly this). Fix anything that prevents it (stale dnsmasq pid file, iptables rule duplication, leftover `Hotspot` profile). `_prepare_interface_for_hotspot` already deletes a stale `Hotspot`; confirm the iptables `-A PREROUTING` rule is not added twice (consider `-C` check first).

### 3.4 `wifi_configurator.py`: new boot flow

Replace the single 30 s wait with a decision based on whether saved profiles exist. Put the decision in a **pure function** so it is unit-testable:

```python
# Constants (read from env with these defaults; document in README)
INITIAL_WIFI_CLIENT_WAIT_SECONDS = 30          # when NO saved profile exists (unchanged)
SAVED_PROFILE_WAIT_SECONDS = 300               # env SAVED_PROFILE_WAIT_SECONDS; when saved profiles exist
SAVED_PROFILE_RETRY_INTERVAL_SECONDS = 30      # how often to actively retry during that wait
PORTAL_RETRY_INTERVAL_SECONDS = 300            # env PORTAL_RETRY_INTERVAL_SECONDS; while portal is up
PORTAL_IDLE_BEFORE_RETRY_SECONDS = 180         # portal must have had no requests for this long
PORTAL_RETRY_CONNECT_SECONDS = 60              # budget per retry attempt (AP is down during it)
```

New flow in `main()`:

1. (unchanged) validate `AP_PASSWORD`; install signal handlers.
2. `saved = connectivity.has_saved_wifi_profiles()`.
3. `wait = SAVED_PROFILE_WAIT_SECONDS if saved else INITIAL_WIFI_CLIENT_WAIT_SECONDS`.
4. Wait loop up to `wait` seconds, honoring the `shutdown` event, polling `wifi_station_connected()` every few seconds. **If `saved`, every `SAVED_PROFILE_RETRY_INTERVAL_SECONDS` also call `try_connect_saved_profiles()`.** If connected: log and `return 0`.
5. Otherwise start the AP + portal as today.
6. **While the portal is up, start a retry watcher** (section 3.5) *if* `saved` was true.

Log clearly at each step (which branch, how long, why portal opened) because the user will debug from `journalctl -u wifi_configurator`.

### 3.5 Portal retry watcher (the key fix)

Today `_run_portal()` uses `app.run(...)`, which cannot be stopped from another thread. Change it to use `werkzeug.serving.make_server(PORTAL_HOST, PORTAL_PORT, app, threaded=True)` and run `serve_forever()` in a thread, so the orchestrator can call `server.shutdown()`. (Werkzeug is already a Flask dependency; no new package.)

Watcher thread, runs only when saved profiles exist:

```
every PORTAL_RETRY_INTERVAL_SECONDS:
    if user_saved_credentials:            # F: they pressed Save; a reboot is coming
        continue
    if now - last_portal_request < PORTAL_IDLE_BEFORE_RETRY_SECONDS:   # E
        continue                           # someone is using the portal
    if ap_has_clients():                   # E (belt and braces)
        continue
    teardown_ap(ap_state)                  # frees wlan0 for client mode
    if try_connect_saved_profiles(budget=PORTAL_RETRY_CONNECT_SECONDS):
        stop the portal server; exit 0     # C: recovered on its own
    else:
        ap_state = setup_ap(...)           # restore the portal
```

Details:

- **Activity signal:** in `portal/server.py` `create_app()`, add an `@app.before_request` that updates `app.config["LAST_REQUEST_TS"] = time.monotonic()` (guarded by the existing `STATUS_LOCK`). The catch-all `/<path:probe>` route (line ~211) means phones' captive-portal probes also count as activity, which is what we want.
- **User saved flag:** set `app.config["USER_SAVED_CREDENTIALS"] = True` in the `/connect` handler (line ~136) when the background `_attempt_connection` succeeds in saving a profile (see `_attempt_connection`, line ~232). Once set, the watcher stops forever. The `/reboot` endpoint (line ~187) must keep working exactly as today, including calling `on_success` to tear down the AP.
- **AP clients:** `ap_has_clients()` can use `iw dev wlan0 station dump` (count lines starting with `Station`). If `iw` is missing or errors, return `True` (assume someone is connected; fail safe toward *not* tearing the portal down). Put it in `ap_manager.py`.
- After a successful self-recovery: `server.shutdown()`, make sure `teardown_ap` ran once, `enable_autoconnect()`, and `main()` returns 0 so the oneshot unit completes and `network-online.target` is reached.
- If the retry fails, `setup_ap()` again. If *that* raises, log and keep trying on the next interval rather than crashing the process (a crash currently returns 1 and leaves the Pi with no AP and no Wi-Fi).
- Use a `threading.Event` for stopping so SIGTERM/SIGINT (`_shutdown_event`) cleanly stops the watcher and the server.

### 3.6 `deployment/wifi_configurator.service`

**Keep `Type=oneshot`, `Before=network-online.target`, `TimeoutStartSec=0`, `Restart=no` for now.** With 3.4/3.5 the portal can only appear after the extended wait and now exits on its own once Wi-Fi returns, so blocking `network-online.target` is no longer permanent.

Do **not** switch to `Type=simple` / remove the ordering in this change. CharlieBoard's services currently rely on `After=network-online.target` and have not yet been verified to start cleanly with no network. Mention this as a possible follow-up in the PR description only.

Only change the unit if needed to pass new env vars through (document `SAVED_PROFILE_WAIT_SECONDS` / `PORTAL_RETRY_INTERVAL_SECONDS` as optional commented `Environment=` lines like the existing ones).

### 3.7 Docs

Update `README.md` (Configuration section): the new env vars and defaults, and a short "How boot behaves" section with the table in section 2. Remove/adjust any text implying the portal opens after 30 s regardless of saved networks.

---

## 4. Tests (there is no `tests/` directory yet; add one)

Add `pytest` as a dev dependency (do not add it to the Pi runtime `requirements.txt`; use `requirements-dev.txt`). All tests must run on a laptop with **no NetworkManager**: mock `subprocess.run` / `_run_nmcli`.

1. **Pure decision function** (`tests/test_boot_flow.py`): `choose_wait_seconds(has_saved_profiles)` returns 30 vs 300; table-driven.
2. **Profile listing** (`tests/test_connectivity_profiles.py`): feed canned `nmcli -t` output; assert AP-mode profiles and `Hotspot` are excluded, escaped colons in names are preserved, order is by priority, `[]` on nmcli failure.
3. **`try_connect_saved_profiles`**: first profile fails, second succeeds -> returns True and stops; all fail -> False; nmcli missing/timeouts -> False and never raises; asserts `autoconnect yes` is set; asserts **no `connection delete`/`modify` call is ever made**.
4. **`save_wifi_profile_for_reboot`**: assert the `connection add` args include `connection.autoconnect-retries 0`, `connection.autoconnect yes`, priority 100, and that the id is unchanged (`wifi-portal-` + 24 hex chars).
5. **Watcher logic** (`tests/test_portal_retry.py`): factor the loop body into a function that takes injected `now`, `last_request`, `ap_has_clients`, `user_saved`, `teardown`, `try_connect`, `setup_ap`. Cases: recently active portal -> no teardown; clients connected -> no teardown; user saved -> no teardown; idle + connect succeeds -> teardown called once, setup_ap not called, returns "recovered"; idle + connect fails -> teardown then setup_ap; setup_ap raising does not crash.
6. **`ap_has_clients`**: parses `iw` output; missing `iw` -> True (fail safe).
7. **Teardown**: `teardown_ap` calls `nmcli device set wlan0 autoconnect yes`, is idempotent.

Add a minimal CI workflow (GitHub Actions, Python 3.11, `pip install -r requirements.txt -r requirements-dev.txt`, `pytest -q`).

---

## 5. Acceptance test on a real Pi (include the results in the PR description)

Use a Pi with a saved home network and a router you can power-cycle.

1. **Power-cut case (B):** power off router, boot the Pi, wait ~2 min (no `PiWifiSetup` AP should appear), power the router on. The Pi must join Wi-Fi and the boot must complete with **no portal ever shown**. `journalctl -u wifi_configurator -b` shows the retry attempts.
2. **Late-recovery case (C):** keep the router off past the extended wait so `PiWifiSetup` appears; with no phone connected, power the router on. Within ~`PORTAL_RETRY_INTERVAL_SECONDS` (+ up to 60 s) the AP disappears, the Pi joins Wi-Fi, and the service exits 0 on its own.
3. **In-use case (E):** with `PiWifiSetup` up, connect a phone and leave the portal open past two retry intervals. The AP must **not** drop while you are connected.
4. **Fresh device (D):** `nmcli connection delete` all saved Wi-Fi, reboot. Portal appears after ~30 s as before.
5. **New credentials flow (F):** save a new network in the portal and press Reboot. Behaves as before and the new profile has `connection.autoconnect-retries` = `0` (`nmcli connection show <id> | grep autoconnect-retries`).
6. **Wrong password:** save a bad password, reboot. Portal returns after the extended wait; the retry loop does not lock the user out.
7. After every scenario run `nmcli device show wlan0 | grep -i autoconnect` and confirm autoconnect is `yes`.
8. **No CharlieBoard reboots during retries (contract item 3):** with CharlieBoard installed and unhealthy for more than 5 minutes (router off), let at least two portal retry cycles run, including the window where the AP is down. The Pi must not reboot. `grep "Recovery decision" ~/CharlieBoard/logs/system_health.log` should show `wait (ap_mode=True ...)`, never `reboot`, for the whole period. (If you do not have CharlieBoard on the test Pi, check instead that `systemctl is-active wifi_configurator.service` prints `activating` continuously across a retry window, including while the AP is down.)

---

## 6. Contract with CharlieBoard (do not break)

CharlieBoard integrates with this repo in five places. Keep these stable:

1. **Unit name:** CharlieBoard detects the helper via `systemctl list-unit-files wifi_configurator.service`. Do not rename the unit.
2. **Profile ids:** portal-created profiles are `wifi-portal-<sha256(ssid)[:24]>`. CharlieBoard keeps a per-connection history keyed on the NetworkManager connection **name** to decide whether a network has ever worked (and protects it from deletion if so). Re-saving the same SSID recreates the same id, which is fine. Changing the scheme would reset that history.
3. **Service state = "setup in progress":** CharlieBoard's health and network monitors call `systemctl is-active wifi_configurator.service`. While it reports `activating` or `active` they do **nothing** (no reboot, no Wi-Fi bounce, no profile deletion), because the helper owns Wi-Fi during that time. This is what makes the portal's retry loop safe: when the watcher (3.5) takes the AP down to retry saved networks, wlan0 briefly has no connection at all, and the running service is the only signal CharlieBoard has. Therefore **keep all portal and retry work inside the one `wifi_configurator.service` process for its whole lifetime**. Do not split it into a second unit, a detached subprocess, or a service that exits and is relaunched between retries, and do not exit 0 until Wi-Fi is up (or the user pressed Reboot). Switching away from `Type=oneshot` is fine for this check (`active` is also honored), but see 3.6 for why not to do it in this change.
4. **The AP profile name `Hotspot` and AP mode:** as a second signal, CharlieBoard treats wlan0 as "setup in progress" when its active connection is named `Hotspot` (`ap_manager.HOTSPOT_CONNECTION_NAME`) or has `802-11-wireless.mode = ap`. Keep that name and keep the profile in AP mode.
5. **Boot ordering:** CharlieBoard's services are `After=network-online.target`. The helper must therefore still exit 0 once Wi-Fi is up, and `Before=network-online.target` stays as is. (Field note: the CharlieBoard monitor was observed running while the portal was up, so ordering may not always gate it; the two signals above make that safe regardless.)

CharlieBoard's own behavior after its fix (so you know what the helper no longer needs to defend against): it **no longer deletes** a Wi-Fi profile that has ever reached the Internet, and no longer reboots during an upstream ISP outage. It may still delete a profile that has *never* worked after 24 h of observation (captive-portal/wrong-upstream recovery), then reboot into this helper's portal. That path is intentional and should keep working: with no saved profile, the helper must open the portal after the short 30 s wait (scenario D).

---

## 7. Out of scope

- Changing `Type=oneshot` / boot ordering (see 3.6).
- Changing the portal UI, AP SSID/password handling, or the API-key writing.
- Any change to the CharlieBoard repo.
- Supporting non-NetworkManager backends.

## 8. Definition of done

- All scenarios in section 2 behave as specified on a real Pi (section 5 evidence in the PR).
- `pytest -q` passes; CI workflow added and green.
- No new runtime dependencies on the Pi.
- No code path deletes or rewrites a user's saved Wi-Fi profile except the pre-existing same-SSID replacement in `save_wifi_profile_for_reboot`.
- README documents the new behavior and env vars.
