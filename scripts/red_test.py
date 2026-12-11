#!/usr/bin/env python3
"""
Simple script to turn all LEDs attached to GPIO pin 18 (board.D18) to red.
This script can be run independently to test LED functionality.
"""

import time

import board
import neopixel


def set_leds_to_red():
    """Turn all LEDs on GPIO pin 18 to red color."""

    # Configuration
    LED_PIN = board.D18  # GPIO pin 18
    LED_COUNT = 47  # Adjust this to match your actual LED count

    # Strip length is the highest station index plus one, plus the 3 color-key LEDs.
    # Red: 47
    # Blue: 27
    # Orange: 43
    # Green-B: 49
    # Green-C: 41
    # Green-D: 53
    # Green-E: 53

    BRIGHTNESS = 1.0  # Full brightness

    try:
        # Initialize the LED strip
        print(f"Initializing {LED_COUNT} LEDs on GPIO pin 18...")
        pixels = neopixel.NeoPixel(
            LED_PIN, LED_COUNT, brightness=BRIGHTNESS, auto_write=False, pixel_order=neopixel.GRB
        )

        # Set all LEDs to red
        print("Setting all LEDs to red...")
        red_color = (255, 0, 0)  # Red in RGB format
        pixels.fill(red_color)
        pixels.show()

        print(f"Successfully set {LED_COUNT} LEDs to red!")
        print("Press Ctrl+C to exit...")

        # Keep the LEDs on until interrupted
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        print("\nTurning off all LEDs...")
        pixels.fill((0, 0, 0))  # Turn off all LEDs
        pixels.show()
        print("All LEDs turned off. Goodbye!")

    except Exception as e:
        print(f"Error: {e}")
        print("Make sure you have the required libraries installed:")
        print("pip install adafruit-circuitpython-neopixel")


if __name__ == "__main__":
    set_leds_to_red()
