# MTA GTFS parent stop IDs for the Flushing (7) line.
# Directional platform IDs append N or S (e.g. 726N, 726S); the feed adapter
# strips the suffix before looking up names here.

def flushing_line_map():
    return {
        '726': '34 St-Hudson Yards',
        '725': 'Times Sq-42 St',
        '724': '5 Av',
        '723': 'Grand Central-42 St',
        '721': 'Vernon Blvd-Jackson Av',
        '720': 'Hunters Point Av',
        '719': 'Court Sq',
        '718': 'Queensboro Plaza',
        '716': '33 St-Rawson St',
        '715': '40 St-Lowery St',
        '714': '46 St-Bliss St',
        '713': '52 St',
        '712': '61 St-Woodside',
        '711': '69 St',
        '710': '74 St-Broadway',
        '709': '82 St-Jackson Hts',
        '708': '90 St-Elmhurst Av',
        '707': 'Junction Blvd',
        '706': '103 St-Corona Plaza',
        '705': '111 St',
        '702': 'Mets-Willets Point',
        '701': 'Flushing-Main St',
    }


station_id_maps = {
    "7": flushing_line_map,
}
