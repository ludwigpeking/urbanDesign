"""Build a layered, true-scale DXF map of Beijing (5th Ring) from OSM data.

Reads the raw Overpass JSON files produced by download_osm_data.py and
download_osm_details.py, projects all geometry to UTM Zone 50N (EPSG:32650)
so that 1 drawing unit = 1 meter, clips everything to the map boundary and
writes a DXF with separate layers per feature class, plus a scale bar,
north arrow and title block.

Usage: build_cad_dxf.py <input_directory> [<input_directory> ...] <output.dxf>
"""

import json
import math
import pathlib
import sys

import ezdxf
from pyproj import Transformer

INPUT_DIRECTORIES = [pathlib.Path(argument) for argument in sys.argv[1:-1]]
OUTPUT_DXF_PATH = pathlib.Path(sys.argv[-1])

WGS84_TO_UTM50N = Transformer.from_crs("EPSG:4326", "EPSG:32650", always_xy=True)

CLIP_WEST = 116.185
CLIP_SOUTH = 39.745
CLIP_EAST = 116.560
CLIP_NORTH = 40.035

LAYER_DEFINITIONS = {
    "ROADS_HIGHWAY": {"color": 1, "lineweight": 50},
    "ROADS_PRIMARY": {"color": 30, "lineweight": 35},
    "ROADS_SECONDARY": {"color": 2, "lineweight": 25},
    "ROADS_MINOR": {"color": 8, "lineweight": 13},
    "ROADS_SERVICE": {"color": 9, "lineweight": 9},
    "PATHS": {"color": 253, "lineweight": 5},
    "RAILWAY": {"color": 6, "lineweight": 25},
    "SUBWAY": {"color": 140, "lineweight": 25},
    "STATIONS": {"color": 210, "lineweight": 25},
    "WATER_LINE": {"color": 5, "lineweight": 25},
    "WATER_BODY": {"color": 150, "lineweight": 13},
    "BUILDINGS": {"color": 252, "lineweight": 13},
    "PARKS": {"color": 3, "lineweight": 13},
    "LEISURE_SPORT": {"color": 84, "lineweight": 9},
    "LANDUSE_GREEN": {"color": 72, "lineweight": 9},
    "LANDUSE_RESIDENTIAL": {"color": 254, "lineweight": 9},
    "LANDUSE_COMMERCIAL": {"color": 31, "lineweight": 9},
    "LANDUSE_INDUSTRIAL": {"color": 250, "lineweight": 9},
    "CAMPUS": {"color": 40, "lineweight": 9},
    "BOUNDARY_ADMIN": {"color": 7, "lineweight": 35, "linetype": "DASHED"},
    "ANNOTATION": {"color": 7, "lineweight": 35},
}

CLOSED_AREA_LAYERS = {
    "WATER_BODY", "BUILDINGS", "PARKS", "LEISURE_SPORT", "LANDUSE_GREEN",
    "LANDUSE_RESIDENTIAL", "LANDUSE_COMMERCIAL", "LANDUSE_INDUSTRIAL", "CAMPUS",
}

HIGHWAY_CLASS_TO_LAYER = {
    "motorway": "ROADS_HIGHWAY", "motorway_link": "ROADS_HIGHWAY",
    "trunk": "ROADS_HIGHWAY", "trunk_link": "ROADS_HIGHWAY",
    "primary": "ROADS_PRIMARY", "primary_link": "ROADS_PRIMARY",
    "secondary": "ROADS_SECONDARY", "secondary_link": "ROADS_SECONDARY",
    "tertiary": "ROADS_SECONDARY", "tertiary_link": "ROADS_SECONDARY",
    "unclassified": "ROADS_MINOR", "residential": "ROADS_MINOR",
    "living_street": "ROADS_MINOR", "pedestrian": "ROADS_MINOR",
    "service": "ROADS_SERVICE",
    "footway": "PATHS", "path": "PATHS", "cycleway": "PATHS",
    "steps": "PATHS", "track": "PATHS",
}

RAILWAY_CLASS_TO_LAYER = {
    "rail": "RAILWAY", "tram": "RAILWAY",
    "subway": "SUBWAY", "light_rail": "SUBWAY",
}

LANDUSE_CLASS_TO_LAYER = {
    "residential": "LANDUSE_RESIDENTIAL",
    "commercial": "LANDUSE_COMMERCIAL", "retail": "LANDUSE_COMMERCIAL",
    "industrial": "LANDUSE_INDUSTRIAL", "railway": "LANDUSE_INDUSTRIAL",
    "construction": "LANDUSE_INDUSTRIAL", "brownfield": "LANDUSE_INDUSTRIAL",
    "grass": "LANDUSE_GREEN", "forest": "LANDUSE_GREEN", "meadow": "LANDUSE_GREEN",
    "cemetery": "LANDUSE_GREEN", "farmland": "LANDUSE_GREEN",
    "recreation_ground": "LANDUSE_GREEN", "village_green": "LANDUSE_GREEN",
}

LEISURE_CLASS_TO_LAYER = {
    "park": "PARKS", "garden": "PARKS",
    "pitch": "LEISURE_SPORT", "playground": "LEISURE_SPORT",
    "sports_centre": "LEISURE_SPORT", "stadium": "LEISURE_SPORT",
    "golf_course": "LEISURE_SPORT",
}

NATURAL_CLASS_TO_LAYER = {
    "wood": "LANDUSE_GREEN", "scrub": "LANDUSE_GREEN",
    "grassland": "LANDUSE_GREEN", "wetland": "LANDUSE_GREEN",
    "water": "WATER_BODY",
}

CAMPUS_AMENITY_CLASSES = {"school", "university", "college", "kindergarten", "hospital"}


def choose_layer_for_way(way_tags):
    if "building" in way_tags and way_tags["building"] != "no":
        return "BUILDINGS"
    highway_class = way_tags.get("highway")
    if highway_class in HIGHWAY_CLASS_TO_LAYER:
        return HIGHWAY_CLASS_TO_LAYER[highway_class]
    railway_class = way_tags.get("railway")
    if railway_class in RAILWAY_CLASS_TO_LAYER:
        return RAILWAY_CLASS_TO_LAYER[railway_class]
    if way_tags.get("waterway") in ("river", "canal", "stream"):
        return "WATER_LINE"
    natural_class = way_tags.get("natural")
    if natural_class in NATURAL_CLASS_TO_LAYER:
        return NATURAL_CLASS_TO_LAYER[natural_class]
    if way_tags.get("landuse") == "reservoir":
        return "WATER_BODY"
    landuse_class = way_tags.get("landuse")
    if landuse_class in LANDUSE_CLASS_TO_LAYER:
        return LANDUSE_CLASS_TO_LAYER[landuse_class]
    leisure_class = way_tags.get("leisure")
    if leisure_class in LEISURE_CLASS_TO_LAYER:
        return LEISURE_CLASS_TO_LAYER[leisure_class]
    if way_tags.get("amenity") in CAMPUS_AMENITY_CLASSES:
        return "CAMPUS"
    if way_tags.get("boundary") == "administrative":
        return "BOUNDARY_ADMIN"
    return None


def clip_segment_to_bounding_box(segment_start, segment_end):
    """Liang-Barsky clipping of one segment against the geographic bounding box.

    Returns (clipped_start, clipped_end) or None if fully outside.
    Each point is a (longitude, latitude) tuple.
    """
    delta_longitude = segment_end[0] - segment_start[0]
    delta_latitude = segment_end[1] - segment_start[1]
    parameter_enter = 0.0
    parameter_exit = 1.0
    for direction_delta, boundary_distance in (
        (-delta_longitude, segment_start[0] - CLIP_WEST),
        (delta_longitude, CLIP_EAST - segment_start[0]),
        (-delta_latitude, segment_start[1] - CLIP_SOUTH),
        (delta_latitude, CLIP_NORTH - segment_start[1]),
    ):
        if direction_delta == 0.0:
            if boundary_distance < 0.0:
                return None
            continue
        boundary_parameter = boundary_distance / direction_delta
        if direction_delta < 0.0:
            if boundary_parameter > parameter_exit:
                return None
            if boundary_parameter > parameter_enter:
                parameter_enter = boundary_parameter
        else:
            if boundary_parameter < parameter_enter:
                return None
            if boundary_parameter < parameter_exit:
                parameter_exit = boundary_parameter
    clipped_start = (
        segment_start[0] + parameter_enter * delta_longitude,
        segment_start[1] + parameter_enter * delta_latitude,
    )
    clipped_end = (
        segment_start[0] + parameter_exit * delta_longitude,
        segment_start[1] + parameter_exit * delta_latitude,
    )
    return clipped_start, clipped_end


def clip_polyline_to_bounding_box(geometry_points):
    """Clip a lon/lat polyline to the bounding box.

    Returns a list of point runs; a way crossing the boundary several times
    yields several runs.
    """
    point_runs = []
    current_run = []
    for point_index in range(len(geometry_points) - 1):
        segment_start = (geometry_points[point_index]["lon"], geometry_points[point_index]["lat"])
        segment_end = (geometry_points[point_index + 1]["lon"], geometry_points[point_index + 1]["lat"])
        clipped_segment = clip_segment_to_bounding_box(segment_start, segment_end)
        if clipped_segment is None:
            if len(current_run) >= 2:
                point_runs.append(current_run)
            current_run = []
            continue
        clipped_start, clipped_end = clipped_segment
        if not current_run or current_run[-1] != clipped_start:
            if len(current_run) >= 2:
                point_runs.append(current_run)
            current_run = [clipped_start]
        current_run.append(clipped_end)
    if len(current_run) >= 2:
        point_runs.append(current_run)
    return point_runs


def project_geometry(longitude_latitude_points):
    longitudes = [point[0] for point in longitude_latitude_points]
    latitudes = [point[1] for point in longitude_latitude_points]
    eastings, northings = WGS84_TO_UTM50N.transform(longitudes, latitudes)
    return [
        (round(easting, 2), round(northing, 2))
        for easting, northing in zip(eastings, northings)
    ]


def add_scale_bar(model_space, origin_easting, origin_northing):
    bar_height_meters = 200.0
    segment_length_meters = 1000.0
    segment_count = 5
    cursor_easting = origin_easting
    for segment_index in range(segment_count):
        corners = [
            (cursor_easting, origin_northing),
            (cursor_easting + segment_length_meters, origin_northing),
            (cursor_easting + segment_length_meters, origin_northing + bar_height_meters),
            (cursor_easting, origin_northing + bar_height_meters),
        ]
        model_space.add_lwpolyline(corners, close=True, dxfattribs={"layer": "ANNOTATION"})
        if segment_index % 2 == 0:
            model_space.add_hatch(
                color=7, dxfattribs={"layer": "ANNOTATION"}
            ).paths.add_polyline_path(corners, is_closed=True)
        label_text = f"{segment_index} km" if segment_index > 0 else "0"
        model_space.add_text(
            label_text, height=150.0, dxfattribs={"layer": "ANNOTATION"}
        ).set_placement((cursor_easting, origin_northing - 250.0))
        cursor_easting += segment_length_meters
    model_space.add_text(
        "5 km", height=150.0, dxfattribs={"layer": "ANNOTATION"}
    ).set_placement((cursor_easting, origin_northing - 250.0))
    model_space.add_text(
        "SCALE 1 DRAWING UNIT = 1 METER (UTM ZONE 50N / EPSG:32650)",
        height=180.0,
        dxfattribs={"layer": "ANNOTATION"},
    ).set_placement((origin_easting, origin_northing + bar_height_meters + 150.0))


def add_north_arrow(model_space, center_easting, center_northing):
    arrow_height_meters = 800.0
    arrow_half_width_meters = 200.0
    model_space.add_solid(
        [
            (center_easting - arrow_half_width_meters, center_northing),
            (center_easting + arrow_half_width_meters, center_northing),
            (center_easting, center_northing + arrow_height_meters),
        ],
        dxfattribs={"layer": "ANNOTATION"},
    )
    model_space.add_text(
        "N", height=300.0, dxfattribs={"layer": "ANNOTATION"}
    ).set_placement((center_easting - 100.0, center_northing + arrow_height_meters + 120.0))


def main():
    dxf_document = ezdxf.new("R2013", setup=True)
    dxf_document.header["$INSUNITS"] = 6  # meters
    model_space = dxf_document.modelspace()

    for layer_name, layer_properties in LAYER_DEFINITIONS.items():
        layer_attributes = {
            "color": layer_properties["color"],
            "lineweight": layer_properties["lineweight"],
        }
        if "linetype" in layer_properties:
            layer_attributes["linetype"] = layer_properties["linetype"]
        dxf_document.layers.add(layer_name, **layer_attributes)

    seen_element_identifiers = set()
    entity_count_per_layer = {layer_name: 0 for layer_name in LAYER_DEFINITIONS}
    minimum_easting = math.inf
    minimum_northing = math.inf
    maximum_easting = -math.inf
    maximum_northing = -math.inf

    input_files = []
    for input_directory in INPUT_DIRECTORIES:
        input_files.extend(sorted(input_directory.glob("osm_*.json")))
    if not input_files:
        raise SystemExit(f"no OSM json files found in {INPUT_DIRECTORIES}")

    def track_extent(projected_points):
        nonlocal minimum_easting, minimum_northing, maximum_easting, maximum_northing
        for easting, northing in projected_points:
            if easting < minimum_easting:
                minimum_easting = easting
            if easting > maximum_easting:
                maximum_easting = easting
            if northing < minimum_northing:
                minimum_northing = northing
            if northing > maximum_northing:
                maximum_northing = northing

    def add_clipped_geometry(layer_name, geometry_points):
        added_count = 0
        for clipped_run in clip_polyline_to_bounding_box(geometry_points):
            projected_points = project_geometry(clipped_run)
            if len(projected_points) < 2:
                continue
            is_closed_ring = projected_points[0] == projected_points[-1]
            if is_closed_ring:
                projected_points = projected_points[:-1]
            if len(projected_points) < 2:
                continue
            should_close = is_closed_ring or (
                layer_name in CLOSED_AREA_LAYERS and len(projected_points) >= 3
            )
            model_space.add_lwpolyline(
                projected_points, close=should_close, dxfattribs={"layer": layer_name}
            )
            track_extent(projected_points)
            added_count += 1
        return added_count

    station_count = 0
    boundary_label_names = set()

    for input_file in input_files:
        print(f"processing {input_file.name}", flush=True)
        payload = json.loads(input_file.read_text(encoding="utf-8"))
        for element in payload.get("elements", []):
            element_identifier = (element["type"], element["id"])
            if element_identifier in seen_element_identifiers:
                continue
            seen_element_identifiers.add(element_identifier)
            element_tags = element.get("tags", {})

            if element["type"] == "node":
                is_station = (
                    element_tags.get("railway") == "station"
                    or element_tags.get("station") == "subway"
                )
                if not is_station:
                    continue
                longitude = element.get("lon")
                latitude = element.get("lat")
                if longitude is None or latitude is None:
                    continue
                if not (CLIP_WEST <= longitude <= CLIP_EAST and CLIP_SOUTH <= latitude <= CLIP_NORTH):
                    continue
                projected_point = project_geometry([(longitude, latitude)])[0]
                model_space.add_circle(
                    projected_point, radius=60.0, dxfattribs={"layer": "STATIONS"}
                )
                station_name = element_tags.get("name", "")
                if station_name:
                    model_space.add_text(
                        station_name, height=100.0, dxfattribs={"layer": "STATIONS"}
                    ).set_placement((projected_point[0] + 80.0, projected_point[1] + 80.0))
                entity_count_per_layer["STATIONS"] += 1
                station_count += 1
                continue

            layer_name = choose_layer_for_way(element_tags)
            if layer_name is None:
                continue

            geometry_segments = []
            if element["type"] == "way" and element.get("geometry"):
                geometry_segments.append(element["geometry"])
            elif element["type"] == "relation":
                for relation_member in element.get("members", []):
                    if relation_member.get("type") == "way" and relation_member.get("geometry"):
                        geometry_segments.append(relation_member["geometry"])

            label_position_sum_easting = 0.0
            label_position_sum_northing = 0.0
            label_position_count = 0
            for geometry_points in geometry_segments:
                added_count = add_clipped_geometry(layer_name, geometry_points)
                entity_count_per_layer[layer_name] += added_count
                if layer_name == "BOUNDARY_ADMIN" and added_count:
                    for clipped_run in clip_polyline_to_bounding_box(geometry_points):
                        for projected_point in project_geometry(clipped_run):
                            label_position_sum_easting += projected_point[0]
                            label_position_sum_northing += projected_point[1]
                            label_position_count += 1

            if (
                layer_name == "BOUNDARY_ADMIN"
                and label_position_count
                and element_tags.get("name")
                and element_tags["name"] not in boundary_label_names
            ):
                boundary_label_names.add(element_tags["name"])
                model_space.add_text(
                    element_tags["name"],
                    height=500.0,
                    dxfattribs={"layer": "BOUNDARY_ADMIN"},
                ).set_placement(
                    (
                        label_position_sum_easting / label_position_count,
                        label_position_sum_northing / label_position_count,
                    )
                )

    add_scale_bar(model_space, minimum_easting + 500.0, minimum_northing - 1500.0)
    add_north_arrow(model_space, maximum_easting - 1500.0, maximum_northing + 500.0)
    model_space.add_text(
        "BEIJING - CENTRAL CITY WITHIN 5TH RING ROAD"
        " | MAP DATA (C) OPENSTREETMAP CONTRIBUTORS (ODBL)"
        " | COORDINATES: UTM ZONE 50N (EPSG:32650), METERS",
        height=250.0,
        dxfattribs={"layer": "ANNOTATION"},
    ).set_placement((minimum_easting + 500.0, minimum_northing - 2500.0))

    OUTPUT_DXF_PATH.parent.mkdir(parents=True, exist_ok=True)
    dxf_document.saveas(OUTPUT_DXF_PATH)

    print("entity counts per layer:", flush=True)
    for layer_name, entity_count in entity_count_per_layer.items():
        print(f"  {layer_name}: {entity_count}", flush=True)
    print(f"stations: {station_count}", flush=True)
    extent_width_kilometers = (maximum_easting - minimum_easting) / 1000.0
    extent_height_kilometers = (maximum_northing - minimum_northing) / 1000.0
    print(
        f"extent: {extent_width_kilometers:.1f} km x {extent_height_kilometers:.1f} km",
        flush=True,
    )
    print(f"DXF DONE: {OUTPUT_DXF_PATH}", flush=True)


if __name__ == "__main__":
    main()
