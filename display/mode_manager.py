from typing import Dict, Type, Optional
from .modes.base_mode import DisplayModeBase
from .controller.led_controller import LEDController
from .speed_estimator import SpeedEstimator
from config.validation import DEFAULT_SETTINGS
import time
import signal
import functools
import logging

logger = logging.getLogger(__name__)


def _guarded(method):
    """Mark the manager busy while mutating mode/LED state.

    The animation timer fires as a signal handler on the main thread, so it can
    interrupt these methods mid-way. While busy, the handler skips its frame
    instead of re-entering the LED code.
    """
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        self._busy += 1
        try:
            return method(self, *args, **kwargs)
        finally:
            self._busy -= 1
    return wrapper


class ModeManager:
    """Manages display modes and handles switching between them."""
    
    def __init__(self, led_controller: LEDController, station_maps: Dict, station_id_map: Dict, settings: Dict, metrics=None):
        """Initialize the mode manager.
        
        Args:
            led_controller: LED controller instance
            station_maps: Dictionary containing station mappings
            station_id_map: Dictionary mapping station IDs to station names
            settings: Dictionary containing display settings
            metrics: Optional SystemMetrics instance for performance tracking
        """
        self.led_controller = led_controller
        self.station_maps = station_maps
        self.station_id_map = station_id_map
        self.settings = settings
        self.metrics = metrics
        self.available_modes: Dict[str, Type[DisplayModeBase]] = {}
        self.current_mode: Optional[DisplayModeBase] = None
        self.current_mode_name: Optional[str] = None
        # Track all known vehicles for mode switching
        self.known_vehicles: Dict[str, Dict] = {}
        # Survives mode switches so speed history stays warm
        self.speed_estimator = SpeedEstimator()
        # Re-entrancy guard for the animation timer (see _guarded)
        self._busy = 0
        self._timer_running = False
        self._timer_supported = hasattr(signal, 'SIGALRM') and hasattr(signal, 'setitimer')
        if self._timer_supported:
            try:
                signal.signal(signal.SIGALRM, self._on_animation_timer)
            except ValueError:
                # Not on the main thread: signals unavailable, animation disabled
                self._timer_supported = False
                logger.warning("Animation timer unavailable (not on main thread)")
    
    def register_mode(self, name: str, mode_class: Type[DisplayModeBase]) -> None:
        """Register a new display mode.
        
        Args:
            name: Name of the mode
            mode_class: Class implementing DisplayModeBase
        """
        self.available_modes[name] = mode_class

    def _enrich_display_speed(self, vehicle_data: Dict) -> None:
        """Attach attributes._display_speed_mph from API and/or GPS estimate."""
        attrs = vehicle_data.get('attributes')
        if attrs is None:
            vehicle_data['attributes'] = {}
            attrs = vehicle_data['attributes']
        route = self.settings.get('route', 'Red')
        attrs['_display_speed_mph'] = self.speed_estimator.resolve(vehicle_data, route)
    
    @_guarded
    def switch_mode(self, mode_name: str) -> bool:
        """Switch to a different display mode.
        
        Args:
            mode_name: Name of the mode to switch to
            
        Returns:
            bool: True if switch successful, False otherwise
        """
        if mode_name not in self.available_modes:
            return False
        
        # Clear current mode if it exists
        if self.current_mode:
            self.current_mode.clear_display()
        
        # Initialize new mode
        mode_class = self.available_modes[mode_name]
        self.current_mode = mode_class(
            self.led_controller.led_count,
            self.station_maps,
            self.station_id_map,
            self.settings
        )
        self.current_mode_name = mode_name
        self._sync_animation_timer()
        
        # Reprocess all known vehicles in new mode
        for vehicle_data in self.known_vehicles.values():
            self.current_mode.process_vehicle(vehicle_data)
        
        # Update display with reprocessed vehicles
        self.update_display()
        
        return True
    
    @_guarded
    def process_vehicle(self, vehicle_data: Dict) -> None:
        """Process vehicle data with current mode.
        
        Args:
            vehicle_data: Dictionary containing vehicle data
        """
        if self.current_mode:
            # Enrich speed for SpeedMode (runs for all modes so history stays warm)
            self._enrich_display_speed(vehicle_data)

            # Update known vehicles
            vehicle_id = vehicle_data.get('id')
            if vehicle_id:
                self.known_vehicles[vehicle_id] = vehicle_data
                
                # Record vehicle update for health monitoring
                if self.metrics:
                    vehicle_status = vehicle_data.get('attributes', {}).get('current_status', 'unknown')
                    self.metrics.record_vehicle_update(vehicle_id, vehicle_status)
                    self.metrics.update_active_vehicles(len(self.known_vehicles))
            
            self.current_mode.process_vehicle(vehicle_data)
            self.update_display()
    
    def _sync_animation_timer(self) -> None:
        """Start or stop the interval timer to match the current mode.

        The timer delivers SIGALRM to the main thread, which interrupts the
        blocking stream read, runs one animation frame, and resumes. No extra
        threads are needed.
        """
        if not self._timer_supported:
            return
        interval = getattr(self.current_mode, 'frame_interval', None) if self.current_mode else None
        if interval:
            signal.setitimer(signal.ITIMER_REAL, interval, interval)
            self._timer_running = True
        elif self._timer_running:
            signal.setitimer(signal.ITIMER_REAL, 0)
            self._timer_running = False

    def _on_animation_timer(self, signum, frame) -> None:
        """SIGALRM handler: render one frame of a time-based mode."""
        if self._busy or not self.current_mode:
            return  # Interrupted a state change; skip this frame
        self._busy += 1
        try:
            mode = self.current_mode
            # While off (bedtime/power) or showing network status there is
            # nothing to animate; skip so we don't hammer the LEDs.
            if (self.led_controller.is_display_on() and
                    getattr(self.led_controller, '_network_status', 'connected') == 'connected'):
                mode.tick()
                self.led_controller.update_display(mode.get_led_colors(), mode.get_color_key())
        except Exception as e:
            logger.error(f"Error in animation frame: {e}")
        finally:
            self._busy -= 1

    def update_display(self) -> None:
        """Update the LED display with current mode's colors."""
        if self.current_mode:
            start_time = time.time()
            colors = self.current_mode.get_led_colors()
            color_key = self.current_mode.get_color_key()
            self.led_controller.update_display(colors, color_key)
            
            # Record LED update time for health monitoring
            if self.metrics:
                update_time = (time.time() - start_time) * 1000  # Convert to milliseconds
                self.metrics.record_update_time(update_time)
    
    @_guarded
    def update_settings(self, new_settings: Dict) -> None:
        """Update settings and reinitialize current mode if needed.
        
        Args:
            new_settings: Dictionary containing new settings
        """
        old_mode = self.settings.get('display_mode')
        self.settings = new_settings
        
        # Update power state
        power_state = new_settings.get('power_switch', 'off')
        self.led_controller.set_power(power_state)
        
        # Always update bedtime with current settings (using defaults if not provided)
        bedtime_start = new_settings.get('bedtime_start', DEFAULT_SETTINGS['bedtime_start'])
        bedtime_end = new_settings.get('bedtime_end', DEFAULT_SETTINGS['bedtime_end'])
        self.led_controller.update_bedtime(bedtime_start, bedtime_end)
        
        # If display mode changed, switch to new mode
        new_mode = new_settings.get('display_mode')
        if new_mode != old_mode:
            self.switch_mode(new_mode)
        else:
            # If mode didn't change, update the current mode's settings
            if self.current_mode and hasattr(self.current_mode, 'update_settings'):
                self.current_mode.update_settings(new_settings)
                # Reprocess all known vehicles with the new color settings
                # This ensures existing vehicles get the new colors immediately
                # Skip reprocessing for rainbow mode since it doesn't use vehicle colors
                if self.current_mode_name != 'rainbow':
                    for vehicle_data in self.known_vehicles.values():
                        self.current_mode.process_vehicle(vehicle_data)
                # Force a display update to show the new colors
                self.update_display()
        
        # Update brightness
        brightness = new_settings.get('brightness', DEFAULT_SETTINGS['brightness'])
        self.led_controller.set_brightness(brightness)
    
    @_guarded
    def remove_vehicle(self, vehicle_data: Dict) -> None:
        """Remove a vehicle from tracking and display.
        
        Args:
            vehicle_data: Dictionary containing vehicle data
        """
        if self.current_mode:
            vehicle_id = vehicle_data.get('id')
            if vehicle_id and vehicle_id in self.known_vehicles:
                del self.known_vehicles[vehicle_id]
                self.speed_estimator.forget(vehicle_id)
                self.current_mode.clear_vehicle(vehicle_data)
                
                # Update active vehicle count for health monitoring
                if self.metrics:
                    self.metrics.update_active_vehicles(len(self.known_vehicles))
                
                self.update_display()
    
    @_guarded
    def clear_all_vehicles(self) -> None:
        """Clear all tracked vehicles and reset display (used for straggler trains during quiet hours).
        
        This clears the internal vehicle tracking and updates metrics to show 0 active vehicles.
        The caller is responsible for updating the physical LED display as needed.
        """
        if self.current_mode:
            # Clear each vehicle from the mode's internal tracking
            for vehicle_data in list(self.known_vehicles.values()):
                self.current_mode.clear_vehicle(vehicle_data)
            
            # Clear the known vehicles dictionary
            self.known_vehicles.clear()
            self.speed_estimator.clear()
            
            # Update metrics to show 0 active vehicles
            if self.metrics:
                self.metrics.update_active_vehicles(0)
    
    @_guarded
    def cleanup(self) -> None:
        """Clean up resources before shutting down."""
        if self._timer_supported and self._timer_running:
            signal.setitimer(signal.ITIMER_REAL, 0)
            self._timer_running = False
        # Clear all known vehicles
        if self.current_mode:
            for vehicle_data in list(self.known_vehicles.values()):
                self.current_mode.clear_vehicle(vehicle_data)
            self.current_mode.clear_display()
        self.led_controller.cleanup()
        self.known_vehicles.clear()
        self.speed_estimator.clear()
 