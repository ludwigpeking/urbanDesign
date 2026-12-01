"""Survey of the current scheme, written in the sketch-board protocol.

Reads the OpenStreetMap layers of Beijing South (data/sites/beijing_south.json)
and writes 04_sketchboard/sketches/existing.json: platforms, tracks, the oval
roof, the elevated ring viaduct, ground driveways, bus bays, both metro lines.
Because the survey uses the same element types and levels as a design sketch,
it can be opened in the sketch board, corrected by hand, measured by the same
specification sheet and converted to USD by the same builder.

What OpenStreetMap does not contain (interior halls, parking floors) is added
as clearly labelled approximations — see APPROXIMATION NOTES below and the
'source' field of each element. Redraw them in the sketch board when a measured
plan is available.

Usage:  python 01_survey/build_existing_sketch.py
"""

import math
import pathlib
import sys

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))

from station_toolkit import project_paths, solid_geometry  # noqa: E402

SITE_KEY = "beijing_south"

# APPROXIMATION NOTES
# The waiting hall (L2) and the transfer hall (B1) sit in the middle of the oval,
# across all platforms; car parks flank the transfer hall on B1. Their real
# outlines are not in OpenStreetMap, so the oval is split by a band along the
# track axis: the central band is hall, the two outer caps are canopy / parking.
CENTRAL_HALL_HALF_LENGTH_ALONG_TRACKS_METERS = 95.0
ELEVATED_HALL_KERB_SETBACK_METERS = 14.0
OVAL_ROOF_CLEAR_HEIGHT_ABOVE_PLATFORM_METERS = 20.0  # eaves; the crown reaches 40 m
STATION_TRACK_CLIP_RADIUS_METERS = 780.0
METRO_TRACK_CLIP_RADIUS_METERS = 650.0
METRO_ISLAND_PLATFORM_WIDTH_METERS = 12.0
METRO_PLATFORM_SEARCH_DISTANCE_METERS = 40.0
VIADUCT_SEARCH_RADIUS_METERS = 520.0
VIADUCT_DECK_WIDTH_METERS = 9.0
BUS_BAY_WIDTH_METERS = 6.0
SITE_BOUNDARY_MARGIN_METERS = 25.0
GROUND_DRIVEWAY_CLASSES = {"service", "tertiary", "tertiary_link", "unclassified", "residential", "secondary_link"}

METRO_LEVEL_BY_LINE_NAME_FRAGMENT = {"4": "B2", "14": "B3"}


def rounded_points(coordinate_sequence):
    return [[round(x_meters, 2), round(y_meters, 2)] for x_meters, y_meters in coordinate_sequence]


def outline_points(polygon):
    return rounded_points(polygon.exterior.coords[:-1])


def iterate_lines(geometry):
    if geometry is None or geometry.is_empty:
        return
    if geometry.geom_type == "LineString":
        yield geometry
    elif hasattr(geometry, "geoms"):
        for member_geometry in geometry.geoms:
            yield from iterate_lines(member_geometry)


def metro_level_key(track_name):
    digits = "".join(character for character in str(track_name or "") if character.isdigit())
    return METRO_LEVEL_BY_LINE_NAME_FRAGMENT.get(digits)


def main():
    site_layers = project_paths.load_site_layers(SITE_KEY)
    site_config = project_paths.load_site_config()["sites"][SITE_KEY]
    protocol = project_paths.load_sketch_protocol()
    layers = site_layers["layers"]
    levels = (
        project_paths.load_json(project_paths.EXISTING_LEVELS_FILE)["levels"]
        if project_paths.EXISTING_LEVELS_FILE.exists() else protocol["default_levels"]
    )

    elements = []
    counters = {}

    def add_element(element_type, level_key, points, name, source, **extra_fields):
        counters[element_type] = counters.get(element_type, 0) + 1
        element = {
            "id": f"existing_{element_type}_{counters[element_type]:03d}",
            "element_type": element_type,
            "level_key": level_key,
            "name": name,
            "status": "existing",
            "source": source,
            "points": points,
        }
        element.update({key: value for key, value in extra_fields.items() if value is not None})
        elements.append(element)
        return element

    # --- the oval station building -------------------------------------------------
    station_buildings = [building for building in layers["buildings"] if building["is_station_building"]]
    station_record = max(station_buildings, key=lambda building: building["area_square_meters"])
    oval = solid_geometry.polygon_from_record(station_record)
    oval_center = oval.centroid

    track_azimuth_radians = math.radians(site_config["track_azimuth_degrees"])
    along_track = (math.sin(track_azimuth_radians), math.cos(track_azimuth_radians))
    across_track = (math.cos(track_azimuth_radians), -math.sin(track_azimuth_radians))
    half_length = CENTRAL_HALL_HALF_LENGTH_ALONG_TRACKS_METERS
    far_distance = 2000.0
    central_band = Polygon([
        (
            oval_center.x + along_sign * half_length * along_track[0] + across_sign * far_distance * across_track[0],
            oval_center.y + along_sign * half_length * along_track[1] + across_sign * far_distance * across_track[1],
        )
        for along_sign, across_sign in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ])
    central_hall = oval.intersection(central_band)
    outer_caps = list(solid_geometry.iterate_polygons(oval.difference(central_band)))

    add_element(
        "canopy", "G", outline_points(oval), "Oval roof (whole station envelope)",
        f"OpenStreetMap {station_record['osm_id']}",
        base_offset_meters=OVAL_ROOF_CLEAR_HEIGHT_ABOVE_PLATFORM_METERS,
        note="Outline is surveyed; roof height is approximate.",
    )
    # The elevated ring viaduct runs under the roof on both sides of the waiting hall,
    # so the area it encloses (minus the kerb zone) is a better hall outline than the band.
    ring_road_lines = [
        LineString(road["points"]) for road in layers["roads"]
        if road["is_bridge"] and road["highway_class"] not in ("footway", "steps", "path", "cycleway")
    ]
    enclosed_areas = [
        area for area in polygonize(unary_union(ring_road_lines)) if area.contains(Point(oval_center.x, oval_center.y))
    ]
    elevated_hall = central_hall
    elevated_hall_source = "approximation: central band of the OSM oval"
    if enclosed_areas:
        candidate_hall = max(enclosed_areas, key=lambda area: area.area).buffer(-ELEVATED_HALL_KERB_SETBACK_METERS)
        candidate_parts = list(solid_geometry.iterate_polygons(candidate_hall))
        if candidate_parts:
            elevated_hall = max(candidate_parts, key=lambda part: part.area).simplify(1.0)
            elevated_hall_source = (
                "approximation: area enclosed by the OSM ring viaduct, set back "
                f"{ELEVATED_HALL_KERB_SETBACK_METERS:.0f} m for kerb and drop-off lanes"
            )
    add_element(
        "concourse", "L2", outline_points(elevated_hall), "Elevated departure / waiting hall",
        elevated_hall_source, program="station",
        note="APPROXIMATE outline. Real hall plan to be traced.",
    )
    add_element(
        "concourse", "B1", outline_points(central_hall), "Transfer hall / arrivals",
        "approximation: central band of the OSM oval", program="station",
        note="APPROXIMATE outline. Arrivals, metro transfer, taxi pick-up.",
    )
    for cap_index, cap_polygon in enumerate(outer_caps):
        side_name = "north-east" if cap_polygon.centroid.x > oval_center.x else "south-west"
        add_element(
            "parking", "B1", outline_points(cap_polygon), f"Underground car park ({side_name})",
            "approximation: outer cap of the OSM oval", program="parking", floor_count=1,
            note="APPROXIMATE outline.",
        )

    # --- platforms -----------------------------------------------------------------
    surface_platforms = [
        platform for platform in layers["platforms"]
        if platform["geometry_kind"] == "polygon" and not platform["is_subway"] and not platform["is_bus"]
        and platform["area_square_meters"] > 2000
    ]
    surface_platforms.sort(key=lambda platform: str(platform["name"]))
    for platform in surface_platforms:
        polygon = solid_geometry.polygon_from_record(platform)
        add_element(
            "platform", "G", outline_points(polygon), platform["name"] or "Platform",
            f"OpenStreetMap {platform['osm_id']}",
        )

    # --- main-line tracks ----------------------------------------------------------
    station_disc = Point(0, 0).buffer(STATION_TRACK_CLIP_RADIUS_METERS, quad_segs=32)
    for track in layers["rail_tracks"]:
        if track["kind"] != "rail" or track["is_tunnel"]:
            continue
        for line in iterate_lines(LineString(track["points"]).intersection(station_disc)):
            if line.length < 5:
                continue
            add_element(
                "track", "G", rounded_points(line.coords), track["name"] or track["service"] or "Track",
                f"OpenStreetMap {track['osm_id']}", width_meters=3.4,
                note="on viaduct" if track["is_bridge"] else None,
            )

    # --- metro lines and platforms -------------------------------------------------
    metro_disc = Point(0, 0).buffer(METRO_TRACK_CLIP_RADIUS_METERS, quad_segs=32)
    metro_track_lines = []
    for track in layers["rail_tracks"]:
        level_key = metro_level_key(track["name"]) if track["kind"] == "subway" else None
        if level_key is None:
            continue
        for line in iterate_lines(LineString(track["points"]).intersection(metro_disc)):
            if line.length < 5:
                continue
            metro_track_lines.append((line, level_key, track["name"]))
            add_element(
                "track", level_key, rounded_points(line.coords), track["name"],
                f"OpenStreetMap {track['osm_id']}", width_meters=4.5, note="metro tunnel",
            )
    platform_edges_by_level = {}
    for platform in layers["platforms"]:
        if platform["geometry_kind"] != "line" or platform["length_meters"] < 100:
            continue
        platform_line = LineString(platform["points"])
        if platform_line.distance(Point(0, 0)) > METRO_TRACK_CLIP_RADIUS_METERS:
            continue
        # The two lines cross under the station, so the closest approach is near zero for
        # both. A platform edge belongs to the line it runs alongside: compare the largest
        # distance from any point of the edge to each track.
        sample_points = [
            platform_line.interpolate(sample_fraction, normalized=True)
            for sample_fraction in (0.0, 0.25, 0.5, 0.75, 1.0)
        ]
        nearest_distance, nearest_level_key = min(
            (max(sample_point.distance(track_line) for sample_point in sample_points), level_key)
            for track_line, level_key, _ in metro_track_lines
        )
        if nearest_distance <= METRO_PLATFORM_SEARCH_DISTANCE_METERS:
            platform_edges_by_level.setdefault(nearest_level_key, []).append(platform_line)
    for level_key, platform_edges in platform_edges_by_level.items():
        island = unary_union(platform_edges).convex_hull.buffer(1.0, join_style="mitre")
        if island.area < 200:
            island = unary_union(platform_edges).buffer(METRO_ISLAND_PLATFORM_WIDTH_METERS / 2, cap_style="flat")
        for island_polygon in solid_geometry.iterate_polygons(island):
            add_element(
                "platform", level_key, outline_points(island_polygon),
                f"Metro Line {'4' if level_key == 'B2' else '14'} platform",
                "OpenStreetMap platform edges (hull)",
            )

    # --- elevated ring viaduct (drop-off level) and site boundary --------------------
    viaduct_lines = []
    for road in layers["roads"]:
        if not road["is_bridge"] or road["highway_class"] in ("footway", "steps", "path", "cycleway"):
            continue
        road_line = LineString(road["points"])
        if road_line.hausdorff_distance(Point(0, 0)) > VIADUCT_SEARCH_RADIUS_METERS:
            continue
        viaduct_lines.append(road_line)
        add_element(
            "driveway", "L2", rounded_points(road_line.coords), road["name_local"] or "Elevated ring viaduct",
            f"OpenStreetMap {road['osm_id']}", width_meters=VIADUCT_DECK_WIDTH_METERS,
            note="one-way" if road["is_one_way"] else None,
        )

    site_boundary = unary_union([oval] + viaduct_lines).convex_hull.buffer(
        SITE_BOUNDARY_MARGIN_METERS, quad_segs=4
    ).simplify(5.0)
    elements.insert(0, {
        "id": "existing_site_boundary_001",
        "element_type": "site_boundary",
        "level_key": "G",
        "applies_to_all_levels": True,
        "name": "Station precinct (approximate)",
        "status": "existing",
        "source": "approximation: hull of the oval and the ring viaduct + 25 m",
        "note": "APPROXIMATE. Replace with the planning red line.",
        "points": outline_points(site_boundary),
    })

    # --- ground driveways inside the precinct ----------------------------------------
    for road in layers["roads"]:
        if road["is_bridge"] or road["is_tunnel"] or road["highway_class"] not in GROUND_DRIVEWAY_CLASSES:
            continue
        for line in iterate_lines(LineString(road["points"]).intersection(site_boundary)):
            if line.length < 15:
                continue
            add_element(
                "driveway", "G", rounded_points(line.coords), road["name_local"] or "Ground driveway",
                f"OpenStreetMap {road['osm_id']}", width_meters=road["width_meters"],
            )
    for road in layers["roads"]:
        if not road["is_tunnel"] or road["highway_class"] in ("footway", "steps", "path", "cycleway"):
            continue
        for line in iterate_lines(LineString(road["points"]).intersection(site_boundary)):
            if line.length < 15:
                continue
            add_element(
                "driveway", "B1", rounded_points(line.coords), road["name_local"] or "Underground driveway",
                f"OpenStreetMap {road['osm_id']}", width_meters=road["width_meters"],
            )

    # --- bus bays --------------------------------------------------------------------
    for platform in layers["platforms"]:
        if platform["geometry_kind"] != "line" or platform["length_meters"] >= 100:
            continue
        platform_line = LineString(platform["points"])
        if not platform_line.intersects(site_boundary.buffer(150)):
            continue
        bay = platform_line.buffer(BUS_BAY_WIDTH_METERS / 2, cap_style="flat")
        add_element(
            "dropoff", "G", outline_points(bay), "Bus bay", f"OpenStreetMap {platform['osm_id']}",
        )

    # --- point features ----------------------------------------------------------------
    for point in layers["points"]:
        if not Point(point["position"]).within(site_boundary.buffer(120)):
            continue
        if point["kind"] in ("taxi", "bus_station"):
            add_element(
                "note", "G", [point["position"]], point["name_local"] or point["kind"],
                f"OpenStreetMap {point['osm_id']}", text=point["name_local"] or point["kind"],
            )
        elif point["kind"] == "subway_entrance":
            add_element(
                "entrance", "G", [point["position"]],
                f"Metro entrance {point['reference'] or ''}".strip(), f"OpenStreetMap {point['osm_id']}",
            )

    sketch = {
        "protocol_version": protocol["protocol_version"],
        "sketch_name": "existing",
        "sketch_role": "existing_survey",
        "description": "Beijing South Station as it is now (OpenStreetMap geometry + labelled approximations).",
        "site_key": SITE_KEY,
        "coordinate_frame": {
            "utm_epsg_code": site_layers["utm_epsg_code"],
            "origin_easting": site_layers["origin_easting"],
            "origin_northing": site_layers["origin_northing"],
            "track_azimuth_degrees": site_config["track_azimuth_degrees"],
        },
        "levels": levels,
        "elements": elements,
    }
    output_file = project_paths.SKETCHES_DIRECTORY / "existing.json"
    project_paths.save_json(output_file, sketch, indent=1)
    summary = ", ".join(f"{element_type} {count}" for element_type, count in sorted(counters.items()))
    print(f"wrote {output_file} — {len(elements)} elements ({summary})")
    print(f"site boundary {site_boundary.area / 10000:.1f} ha, oval {oval.area:,.0f} square metres")


if __name__ == "__main__":
    main()
