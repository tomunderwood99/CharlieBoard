from abc import ABC, abstractmethod
from typing import Dict, Any, List, Tuple, Optional
from config.constants import LED_OFF

class DisplayModeBase(ABC):
    """Base class for all display modes.
    
    This class defines the interface that all display modes must implement.
    Each mode is responsible for processing vehicle data and determining LED colors.
    """
    
    def __init__(self, led_count: int, station_maps: Dict, station_id_map: Dict, settings: Dict):
        """Initialize the display mode.
        
        Args:
            led_count: Number of LEDs in the strip (excluding color key LEDs)
            station_maps: Dictionary containing inbound and outbound station to LED mappings
            station_id_map: Dictionary mapping station IDs to station names
            settings: Dictionary containing display settings (colors, etc.)
        """
        self.led_count = led_count
        self.outbound_map = station_maps.get('outbound', {})
        self.inbound_map = station_maps.get('inbound', {})
        self.station_id_map = station_id_map
        self.settings = settings
        self.led_colors = [LED_OFF] * led_count  # Initialize all LEDs to off
        # vehicle id -> LED index, or None when the last update had no resolvable stop
        self.vehicle_positions = {}
        # vehicle id -> last payload, so a shared LED can be repainted after one train leaves
        self.tracked_vehicles = {}
        # LED index -> vehicle ids at that index, last entry is the one currently shown
        self._occupants = {}
    
    # Animated modes set this to a number of seconds between frames. The
    # ModeManager then calls tick() on that cadence, independent of vehicle
    # updates. None (the default) means the mode only changes on vehicle data.
    frame_interval: Optional[float] = None
    
    def tick(self) -> None:
        """Advance time-based animation by one frame.
        
        Called periodically by the ModeManager when frame_interval is set.
        Implementations should update self.led_colors; the manager pushes
        the result to the LEDs.
        """
        pass
    
    def process_vehicle(self, vehicle_data: Dict[str, Any]) -> None:
        """Process a vehicle update and update LED colors accordingly.
        
        This method handles the common vehicle position tracking and delegates
        the specific color determination to set_vehicle_led_color().
        
        Args:
            vehicle_data: Dictionary containing vehicle data from MBTA API
        """
        vehicle_id = vehicle_data.get('id')
        led_position = self.get_vehicle_led_position(vehicle_data)
        old_position = self.vehicle_positions.get(vehicle_id) if vehicle_id is not None else None

        if vehicle_id is not None:
            self.tracked_vehicles[vehicle_id] = vehicle_data
            # None means this update had no resolvable stop. Leaving the old
            # index stored made the next update treat a dark LED as still occupied.
            self.vehicle_positions[vehicle_id] = led_position

        if vehicle_id is not None and old_position is not None and old_position != led_position:
            self._release_led(vehicle_id, old_position)

        if led_position is None:
            return

        if vehicle_id is not None:
            self._claim_led(vehicle_id, led_position)
        color = self.set_vehicle_led_color(vehicle_data, led_position)
        if color is not None:
            self.led_colors[led_position] = color
    
    @abstractmethod
    def set_vehicle_led_color(self, vehicle_data: Dict[str, Any], led_position: int) -> Optional[Tuple[int, int, int]]:
        """Determine the LED color for a vehicle at the given position.
        
        This method should be implemented by each mode to determine the specific
        color logic for that mode.
        
        Args:
            vehicle_data: Dictionary containing vehicle data from MBTA API
            led_position: The LED position to set
            
        Returns:
            RGB color tuple or None if the LED should not be updated
        """
        pass
    
    @abstractmethod
    def get_color_key(self) -> List[Tuple[int, int, int]]:
        """Return the colors for the mode's color key LEDs.
        
        Returns:
            List of RGB tuples for the color key LEDs
        """
        pass
    
    def _claim_led(self, vehicle_id: str, position: int) -> None:
        """Record that this vehicle is showing at ``position``.

        The last claimant is the color on the LED. Re-claiming moves the
        vehicle to the end so a status change wins over an older train.
        """
        occupants = self._occupants.setdefault(position, [])
        if vehicle_id in occupants:
            occupants.remove(vehicle_id)
        occupants.append(vehicle_id)

    def _release_led(self, vehicle_id: str, position: int) -> None:
        """Drop this vehicle from ``position`` and repaint whoever remains.

        Turning the LED off unconditionally used to darken a second train
        that was still stopped at the same station.
        """
        occupants = self._occupants.get(position)
        if occupants and vehicle_id in occupants:
            occupants.remove(vehicle_id)
        if not occupants:
            self._occupants.pop(position, None)
            if 0 <= position < len(self.led_colors):
                self.led_colors[position] = LED_OFF
            return
        shown_id = occupants[-1]
        shown = self.tracked_vehicles.get(shown_id)
        if shown is None:
            self.led_colors[position] = LED_OFF
            return
        color = self.set_vehicle_led_color(shown, position)
        self.led_colors[position] = color if color is not None else LED_OFF

    def get_vehicle_led_position(self, vehicle_data: Dict[str, Any]) -> Optional[int]:
        """Get the LED position for a vehicle based on its stop data.
        
        Args:
            vehicle_data: Dictionary containing vehicle data
            
        Returns:
            LED position index if valid stop found, None otherwise
        """
        attrs = vehicle_data['attributes']
        stop_data = vehicle_data.get('relationships', {}).get('stop', {}).get('data')
        
        if stop_data:
            stop_id = stop_data['id']
            station_name = self.station_id_map.get(stop_id)
            direction = int(attrs.get('direction_id', 0))
            
            if station_name:
                return (self.outbound_map if direction == 0 else self.inbound_map).get(station_name)
        return None
    
    def clear_vehicle(self, vehicle_data: Dict[str, Any]) -> None:
        """Clear the LED for a vehicle's previous position.
        
        Args:
            vehicle_data: Dictionary containing vehicle data
        """
        vehicle_id = vehicle_data.get('id')
        if vehicle_id is None or vehicle_id not in self.vehicle_positions:
            return
        position = self.vehicle_positions.pop(vehicle_id)
        self.tracked_vehicles.pop(vehicle_id, None)
        if position is not None:
            self._release_led(vehicle_id, position)
    
    def get_led_colors(self) -> List[Tuple[int, int, int]]:
        """Get the current LED colors for the strip.
        
        Returns:
            List of RGB tuples for each LED
        """
        return self.led_colors
    
    def clear_display(self) -> None:
        """Clear all LEDs in the display and reset vehicle positions."""
        self.led_colors = [LED_OFF] * self.led_count
        self.vehicle_positions = {}
        self.tracked_vehicles = {}
        self._occupants = {}
    
    def update_settings(self, new_settings: Dict[str, Any]) -> None:
        """Update the mode's settings.
        
        This method can be overridden by subclasses that need to update
        additional instance variables when settings change.
        
        Args:
            new_settings: Dictionary containing new settings
        """
        self.settings = new_settings 