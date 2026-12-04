# Daisy-chain LED positions for the Flushing (7) line PCB.
# Marker 1 (Flushing-bound / stop_id suffix N): LEDs 0–21, Hudson Yards → Main St
# Marker 0 (Manhattan-bound / stop_id suffix S): LEDs 22–43, Main St → Hudson Yards

"""
Provides LED mapping configurations for MTA subway lines.
Each function returns a tuple of two dictionaries mapping station names to LED positions:
- First dictionary: Outbound / Flushing-bound (direction_id 0)
- Second dictionary: Inbound / Manhattan-bound (direction_id 1)
"""


def flushing_led_map():
    return (
        # Marker 1 — Flushing-bound (Hudson Yards toward Flushing-Main St)
        {
            "34 St-Hudson Yards": 0,
            "Times Sq-42 St": 1,
            "5 Av": 2,
            "Grand Central-42 St": 3,
            "Vernon Blvd-Jackson Av": 4,
            "Hunters Point Av": 5,
            "Court Sq": 6,
            "Queensboro Plaza": 7,
            "33 St-Rawson St": 8,
            "40 St-Lowery St": 9,
            "46 St-Bliss St": 10,
            "52 St": 11,
            "61 St-Woodside": 12,
            "69 St": 13,
            "74 St-Broadway": 14,
            "82 St-Jackson Hts": 15,
            "90 St-Elmhurst Av": 16,
            "Junction Blvd": 17,
            "103 St-Corona Plaza": 18,
            "111 St": 19,
            "Mets-Willets Point": 20,
            "Flushing-Main St": 21,
        },
        # Marker 0 — Manhattan-bound (Flushing-Main St toward Hudson Yards)
        {
            "Flushing-Main St": 22,
            "Mets-Willets Point": 23,
            "111 St": 24,
            "103 St-Corona Plaza": 25,
            "Junction Blvd": 26,
            "90 St-Elmhurst Av": 27,
            "82 St-Jackson Hts": 28,
            "74 St-Broadway": 29,
            "69 St": 30,
            "61 St-Woodside": 31,
            "52 St": 32,
            "46 St-Bliss St": 33,
            "40 St-Lowery St": 34,
            "33 St-Rawson St": 35,
            "Queensboro Plaza": 36,
            "Court Sq": 37,
            "Hunters Point Av": 38,
            "Vernon Blvd-Jackson Av": 39,
            "Grand Central-42 St": 40,
            "5 Av": 41,
            "Times Sq-42 St": 42,
            "34 St-Hudson Yards": 43,
        },
    )


station_led_maps = {
    "7": flushing_led_map,
}
