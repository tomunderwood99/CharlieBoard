# Hardware Introduction

CharlieBoard is a Raspberry Pi Zero 2W driving WS2812B LEDs, one pixel per station, with three extra LEDs at the end of the strip as a color legend. Two physical builds run the same software. This page is the overview: what each build is, why the wiring looks the way it does, and where to go next.

Parts, quantities, and prices are in the [Bill of Materials](bill_of_materials.md). Soldering and mounting steps are in the [Hardware Assembly Guide](hardware_assembly_guide.md).

## The two builds

Both builds use the same Pi, the same 5 V supply, and the same data pin. The difference is where the pixels sit.

**LED strip.** A WS2812B strip is the cheaper build, about $50 in parts, and it is the easier one to assemble. You mount the pixels yourself, so the result is a diagram you lay out, rather than a geographic map. Counts below include the three legend LEDs:

| Line | LEDs |
|------|------|
| Red | 47 |
| Blue | 27 |
| Orange | 43 |
| Green (combined) | 131 |

**Custom PCB.** The LEDs are WS2812B-2020 packages placed on a map of the line. Red, Orange, and Blue boards are in the repository. The Green Line board is in progress. Design files (Gerber and KiCad) are in `hardware/PCB Production/`. Ordering the boards assembled is the practical path. The 2020 LEDs are 2 mm × 2 mm, so hand-soldering them means reflow. An 8"×10" picture frame fits the Red Line board. Take the glass out and clear the back panel for the connector.

The design files under `hardware/` are licensed under CERN-OHL-S. A sparse checkout skips that directory. `git sparse-checkout disable` downloads it. The license note for those files is [hardware/README.md](../hardware/README.md).

## Design choices

**Raspberry Pi Zero 2W.** It is small enough to hide behind the frame, it has Wi-Fi, and it is the board this project was built and tested on. Pi 3, 4, and 5 can run the software. The original Pi Zero W may run it and is slower. See the [FAQ](FAQ.md).

**WS2812B.** One data wire clocks a chain of pixels, and each pixel has its own address, so one LED can be one station. The strip and the PCB speak the same protocol. Other addressable families may work with code changes. Non-addressable LEDs will not.

**GPIO 18.** Data leaves the Pi on GPIO 18 (physical pin 12). That is the PWM pin the NeoPixel library already uses, and it is the pin [PixelBonnet](https://github.com/tomunderwood99/PixelBonnet) buffers.

**One 5 V supply, and one ground.** A 5 V 4 A USB-C supply powers the Pi and the LEDs together. The Pi ground, the LED ground, and the supply ground have to be the same net. Without that, the data line has no reference and the pixels stay dark. The hand-wired harness puts a 1N5819 Schottky diode on the 5 V feed into the Pi so the Pi's 5 V rail cannot feed back into the supply. The banded end points toward the Pi. A backwards diode keeps the Pi from booting.

**Three legend LEDs.** The last three pixels are a color key for the current display mode. In the vehicle view they show stopped, incoming, and in transit. Station LEDs occupy the indexes in front of them. The LED counts in the table above already include the key.

**Brightness.** The slider and the `charlieboard` command use a 0–1 scale. The strip is driven at 30% of that value, so a slider at full is the brightness the board was designed around. That keeps a long run of pixels inside a small supply.

## PixelBonnet

The assembly guide builds a hand-wired harness: Dupont connectors on the Pi, a 3-pin JST on the display, and the diode spliced into 5 V. [PixelBonnet](https://github.com/tomunderwood99/PixelBonnet) is a Pi Zero bonnet that makes those same three connections on a board.

- One USB-C supply feeds the Pi and the strip. An ideal diode on the Pi's 5 V pins blocks backfeed, which is the job the 1N5819 does in the harness.
- GPIO 18 is buffered up to the LED rail before it leaves the board. The hand-wired build does not do this. WS2812B-2020 pixels on a shared 5 V supply generally run from 3.3 V GPIO directly. The buffer is there because a 5 V pixel's high threshold sits near 3.5 V, so a 3.3 V high is marginal.
- The strip connector is a JST PH, pin 1 DIN, pin 2 5 V, pin 3 GND. Match that order to the connector on the CharlieBoard PCB. The PCB's 3-pin JST is soldered on by hand, so its pin order is whatever was chosen at assembly.
- The same USB-C cable can be a serial console (115200 8N1) through a CP2102N.

PixelBonnet is optional. The harness in the assembly guide is a complete build. A few limits matter if you use the bonnet:

- The outline and the Pi power path are for the Zero family. The Pi feed is rated 1.5 A continuous, which covers a Zero 2W and is too little for a Pi 4 or Pi 5.
- The strip rail is fused at a 2 A hold. A 4 A charger does not raise that. CharlieBoard's brightness scale is what keeps a full strip inside it.
- The strip is powered from the bonnet's USB-C port. Powering the Pi from its own connector leaves the pixels dark.

Fabrication files, the schematic, and the circuit notes are in that repository.

## Where to go next

| Guide | What it covers |
|-------|----------------|
| [Bill of Materials](bill_of_materials.md) | Parts, quantities, and prices for both builds |
| [Hardware Assembly](hardware_assembly_guide.md) | Wiring, mounting, and the first LED test |
| [FAQ](FAQ.md) | Short answers: other Pi models, other LEDs, one supply |
| [Operations & Troubleshooting](operations_and_troubleshooting.md) | LEDs that stay dark, and everything after the build |
| [PixelBonnet](https://github.com/tomunderwood99/PixelBonnet) | Optional Pi Zero bonnet for power, data, and a USB serial console |
