# These mappings convert a station name to their respective LED position
# Currently it is assumed that the LED strip is connected
# at the southmost or westmost point of the train line
# If using a different configuration, the LED map will need to be updated

"""
Provides LED mapping configurations for MBTA train lines.
Each function returns a tuple of two dictionaries mapping station names to LED positions:
- First dictionary: Outbound direction
- Second dictionary: Inbound direction
"""


def red_led_map():
    return (
        # Mapping for one direction of travel - Northbound LEDs
        {
            "Ashmont": 0,
            "Shawmut": 1,
            "Fields Corner": 2,
            "Savin Hill": 3,
            "JFK/UMass": 4,
            "Andrew": 5,
            "Broadway": 6,
            "South Station": 7,
            "Downtown Crossing": 8,
            "Park Street": 9,
            "Charles/MGH": 10,
            "Kendall/MIT": 11,
            "Central": 12,
            "Harvard": 13,
            "Porter": 14,
            "Davis": 15,
            "Alewife": 16,
            "Braintree": 38,
            "Quincy Adams": 37,
            "Quincy Center": 36,
            "Wollaston": 35,
            "North Quincy": 34,
        },
        # Mapping for the opposite direction of travel - Southbound LEDs
        {
            "Ashmont": 33,
            "Shawmut": 32,
            "Fields Corner": 31,
            "Savin Hill": 30,
            "JFK/UMass": 29,
            "Andrew": 28,
            "Broadway": 27,
            "South Station": 26,
            "Downtown Crossing": 25,
            "Park Street": 24,
            "Charles/MGH": 23,
            "Kendall/MIT": 22,
            "Central": 21,
            "Harvard": 20,
            "Porter": 19,
            "Davis": 18,
            "Alewife": 17,
            "Braintree": 39,
            "Quincy Adams": 40,
            "Quincy Center": 41,
            "Wollaston": 42,
            "North Quincy": 43,
        },
    )


def blue_led_map():
    return (
        # Mapping for one direction of travel (Southbound towards Bowdoin)
        {
            "Wonderland": 11,
            "Revere Beach": 10,
            "Beachmont": 9,
            "Suffolk Downs": 8,
            "Orient Heights": 7,
            "Wood Island": 6,
            "Airport": 5,
            "Maverick": 4,
            "Aquarium": 3,
            "State": 2,
            "Government Center": 1,
            "Bowdoin": 0,
        },
        # Mapping for the opposite direction of travel (Northbound towards Wonderland)
        {
            "Wonderland": 12,
            "Revere Beach": 13,
            "Beachmont": 14,
            "Suffolk Downs": 15,
            "Orient Heights": 16,
            "Wood Island": 17,
            "Airport": 18,
            "Maverick": 19,
            "Aquarium": 20,
            "State": 21,
            "Government Center": 22,
            "Bowdoin": 23,
        },
    )


def orange_led_map():
    return (
        # Mapping for one direction of travel (Southbound towards Forest Hills)
        {
            "Oak Grove": 19,
            "Malden Center": 18,
            "Wellington": 17,
            "Assembly": 16,
            "Sullivan Square": 15,
            "Community College": 14,
            "North Station": 13,
            "Haymarket": 12,
            "State": 11,
            "Downtown Crossing": 10,
            "Chinatown": 9,
            "Tufts Medical Center": 8,
            "Back Bay": 7,
            "Massachusetts Avenue": 6,
            "Ruggles": 5,
            "Roxbury Crossing": 4,
            "Jackson Square": 3,
            "Stony Brook": 2,
            "Green Street": 1,
            "Forest Hills": 0,
        },
        # Mapping for the opposite direction of travel (Northbound towards Oak Grove)
        {
            "Oak Grove": 20,
            "Malden Center": 21,
            "Wellington": 22,
            "Assembly": 23,
            "Sullivan Square": 24,
            "Community College": 25,
            "North Station": 26,
            "Haymarket": 27,
            "State": 28,
            "Downtown Crossing": 29,
            "Chinatown": 30,
            "Tufts Medical Center": 31,
            "Back Bay": 32,
            "Massachusetts Avenue": 33,
            "Ruggles": 34,
            "Roxbury Crossing": 35,
            "Jackson Square": 36,
            "Stony Brook": 37,
            "Green Street": 38,
            "Forest Hills": 39,
        },
    )


def green_b_led_map():
    return (
        # One side of the strip, index 0 at Boston College, increasing toward Government Center
        {
            "Boston College": 0,
            "South Street": 1,
            "Chestnut Hill Avenue": 2,
            "Chiswick Road": 3,
            "Sutherland Road": 4,
            "Washington Street": 5,
            "Warren Street": 6,
            "Allston Street": 7,
            "Griggs Street": 8,
            "Harvard Avenue": 9,
            "Packard's Corner": 10,
            "Babcock Street": 11,
            "Amory Street": 12,
            "Boston University Central": 13,
            "Boston University East": 14,
            "Blandford Street": 15,
            "Kenmore": 16,
            "Hynes Convention Center": 17,
            "Copley": 18,
            "Arlington": 19,
            "Boylston": 20,
            "Park Street": 21,
            "Government Center": 22,
        },
        # Return side, index 23 at Government Center, increasing toward Boston College
        {
            "Boston College": 45,
            "South Street": 44,
            "Chestnut Hill Avenue": 43,
            "Chiswick Road": 42,
            "Sutherland Road": 41,
            "Washington Street": 40,
            "Warren Street": 39,
            "Allston Street": 38,
            "Griggs Street": 37,
            "Harvard Avenue": 36,
            "Packard's Corner": 35,
            "Babcock Street": 34,
            "Amory Street": 33,
            "Boston University Central": 32,
            "Boston University East": 31,
            "Blandford Street": 30,
            "Kenmore": 29,
            "Hynes Convention Center": 28,
            "Copley": 27,
            "Arlington": 26,
            "Boylston": 25,
            "Park Street": 24,
            "Government Center": 23,
        },
    )


def green_c_led_map():
    return (
        # One side of the strip, index 0 at Cleveland Circle, increasing toward Government Center
        {
            "Cleveland Circle": 0,
            "Englewood Avenue": 1,
            "Dean Road": 2,
            "Tappan Street": 3,
            "Washington Square": 4,
            "Brandon Hall": 5,
            "Summit Avenue": 6,
            "Coolidge Corner": 7,
            "Saint Paul Street": 8,
            "Kent Street": 9,
            "Hawes Street": 10,
            "Saint Mary's Street": 11,
            "Kenmore": 12,
            "Hynes Convention Center": 13,
            "Copley": 14,
            "Arlington": 15,
            "Boylston": 16,
            "Park Street": 17,
            "Government Center": 18,
        },
        # Return side, index 19 at Government Center, increasing toward Cleveland Circle
        {
            "Cleveland Circle": 37,
            "Englewood Avenue": 36,
            "Dean Road": 35,
            "Tappan Street": 34,
            "Washington Square": 33,
            "Brandon Hall": 32,
            "Summit Avenue": 31,
            "Coolidge Corner": 30,
            "Saint Paul Street": 29,
            "Kent Street": 28,
            "Hawes Street": 27,
            "Saint Mary's Street": 26,
            "Kenmore": 25,
            "Hynes Convention Center": 24,
            "Copley": 23,
            "Arlington": 22,
            "Boylston": 21,
            "Park Street": 20,
            "Government Center": 19,
        },
    )


def green_d_led_map():
    return (
        # One side of the strip, index 0 at Riverside, increasing toward Union Square
        {
            "Riverside": 0,
            "Woodland": 1,
            "Waban": 2,
            "Eliot": 3,
            "Newton Highlands": 4,
            "Newton Centre": 5,
            "Chestnut Hill": 6,
            "Reservoir": 7,
            "Beaconsfield": 8,
            "Brookline Hills": 9,
            "Brookline Village": 10,
            "Longwood": 11,
            "Fenway": 12,
            "Kenmore": 13,
            "Hynes Convention Center": 14,
            "Copley": 15,
            "Arlington": 16,
            "Boylston": 17,
            "Park Street": 18,
            "Government Center": 19,
            "Haymarket": 20,
            "North Station": 21,
            "Science Park/West End": 22,
            "Lechmere": 23,
            "Union Square": 24,
        },
        # Return side, index 25 at Union Square, increasing toward Riverside
        {
            "Riverside": 49,
            "Woodland": 48,
            "Waban": 47,
            "Eliot": 46,
            "Newton Highlands": 45,
            "Newton Centre": 44,
            "Chestnut Hill": 43,
            "Reservoir": 42,
            "Beaconsfield": 41,
            "Brookline Hills": 40,
            "Brookline Village": 39,
            "Longwood": 38,
            "Fenway": 37,
            "Kenmore": 36,
            "Hynes Convention Center": 35,
            "Copley": 34,
            "Arlington": 33,
            "Boylston": 32,
            "Park Street": 31,
            "Government Center": 30,
            "Haymarket": 29,
            "North Station": 28,
            "Science Park/West End": 27,
            "Lechmere": 26,
            "Union Square": 25,
        },
    )


def green_e_led_map():
    return (
        # One side of the strip, index 0 at Heath Street, increasing toward Medford/Tufts
        {
            "Heath Street": 0,
            "Back of the Hill": 1,
            "Riverway": 2,
            "Mission Park": 3,
            "Fenwood Road": 4,
            "Brigham Circle": 5,
            "Longwood Medical Area": 6,
            "Museum of Fine Arts": 7,
            "Northeastern University": 8,
            "Symphony": 9,
            "Prudential": 10,
            "Copley": 11,
            "Arlington": 12,
            "Boylston": 13,
            "Park Street": 14,
            "Government Center": 15,
            "Haymarket": 16,
            "North Station": 17,
            "Science Park/West End": 18,
            "Lechmere": 19,
            "East Somerville": 20,
            "Gilman Square": 21,
            "Magoun Square": 22,
            "Ball Square": 23,
            "Medford/Tufts": 24,
        },
        # Return side, index 25 at Medford/Tufts, increasing toward Heath Street
        {
            "Heath Street": 49,
            "Back of the Hill": 48,
            "Riverway": 47,
            "Mission Park": 46,
            "Fenwood Road": 45,
            "Brigham Circle": 44,
            "Longwood Medical Area": 43,
            "Museum of Fine Arts": 42,
            "Northeastern University": 41,
            "Symphony": 40,
            "Prudential": 39,
            "Copley": 38,
            "Arlington": 37,
            "Boylston": 36,
            "Park Street": 35,
            "Government Center": 34,
            "Haymarket": 33,
            "North Station": 32,
            "Science Park/West End": 31,
            "Lechmere": 30,
            "East Somerville": 29,
            "Gilman Square": 28,
            "Magoun Square": 27,
            "Ball Square": 26,
            "Medford/Tufts": 25,
        },
    )


# Green-All is the combined Green Line board (B, C, D, and E on one strip).
# It is not selectable yet. Before adding "Green-All" to this dict, to
# station_id_maps, and to VALID_ROUTES:
#   - fill in both directions below for one physical strip
#   - do not concatenate the branch maps; each branch numbers its own strip from 0
#   - add the matching stop-id map in config/station_id_maps.py
#
# def green_all_led_map():
#     return (
#         {},  # outbound: station name -> LED index
#         {},  # inbound: station name -> LED index
#     )

# Dictionary mapping line names to their respective LED map functions
station_led_maps = {
    "Red": red_led_map,
    "Blue": blue_led_map,
    "Orange": orange_led_map,
    "Green-B": green_b_led_map,
    "Green-C": green_c_led_map,
    "Green-D": green_d_led_map,
    "Green-E": green_e_led_map,
}
