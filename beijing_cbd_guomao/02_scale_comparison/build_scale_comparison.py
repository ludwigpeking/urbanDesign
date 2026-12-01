"""Scale comparison of the Beijing CBD (Guomao) with seven world business districts.

Everything is drawn in metres at one common scale, north up, each district centred
in its own 3 km window. The outline of the Beijing CBD (3.99 square kilometres) is
dashed on top of every other district.

Outputs (in 02_scale_comparison/):
  scale_comparison_figure_ground.png  buildings on white, coloured by height
  scale_comparison_aerial.png         aerial photos
  scale_overlay.png                   every district's buildings laid over the Beijing CBD
  scale_comparison.md / .csv          measured quantities + published figures (district_facts.json)
  beijing_cbd_boundary.json           the CBD outline built from the four bounding roads

Usage:  python 02_scale_comparison/build_scale_comparison.py
"""

import csv
import math
import pathlib
import statistics
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import shapely  # noqa: E402
from matplotlib import patheffects  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch, PathPatch  # noqa: E402
from matplotlib.path import Path  # noqa: E402
from PIL import Image  # noqa: E402
from shapely.geometry import LineString, Point, Polygon  # noqa: E402
import pyproj  # noqa: E402
from shapely.ops import polygonize, unary_union  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))

from station_toolkit import project_paths, solid_geometry  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "Yu Gothic", "SimHei", "DejaVu Sans"]

STUDY_SITE_KEY = "beijing_cbd"
# The origin of the Beijing data is the Guomao interchange, which lies in the south-west of the CBD.
# Its panel and its measurement circle are centred on this point instead (metres east, north of Guomao),
# so that the whole CBD is inside the panel.
STUDY_PANEL_CENTER_METERS = (150.0, 300.0)
PANEL_HALF_SIZE_METERS = 1500.0
MEASUREMENT_RADIUS_METERS = 1000.0
PANEL_COLUMN_COUNT = 4
SCALE_BAR_LENGTH_METERS = 500.0

# Streets that carry the public street network; paths inside blocks are left out.
STREET_CLASSES = {
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link", "secondary", "secondary_link",
    "tertiary", "tertiary_link", "residential", "unclassified", "living_street", "pedestrian", "busway",
}
MINIMUM_BLOCK_AREA_SQUARE_METERS = 1500.0
JUNCTION_MERGE_DISTANCE_METERS = 30.0
STATION_MERGE_DISTANCE_METERS = 250.0

HEIGHT_CLASSES = [
    # lowest height of the class in metres, colour, legend label
    (200.0, "#C1121F", "200 m and taller"),
    (150.0, "#F3722C", "150 – 200 m"),
    (100.0, "#F9C74F", "100 – 150 m"),
    (0.0, "#1B1B1B", "lower than 100 m, or height not recorded"),
]
COLOR_WATER = "#BFD9EA"
COLOR_GREEN = "#D5E8C8"
COLOR_STREET = "#9A9A9A"
COLOR_RAILWAY = "#5B5B8C"
COLOR_STUDY_OUTLINE = "#00A6D6"
COLOR_STUDY_BUILDING = "#8C8C8C"
COLOR_OVERLAID_BUILDING = "#D1495B"
COLOR_STUDY_RAIL = "#2B2B2B"
COLOR_OVERLAID_RAIL = "#7A0019"

# The four bounding roads of the 3.99 square kilometre CBD, as named in OpenStreetMap.
STUDY_BOUNDARY_ROAD_NAMES = {
    "west": ["东大桥路"],
    "east": ["西大望路"],
    # Chaoyang Road; OpenStreetMap names its first stretch (Dongdaqiao to the 3rd Ring) Chaoyangmenwai Street.
    "north": ["朝阳路", "朝阳门外大街"],
    "south": ["通惠河"],   # the river itself, taken from the water layer
}
BOUNDARY_ROAD_EXTENSION_METERS = 700.0


def polygon_patch(polygon, **patch_style):
    path_vertices = []
    path_codes = []
    for ring in [polygon.exterior] + list(polygon.interiors):
        ring_points = list(ring.coords)
        path_vertices.extend(ring_points)
        path_codes.extend([Path.MOVETO] + [Path.LINETO] * (len(ring_points) - 2) + [Path.CLOSEPOLY])
    return PathPatch(Path(path_vertices, path_codes), **patch_style)


def shift_site_layers(site_layers, shift_east_meters, shift_north_meters):
    """Moves every coordinate of the layers, so that a chosen point becomes the centre (0, 0)."""
    def shifted(points):
        return [[point[0] + shift_east_meters, point[1] + shift_north_meters] for point in points]

    for records in site_layers["layers"].values():
        for record in records:
            if "exterior" in record:
                record["exterior"] = shifted(record["exterior"])
                record["interiors"] = [shifted(interior) for interior in record.get("interiors") or []]
            if "points" in record:
                record["points"] = shifted(record["points"])
            if "position" in record:
                record["position"] = shifted([record["position"]])[0]
    site_layers["panel_shift_meters"] = (-shift_east_meters, -shift_north_meters)


def load_available_sites():
    site_config = project_paths.load_site_config()
    available_sites = {}
    for site_key in site_config["sites"]:
        layers_file = project_paths.SITE_LAYERS_DIRECTORY / f"{site_key}.json"
        if layers_file.exists():
            available_sites[site_key] = project_paths.load_json(layers_file)
            if site_key == STUDY_SITE_KEY:
                shift_site_layers(available_sites[site_key], -STUDY_PANEL_CENTER_METERS[0], -STUDY_PANEL_CENTER_METERS[1])
        else:
            print(f"[{site_key}] no site layers yet — skipped")
    return available_sites


def load_signature_building_heights():
    """Published heights of the signature towers, as (x, y, height) in the Beijing local frame."""
    facts_file = project_paths.SURVEY_DIRECTORY / "signature_buildings_facts.json"
    if not facts_file.exists():
        return []
    import pyproj

    site = project_paths.load_site_config()["sites"][STUDY_SITE_KEY]
    transformer = pyproj.Transformer.from_crs("EPSG:4326", f"EPSG:{site['utm_epsg_code']}", always_xy=True)
    origin_easting, origin_northing = transformer.transform(site["center_longitude"], site["center_latitude"])
    located_heights = []
    for building in project_paths.load_json(facts_file)["buildings"]:
        height_meters = building.get("architectural_height_meters")
        if not height_meters or building.get("latitude") is None or building.get("longitude") is None:
            continue
        easting, northing = transformer.transform(building["longitude"], building["latitude"])
        located_heights.append((
            easting - origin_easting - STUDY_PANEL_CENTER_METERS[0],
            northing - origin_northing - STUDY_PANEL_CENTER_METERS[1], float(height_meters),
        ))
    return located_heights


def building_footprints_with_heights(site_layers, published_heights=()):
    """List of (polygon, height in metres or None) for whole buildings.

    A building without a height of its own takes the height of the tallest building part inside it,
    and a published height where a signature tower stands on it.
    """
    footprints = []
    part_shapes = []
    part_heights = []
    for building in site_layers["layers"]["buildings"]:
        polygon = solid_geometry.polygon_from_record(building)
        if polygon.is_empty:
            continue
        # Underground station halls and basements are mapped as buildings with a layer below ground
        # (Grand Central's train shed reaches under ten blocks of Park Avenue); they are not built form.
        if (building.get("layer") or 0) < 0:
            continue
        if building["is_building_part"]:
            if building["height_meters"]:
                part_shapes.append(polygon.representative_point())
                part_heights.append(building["height_meters"])
            continue
        footprints.append([polygon, building["height_meters"]])
    if not footprints:
        return []
    footprint_index = shapely.STRtree([footprint[0] for footprint in footprints])
    for part_point, part_height in zip(part_shapes, part_heights):
        containing_positions = list(footprint_index.query(part_point, predicate="within"))
        if containing_positions:
            # Only the building the part belongs to: the smallest outline around it.
            smallest_position = min(containing_positions, key=lambda position: footprints[position][0].area)
            footprints[smallest_position][1] = max(footprints[smallest_position][1] or 0.0, part_height)
    for x_meters, y_meters, published_height in published_heights:
        tower_point = Point(x_meters, y_meters)
        containing_positions = list(footprint_index.query(tower_point, predicate="within"))
        if not containing_positions:
            nearest_position = footprint_index.nearest(tower_point)
            if footprints[nearest_position][0].distance(tower_point) > 40.0:
                continue
            containing_positions = [nearest_position]
        smallest_position = min(containing_positions, key=lambda position: footprints[position][0].area)
        footprints[smallest_position][1] = max(footprints[smallest_position][1] or 0.0, published_height)
    return [(polygon, height_meters) for polygon, height_meters in footprints]


def color_for_height(height_meters):
    for lowest_height_meters, color, _ in HEIGHT_CLASSES:
        if (height_meters or 0.0) >= lowest_height_meters:
            return color
    return HEIGHT_CLASSES[-1][1]


def street_records(site_layers):
    return [
        road for road in site_layers["layers"]["roads"]
        if road["highway_class"] in STREET_CLASSES and not road["is_tunnel"]
    ]


def build_study_boundary(study_layers):
    """The CBD outline: the block of land enclosed by its four bounding roads and the river."""
    named_lines = {side: [] for side in STUDY_BOUNDARY_ROAD_NAMES}
    for road in study_layers["layers"]["roads"]:
        for side in ("west", "east", "north"):
            if any(accepted_name in (road.get("name_local") or "") for accepted_name in STUDY_BOUNDARY_ROAD_NAMES[side]):
                named_lines[side].append(LineString(road["points"]))
    for water in study_layers["layers"]["water"]:
        water_name = water.get("name") or ""
        if water.get("geometry_kind") == "line" and ("Tonghui" in water_name or "通惠河" in water_name):
            named_lines["south"].append(LineString(water["points"]))
    missing_sides = [side for side, lines in named_lines.items() if not lines]
    if missing_sides:
        print(f"CBD boundary: no line found for the {missing_sides} side — boundary not drawn")
        return None
    # Dongdaqiao Road and Xidawang Road stop short of the river and of Chaoyang Road:
    # each is carried straight on, north and south, until it meets them.
    for side in ("west", "east"):
        side_points = [point for line in named_lines[side] for point in line.coords]
        southern_point = min(side_points, key=lambda point: point[1])
        northern_point = max(side_points, key=lambda point: point[1])
        named_lines[side].append(LineString([southern_point, (southern_point[0], southern_point[1] - BOUNDARY_ROAD_EXTENSION_METERS)]))
        named_lines[side].append(LineString([northern_point, (northern_point[0], northern_point[1] + BOUNDARY_ROAD_EXTENSION_METERS)]))
    # Each side becomes one band wide enough to close the two carriageways and small gaps.
    side_bands = [unary_union(lines).buffer(35.0) for lines in named_lines.values()]
    enclosed_candidates = [
        candidate for candidate in solid_geometry.iterate_polygons(
            Point(0, 0).buffer(4000.0).difference(unary_union(side_bands))
        )
    ]
    enclosed_candidates = [candidate for candidate in enclosed_candidates if candidate.contains(Point(0.0, 0.0))]
    if not enclosed_candidates or enclosed_candidates[0].area > 8.0e6:
        print("CBD boundary: the four roads do not close a block — boundary not drawn")
        return None
    # Grow back to the road centre lines and drop the holes left by inner pieces of the same roads.
    boundary = Polygon(enclosed_candidates[0].buffer(35.0).exterior)
    project_paths.save_json(project_paths.COMPARISON_DIRECTORY / "beijing_cbd_boundary.json", {
        "note": "Outline of the Beijing CBD (Dongdaqiao Road, Chaoyang Road, Xidawang Road, Tonghui River) "
                "built from OpenStreetMap centre lines, in metres east / north of the Guomao interchange.",
        "area_square_meters": round(boundary.area),
        "exterior": [
            [round(x_meters + STUDY_PANEL_CENTER_METERS[0], 1), round(y_meters + STUDY_PANEL_CENTER_METERS[1], 1)]
            for x_meters, y_meters in boundary.exterior.coords
        ],
    }, indent=1)
    print(f"CBD boundary: {boundary.area / 1e6:.2f} square kilometres")
    return boundary


def measure_site(site_layers, footprints):
    """Quantities measured from the map data inside a 1 km radius of the district centre."""
    measurement_disc = Point(0, 0).buffer(MEASUREMENT_RADIUS_METERS, quad_segs=32)
    disc_area_square_kilometers = measurement_disc.area / 1e6

    clipped_footprints = []
    footprint_areas = []
    recorded_height_count = 0
    counted_building_count = 0
    count_by_lowest_height = {lowest_height: 0 for lowest_height, _, _ in HEIGHT_CLASSES[:-1]}
    for polygon, height_meters in footprints:
        if not polygon.representative_point().within(measurement_disc):
            continue
        counted_building_count += 1
        clipped_footprints.append(polygon.intersection(measurement_disc))
        footprint_areas.append(polygon.area)
        if height_meters:
            recorded_height_count += 1
            for lowest_height in count_by_lowest_height:
                if height_meters >= lowest_height:
                    count_by_lowest_height[lowest_height] += 1
    built_area_square_meters = unary_union(clipped_footprints).area if clipped_footprints else 0.0

    street_lines = []
    street_surfaces = []
    for road in street_records(site_layers):
        line = LineString(road["points"])
        if not line.intersects(measurement_disc):
            continue
        street_lines.append(line)
        street_surfaces.append(line.buffer(road["width_meters"] / 2, cap_style="flat"))
    street_network = unary_union(street_lines).intersection(measurement_disc) if street_lines else LineString()
    street_surface = unary_union(street_surfaces).intersection(measurement_disc) if street_surfaces else Polygon()

    # Blocks: the land left between the street surfaces. Slivers (medians, traffic islands) are dropped.
    block_areas = sorted(
        block.area for block in solid_geometry.iterate_polygons(measurement_disc.difference(street_surface))
        if block.area >= MINIMUM_BLOCK_AREA_SQUARE_METERS and not block.intersects(measurement_disc.exterior)
    )
    typical_block_area = None
    if block_areas:
        # Area-weighted median: half of the block land lies in blocks at least this large.
        half_of_block_land = sum(block_areas) / 2
        accumulated_area = 0.0
        for block_area in block_areas:
            accumulated_area += block_area
            if accumulated_area >= half_of_block_land:
                typical_block_area = block_area
                break

    # Junctions: places where three or more street pieces meet; nearby ones (two carriageways) count once.
    end_point_counts = {}
    for line in solid_geometry_lines(unary_union(street_lines)) if street_lines else []:
        for end_point in (line.coords[0], line.coords[-1]):
            rounded_point = (round(end_point[0], 1), round(end_point[1], 1))
            end_point_counts[rounded_point] = end_point_counts.get(rounded_point, 0) + 1
    junction_points = [
        Point(rounded_point) for rounded_point, piece_count in end_point_counts.items()
        if piece_count >= 3 and Point(rounded_point).within(measurement_disc)
    ]
    junction_count = 0
    if junction_points:
        merged_junctions = unary_union([point.buffer(JUNCTION_MERGE_DISTANCE_METERS / 2) for point in junction_points])
        junction_count = len(list(solid_geometry.iterate_polygons(merged_junctions)))

    # One station per name (the lines of an interchange share the name); stations without a name are merged by distance.
    stations_in_disc = [(Point(position), station_name) for position, station_name in station_positions(site_layers) if Point(position).within(measurement_disc)]
    station_count = len({station_name for _, station_name in stations_in_disc if station_name})
    unnamed_station_points = [point for point, station_name in stations_in_disc if not station_name]
    if unnamed_station_points:
        merged_stations = unary_union([point.buffer(STATION_MERGE_DISTANCE_METERS / 2) for point in unnamed_station_points])
        station_count += len(list(solid_geometry.iterate_polygons(merged_stations)))

    return {
        "built_coverage_ratio_within_1_km": round(built_area_square_meters / measurement_disc.area, 3),
        "building_count_within_1_km": counted_building_count,
        "median_building_footprint_square_meters": round(statistics.median(footprint_areas)) if footprint_areas else None,
        "share_of_buildings_with_recorded_height": round(recorded_height_count / counted_building_count, 2) if counted_building_count else None,
        "buildings_100_m_and_taller_within_1_km": count_by_lowest_height[100.0],
        "buildings_150_m_and_taller_within_1_km": count_by_lowest_height[150.0],
        "buildings_200_m_and_taller_within_1_km": count_by_lowest_height[200.0],
        "street_length_kilometers_per_square_kilometer": round(street_network.length / 1000 / disc_area_square_kilometers, 1),
        "street_surface_ratio_within_1_km": round(street_surface.area / measurement_disc.area, 3),
        "junctions_per_square_kilometer": round(junction_count / disc_area_square_kilometers),
        "typical_block_area_square_meters": round(typical_block_area) if typical_block_area else None,
        "rail_and_metro_stations_within_1_km": station_count,
    }


def solid_geometry_lines(geometry):
    if geometry is None or geometry.is_empty:
        return
    if geometry.geom_type == "LineString":
        yield geometry
    elif hasattr(geometry, "geoms"):
        for member_geometry in geometry.geoms:
            yield from solid_geometry_lines(member_geometry)


def local_position_converter(site_layers):
    """Function from (longitude, latitude) to metres east / north in the frame of the site layers."""
    transformer = pyproj.Transformer.from_crs(4326, site_layers["utm_epsg_code"], always_xy=True)
    shift_east, shift_north = site_layers.get("panel_shift_meters", (0.0, 0.0))

    def convert(longitude, latitude):
        easting, northing = transformer.transform(longitude, latitude)
        return (easting - site_layers["origin_easting"] - shift_east, northing - site_layers["origin_northing"] - shift_north)

    return convert


def raw_map_elements(site_key, file_suffix=""):
    raw_file = project_paths.DATA_DIRECTORY / "osm_raw" / f"{site_key}{file_suffix}.json"
    if not raw_file.exists():
        return []
    return project_paths.load_json(raw_file).get("elements", [])


def sea_polygons(site_layers):
    """Sea surface inside the panel. OpenStreetMap draws the coastline with the sea on its right-hand side."""
    convert = local_position_converter(site_layers)
    coastlines = [
        LineString([convert(vertex["lon"], vertex["lat"]) for vertex in element["geometry"]])
        for element in raw_map_elements(site_layers["site_key"], "_coastline") if len(element.get("geometry", [])) >= 2
    ]
    if not coastlines:
        return []
    panel = shapely.geometry.box(-PANEL_HALF_SIZE_METERS, -PANEL_HALF_SIZE_METERS, PANEL_HALF_SIZE_METERS, PANEL_HALF_SIZE_METERS)
    faces = list(polygonize(unary_union(coastlines + [panel.exterior])))
    faces = [face for face in faces if face.representative_point().within(panel)]
    sea_length_by_face = [0.0] * len(faces)
    land_length_by_face = [0.0] * len(faces)
    probe_offset_meters = 3.0
    for coastline in coastlines:
        coordinates = list(coastline.coords)
        for start, end in zip(coordinates[:-1], coordinates[1:]):
            segment_length = math.hypot(end[0] - start[0], end[1] - start[1])
            if segment_length < 1e-6:
                continue
            right_normal = ((end[1] - start[1]) / segment_length, -(end[0] - start[0]) / segment_length)
            middle = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
            for side_sign, length_by_face in ((1.0, sea_length_by_face), (-1.0, land_length_by_face)):
                probe = Point(middle[0] + side_sign * probe_offset_meters * right_normal[0], middle[1] + side_sign * probe_offset_meters * right_normal[1])
                for face_index, face in enumerate(faces):
                    if face.contains(probe):
                        length_by_face[face_index] += segment_length
                        break
    return [face for face_index, face in enumerate(faces) if sea_length_by_face[face_index] > land_length_by_face[face_index]]


def station_positions(site_layers):
    """Rail and metro stations from the raw map data: station points and station areas, bus and ferry stations left out."""
    convert = local_position_converter(site_layers)
    positions = []
    for element in raw_map_elements(site_layers["site_key"]):
        tags = element.get("tags", {})
        is_rail_station = tags.get("railway") in ("station", "halt") or (
            tags.get("public_transport") == "station" and (tags.get("train") == "yes" or tags.get("subway") == "yes" or tags.get("light_rail") == "yes")
        )
        if not is_rail_station or tags.get("amenity") in ("bus_station", "ferry_terminal"):
            continue
        station_name = tags.get("name:en") or tags.get("name") or ""
        if "lat" in element:
            positions.append((convert(element["lon"], element["lat"]), station_name))
        elif "bounds" in element:
            bounds = element["bounds"]
            positions.append((convert((bounds["minlon"] + bounds["maxlon"]) / 2, (bounds["minlat"] + bounds["maxlat"]) / 2), station_name))
    return positions


def draw_ground_layers(axes, site_layers, street_color=COLOR_STREET):
    layers = site_layers["layers"]
    for sea in sea_polygons(site_layers):
        axes.add_patch(polygon_patch(sea, facecolor=COLOR_WATER, edgecolor="none", zorder=0.5))
    for green in layers["green"]:
        for part in solid_geometry.iterate_polygons(solid_geometry.polygon_from_record(green)):
            axes.add_patch(polygon_patch(part, facecolor=COLOR_GREEN, edgecolor="none", zorder=1))
    for water in layers["water"]:
        if water.get("geometry_kind") == "line":
            if water.get("is_tunnel"):
                continue
            ribbon = LineString(water["points"]).buffer(water["width_meters"] / 2, cap_style="flat")
            for part in solid_geometry.iterate_polygons(ribbon):
                axes.add_patch(polygon_patch(part, facecolor=COLOR_WATER, edgecolor="none", zorder=1.2))
        else:
            for part in solid_geometry.iterate_polygons(solid_geometry.polygon_from_record(water)):
                axes.add_patch(polygon_patch(part, facecolor=COLOR_WATER, edgecolor="none", zorder=1.2))
    for road in street_records(site_layers):
        axes.plot(
            [point[0] for point in road["points"]], [point[1] for point in road["points"]],
            color=street_color, linewidth=max(0.3, road["width_meters"] / 14.0), solid_capstyle="round", zorder=2,
        )
    for track in layers["rail_tracks"]:
        if track["is_tunnel"] or track["kind"] == "subway":
            continue
        axes.plot(
            [point[0] for point in track["points"]], [point[1] for point in track["points"]],
            color=COLOR_RAILWAY, linewidth=0.6, zorder=2.5,
        )


def merged_station_positions(site_layers):
    """One (position in the panel, name) per station name; unnamed stations are kept as they are."""
    shift_east_meters, shift_north_meters = site_layers.get("panel_shift_meters", (0.0, 0.0))
    positions_by_name = {}
    stations = []
    for position, station_name in station_positions(site_layers):
        panel_position = (position[0] - shift_east_meters, position[1] - shift_north_meters)
        if max(abs(panel_position[0]), abs(panel_position[1])) > PANEL_HALF_SIZE_METERS:
            continue
        if station_name:
            positions_by_name.setdefault(station_name, []).append(panel_position)
        else:
            stations.append((panel_position, ""))
    for station_name, positions in positions_by_name.items():
        stations.append((
            (sum(position[0] for position in positions) / len(positions), sum(position[1] for position in positions) / len(positions)),
            station_name,
        ))
    return stations


def draw_rail_and_stations(axes, site_layers, line_color, station_fill_color, show_names, drawing_order):
    """Railway lines solid, metro lines dashed (running tracks only, also underground), stations as dots."""
    for track in site_layers["layers"]["rail_tracks"]:
        if track.get("service") or track["kind"] not in ("rail", "subway", "light_rail"):
            continue
        is_metro = track["kind"] != "rail"
        axes.plot(
            [point[0] for point in track["points"]], [point[1] for point in track["points"]],
            color=line_color, linewidth=1.1 if is_metro else 1.5, linestyle=(0, (4, 2)) if is_metro else "-",
            zorder=drawing_order,
        )
    for position, station_name in merged_station_positions(site_layers):
        axes.plot(
            [position[0]], [position[1]], marker="o", markersize=6.5, markerfacecolor=station_fill_color,
            markeredgecolor=line_color, markeredgewidth=1.3, linestyle="none", zorder=drawing_order + 0.2,
        )
        if show_names and station_name:
            label = axes.text(
                position[0] + 35, position[1] + 25, station_name, fontsize=6.5, color=line_color,
                zorder=drawing_order + 0.4, clip_on=True,
            )
            label.set_path_effects([patheffects.withStroke(linewidth=2.0, foreground="white")])


def finish_panel(axes, title, scale_bar_color="black"):
    half_size = PANEL_HALF_SIZE_METERS
    axes.plot(
        [-half_size + 80, -half_size + 80 + SCALE_BAR_LENGTH_METERS], [-half_size + 90, -half_size + 90],
        color=scale_bar_color, linewidth=4, zorder=20,
    )
    axes.text(
        -half_size + 80 + SCALE_BAR_LENGTH_METERS / 2, -half_size + 130, f"{SCALE_BAR_LENGTH_METERS:.0f} m",
        ha="center", va="bottom", fontsize=10, color=scale_bar_color, zorder=20,
    )
    axes.set_xlim(-half_size, half_size)
    axes.set_ylim(-half_size, half_size)
    axes.set_aspect("equal")
    axes.set_xticks([])
    axes.set_yticks([])
    axes.set_title(title, fontsize=14, fontweight="bold")


def draw_study_outline(axes, study_boundary, line_width=2.0):
    if study_boundary is None:
        return
    outline_x, outline_y = study_boundary.exterior.xy
    axes.plot(outline_x, outline_y, color=COLOR_STUDY_OUTLINE, linewidth=line_width, linestyle="--", zorder=15)


def new_figure(site_count):
    row_count = -(-site_count // PANEL_COLUMN_COUNT)
    return plt.subplots(
        row_count, PANEL_COLUMN_COUNT, figsize=(6.2 * PANEL_COLUMN_COUNT, 6.6 * row_count), squeeze=False
    )


def save_figure(figure, output_file, caption, legend_handles=None):
    figure.suptitle(caption, fontsize=13, y=0.995)
    if legend_handles:
        figure.legend(handles=legend_handles, loc="lower center", ncol=len(legend_handles), fontsize=11, frameon=False)
    figure.tight_layout(rect=(0, 0.03 if legend_handles else 0, 1, 0.97), h_pad=5.0)
    figure.savefig(output_file, dpi=100)
    plt.close(figure)
    print(f"wrote {output_file}")


def draw_figure_ground(available_sites, footprints_by_site, study_boundary, output_file):
    site_keys = list(available_sites.keys())
    figure, axes_grid = new_figure(len(site_keys))
    for panel_index, axes in enumerate(axes_grid.flat):
        if panel_index >= len(site_keys):
            axes.axis("off")
            continue
        site_key = site_keys[panel_index]
        axes.set_facecolor("white")
        draw_ground_layers(axes, available_sites[site_key], street_color="#D8D8D8")
        for polygon, height_meters in sorted(footprints_by_site[site_key], key=lambda footprint: footprint[1] or 0.0):
            for part in solid_geometry.iterate_polygons(polygon):
                axes.add_patch(polygon_patch(part, facecolor=color_for_height(height_meters), edgecolor="none", zorder=5))
        draw_study_outline(axes, study_boundary)
        finish_panel(axes, available_sites[site_key]["display_name"])
    legend_handles = [Patch(facecolor=color, label=label) for _, color, label in HEIGHT_CLASSES]
    legend_handles.append(Patch(facecolor="none", edgecolor=COLOR_STUDY_OUTLINE, linestyle="--", linewidth=2, label="Beijing CBD outline (3.99 km²) at the same scale"))
    save_figure(
        figure, output_file,
        "Business district scale comparison — every panel is 3 km × 3 km, north up. Buildings coloured by recorded height.",
        legend_handles,
    )


def draw_aerial_figure(available_sites, study_boundary, output_file):
    site_keys = list(available_sites.keys())
    figure, axes_grid = new_figure(len(site_keys))
    for panel_index, axes in enumerate(axes_grid.flat):
        if panel_index >= len(site_keys):
            axes.axis("off")
            continue
        site_key = site_keys[panel_index]
        site_layers = available_sites[site_key]
        aerial_file = project_paths.AERIAL_DIRECTORY / f"{site_key}.jpg"
        if aerial_file.exists():
            aerial_half_size = site_layers["window_half_size_meters"]
            aerial_image = Image.open(aerial_file)
            aerial_image.draft("RGB", (3000, 3000))
            center_east, center_north = STUDY_PANEL_CENTER_METERS if site_key == STUDY_SITE_KEY else (0.0, 0.0)
            axes.imshow(aerial_image, zorder=0, extent=(
                -aerial_half_size - center_east, aerial_half_size - center_east,
                -aerial_half_size - center_north, aerial_half_size - center_north,
            ))
        draw_study_outline(axes, study_boundary, line_width=2.4)
        finish_panel(axes, site_layers["display_name"], scale_bar_color="white")
    save_figure(
        figure, output_file,
        "Business district scale comparison, aerial photos — every panel is 3 km × 3 km, north up. "
        "Dashed cyan = Beijing CBD outline (3.99 km²) at the same scale.",
    )


def draw_overlay_figure(available_sites, footprints_by_site, study_boundary, output_file):
    """Every district's buildings in red over the Beijing CBD's buildings and streets in grey."""
    site_keys = list(available_sites.keys())
    figure, axes_grid = new_figure(len(site_keys))
    study_layers = available_sites[STUDY_SITE_KEY]
    for panel_index, axes in enumerate(axes_grid.flat):
        if panel_index >= len(site_keys):
            axes.axis("off")
            continue
        site_key = site_keys[panel_index]
        axes.set_facecolor("white")
        draw_ground_layers(axes, study_layers, street_color="#CFCFCF")
        for polygon, _ in footprints_by_site[STUDY_SITE_KEY]:
            for part in solid_geometry.iterate_polygons(polygon):
                axes.add_patch(polygon_patch(part, facecolor=COLOR_STUDY_BUILDING, edgecolor="none", zorder=5))
        draw_study_outline(axes, study_boundary)
        is_study_panel = site_key == STUDY_SITE_KEY
        draw_rail_and_stations(axes, study_layers, COLOR_STUDY_RAIL, "white", is_study_panel, 10)
        if is_study_panel:
            title = study_layers["display_name"] + " alone"
        else:
            for polygon, _ in footprints_by_site[site_key]:
                for part in solid_geometry.iterate_polygons(polygon):
                    axes.add_patch(polygon_patch(
                        part, facecolor=COLOR_OVERLAID_BUILDING, edgecolor="none", alpha=0.62, zorder=8,
                    ))
            draw_rail_and_stations(axes, available_sites[site_key], COLOR_OVERLAID_RAIL, COLOR_OVERLAID_RAIL, True, 12)
            title = available_sites[site_key]["display_name"] + "\nover the Beijing CBD"
        finish_panel(axes, title)
    legend_handles = [
        Patch(facecolor=COLOR_STUDY_BUILDING, label="Beijing CBD buildings and streets"),
        Patch(facecolor=COLOR_OVERLAID_BUILDING, alpha=0.62, label="buildings of the other district, same scale, centre on centre"),
        Patch(facecolor="none", edgecolor=COLOR_STUDY_OUTLINE, linestyle="--", linewidth=2, label="Beijing CBD outline (3.99 km²)"),
        Line2D([], [], color=COLOR_OVERLAID_RAIL, linewidth=1.5, label="railway"),
        Line2D([], [], color=COLOR_OVERLAID_RAIL, linewidth=1.1, linestyle=(0, (4, 2)), label="metro (also underground)"),
        Line2D([], [], color=COLOR_OVERLAID_RAIL, marker="o", markerfacecolor=COLOR_OVERLAID_RAIL, linestyle="none", label="station of the other district"),
        Line2D([], [], color=COLOR_STUDY_RAIL, linewidth=1.5, marker="o", markerfacecolor="white", label="Beijing railway, metro and stations"),
    ]
    save_figure(
        figure, output_file,
        "Scale overlay — each district laid over the Beijing CBD at the same scale (3 km × 3 km panels, north up, "
        "centre on centre).",
        legend_handles,
    )


MEASURED_COLUMNS = [
    ("built_coverage_ratio_within_1_km", "Built coverage"),
    ("building_count_within_1_km", "Buildings"),
    ("median_building_footprint_square_meters", "Median footprint m²"),
    ("street_length_kilometers_per_square_kilometer", "Street length km/km²"),
    ("street_surface_ratio_within_1_km", "Street surface"),
    ("junctions_per_square_kilometer", "Junctions per km²"),
    ("typical_block_area_square_meters", "Typical block m²"),
    ("rail_and_metro_stations_within_1_km", "Rail + metro stations (by name)"),
    ("buildings_150_m_and_taller_within_1_km", "Buildings ≥ 150 m (map data)"),
    ("share_of_buildings_with_recorded_height", "Share with recorded height"),
]
PUBLISHED_FACT_NAMES = [
    "boundary_definition", "land_area_square_kilometers", "office_floor_area_square_meters",
    "total_floor_area_square_meters", "workers", "residents", "tallest_building_name",
    "tallest_building_height_meters", "count_buildings_over_150_meters", "rail_and_metro_stations_count",
    "typical_block_size_meters",
]
RATIO_COLUMN_NAMES = {
    "built_coverage_ratio_within_1_km", "street_surface_ratio_within_1_km", "share_of_buildings_with_recorded_height",
}


def write_comparison_table(available_sites, footprints_by_site):
    facts_file = project_paths.COMPARISON_DIRECTORY / "district_facts.json"
    facts_by_key = {}
    if facts_file.exists():
        facts_by_key = {
            district["district_key"]: district for district in project_paths.load_json(facts_file)["districts"]
        }
    rows = []
    for site_key, site_layers in available_sites.items():
        facts = facts_by_key.get(site_key, {})
        row = {"station_key": site_key, "station": site_layers["display_name"]}
        row.update(measure_site(site_layers, footprints_by_site[site_key]))
        for fact_name in PUBLISHED_FACT_NAMES:
            row[fact_name] = facts.get(fact_name)
        rows.append(row)

    with open(project_paths.COMPARISON_DIRECTORY / "scale_comparison.csv", "w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    def cell(value, column_name=None):
        if value is None or value == "":
            return "–"
        if column_name in RATIO_COLUMN_NAMES:
            return f"{value * 100:.0f} %"
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f"{value:,.0f}" if abs(value) >= 100 else f"{value:g}"
        return str(value)

    lines = [
        "# Scale comparison of business districts",
        "",
        "Drawings (all panels 3 km × 3 km at one scale): `scale_comparison_figure_ground.png`, "
        "`scale_comparison_aerial.png`, `scale_overlay.png`.",
        "",
        "## Measured from the map data (same method for every district)",
        "",
        f"Inside a circle of {MEASUREMENT_RADIUS_METERS / 1000:g} km radius (3.14 km²) around the centre of the panel (for Beijing: 150 m east and 300 m north of the Guomao interchange). "
        "Streets = public carriageways and pedestrian streets from OpenStreetMap, tunnels left out. "
        "Typical block = the block size at which half of the block land lies in larger blocks. "
        "Building heights are incomplete in the map data (see the last column), so the count of tall buildings "
        "is a lower bound; the published count is in the second table.",
        "",
        "| District | " + " | ".join(label for _, label in MEASURED_COLUMNS) + " |",
        "|---|" + "---:|" * len(MEASURED_COLUMNS),
    ]
    for row in rows:
        lines.append(
            f"| {row['station']} | " + " | ".join(cell(row[column_name], column_name) for column_name, _ in MEASURED_COLUMNS) + " |"
        )
    lines += [
        "", "## Published figures (sources, years and caveats in `district_facts.json`)", "",
        "The districts are defined differently by each city — read the boundary before comparing.",
        "",
        "| District | Boundary used | Land km² | Office floor area m² | Workers | Residents | Tallest building | Buildings > 150 m | Stations |",
        "|---|---|---:|---:|---:|---:|---|---:|---:|",
    ]
    for row in rows:
        tallest_building = "–"
        if row["tallest_building_name"]:
            tallest_building = f"{row['tallest_building_name']} ({cell(row['tallest_building_height_meters'])} m)"
        lines.append(
            f"| {row['station']} | {cell(row['boundary_definition'])} | {cell(row['land_area_square_kilometers'])} | "
            f"{cell(row['office_floor_area_square_meters'])} | {cell(row['workers'])} | {cell(row['residents'])} | "
            f"{tallest_building} | {cell(row['count_buildings_over_150_meters'])} | {cell(row['rail_and_metro_stations_count'])} |"
        )
    lines += ["", "## Streets and blocks", ""]
    for row in rows:
        facts = facts_by_key.get(row["station_key"], {})
        if facts.get("street_pattern_note"):
            block_text = f" Typical block: {facts['typical_block_size_meters']}." if facts.get("typical_block_size_meters") else ""
            lines.append(f"- **{row['station']}**: {facts['street_pattern_note']}{block_text}")
    lines += [
        "", "Map data: © OpenStreetMap contributors (ODbL), Overture Maps Foundation, GSI Japan. "
        "Aerial photos: Esri World Imagery.",
    ]
    output_file = project_paths.COMPARISON_DIRECTORY / "scale_comparison.md"
    output_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {output_file}")


def main():
    available_sites = load_available_sites()
    published_heights = load_signature_building_heights()
    footprints_by_site = {
        site_key: building_footprints_with_heights(
            site_layers, published_heights if site_key == STUDY_SITE_KEY else ()
        )
        for site_key, site_layers in available_sites.items()
    }
    study_boundary = build_study_boundary(available_sites[STUDY_SITE_KEY])
    draw_figure_ground(
        available_sites, footprints_by_site, study_boundary,
        project_paths.COMPARISON_DIRECTORY / "scale_comparison_figure_ground.png",
    )
    draw_overlay_figure(
        available_sites, footprints_by_site, study_boundary, project_paths.COMPARISON_DIRECTORY / "scale_overlay.png"
    )
    draw_aerial_figure(available_sites, study_boundary, project_paths.COMPARISON_DIRECTORY / "scale_comparison_aerial.png")
    write_comparison_table(available_sites, footprints_by_site)


if __name__ == "__main__":
    main()
