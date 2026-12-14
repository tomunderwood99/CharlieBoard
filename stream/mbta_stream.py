#!/usr/bin/env python3
import os
import sys

# Add project root to Python path to ensure local modules are found first
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import atexit
import glob
import json
import logging
import signal
import threading
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler

import requests
import sseclient
from config.bedtime import is_mbta_quiet_hours
from config.constants import (
    API_REQUEST_TIMEOUT_SECONDS,
    COLOR_KEY_LED_COUNT,
    ERROR_DATA_PREVIEW_LENGTH,
    ERROR_FILE_MAX_AGE_DAYS,
    ERROR_LOG_COOLDOWN_SECONDS,
    ERROR_LOG_PREVIEW_LENGTH,
    HEALTH_CHECK_INTERVAL_SECONDS,
    LOG_FILE_BACKUP_COUNT,
    LOG_FILE_MAX_BYTES,
    MAX_CONSECUTIVE_ERRORS,
    NETWORK_DISCONNECTION_WAIT_SECONDS,
    SSE_CHUNK_SIZE,
    STALE_VEHICLE_DATA_SECONDS,
    STREAM_ERROR_RETRY_WAIT_SECONDS,
)
from config.reload_signal import RELOAD_SIGNAL, remove_pid_file, write_pid_file
from config.route_maps import MissingRouteMapsError, require_route_maps
from config.settings import SettingsManager
from config.station_id_maps import station_id_maps
from config.station_led_maps import station_led_maps
from config.validation import validate_vehicle_data
from display.controller.led_controller import LEDController
from display.mode_manager import ModeManager
from display.modes.occupancy_mode import OccupancyMode
from display.modes.rainbow_mode import RainbowMode
from display.modes.speed_mode import SpeedMode

# Import all available modes
from display.modes.vehicle_mode import VehicleMode
from monitoring.metrics import SystemMetrics
from monitoring.network_monitor import NetworkMonitor
from runtime.sd_notify import watchdog
from runtime.settings_watch import watch_settings_file
from runtime.startup import reset_reboot_count

from stream.mbta_api import fetch_route_vehicles

# Import additional modes here as they are created

# Configure logging
os.makedirs("logs", exist_ok=True)
logging.basicConfig(
    level=logging.WARNING,  # Changed back to WARNING to reduce noise
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        RotatingFileHandler(
            "logs/mbta_display.log",
            maxBytes=LOG_FILE_MAX_BYTES,
            backupCount=LOG_FILE_BACKUP_COUNT,
            encoding="utf-8",
        )
    ],
)
logger = logging.getLogger(__name__)

# Set specific loggers to reduce noise
logging.getLogger("urllib3").setLevel(logging.ERROR)
logging.getLogger("requests").setLevel(logging.ERROR)


class _SettingsChanged(BaseException):
    """Raised from the settings signal handler to break out of the blocking
    stream read. Deliberately a BaseException so the broad `except Exception`
    blocks inside event handling cannot swallow it."""


class MBTAStream:
    """Handles MBTA data streaming and display coordination."""

    def __init__(self, line: str = None) -> None:
        """Initialize the MBTA stream handler.

        Args:
            line: MBTA line to track (e.g., 'Red', 'Blue', etc.)
        """
        # Error tracking for graceful recovery
        self.consecutive_json_errors = 0
        self.consecutive_data_errors = 0
        self.max_consecutive_errors = (
            MAX_CONSECUTIVE_ERRORS  # Suppress detailed logs after this many consecutive errors
        )
        self.last_error_time = 0
        self.error_cooldown = (
            ERROR_LOG_COOLDOWN_SECONDS  # Seconds between detailed error logs when errors persist
        )

        # Error data saving (disabled by default, enable via SAVE_ERROR_DATA=true in .env)
        self.save_error_data_enabled = False  # Will be set after settings load
        self.error_data_dir = "logs/error_data"

        # Load settings
        self.settings_manager = SettingsManager()
        self.settings = self.settings_manager.load_settings()

        # Configure error data saving based on settings
        self.save_error_data_enabled = self.settings.get("save_error_data", False)
        if self.save_error_data_enabled:
            os.makedirs(self.error_data_dir, exist_ok=True)
            self.cleanup_old_error_files()  # Clean up old error files on startup
            logger.info(
                "Error data saving enabled - problematic API data will be saved to logs/error_data/"
            )

        self.line = line or self.settings["route"]

        # Get station mappings. A missing map used to raise KeyError, which
        # startup.py treats like any other crash and reboots the Pi. Fail with
        # a named error instead. Selectable routes are already filtered by
        # validate_settings; this guards a direct line= argument and the day a
        # route such as Green-All is re-enabled before its maps exist.
        try:
            require_route_maps(self.line)
        except MissingRouteMapsError as exc:
            logger.error("%s", exc)
            raise
        self.outbound_map, self.inbound_map = station_led_maps[self.line]
        self.station_maps = {"outbound": self.outbound_map, "inbound": self.inbound_map}
        self.station_id_map = station_id_maps[self.line]

        # Calculate LED strip size
        self.train_leds = max(
            max(self.outbound_map.values() if self.outbound_map else [0]),
            max(self.inbound_map.values() if self.inbound_map else [0]),
        )

        # Initialize SystemMetrics for health tracking (as writer)
        self.metrics = SystemMetrics(is_writer=True)

        # Initialize LED controller
        # Note: LEDController adds color_key_count to led_count internally to get total_leds
        color_key_count = COLOR_KEY_LED_COUNT
        train_led_count = self.train_leds + 1  # +1 because LED positions are 0-indexed

        self.led_controller = LEDController(
            led_count=train_led_count,
            color_key_count=color_key_count,
            brightness=self.settings["brightness"],
            power_state=self.settings["power_switch"],
            bedtime_start=self.settings["bedtime_start"],
            bedtime_end=self.settings["bedtime_end"],
            metrics=self.metrics,  # Pass metrics to LED controller
        )

        # Initialize mode manager
        self.mode_manager = ModeManager(
            self.led_controller,
            self.station_maps,
            self.station_id_map,
            self.settings,
            self.metrics,  # Pass metrics to mode manager
        )

        # Register available modes
        self.register_modes()

        # Set initial mode
        self.mode_manager.switch_mode(self.settings["display_mode"])

        # Initialize network monitor
        self.network_monitor = NetworkMonitor(
            on_disconnect=self._handle_network_disconnect,
            on_reconnect=self._handle_network_reconnect,
            max_retries=5,
            check_interval=30,
        )

    def register_modes(self) -> None:
        """Register all available display modes."""
        self.mode_manager.register_mode("vehicles", VehicleMode)
        self.mode_manager.register_mode("occupancy", OccupancyMode)
        self.mode_manager.register_mode("speed", SpeedMode)
        self.mode_manager.register_mode("rainbow", RainbowMode)
        # Register additional modes here as they are created

    def save_error_data(
        self, event_type: str, raw_data: str, error: Exception, error_category: str
    ) -> str:
        """Save problematic data to a file for debugging.

        This method only saves data if save_error_data is enabled in settings.
        Enable via SAVE_ERROR_DATA=true in .env file.

        Args:
            event_type: Type of SSE event that caused the error
            raw_data: Raw data string that caused the error (JSON or non-JSON)
            error: The exception that occurred
            error_category: Category of error (e.g., 'json_decode', 'data_structure')

        Returns:
            Path to the saved error file, or None if saving is disabled
        """
        # Skip if error data saving is disabled
        if not self.save_error_data_enabled:
            return None

        try:
            # Handle None or non-string data
            if raw_data is None:
                raw_data = "None"
            elif not isinstance(raw_data, str):
                raw_data = str(raw_data)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]  # Include milliseconds

            # Use .txt extension for clearly non-JSON data, .json for potential JSON
            file_extension = ".json" if error_category == "json_decode" else ".txt"
            filename = f"{error_category}_{event_type}_{timestamp}{file_extension}"
            filepath = os.path.join(self.error_data_dir, filename)

            # Create error metadata - handle potential issues with data preview
            try:
                # Keep the preview but make it longer and always show full data in raw section
                data_preview = (
                    raw_data[:ERROR_DATA_PREVIEW_LENGTH] + "..."
                    if len(raw_data) > ERROR_DATA_PREVIEW_LENGTH
                    else raw_data
                )
                # Ensure preview is safe for JSON serialization
                data_preview = data_preview.encode("utf-8", errors="replace").decode("utf-8")
            except (UnicodeError, AttributeError, TypeError):
                data_preview = "[Data preview unavailable - contains problematic characters]"

            error_metadata = {
                "timestamp": datetime.now().isoformat(),
                "event_type": event_type,
                "error_category": error_category,
                "error_type": type(error).__name__,
                "error_message": str(error),
                "data_length": len(raw_data),
                "data_preview": data_preview,
                "data_type": type(raw_data).__name__,
            }

            # Save both metadata and raw data
            with open(filepath, "w", encoding="utf-8", errors="replace") as f:
                f.write("=== ERROR METADATA ===\n")
                f.write(json.dumps(error_metadata, indent=2, ensure_ascii=False))
                f.write("\n\n=== RAW DATA ===\n")
                f.write(raw_data)

            return filepath
        except (OSError, TypeError, ValueError) as save_error:
            logger.error(f"Failed to save error data: {save_error}")
            return None

    def cleanup_old_error_files(self, max_age_days: int = ERROR_FILE_MAX_AGE_DAYS) -> None:
        """Clean up error data files older than specified days.

        Args:
            max_age_days: Maximum age of error files to keep (default: 7 days)
        """
        try:
            cutoff_time = time.time() - (max_age_days * 24 * 60 * 60)

            cleaned_count = 0
            # Clean up both .json and .txt error files
            for pattern in ["*.json", "*.txt"]:
                full_pattern = os.path.join(self.error_data_dir, pattern)
                for filepath in glob.glob(full_pattern):
                    try:
                        if os.path.getmtime(filepath) < cutoff_time:
                            os.remove(filepath)
                            cleaned_count += 1
                    except OSError:
                        continue  # Skip files that can't be removed

            if cleaned_count > 0:
                logger.info(f"Cleaned up {cleaned_count} old error data files")

        except OSError as cleanup_error:
            logger.warning(f"Error during error file cleanup: {cleanup_error}")

    def _process_single_vehicle(
        self, vehicle_data: dict, event_type: str, raw_event_data: str = None
    ) -> bool:
        """Process a single vehicle and return True if successful.

        Args:
            vehicle_data: Dictionary containing vehicle data from MBTA API
            event_type: Type of event (reset, add, update, remove)
            raw_event_data: Optional raw event data for error logging

        Returns:
            True if vehicle was processed successfully, False otherwise
        """
        try:
            validated_vehicle = validate_vehicle_data(vehicle_data)

            if event_type == "remove":
                if self.mode_manager.current_mode:
                    self.mode_manager.remove_vehicle(validated_vehicle)
            else:
                self.mode_manager.process_vehicle(validated_vehicle)

            return True
        except ValueError as e:
            logger.debug(f"Skipping invalid vehicle in {event_type}: {e}")
            return False
        except Exception as e:
            logger.warning(f"Error processing vehicle in {event_type}: {e}")
            if raw_event_data:
                self.save_error_data(event_type, raw_event_data, e, "processing_error")
            return False

    def initialize_state(self) -> None:
        """Get initial state of all vehicles on the line."""
        try:
            start_time = time.time()
            data = fetch_route_vehicles(
                self.line,
                self.settings.get("mbta_api_key"),
                API_REQUEST_TIMEOUT_SECONDS,
            )
            api_latency = (time.time() - start_time) * 1000  # Convert to milliseconds
            self.metrics.record_api_latency(api_latency)

            vehicles = data.get("data") if isinstance(data, dict) else None
            if vehicles is not None:
                logger.info(f"Initializing state with {len(vehicles)} vehicles")
                for vehicle in vehicles:
                    self._process_single_vehicle(vehicle, "reset")

        except requests.exceptions.RequestException as e:
            logger.error(f"Error getting initial state: {e}")

    def _parse_event(self, event):
        """Parse one SSE event, or return None when it should be skipped."""
        # Skip events with no data or invalid event types
        if not event or not hasattr(event, "event") or not hasattr(event, "data"):
            logger.warning("Received invalid event object, skipping")
            return None

        event_type = event.event
        if not event_type:
            logger.warning("Received event with no event type, skipping")
            return None

        # Handle empty data
        if not event.data or event.data.strip() == "":
            logger.debug(f"Received empty event (type: '{event_type}')")
            # Note: True keep-alive comment lines (": keep-alive") are not exposed by sseclient
            # This is an event with no data. record_stream_activity() already counted it.
            return None

        data = json.loads(event.data)

        # Validate that data is not None and has expected structure
        if data is None:
            logger.warning(f"Received null data for event type '{event_type}', skipping")
            return None

        # Record successful data reception from SSE stream after successful JSON parsing
        self.metrics.record_stream_activity()
        return event_type, data

    def _handle_reset(self, data, raw_event_data: str) -> None:
        """Replace the board from one reset event."""
        # Clear display and process all vehicles
        if self.mode_manager.current_mode:
            self.mode_manager.current_mode.clear_display()

        # Handle empty or missing data in reset events
        if not data:
            logger.debug("Reset event has no data, display cleared")
            return

        # Ensure data is a list for reset events
        if not isinstance(data, list):
            logger.warning(f"Reset event data is not a list (type: {type(data)}), skipping")
            return

        # Process all vehicles in the reset event
        vehicles_processed = sum(
            1
            for vehicle in data
            if isinstance(vehicle, dict)
            and vehicle.get("type") == "vehicle"
            and self._process_single_vehicle(vehicle, "reset", raw_event_data)
        )

        if vehicles_processed > 0:
            self.metrics.record_vehicle_update("multiple", "reset")

    def _handle_upsert(self, event_type: str, data, raw_event_data: str) -> None:
        """Apply one add or update event."""
        if not isinstance(data, dict):
            logger.warning(
                f"{event_type.capitalize()} event data is not a dict (type: {type(data)}), skipping"
            )
            return

        # Only process vehicle data, skip stop data
        if data.get("type") != "vehicle":
            kind = data.get("type", "unknown")
            logger.debug(f"Skipping non-vehicle {event_type} event: {kind} data")
            return

        if self._process_single_vehicle(data, event_type, raw_event_data):
            self.metrics.record_vehicle_update(data.get("id", "unknown"), event_type)

    def _handle_remove(self, data, raw_event_data: str) -> None:
        """Apply one remove event."""
        if not isinstance(data, dict):
            logger.warning(f"Remove event data is not a dict (type: {type(data)}), skipping")
            return

        # Remove events can contain stop data or vehicle data
        if data.get("type") == "vehicle":
            if self._process_single_vehicle(data, "remove", raw_event_data):
                self.metrics.record_vehicle_update(data.get("id", "unknown"), "remove")
        elif data.get("type") == "stop":
            logger.debug(f"Received stop removal event for stop {data.get('id', 'unknown')}")
        else:
            logger.debug(f"Skipping unknown remove event type: {data.get('type', 'unknown')}")

    def _record_error(self, counter: str, category: str, event, event_type, error) -> bool:
        """Count one event error and log it without repeating a burst.

        Returns True when the caller should stop, which happens after a
        truncated reset falls back to the REST API.
        """
        if counter == "json":
            self.consecutive_json_errors += 1
            consecutive = self.consecutive_json_errors
        else:
            self.consecutive_data_errors += 1
            consecutive = self.consecutive_data_errors
        current_time = time.time()

        # Save the problematic data for debugging
        saved_file = None
        if category == "json_decode":
            saved_file = self.save_error_data(event_type or "unknown", event.data, error, category)
        elif hasattr(event, "data") and event.data:
            saved_file = self.save_error_data(event_type or "unknown", event.data, error, category)

        # For reset events, fall back to REST API since SSE can truncate large payloads
        if category == "json_decode" and event_type == "reset":
            logger.info(
                f"Reset event JSON truncated ({len(event.data)} chars), falling back to REST API"
            )
            self.initialize_state()
            return True  # Skip further error handling since we recovered

        # Only log detailed errors if we haven't exceeded max consecutive errors
        # or if enough time has passed since the last detailed error log
        if (
            consecutive <= self.max_consecutive_errors
            or current_time - self.last_error_time > self.error_cooldown
        ):
            if category == "json_decode":
                error_preview = (
                    event.data[:ERROR_LOG_PREVIEW_LENGTH] + "..."
                    if len(event.data) > ERROR_LOG_PREVIEW_LENGTH
                    else event.data
                )
                log_message = (
                    f"JSON decode error for event '{event_type}': {error}. "
                    f"Data preview: {error_preview}"
                )
            else:
                log_message = f"Data structure error for event '{event_type}': {error}"
            if saved_file:
                log_message += f" Raw data saved to: {saved_file}"
            logger.warning(log_message)
            self.last_error_time = current_time
        elif consecutive == self.max_consecutive_errors + 1:
            label = "JSON decode" if category == "json_decode" else "data structure"
            logger.warning(
                f"Suppressing further {label} error logs for {self.error_cooldown}s to prevent spam"
            )
        return False

    def handle_event(self, event) -> None:
        """Handle different types of SSE events with robust error handling."""
        event_type = getattr(event, "event", None)
        try:
            parsed = self._parse_event(event)
            if parsed is None:
                # Invalid and empty events returned before the processing try,
                # so they do not reset the consecutive error counters.
                if (
                    not event
                    or not hasattr(event, "event")
                    or not hasattr(event, "data")
                    or not event.event
                    or not event.data
                    or event.data.strip() == ""
                ):
                    return
            else:
                event_type, data = parsed
                if event_type == "reset":
                    self._handle_reset(data, event.data)
                elif event_type in ["add", "update"]:
                    self._handle_upsert(event_type, data, event.data)
                elif event_type == "remove":
                    self._handle_remove(data, event.data)
                else:
                    logger.debug(f"Received unknown event type: '{event_type}', skipping")

        except json.JSONDecodeError as e:
            if self._record_error("json", "json_decode", event, event_type, e):
                return

        except AttributeError as e:
            self._record_error("data", "data_structure", event, event_type, e)

        except Exception as e:
            logger.error(f"Unexpected error processing event '{event_type}': {e}")
        else:
            # Reset error counters on successful processing
            if self.consecutive_json_errors > 0:
                logger.info(
                    "JSON processing recovered after "
                    f"{self.consecutive_json_errors} consecutive errors"
                )
                self.consecutive_json_errors = 0
            if self.consecutive_data_errors > 0:
                logger.info(
                    "Data processing recovered after "
                    f"{self.consecutive_data_errors} consecutive errors"
                )
                self.consecutive_data_errors = 0

    def _handle_network_disconnect(self) -> None:
        """Handle network disconnection."""
        logger.warning("Network disconnected - updating display")
        self.led_controller.set_network_status("disconnected")

    def _handle_network_reconnect(self) -> None:
        """Handle network reconnection."""
        logger.info("Network reconnected - restoring display")
        self.led_controller.set_network_status("connected")
        # Reinitialize state to update display
        self.initialize_state()

    def _monitor_and_maintain(self) -> None:
        """Monitor system health and manage display during quiet hours.

        This method runs in a background thread and handles:
        - Bedtime transitions (entering/exiting quiet hours)
        - Clearing stale vehicle data during quiet hours
        """
        # Track bedtime state to detect transitions
        last_display_state = self.led_controller.is_display_on()

        while True:
            try:
                health_status = self.metrics.get_health_status()

                # Check for bedtime transitions (entering or exiting bedtime)
                # This ensures bedtime is enforced even when no events are coming in
                # (e.g., late at night when trains aren't running)
                current_display_state = self.led_controller.is_display_on()
                if current_display_state != last_display_state:
                    # Display state changed - update the display
                    if current_display_state:
                        # Coming out of bedtime - restore last state
                        logger.info("Exiting bedtime - restoring display")
                        self.led_controller.restore()
                    else:
                        # Entering bedtime - clear display
                        logger.info("Entering bedtime - clearing display")
                        self.led_controller.clear_display()
                    last_display_state = current_display_state

                # Check for stale vehicle data during quiet hours (handles "straggler trains")
                # If display is on, in quiet hours, API is healthy, but no vehicle data for 10+ min
                # then clear station LEDs (trains likely stopped running)
                # This prevents end-of-service trains from staying lit until bedtime
                if (
                    is_mbta_quiet_hours()
                    and self.led_controller.is_display_on()
                    and health_status.get("api_healthy", False)
                ):
                    time_since_vehicle_data = self.metrics.get_time_since_last_vehicle_data()
                    # Only clear if we have stale data AND there are still vehicles tracked
                    if (
                        time_since_vehicle_data
                        and time_since_vehicle_data.total_seconds() > STALE_VEHICLE_DATA_SECONDS
                        and health_status.get("active_vehicles", 0) > 0
                    ):  # Still have vehicles
                        # No vehicle data for 10+ minutes during quiet hours
                        # Clear vehicle tracking (sets active_vehicles to 0) and station LEDs
                        # LED health stays True during quiet hours (see metrics.py).
                        logger.info(
                            "No vehicle data for 10+ minutes during quiet hours"
                            " - clearing straggler trains"
                        )
                        self.mode_manager.clear_all_vehicles()  # Clear vehicle tracking
                        self.led_controller.clear_station_leds()  # Clear LEDs but keep color key

                time.sleep(HEALTH_CHECK_INTERVAL_SECONDS)  # Check every 30 seconds
            except Exception as e:
                logger.error(f"Error in _monitor_and_maintain thread: {e}", exc_info=True)
                time.sleep(HEALTH_CHECK_INTERVAL_SECONDS)

    def _apply_settings_change(self) -> bool:
        """Reload settings if the file changed, then update the board.

        Brightness, color, power, and bedtime changes repaint from the
        vehicles already tracked. A route or display-mode change also
        refetches vehicles. A route change returns True so the caller can
        drop the current stream and reconnect with the new route filter.

        Never raises: this runs on the main loop and an escaped exception
        would end the process (and trigger a reboot).
        """
        try:
            new_settings = self.settings_manager.check_and_reload()
            if new_settings is None:
                return False
            old_settings = self.settings
            self.mode_manager.update_settings(new_settings)
            self.settings = new_settings
            route_changed = new_settings.get("route") != old_settings.get("route")
            mode_changed = new_settings.get("display_mode") != old_settings.get("display_mode")
            if route_changed:
                self.line = new_settings["route"]
                logger.info("Route changed to %s; stream will reconnect", self.line)
            if route_changed or mode_changed:
                self.initialize_state()
            return route_changed
        except Exception as e:
            logger.error(f"Error applying settings change: {e}")
            return False

    def _on_settings_signal(self, signum, frame) -> None:
        """SIGUSR1 handler: the web interface just saved settings.

        If we are blocked reading the stream, unwind out of it so the run loop
        can refresh the board and reconnect. The flag is one-shot so a second
        signal can never raise from inside the recovery code; outside the
        stream read we just remember to apply the change at the top of the loop.
        """
        if self._streaming:
            self._streaming = False
            raise _SettingsChanged()
        self._reload_pending = True

    def _current_settings_mtime(self):
        try:
            return os.path.getmtime(self.settings_manager.env_file)
        except OSError:
            return None

    def _request_settings_reload(self) -> None:
        """Apply a save now, including while the stream read is blocked.

        The web app cannot signal this process after the privilege split.
        The stream can signal itself, which uses the same interrupt path
        the website used when it was allowed to send SIGUSR1.
        """
        self._reload_pending = True
        if RELOAD_SIGNAL is not None:
            try:
                os.kill(os.getpid(), RELOAD_SIGNAL)
                return
            except OSError:
                logger.debug("Could not interrupt the stream for a settings save")
        session = self._session
        if session is not None:
            try:
                session.close()
            except Exception:
                logger.debug("Could not close the stream session after a settings save")

    def _watch_settings_file(self) -> None:
        """Notice a settings save as soon as the file is written.

        The web app runs unprivileged and cannot signal this root process.
        A change to `.env` asks this process to apply the save immediately.
        """
        for _change in watch_settings_file(self.settings_manager.env_file):
            self._settings_mtime = self._current_settings_mtime()
            self._request_settings_reload()

    def _watchdog_loop(self) -> None:
        """Pet the systemd watchdog, and clear the reboot count after a stable run."""
        started = time.monotonic()
        cleared = False
        while True:
            watchdog()
            if not cleared and time.monotonic() - started >= 120:
                reset_reboot_count()
                cleared = True
            time.sleep(10)

    def run(self) -> None:
        """Run the MBTA stream and display updates."""
        # Settings-changed signalling from the web interface (see
        # config/reload_signal.py). signal.signal needs the main thread.
        self._streaming = False
        self._reload_pending = False
        if RELOAD_SIGNAL is not None:
            signal.signal(RELOAD_SIGNAL, self._on_settings_signal)
            write_pid_file()
            atexit.register(remove_pid_file)

        # Initialize display with current state once at startup
        self.initialize_state()
        self._session = None
        self._settings_mtime = self._current_settings_mtime()
        threading.Thread(target=self._watch_settings_file, daemon=True).start()
        threading.Thread(target=self._watchdog_loop, daemon=True).start()

        health_thread = threading.Thread(target=self._monitor_and_maintain, daemon=True)
        health_thread.start()

        while True:
            messages = None
            session = None
            try:
                # A settings save arrived while we were not reading the stream.
                if self._reload_pending:
                    self._reload_pending = False
                    self._apply_settings_change()

                # Check network status
                if not self.network_monitor.is_connected():
                    logger.warning("Network not connected - waiting for reconnection")
                    self.led_controller.set_network_status("disconnected")
                    time.sleep(NETWORK_DISCONNECTION_WAIT_SECONDS)
                    continue

                url = "https://api-v3.mbta.com/vehicles"
                headers = (
                    {"Accept": "text/event-stream", "x-api-key": self.settings["mbta_api_key"]}
                    if self.settings.get("mbta_api_key")
                    else {"Accept": "text/event-stream"}
                )
                params = {"filter[route]": self.line, "include": "trip,stop"}

                logger.info(f"\nStarting MBTA {self.line} line vehicle stream...")
                logger.info("Waiting for events (press Ctrl+C to stop)...")

                # Start SSE client with a properly configured session
                # Using a session with chunk_size helps ensure proper buffering of large events
                # (reset events can be 30KB+ and were getting truncated)
                session = requests.Session()
                self._session = session
                # Use larger chunk size to better handle large reset events
                messages = sseclient.SSEClient(
                    url,
                    session=session,
                    headers=headers,
                    params=params,
                    chunk_size=SSE_CHUNK_SIZE,  # 64KB chunks to handle large reset events
                )

                # From here until the loop ends, a settings signal interrupts
                # the blocking read (see _on_settings_signal). Catch up on any
                # that arrived while we were connecting.
                self._streaming = True
                if self._reload_pending:
                    self._streaming = False
                    raise _SettingsChanged()

                # The SSE client's event loop blocks while waiting for MBTA events.
                # It exits when the user stops the stream or a network error occurs.
                for event in messages:
                    # Record that we received an event from the SSE stream
                    # This keeps connection health tracking updated even if events are empty/unknown
                    # sseclient does not expose keep-alive comment lines (": keep-alive"),
                    # but receiving any event from the iterator means the connection is alive
                    self.metrics.record_stream_activity()

                    # Check for settings changes (fallback: normally the web
                    # interface signals us, see _on_settings_signal). A route
                    # change has to reconnect so filter[route] follows self.line.
                    if self._apply_settings_change():
                        break

                    self.handle_event(event)

            except _SettingsChanged:
                # Settings were saved: refresh the board from the API now,
                # then loop around to resume streaming.
                logger.info("Settings changed - refreshing board and restarting stream")
                self._apply_settings_change()
                continue

            except KeyboardInterrupt:
                logger.info("\nStream stopped by user")
                break

            except requests.exceptions.RequestException as e:
                if self._reload_pending:
                    continue
                logger.error(f"Network error in stream: {e}")
                self.led_controller.set_network_status("reconnecting")
                time.sleep(STREAM_ERROR_RETRY_WAIT_SECONDS)
                continue

            except Exception as e:
                if self._reload_pending:
                    continue
                logger.error(f"Error in stream: {e}", exc_info=True)
                time.sleep(STREAM_ERROR_RETRY_WAIT_SECONDS)
                continue

            finally:
                self._streaming = False
                self._session = None
                # Clean up streaming resources
                if messages:
                    del messages
                if session:
                    session.close()
                # The watcher closed the session so this read would end.
                # Apply the save here, then reconnect if the route changed.
                if self._reload_pending:
                    self._reload_pending = False
                    self._apply_settings_change()

        # Clean up
        self.network_monitor.cleanup()
        self.mode_manager.cleanup()
        if hasattr(self, "metrics"):
            self.metrics.cleanup()


if __name__ == "__main__":
    stream = MBTAStream()
    stream.run()
