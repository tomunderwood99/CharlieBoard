"""In-memory stand-in for a NeoPixel strip."""


class FakePixels:
    """Records fill, item assignment, show, and brightness.

    Negative indexes work the same way as NeoPixel, which the color key uses.
    """

    def __init__(self, count, brightness=1.0):
        self.n = count
        self._leds = [(0, 0, 0)] * count
        self.brightness = brightness
        self.show_count = 0

    def __setitem__(self, index, color):
        self._leds[index] = tuple(color)

    def __getitem__(self, index):
        return self._leds[index]

    def fill(self, color):
        self._leds = [tuple(color)] * self.n

    def show(self):
        self.show_count += 1
