#!/usr/bin/env python3
"""Poll the public MTA gtfs-7 feed and drive the Flushing-line LED board."""
import sys
import os

# Add project root to Python path to ensure local modules are found first
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import json
import requests
import time
import threading
from typing import Dict, Any
from datetime import datetime
import logging
from logging.handlers import RotatingFileHandler

from google.transit import gtfs_realtime_pb2

from display.controller.led_controller import LEDController
from display.mode_manager import ModeManager
from config.settings import SettingsManager
from config.station_led_maps import station_led_maps
from config.station_id_maps import station_id_maps
from config.validation import validate_vehicle_data
from config.constants import (
    MAX_CONSECUTIVE_ERRORS,
    ERROR_LOG_COOLDOWN_SECONDS,
    ERROR_FILE_MAX_AGE_DAYS,
    ERROR_DATA_PREVIEW_LENGTH,
    COLOR_KEY_LED_COUNT,
    HEALTH_CHECK_INTERVAL_SECONDS,
    NETWORK_DISCONNECTION_WAIT_SECONDS,
    STREAM_ERROR_RETRY_WAIT_SECONDS,
    LOG_FILE_MAX_BYTES,
    LOG_FILE_BACKUP_COUNT,
)
from monitoring.network_monitor import NetworkMonitor
from monitoring.metrics import SystemMetrics
from display.modes.vehicle_mode import VehicleMode
from display.modes.rainbow_mode import RainbowMode
from main.mta_feed import (
    MTA_GTFS7_FEED_URL,
    MTA_POLL_INTERVAL_SECONDS,
    extract_vehicles_from_feed,
)

# Configure logging
os.makedirs('logs', exist_ok=True)
logging.basicConfig(
    level=logging.WARNING,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        RotatingFileHandler(
            'logs/mta_display.log',
            maxBytes=LOG_FILE_MAX_BYTES,
            backupCount=LOG_FILE_BACKUP_COUNT,
            encoding='utf-8'
        )
    ]
)
logger = logging.getLogger(__name__)

logging.getLogger('urllib3').setLevel(logging.ERROR)
logging.getLogger('requests').setLevel(logging.ERROR)


class MTAStream:
    """Polls the MTA GTFS-Realtime 7-line feed and coordinates the LED display."""

    def __init__(self, line: str = None):
        """Initialize the MTA stream handler.

        Args:
            line: Route key for station maps (default from settings, expected '7')
        """
        self.consecutive_data_errors = 0
        self.max_consecutive_errors = MAX_CONSECUTIVE_ERRORS
        self.last_error_time = 0
        self.error_cooldown = ERROR_LOG_COOLDOWN_SECONDS

        self.save_error_data_enabled = False
        self.error_data_dir = 'logs/error_data'

        self.settings_manager = SettingsManager()
        self.settings = self.settings_manager.load_settings()

        self.save_error_data_enabled = self.settings.get('save_error_data', False)
        if self.save_error_data_enabled:
            os.makedirs(self.error_data_dir, exist_ok=True)
            self.cleanup_old_error_files()
            logger.info("Error data saving enabled - problematic API data will be saved to logs/error_data/")

        self.line = line or self.settings['route']

        self.outbound_map, self.inbound_map = station_led_maps[self.line]()
        self.station_maps = {
            'outbound': self.outbound_map,
            'inbound': self.inbound_map
        }
        self.station_id_map = station_id_maps[self.line]()

        self.train_leds = max(
            max(self.outbound_map.values() if self.outbound_map else [0]),
            max(self.inbound_map.values() if self.inbound_map else [0])
        )

        self.metrics = SystemMetrics(is_writer=True)

        color_key_count = COLOR_KEY_LED_COUNT
        train_led_count = self.train_leds + 1  # +1 because LED positions are 0-indexed

        self.led_controller = LEDController(
            led_count=train_led_count,
            color_key_count=color_key_count,
            brightness=self.settings['brightness'],
            power_state=self.settings['power_switch'],
            bedtime_start=self.settings['bedtime_start'],
            bedtime_end=self.settings['bedtime_end'],
            metrics=self.metrics
        )

        self.mode_manager = ModeManager(
            self.led_controller,
            self.station_maps,
            self.station_id_map,
            self.settings,
            self.metrics
        )

        self.register_modes()
        self.mode_manager.switch_mode(self.settings['display_mode'])

        self.network_monitor = NetworkMonitor(
            on_disconnect=self._handle_network_disconnect,
            on_reconnect=self._handle_network_reconnect,
            max_retries=5,
            check_interval=30
        )

        # Last successful poll snapshot: vehicle_id → vehicle dict
        self._known_feed_vehicles: Dict[str, Dict[str, Any]] = {}

    def register_modes(self) -> None:
        """Register display modes available on the Flushing board."""
        self.mode_manager.register_mode('vehicles', VehicleMode)
        self.mode_manager.register_mode('rainbow', RainbowMode)

    def save_error_data(self, event_type: str, raw_data: str, error: Exception, error_category: str) -> str:
        """Save problematic data to a file for debugging."""
        if not self.save_error_data_enabled:
            return None

        try:
            if raw_data is None:
                raw_data = "None"
            elif not isinstance(raw_data, str):
                raw_data = str(raw_data)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
            file_extension = ".bin" if error_category == "protobuf_decode" else ".txt"
            filename = f"{error_category}_{event_type}_{timestamp}{file_extension}"
            filepath = os.path.join(self.error_data_dir, filename)

            try:
                data_preview = raw_data[:ERROR_DATA_PREVIEW_LENGTH] + "..." if len(raw_data) > ERROR_DATA_PREVIEW_LENGTH else raw_data
                data_preview = data_preview.encode('utf-8', errors='replace').decode('utf-8')
            except Exception:
                data_preview = "[Data preview unavailable - contains problematic characters]"

            error_metadata = {
                "timestamp": datetime.now().isoformat(),
                "event_type": event_type,
                "error_category": error_category,
                "error_type": type(error).__name__,
                "error_message": str(error),
                "data_length": len(raw_data),
                "data_preview": data_preview,
                "data_type": type(raw_data).__name__
            }

            with open(filepath, 'w', encoding='utf-8', errors='replace') as f:
                f.write("=== ERROR METADATA ===\n")
                f.write(json.dumps(error_metadata, indent=2, ensure_ascii=False))
                f.write("\n\n=== RAW DATA ===\n")
                f.write(raw_data)

            return filepath
        except Exception as save_error:
            logger.error(f"Failed to save error data: {save_error}")
            return None

    def cleanup_old_error_files(self, max_age_days: int = ERROR_FILE_MAX_AGE_DAYS) -> None:
        """Clean up error data files older than specified days."""
        try:
            import glob
            cutoff_time = time.time() - (max_age_days * 24 * 60 * 60)

            cleaned_count = 0
            for pattern in ["*.json", "*.txt", "*.bin"]:
                full_pattern = os.path.join(self.error_data_dir, pattern)
                for filepath in glob.glob(full_pattern):
                    try:
                        if os.path.getmtime(filepath) < cutoff_time:
                            os.remove(filepath)
                            cleaned_count += 1
                    except OSError:
                        continue

            if cleaned_count > 0:
                logger.info(f"Cleaned up {cleaned_count} old error data files")

        except Exception as cleanup_error:
            logger.warning(f"Error during error file cleanup: {cleanup_error}")

    def _apply_vehicle_snapshot(self, vehicles: Dict[str, Dict[str, Any]]) -> None:
        """Diff feed snapshot against previous poll and update the display."""
        previous_ids = set(self._known_feed_vehicles.keys())
        current_ids = set(vehicles.keys())

        for vehicle_id in previous_ids - current_ids:
            old = self._known_feed_vehicles[vehicle_id]
            try:
                self.mode_manager.remove_vehicle(validate_vehicle_data(old))
            except Exception as e:
                logger.debug(f"Error removing vehicle {vehicle_id}: {e}")

        for vehicle_id, vehicle in vehicles.items():
            try:
                validated = validate_vehicle_data(vehicle)
                self.mode_manager.process_vehicle(validated)
            except ValueError as e:
                logger.debug(f"Skipping invalid vehicle {vehicle_id}: {e}")
            except Exception as e:
                logger.warning(f"Error processing vehicle {vehicle_id}: {e}")

        self._known_feed_vehicles = vehicles

    def fetch_and_apply(self) -> bool:
        """Fetch the gtfs-7 feed, decode vehicles, and update the display.

        Returns:
            True if the poll succeeded, False otherwise.
        """
        try:
            start_time = time.time()
            response = requests.get(MTA_GTFS7_FEED_URL, timeout=30)
            response.raise_for_status()
            api_latency = (time.time() - start_time) * 1000
            self.metrics.record_api_latency(api_latency)
            self.metrics.record_stream_activity()

            feed = gtfs_realtime_pb2.FeedMessage()
            feed.ParseFromString(response.content)

            vehicles = extract_vehicles_from_feed(feed)
            logger.info(f"MTA feed poll: {len(vehicles)} vehicles on route 7/7X")
            self._apply_vehicle_snapshot(vehicles)

            self.consecutive_data_errors = 0
            return True

        except requests.exceptions.RequestException as e:
            logger.error(f"Network error fetching MTA feed: {e}")
            return False
        except Exception as e:
            self.consecutive_data_errors += 1
            current_time = time.time()
            if (self.consecutive_data_errors <= self.max_consecutive_errors or
                    current_time - self.last_error_time > self.error_cooldown):
                logger.warning(f"Error decoding MTA feed: {e}")
                self.last_error_time = current_time
                self.save_error_data('poll', str(e), e, 'protobuf_decode')
            return False

    def _handle_network_disconnect(self) -> None:
        """Handle network disconnection."""
        logger.warning("Network disconnected - updating display")
        self.led_controller.set_network_status('disconnected')

    def _handle_network_reconnect(self) -> None:
        """Handle network reconnection."""
        logger.info("Network reconnected - restoring display")
        self.led_controller.set_network_status('connected')
        self.fetch_and_apply()

    def _monitor_and_maintain(self) -> None:
        """Enforce bedtime transitions when no poll events are arriving."""
        last_display_state = self.led_controller.is_display_on()

        while True:
            try:
                current_display_state = self.led_controller.is_display_on()
                if current_display_state != last_display_state:
                    if current_display_state:
                        logger.info("Exiting bedtime - restoring display")
                        self.led_controller.update_display(
                            self.led_controller._last_colors,
                            self.led_controller._last_color_key
                        )
                    else:
                        logger.info("Entering bedtime - clearing display")
                        self.led_controller.clear_display()
                    last_display_state = current_display_state

                time.sleep(HEALTH_CHECK_INTERVAL_SECONDS)
            except Exception as e:
                logger.error(f"Error in _monitor_and_maintain thread: {e}")
                time.sleep(HEALTH_CHECK_INTERVAL_SECONDS)

    def run(self) -> None:
        """Poll the MTA feed and update the display until interrupted."""
        self.fetch_and_apply()

        health_thread = threading.Thread(target=self._monitor_and_maintain, daemon=True)
        health_thread.start()

        logger.info(f"Starting MTA {self.line} line vehicle poller "
                    f"(every {MTA_POLL_INTERVAL_SECONDS}s)...")

        while True:
            try:
                if not self.network_monitor.is_connected():
                    logger.warning("Network not connected - waiting for reconnection")
                    self.led_controller.set_network_status('disconnected')
                    time.sleep(NETWORK_DISCONNECTION_WAIT_SECONDS)
                    continue

                new_settings = self.settings_manager.check_and_reload()
                if new_settings is not None:
                    self.mode_manager.update_settings(new_settings)
                    self.settings = new_settings

                ok = self.fetch_and_apply()
                if not ok:
                    self.led_controller.set_network_status('reconnecting')
                    time.sleep(STREAM_ERROR_RETRY_WAIT_SECONDS)
                    continue

                self.led_controller.set_network_status('connected')
                time.sleep(MTA_POLL_INTERVAL_SECONDS)

            except KeyboardInterrupt:
                logger.info("\nPoller stopped by user")
                break
            except Exception as e:
                logger.error(f"Error in poll loop: {e}")
                time.sleep(STREAM_ERROR_RETRY_WAIT_SECONDS)

        self.network_monitor.cleanup()
        self.mode_manager.cleanup()
        if hasattr(self, 'metrics'):
            self.metrics.cleanup()


if __name__ == "__main__":
    stream = MTAStream()
    stream.run()
