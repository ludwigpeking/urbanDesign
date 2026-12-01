"""Turn the raw Overpass answers into clean, classified layers in local metres.

For every site in site_config.json this reads data/osm_raw/<site_key>.json and
writes data/sites/<site_key>.json. Coordinates are metres east / north of the
station centre (the site's UTM zone minus the origin), so all stations can be
overlaid on each other at true scale.

Layers written:
  buildings         polygons, with height / levels / station flag
  platforms         polygons or centre lines
  rail_tracks       centre lines, with kind (rail / subway / ...), tunnel, bridge
  roads             centre lines, with class and estimated width
  pedestrian_areas  polygons (plazas)
  water             polygons and waterway centre lines
  green             polygons (parks, grass, woods)
  land_use          polygons with OSM landuse class
  parking           polygons
  points            metro entrances, stations, bus stops, taxi ranks

Usage:  python 00_context/build_site_layers.py [site_key ...]
"""

import math
import pathlib
import sys

import pyproj
import shapely
import shapely.geometry
import shapely.ops
from shapely.geometry import LineString, MultiPolygon, Polygon, box
from shapely.ops import polygonize, unary_union

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))

from station_toolkit import project_paths  # noqa: E402

VERIFIED_HEIGHTS_FILE = project_paths.SURVEY_DIRECTORY / "building_heights_verified.json"

DEFAULT_STOREY_HEIGHT_METERS = 3.2
LANE_WIDTH_METERS = 3.5
OVERTURE_MINIMUM_FOOTPRINT_SQUARE_METERS = 30.0
OVERTURE_DUPLICATE_OVERLAP_FRACTION = 0.2

ROAD_WIDTH_BY_CLASS_METERS = {
    "motorway": 14.0, "motorway_link": 8.0,
    "trunk": 14.0, "trunk_link": 8.0,
    "primary": 14.0, "primary_link": 7.5,
    "secondary": 10.5, "secondary_link": 7.0,
    "tertiary": 8.0, "tertiary_link": 6.0,
    "residential": 6.0, "unclassified": 6.0, "living_street": 5.0,
    "service": 4.5, "busway": 7.0, "bus_guideway": 7.0,
    "pedestrian": 5.0, "footway": 2.5, "path": 2.0, "cycleway": 2.5,
    "steps": 2.5, "track": 3.0, "corridor": 3.0, "platform": 3.0,
    "construction": 6.0, "proposed": 6.0,
}

RAIL_TRACK_KINDS = {"rail", "subway", "light_rail", "tram", "monorail", "narrow_gauge"}
STATION_BUILDING_VALUES = {"train_station", "station", "transportation"}
GREEN_LANDUSE_VALUES = {"grass", "forest", "meadow", "village_green", "recreation_ground", "greenfield"}
GREEN_LEISURE_VALUES = {"park", "garden", "pitch", "playground", "golf_course", "nature_reserve"}
GREEN_NATURAL_VALUES = {"wood", "scrub", "grassland"}
WATERWAY_WIDTH_BY_CLASS_METERS = {"river": 30.0, "canal": 20.0, "stream": 5.0, "drain": 4.0, "ditch": 2.0}


def parse_meters(text_value):
    if text_value is None:
        return None
    cleaned_text = str(text_value).lower().replace("m", "").replace(",", ".").strip()
    try:
        return float(cleaned_text.split(";")[0])
    except ValueError:
        return None


def parse_integer(text_value):
    parsed_value = parse_meters(text_value)
    return int(parsed_value) if parsed_value is not None else None


def rounded_coordinates(coordinate_sequence):
    return [[round(x_meters, 2), round(y_meters, 2)] for x_meters, y_meters in coordinate_sequence]


def polygon_to_record_geometry(polygon):
    return {
        "exterior": rounded_coordinates(polygon.exterior.coords),
        "interiors": [rounded_coordinates(interior.coords) for interior in polygon.interiors],
    }


def iterate_polygons(geometry):
    if geometry is None or geometry.is_empty:
        return
    if isinstance(geometry, Polygon):
        yield geometry
    elif hasattr(geometry, "geoms"):
        for member_geometry in geometry.geoms:
            yield from iterate_polygons(member_geometry)


def iterate_lines(geometry):
    if geometry is None or geometry.is_empty:
        return
    if isinstance(geometry, LineString):
        yield geometry
    elif hasattr(geometry, "geoms"):
        for member_geometry in geometry.geoms:
            yield from iterate_lines(member_geometry)


class SiteProjector:
    def __init__(self, site):
        self.transformer = pyproj.Transformer.from_crs(
            "EPSG:4326", f"EPSG:{site['utm_epsg_code']}", always_xy=True
        )
        self.origin_easting, self.origin_northing = self.transformer.transform(
            site["center_longitude"], site["center_latitude"]
        )

    def project_point(self, longitude, latitude):
        easting, northing = self.transformer.transform(longitude, latitude)
        return (easting - self.origin_easting, northing - self.origin_northing)

    def project_way_geometry(self, way_geometry):
        longitudes = [vertex["lon"] for vertex in way_geometry if vertex is not None]
        latitudes = [vertex["lat"] for vertex in way_geometry if vertex is not None]
        if not longitudes:
            return []
        eastings, northings = self.transformer.transform(longitudes, latitudes)
        return [
            (easting - self.origin_easting, northing - self.origin_northing)
            for easting, northing in zip(eastings, northings)
        ]


def element_to_polygons(element, projector):
    """Closed way or multipolygon relation -> list of valid shapely polygons."""
    if element["type"] == "way":
        coordinates = projector.project_way_geometry(element.get("geometry", []))
        if len(coordinates) < 4 or coordinates[0] != coordinates[-1]:
            return []
        polygon = Polygon(coordinates)
        if not polygon.is_valid:
            polygon = shapely.make_valid(polygon)
        return [part for part in iterate_polygons(polygon) if part.area > 1.0]

    outer_lines = []
    inner_lines = []
    for member in element.get("members", []):
        if member.get("type") != "way" or "geometry" not in member:
            continue
        coordinates = projector.project_way_geometry(member["geometry"])
        if len(coordinates) < 2:
            continue
        if member.get("role") == "inner":
            inner_lines.append(LineString(coordinates))
        else:
            outer_lines.append(LineString(coordinates))
    if not outer_lines:
        return []
    outer_area = unary_union(list(polygonize(unary_union(outer_lines))))
    if inner_lines:
        inner_area = unary_union(list(polygonize(unary_union(inner_lines))))
        outer_area = outer_area.difference(inner_area)
    return [part for part in iterate_polygons(outer_area) if part.area > 1.0]


def building_height_and_levels(tags):
    height_meters = parse_meters(tags.get("height") or tags.get("building:height"))
    level_count = parse_integer(tags.get("building:levels"))
    height_is_measured = height_meters is not None or level_count is not None
    if height_meters is None and level_count is not None:
        height_meters = level_count * DEFAULT_STOREY_HEIGHT_METERS
    return height_meters, level_count, height_is_measured


def estimate_road_width_meters(tags):
    tagged_width = parse_meters(tags.get("width"))
    if tagged_width is not None and 1.0 <= tagged_width <= 80.0:
        return tagged_width
    lane_count = parse_integer(tags.get("lanes"))
    if lane_count is not None and 1 <= lane_count <= 12:
        return lane_count * LANE_WIDTH_METERS
    return ROAD_WIDTH_BY_CLASS_METERS.get(tags.get("highway"), 5.0)


def vertical_tags(tags):
    return {
        "layer": parse_integer(tags.get("layer")) or 0,
        "level": tags.get("level"),
        "is_tunnel": tags.get("tunnel") not in (None, "no"),
        "is_bridge": tags.get("bridge") not in (None, "no"),
        "is_covered": tags.get("covered") not in (None, "no"),
    }


def display_name(tags):
    return tags.get("name:en") or tags.get("name") or tags.get("ref")


def add_overture_buildings(site_key, projector, window, building_records):
    """Append Overture footprints that OpenStreetMap lacks. Returns how many were added."""
    supplementary_directory = project_paths.DATA_DIRECTORY / "overture"
    supplementary_files = [
        supplementary_file for supplementary_file in (
            supplementary_directory / f"{site_key}_buildings.json",       # Overture Maps
            supplementary_directory / f"{site_key}_gsi_buildings.json",   # GSI Japan (official, no heights)
        ) if supplementary_file.exists()
    ]
    if not supplementary_files:
        return 0
    supplementary_buildings = []
    for supplementary_file in supplementary_files:
        supplementary_buildings.extend(project_paths.load_json(supplementary_file)["buildings"])
    openstreetmap_footprints = [
        Polygon(record["exterior"], record.get("interiors") or []) for record in building_records
    ]
    footprint_index = shapely.STRtree(openstreetmap_footprints) if openstreetmap_footprints else None
    added_count = 0
    for building in supplementary_buildings:
        geographic_shape = shapely.geometry.shape(building["geometry"])
        local_shape = shapely.ops.transform(
            lambda longitude, latitude, elevation=None: projector.project_point(longitude, latitude),
            geographic_shape,
        )
        if not local_shape.is_valid:
            local_shape = shapely.make_valid(local_shape)
        for polygon in iterate_polygons(local_shape):
            if polygon.area < OVERTURE_MINIMUM_FOOTPRINT_SQUARE_METERS or not polygon.intersects(window):
                continue
            if footprint_index is not None:
                overlapping_area = sum(
                    polygon.intersection(openstreetmap_footprints[candidate_index]).area
                    for candidate_index in footprint_index.query(polygon)
                    if openstreetmap_footprints[candidate_index].is_valid
                )
                if overlapping_area > OVERTURE_DUPLICATE_OVERLAP_FRACTION * polygon.area:
                    continue
            height_meters = building.get("height_meters")
            floor_count = building.get("floor_count")
            if height_meters is None and floor_count:
                height_meters = floor_count * DEFAULT_STOREY_HEIGHT_METERS
            record = {
                "osm_id": f"supplement/{building['overture_id'][:24]}",
                "name": building.get("name"),
                "name_local": building.get("name"),
                "building_class": building.get("building_class") or "yes",
                "is_building_part": False,
                "is_station_building": False,
                "height_meters": height_meters,
                "level_count": floor_count,
                "height_is_measured": height_meters is not None,
                "minimum_height_meters": None,
                "layer": 0,
                "footprint_source": "+".join(building["source_datasets"]),
                "area_square_meters": round(polygon.area, 1),
            }
            record.update(polygon_to_record_geometry(polygon))
            building_records.append(record)
            added_count += 1
            # Later sources must not duplicate what an earlier source just added.
            openstreetmap_footprints.append(polygon)
        footprint_index = shapely.STRtree(openstreetmap_footprints) if openstreetmap_footprints else None
    return added_count


def apply_verified_heights(site_key, building_records):
    """Heights checked against published sources replace what the map says (01_survey/building_heights_verified.json).

    The file lists single buildings by their map id, and areas (an outline in local metres) in which every
    footprint of a given size range takes the same storeys and height, for estates whose towers carry no name.
    Returns how many buildings were changed.
    """
    if not VERIFIED_HEIGHTS_FILE.exists():
        return 0
    verified = project_paths.load_json(VERIFIED_HEIGHTS_FILE)
    if verified.get("site_key") != site_key:
        return 0
    heights_by_id = {entry["osm_id"]: entry for entry in verified.get("buildings", [])}
    areas = [(Polygon(area["outline"]), area) for area in verified.get("areas", [])]
    changed_count = 0
    for record in building_records:
        entry = heights_by_id.get(record["osm_id"])
        if entry is None and not record["is_building_part"]:
            footprint = Polygon(record["exterior"])
            for area_shape, area in areas:
                is_size_in_range = area.get("minimum_footprint_square_meters", 0.0) <= footprint.area <= area.get("maximum_footprint_square_meters", math.inf)
                if is_size_in_range and area_shape.contains(footprint.representative_point()):
                    entry = area
                    break
        if entry is None:
            continue
        record["height_meters"] = entry["height_meters"]
        record["level_count"] = entry.get("level_count")
        record["height_is_measured"] = True
        record["height_source"] = entry.get("status", "verified")
        changed_count += 1
    return changed_count


def build_layers_for_site(site_key, site):
    raw_payload = project_paths.load_json(project_paths.OSM_RAW_DIRECTORY / f"{site_key}.json")
    projector = SiteProjector(site)
    half_size_meters = site["window_half_size_meters"]
    window = box(-half_size_meters, -half_size_meters, half_size_meters, half_size_meters)

    layers = {
        "buildings": [], "platforms": [], "rail_tracks": [], "roads": [],
        "pedestrian_areas": [], "water": [], "green": [], "land_use": [],
        "parking": [], "points": [],
    }

    def add_polygon_records(layer_name, element, attributes, clip_to_window=True):
        for polygon in element_to_polygons(element, projector):
            if not polygon.intersects(window):
                continue
            output_geometry = polygon.intersection(window) if clip_to_window else polygon
            for output_polygon in iterate_polygons(output_geometry):
                if output_polygon.area < 1.0:
                    continue
                record = {"osm_id": f"{element['type']}/{element['id']}"}
                record.update(attributes)
                record["area_square_meters"] = round(output_polygon.area, 1)
                record.update(polygon_to_record_geometry(output_polygon))
                layers[layer_name].append(record)

    def add_line_records(layer_name, element, attributes):
        coordinates = projector.project_way_geometry(element.get("geometry", []))
        if len(coordinates) < 2:
            return
        clipped_geometry = LineString(coordinates).intersection(window)
        for line in iterate_lines(clipped_geometry):
            if line.length < 0.5:
                continue
            record = {"osm_id": f"way/{element['id']}"}
            record.update(attributes)
            record["length_meters"] = round(line.length, 1)
            record["points"] = rounded_coordinates(line.coords)
            layers[layer_name].append(record)

    for element in raw_payload.get("elements", []):
        tags = element.get("tags", {})
        element_type = element["type"]

        if element_type == "node":
            x_meters, y_meters = projector.project_point(element["lon"], element["lat"])
            if abs(x_meters) > half_size_meters or abs(y_meters) > half_size_meters:
                continue
            point_kind = tags.get("railway") or tags.get("amenity") or tags.get("highway")
            layers["points"].append({
                "osm_id": f"node/{element['id']}",
                "kind": point_kind,
                "is_subway": tags.get("station") == "subway" or tags.get("subway") == "yes" or point_kind == "subway_entrance",
                "name": display_name(tags),
                "name_local": tags.get("name"),
                "reference": tags.get("ref"),
                "position": [round(x_meters, 2), round(y_meters, 2)],
            })
            continue

        is_closed_way = (
            element_type == "way"
            and len(element.get("geometry", [])) >= 4
            and element["geometry"][0] == element["geometry"][-1]
        )
        is_area = element_type == "relation" or is_closed_way

        if ("building" in tags or "building:part" in tags) and is_area:
            height_meters, level_count, height_is_measured = building_height_and_levels(tags)
            building_class = tags.get("building") or tags.get("building:part")
            add_polygon_records("buildings", element, {
                "name": display_name(tags),
                "name_local": tags.get("name"),
                "building_class": building_class,
                "is_building_part": "building" not in tags,
                "is_station_building": (
                    building_class in STATION_BUILDING_VALUES
                    or tags.get("railway") == "station"
                    or tags.get("public_transport") == "station"
                ),
                "height_meters": height_meters,
                "level_count": level_count,
                "height_is_measured": height_is_measured,
                "minimum_height_meters": parse_meters(tags.get("min_height")),
                "layer": parse_integer(tags.get("layer")) or 0,
            }, clip_to_window=False)
            continue

        if tags.get("railway") == "platform" or tags.get("public_transport") == "platform":
            platform_attributes = {
                "name": display_name(tags),
                "reference": tags.get("ref"),
                "is_subway": tags.get("subway") == "yes" or tags.get("station") == "subway",
                "is_bus": tags.get("bus") == "yes" or tags.get("highway") == "platform",
            }
            platform_attributes.update(vertical_tags(tags))
            if is_area:
                platform_attributes["geometry_kind"] = "polygon"
                add_polygon_records("platforms", element, platform_attributes)
            elif element_type == "way":
                platform_attributes["geometry_kind"] = "line"
                add_line_records("platforms", element, platform_attributes)
            continue

        if tags.get("railway") in RAIL_TRACK_KINDS and element_type == "way":
            track_attributes = {
                "kind": tags["railway"],
                "name": display_name(tags),
                "service": tags.get("service"),
                "usage": tags.get("usage"),
                "is_high_speed": tags.get("highspeed") == "yes",
                "gauge_millimeters": parse_integer(tags.get("gauge")),
            }
            track_attributes.update(vertical_tags(tags))
            add_line_records("rail_tracks", element, track_attributes)
            continue

        if "highway" in tags and element_type == "way":
            if is_closed_way and (tags.get("area") == "yes" or tags["highway"] == "pedestrian" and tags.get("area") != "no" and tags.get("junction") is None and "name" not in tags):
                add_polygon_records("pedestrian_areas", element, {
                    "name": display_name(tags), "highway_class": tags["highway"],
                })
                continue
            road_attributes = {
                "highway_class": tags["highway"],
                "name": display_name(tags),
                "name_local": tags.get("name"),
                "width_meters": estimate_road_width_meters(tags),
                "lane_count": parse_integer(tags.get("lanes")),
                "is_one_way": tags.get("oneway") == "yes",
            }
            road_attributes.update(vertical_tags(tags))
            add_line_records("roads", element, road_attributes)
            continue

        if tags.get("natural") == "water" and is_area:
            add_polygon_records("water", element, {"name": display_name(tags), "geometry_kind": "polygon"})
            continue
        if "waterway" in tags and element_type == "way" and not is_closed_way:
            add_line_records("water", element, {
                "name": display_name(tags),
                "geometry_kind": "line",
                "waterway_class": tags["waterway"],
                "width_meters": parse_meters(tags.get("width"))
                or WATERWAY_WIDTH_BY_CLASS_METERS.get(tags["waterway"], 5.0),
                "is_tunnel": tags.get("tunnel") not in (None, "no"),
            })
            continue

        if tags.get("amenity") == "parking" and is_area:
            add_polygon_records("parking", element, {
                "name": display_name(tags),
                "parking_type": tags.get("parking"),
                "capacity": parse_integer(tags.get("capacity")),
            })
            continue

        is_green = (
            tags.get("landuse") in GREEN_LANDUSE_VALUES
            or tags.get("leisure") in GREEN_LEISURE_VALUES
            or tags.get("natural") in GREEN_NATURAL_VALUES
        )
        if is_green and is_area:
            add_polygon_records("green", element, {
                "name": display_name(tags),
                "green_class": tags.get("leisure") or tags.get("landuse") or tags.get("natural"),
            })
            continue

        if "landuse" in tags and is_area:
            add_polygon_records("land_use", element, {
                "name": display_name(tags), "land_use_class": tags["landuse"],
            })
            continue

        if tags.get("amenity") in ("bus_station", "taxi") and is_area:
            add_polygon_records("land_use", element, {
                "name": display_name(tags), "land_use_class": tags["amenity"],
            })

    supplementary_building_count = add_overture_buildings(site_key, projector, window, layers["buildings"])
    verified_height_count = apply_verified_heights(site_key, layers["buildings"])
    if verified_height_count:
        print(f"[{site_key}] {verified_height_count} buildings take their height from {VERIFIED_HEIGHTS_FILE.name}", flush=True)

    site_layers = {
        "site_key": site_key,
        "display_name": site["display_name"],
        "center_latitude": site["center_latitude"],
        "center_longitude": site["center_longitude"],
        "utm_epsg_code": site["utm_epsg_code"],
        "origin_easting": round(projector.origin_easting, 3),
        "origin_northing": round(projector.origin_northing, 3),
        "window_half_size_meters": half_size_meters,
        "data_credit": "© OpenStreetMap contributors (ODbL); supplementary footprints Overture Maps Foundation",
        "supplementary_building_count": supplementary_building_count,
        "layers": layers,
    }
    project_paths.save_json(project_paths.SITE_LAYERS_DIRECTORY / f"{site_key}.json", site_layers)
    layer_summary = ", ".join(f"{layer_name} {len(records)}" for layer_name, records in layers.items())
    print(f"[{site_key}] {layer_summary} (of which {supplementary_building_count} supplementary footprints)", flush=True)


def main():
    site_config = project_paths.load_site_config()
    requested_site_keys = sys.argv[1:] or list(site_config["sites"].keys())
    for site_key in requested_site_keys:
        build_layers_for_site(site_key, site_config["sites"][site_key])


if __name__ == "__main__":
    main()
