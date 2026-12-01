"""Models of the signature buildings of the Beijing CBD, written as OpenUSD.

No openly licensed detailed model of these towers exists (see ../open_3d_assets.md). The open data that
does exist is used as the base: every tower stands on its OpenStreetMap footprint (position, orientation,
plan outline; ODbL). Heights, floor counts and profiles come from ../signature_buildings_facts.json, which
lists the sources and marks what is estimated.

Outputs:
  usd/signature_buildings/<key>.usdc     one model per building, origin at its centre at street level
  usd/signature_buildings.usda           all models placed in the site frame (metres from the Guomao interchange)
  usd/beijing_cbd_context.usdc           city context: aerial photo, extruded buildings, roads, water, green
  usd/beijing_cbd_guomao.usda            context + signature buildings; the context blocks under them are switched off
  01_survey/signature_buildings/signature_buildings.json / .md    catalogue: position, height, how each was modelled
  01_survey/signature_buildings/previews/                         rendered pictures (with --render)

Usage:  python 01_survey/signature_buildings/build_signature_buildings.py [--render] [key ...]
"""

import argparse
import json
import math
import os
import pathlib
import subprocess
import sys

import pyproj
import shapely
import shapely.affinity
import shapely.geometry

SCRIPT_DIRECTORY = pathlib.Path(__file__).resolve().parent
ROOT_DIRECTORY = SCRIPT_DIRECTORY.parent.parent.parent
sys.path.insert(0, str(ROOT_DIRECTORY))
sys.path.insert(0, str(SCRIPT_DIRECTORY))

import landmark_shapes  # noqa: E402
from station_toolkit import context_usd, project_paths, solid_geometry, usd_helpers  # noqa: E402
from station_toolkit.building_templates.geometry import BuildingModel  # noqa: E402
from station_toolkit.building_templates import placement as template_placement  # noqa: E402
from station_toolkit.building_templates.usd_export import write_building_usd  # noqa: E402

SITE_KEY = "beijing_cbd"
MODEL_DIRECTORY = project_paths.USD_DIRECTORY / "signature_buildings"
PREVIEW_DIRECTORY = SCRIPT_DIRECTORY / "previews"
LANDMARK_DIRECTORY = project_paths.DATA_DIRECTORY / "landmarks"
FACTS_FILE = project_paths.SURVEY_DIRECTORY / "signature_buildings_facts.json"
RENDER_SCRIPT_FILE = ROOT_DIRECTORY / "building_templates" / "render_previews.py"
BLENDER_EXECUTABLE_CANDIDATES = [
    os.environ.get("BLENDER_EXECUTABLE"), r"D:\Blender 5.1\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe",
]

SKIN = landmark_shapes.SKIN_COMPONENT
ROOF = landmark_shapes.ROOF_COMPONENT
PODIUM = landmark_shapes.PODIUM_COMPONENT
ROOF_PLANT_HEIGHT_METERS = 4.0
ROOF_PLANT_INSET_METERS = 5.0


# ---------------------------------------------------------------------------------------------------------
# site data
# ---------------------------------------------------------------------------------------------------------

class SiteFootprints:
    """Building outlines of the site in metres from the Guomao interchange."""

    def __init__(self):
        site = project_paths.load_site_config()["sites"][SITE_KEY]
        self.transformer = pyproj.Transformer.from_crs("EPSG:4326", f"EPSG:{site['utm_epsg_code']}", always_xy=True)
        self.origin_easting, self.origin_northing = self.transformer.transform(site["center_longitude"], site["center_latitude"])
        self.records = project_paths.load_site_layers(SITE_KEY)["layers"]["buildings"]
        self.shapes = [solid_geometry.polygon_from_record(record) for record in self.records]
        self.shape_by_osm_id = {}
        for record, shape in zip(self.records, self.shapes):
            self.shape_by_osm_id.setdefault(record["osm_id"], shape)
        self.whole_building_positions = [position for position, record in enumerate(self.records) if not record["is_building_part"]]

    def site_point(self, latitude, longitude):
        easting, northing = self.transformer.transform(longitude, latitude)
        return (easting - self.origin_easting, northing - self.origin_northing)

    def footprint(self, source):
        """source: an OpenStreetMap id ("way/123") or a (latitude, longitude) pair inside or next to the building."""
        if isinstance(source, str):
            return self.shape_by_osm_id[source]
        point = shapely.geometry.Point(self.site_point(*source))
        containing = [self.shapes[position] for position in self.whole_building_positions if self.shapes[position].contains(point)]
        if containing:
            return min(containing, key=lambda shape: shape.area)
        nearest = min((self.shapes[position] for position in self.whole_building_positions), key=lambda shape: shape.distance(point))
        if nearest.distance(point) > 60.0:
            raise LookupError(f"no building outline within 60 m of {source}")
        return nearest


def grid_angle_degrees(shape):
    """Rotation of the outline's bounding rectangle from the east-west axis, between -45 and 45 degrees."""
    rectangle_points = list(shape.minimum_rotated_rectangle.exterior.coords)
    angle = math.degrees(math.atan2(rectangle_points[1][1] - rectangle_points[0][1], rectangle_points[1][0] - rectangle_points[0][0]))
    return (angle + 45.0) % 90.0 - 45.0


def rectangle_size_along_grid(shape, angle_degrees):
    """Width (east-west before rotation) and depth of the outline, measured along its own axes."""
    upright_shape = shapely.affinity.rotate(shape, -angle_degrees, origin=shape.centroid)
    west, south, east, north = upright_shape.bounds
    return east - west, north - south


# ---------------------------------------------------------------------------------------------------------
# tower parts shared by several buildings
# ---------------------------------------------------------------------------------------------------------

def scaled_profile(base_points, scale_controls=None, center=(0.0, 0.0)):
    """Profile that shrinks or swells the base outline with height. scale_controls: [(height, scale), ...]."""
    def profile(height_meters):
        scale = landmark_shapes.interpolate_profile(scale_controls, height_meters) if scale_controls else 1.0
        return landmark_shapes.scaled_points(base_points, scale, scale, center)
    return profile


def add_roof_plant(model, profile, top_height_meters, material="louver"):
    """Set-back plant storey that ends at the given height (the skin of the tower stops one plant storey lower)."""
    plant_bottom = top_height_meters - ROOF_PLANT_HEIGHT_METERS
    roof_shape = shapely.geometry.Polygon(profile(plant_bottom - 0.001)).buffer(-ROOF_PLANT_INSET_METERS, join_style=2)
    if roof_shape.is_empty or roof_shape.area < 60.0:
        return
    model.add_shape_slab(ROOF, material, roof_shape, plant_bottom, top_height_meters)


def add_outline_tower(model, local_shape, tower):
    """A tower on a plan outline. tower: dictionary of the settings read below. Returns the number of storeys."""
    center = (local_shape.centroid.x, local_shape.centroid.y)
    if tower.get("size"):
        angle = grid_angle_degrees(local_shape)
        base_points = landmark_shapes.rounded_rectangle_points(tower["size"][0], tower["size"][1], tower.get("corner_radius", 3.0))
        base_points = [(point[0] + center[0], point[1] + center[1]) for point in landmark_shapes.rotated_points(base_points, angle)]
    else:
        rounded_shape = landmark_shapes.rounded_polygon(local_shape, tower.get("corner_radius", 0.0))
        base_points = landmark_shapes.counter_clockwise_outline(rounded_shape.simplify(0.2))
    has_roof_plant = not tower.get("scale_controls") and not tower.get("lantern_height")
    roof_height = tower["roof_height"] - (ROOF_PLANT_HEIGHT_METERS if has_roof_plant else 0.0)
    profile = scaled_profile(base_points, tower.get("scale_controls"), center)
    storey_height = roof_height / tower["floors"]
    lantern_height = tower.get("lantern_height", 0.0)
    body_top = roof_height - lantern_height
    storey_count = landmark_shapes.add_banded_tower(
        model, profile, 0.0, body_top, storey_height, tower["vision"], tower["spandrel"], tower.get("spandrel_height", 1.1),
    )
    if lantern_height > 0:
        storey_count += landmark_shapes.add_banded_tower(
            model, profile, body_top, roof_height, storey_height, "curtain_wall_lantern", tower["spandrel"], 0.6,
        )
    if tower.get("fin_spacing"):
        landmark_shapes.add_vertical_fins(
            model, profile, 0.0, roof_height, tower["fin_spacing"], tower.get("fin_depth", 0.45), 0.25, tower.get("fin", tower["spandrel"]),
            segment_height_meters=12.0 if tower.get("scale_controls") else roof_height,
        )
    if tower.get("belt_heights"):
        landmark_shapes.add_horizontal_belts(model, profile, tower["belt_heights"], storey_height, 0.35, tower["spandrel"])
    if has_roof_plant:
        add_roof_plant(model, profile, tower["roof_height"])
    if tower.get("mast_top_height"):
        model.add_cylinder(ROOF, "steel_painted_white", center[0], center[1], 1.6, roof_height, tower["mast_top_height"], segment_count=10)
    return storey_count


# ---------------------------------------------------------------------------------------------------------
# buildings with their own geometry
# ---------------------------------------------------------------------------------------------------------

def build_citic_tower(model, local_shape, facts):
    """Square with rounded corners: 78 m at the ground, 54 m at the waist (385 m), 69 m at the top."""
    angle = grid_angle_degrees(local_shape)
    architectural_height = facts["architectural_height_meters"]
    top_floor_height = facts.get("roof_height_meters") or architectural_height - 6.0
    waist_height, base_side, waist_side, top_side = 385.0, 78.0, 54.0, 69.0

    def side_at(height_meters):
        # Two parabolas that meet at the waist with a vertical tangent, as the published profile describes.
        if height_meters <= waist_height:
            return waist_side + (base_side - waist_side) * (1 - height_meters / waist_height) ** 2
        return waist_side + (top_side - waist_side) * ((height_meters - waist_height) / (architectural_height - waist_height)) ** 2

    def profile(height_meters):
        side = side_at(height_meters)
        return landmark_shapes.rotated_points(landmark_shapes.rounded_rectangle_points(side, side, 0.2 * side), angle)

    floors = facts["floors_above_ground"]
    landmark_shapes.add_banded_tower(model, profile, 0.0, top_floor_height, top_floor_height / floors, "curtain_wall_silver_blue", "spandrel_silver", 0.9)
    landmark_shapes.add_vertical_fins(model, profile, 0.0, architectural_height, 4.5, 0.6, 0.3, "spandrel_silver", segment_height_meters=11.0)
    # Eight belt trusses divide the shaft into nine zones.
    landmark_shapes.add_horizontal_belts(
        model, profile, [top_floor_height * zone_index / 9 for zone_index in range(1, 9)], 5.0, 0.4, "spandrel_silver",
    )
    # Open crown: the skin continues above the top floor as a ring.
    for crown_bottom, crown_top in ((top_floor_height, architectural_height),):
        outer_shape = shapely.geometry.Polygon(profile(crown_top))
        model.add_shape_slab(ROOF, "curtain_wall_silver_blue", outer_shape.difference(outer_shape.buffer(-1.2)), crown_bottom, crown_top)
    model.notes.append("Profile from published dimensions (78 / 54 / 69 m); corner radius and belt positions estimated.")


def build_china_world_tower_3a(model, local_shape, facts):
    """Square 52.2 m with chamfered corners, tapering gently; a lantern crown above the top floor at 311.8 m."""
    angle = grid_angle_degrees(local_shape)
    architectural_height = facts["architectural_height_meters"]
    top_floor_height = facts.get("roof_height_meters") or 311.8
    base_side, top_side, crown_side = 52.2, 45.0, 42.5

    def profile(height_meters):
        if height_meters <= top_floor_height:
            side = base_side + (top_side - base_side) * height_meters / top_floor_height
        else:
            side = top_side + (crown_side - top_side) * (height_meters - top_floor_height) / (architectural_height - top_floor_height)
        return landmark_shapes.rotated_points(landmark_shapes.rounded_rectangle_points(side, side, 0.09 * side, segments_per_corner=1), angle)

    floors = facts["floors_above_ground"]
    landmark_shapes.add_banded_tower(model, profile, 0.0, top_floor_height, top_floor_height / floors, "curtain_wall_silver", "spandrel_silver", 0.9)
    landmark_shapes.add_banded_tower(model, profile, top_floor_height, architectural_height, 4.5, "curtain_wall_lantern", "spandrel_silver", 0.5)
    landmark_shapes.add_vertical_fins(model, profile, 0.0, top_floor_height, 1.6, 0.5, 0.18, "spandrel_silver", segment_height_meters=top_floor_height)
    landmark_shapes.add_vertical_fins(model, profile, top_floor_height, architectural_height, 1.6, 0.5, 0.18, "spandrel_silver", segment_height_meters=architectural_height)
    landmark_shapes.add_horizontal_belts(model, profile, [top_floor_height * 0.27, top_floor_height * 0.55, top_floor_height * 0.8], 8.0, 0.3, "spandrel_silver")
    model.notes.append("Base 52.2 m published; top width (45 m), crown and belt positions estimated. Podium not modelled.")


def build_china_world_tower_3b(model, local_shape, facts):
    """Rounded square in stacked segments; inside each segment the wall leans outward by about 3 degrees."""
    angle = grid_angle_degrees(local_shape)
    width, depth = rectangle_size_along_grid(local_shape, angle)
    architectural_height = facts["architectural_height_meters"]
    floors = facts["floors_above_ground"]
    storey_height = architectural_height / floors
    segment_height = storey_height * 6
    lean_per_meter = math.tan(math.radians(3.0))

    def profile(height_meters):
        swell = lean_per_meter * (height_meters % segment_height)
        return landmark_shapes.rotated_points(
            landmark_shapes.rounded_rectangle_points(width - 3.0 + 2 * swell, depth - 3.0 + 2 * swell, 6.0), angle,
        )

    landmark_shapes.add_banded_tower(
        model, profile, 0.0, architectural_height - ROOF_PLANT_HEIGHT_METERS, storey_height, "curtain_wall_blue", "spandrel_silver", 0.8,
    )
    add_roof_plant(model, profile, architectural_height)
    model.notes.append("Plan from the OpenStreetMap outline; segment height (6 storeys) estimated. Podium not modelled.")


def build_cctv_headquarters(model, local_shape, facts):
    """The loop cut from a pyramid with a 160 m square base and its apex 760 m above the centre."""
    angle = grid_angle_degrees(local_shape)
    base_half_side, apex_height = 80.0, 760.0
    tower_width = 43.0                  # short side of both towers, and depth of the overhang arms
    tower_one_length, tower_two_length = 58.0, 50.0
    base_arm_depth, base_height = 55.0, 45.0
    overhang_underside_height = 162.2
    highest_roof_height = facts["architectural_height_meters"]
    lowest_roof_height = 210.0
    roof_middle_height = (highest_roof_height + lowest_roof_height) / 2

    def half_side(height_meters):
        return base_half_side * (1 - height_meters / apex_height)

    # Plans at a height, in the building's own axes: x east, y north, Tower 1 in the north-west corner.
    def tower_one_plan(height_meters):
        half = half_side(height_meters)
        return [(-half, half - tower_one_length), (-half + tower_width, half - tower_one_length), (-half + tower_width, half), (-half, half)]

    def tower_two_plan(height_meters):
        half = half_side(height_meters)
        return [(half - tower_two_length, -half), (half, -half), (half, -half + tower_width), (half - tower_two_length, -half + tower_width)]

    def overhang_plan(height_meters):
        half = half_side(height_meters)
        return [
            (-half, -half), (half - tower_two_length, -half), (half - tower_two_length, -half + tower_width),
            (-half + tower_width, -half + tower_width), (-half + tower_width, half - tower_one_length), (-half, half - tower_one_length),
        ]

    def base_plan(height_meters):
        half = half_side(height_meters)
        return [
            (-half + tower_width, half - base_arm_depth), (half - base_arm_depth, half - base_arm_depth),
            (half - base_arm_depth, -half + tower_width), (half, -half + tower_width), (half, half), (-half + tower_width, half),
        ]

    half_side_at_roof = half_side(roof_middle_height)
    roof_slope = (highest_roof_height - lowest_roof_height) / 2 / (2 * half_side_at_roof)

    def roof_height_above(plan, point_index):
        # The roof is one sloping plane, highest at the north-west corner (Tower 1), lowest at the south-east.
        height = roof_middle_height
        for _ in range(3):
            x_meters, y_meters = plan(height)[point_index]
            height = roof_middle_height + roof_slope * (-x_meters + y_meters)
        return height

    solids = [
        ("tower_one", tower_one_plan, 0.0, None), ("tower_two", tower_two_plan, 0.0, None),
        ("overhang", overhang_plan, overhang_underside_height, None), ("base", base_plan, 0.0, base_height),
    ]
    solid_rings = []
    for solid_name, plan, bottom_height, flat_top_height in solids:
        point_count = len(plan(0.0))
        bottom_ring = [(point[0], point[1], bottom_height) for point in plan(bottom_height)]
        top_ring = []
        for point_index in range(point_count):
            top_height = flat_top_height if flat_top_height is not None else roof_height_above(plan, point_index)
            top_point = plan(top_height)[point_index]
            top_ring.append((top_point[0], top_point[1], top_height))
        solid_rings.append((solid_name, plan, bottom_ring, top_ring))

    def turned(ring):
        plan_points = landmark_shapes.rotated_points([(point[0], point[1]) for point in ring], angle)
        return [(plan_point[0], plan_point[1], point[2]) for plan_point, point in zip(plan_points, ring)]

    for solid_name, plan, bottom_ring, top_ring in solid_rings:
        landmark_shapes.add_loft(model, SKIN, "curtain_wall_charcoal", [turned(bottom_ring), turned(top_ring)])
        point_count = len(bottom_ring)
        for point_index in range(point_count):
            next_index = (point_index + 1) % point_count
            face = [bottom_ring[point_index], bottom_ring[next_index], top_ring[next_index], top_ring[point_index]]
            # A face that lies against another solid of the loop is not seen and gets no bracing.
            face_center = [sum(corner[axis] for corner in face) / 4 for axis in range(3)]
            edge_x, edge_y = face[1][0] - face[0][0], face[1][1] - face[0][1]
            edge_length = math.hypot(edge_x, edge_y)
            probe = shapely.geometry.Point(face_center[0] + edge_y / edge_length * 1.0, face_center[1] - edge_x / edge_length * 1.0)
            is_hidden = False
            for other_name, other_plan, other_bottom_ring, other_top_ring in solid_rings:
                if other_name == solid_name:
                    continue
                if other_bottom_ring[0][2] - 0.1 <= face_center[2] <= max(point[2] for point in other_top_ring):
                    if shapely.geometry.Polygon(other_plan(face_center[2])).buffer(0.2).contains(probe):
                        is_hidden = True
            if not is_hidden:
                landmark_shapes.add_face_diagrid(model, "Structure", "dark_metal", turned(face), 11.0, 15.0)
    model.notes.append(
        "Envelope, lean (6 degrees), tower plans, overhang underside (162.2 m) and base height from published figures; "
        "Tower 2 height (210 m, also given as 194 m), the roof slope and the base arm depth are estimates. "
        "The real bracing is irregular; a regular diagonal grid stands in for it."
    )


def build_tvcc(model, local_shape, facts):
    """Estimated massing only: a stepped, tapering slab at the east end of its plot, on a low podium."""
    height = facts["architectural_height_meters"]
    west, south, east, north = local_shape.bounds
    model.add_shape_slab(PODIUM, "zinc_panel", local_shape.buffer(-4.0, join_style=2), 0.0, 26.0)
    tower_center_x = east - 58.0
    tower_center_y = (south + north) / 2
    steps = [(0.0, 100.0, 44.0, 0.0), (60.0, 84.0, 40.0, 6.0), (105.0, 64.0, 36.0, 12.0), (135.0, 44.0, 32.0, 17.0), (height, 30.0, 28.0, 20.0)]

    def profile(height_meters):
        for (lower_height, lower_length, lower_depth, lower_shift), (upper_height, upper_length, upper_depth, upper_shift) in zip(steps[:-1], steps[1:]):
            if lower_height <= height_meters <= upper_height:
                fraction = (height_meters - lower_height) / (upper_height - lower_height)
                length = lower_length + (upper_length - lower_length) * fraction
                depth = lower_depth + (upper_depth - lower_depth) * fraction
                shift = lower_shift + (upper_shift - lower_shift) * fraction
                points = landmark_shapes.rounded_rectangle_points(length, depth, 3.0, segments_per_corner=1)
                return [(point[0] + tower_center_x + shift, point[1] + tower_center_y) for point in points]
        return profile(height)

    landmark_shapes.add_banded_tower(model, profile, 0.0, height, height / facts["floors_above_ground"], "curtain_wall_charcoal", "zinc_panel", 1.6)
    model.notes.append("ESTIMATED MASSING: no published plan was found; only the height (159 m) and the plot outline are real.")


# ---------------------------------------------------------------------------------------------------------
# catalogue
# ---------------------------------------------------------------------------------------------------------

def build_china_world_hotel(model, local_shape, facts):
    """Arc slab of 21 storeys, hollow side to the south, standing on a podium that fills the mapped outline."""
    podium_height = 15.0
    slab_depth = 20.0
    # Read off the aerial photo: the roof of the slab is an arc with a chord of about 115 m that bows 14 m to the north.
    chord_length = 115.0
    bow_meters = 14.0
    center_line_radius = ((chord_length / 2.0) ** 2 + bow_meters ** 2) / (2.0 * bow_meters)
    half_angle = math.asin(chord_length / 2.0 / center_line_radius)
    minimum_x, minimum_y, maximum_x, maximum_y = local_shape.bounds
    # The centre line of the arc peaks 19 m inside the north edge of the outline, about two thirds of the way east.
    # The photo shows the roof some 12 m further north, because the building leans away from the camera in it.
    arc_middle = (minimum_x + 0.655 * (maximum_x - minimum_x), maximum_y - 9.0 - slab_depth / 2.0)
    arc_center = (arc_middle[0], arc_middle[1] - center_line_radius)
    segment_count = 24
    outer_points = []
    inner_points = []
    for segment_index in range(segment_count + 1):
        angle = math.pi / 2.0 + half_angle - 2.0 * half_angle * segment_index / segment_count
        direction = (math.cos(angle), math.sin(angle))
        outer_radius = center_line_radius + slab_depth / 2.0
        inner_radius = center_line_radius - slab_depth / 2.0
        outer_points.append((arc_center[0] + outer_radius * direction[0], arc_center[1] + outer_radius * direction[1]))
        inner_points.append((arc_center[0] + inner_radius * direction[0], arc_center[1] + inner_radius * direction[1]))
    slab_outline = landmark_shapes.counter_clockwise_outline(shapely.geometry.Polygon(outer_points + inner_points[::-1]))

    def profile(height_meters):
        return slab_outline

    architectural_height = facts["architectural_height_meters"]
    floors = facts["floors_above_ground"]
    model.add_shape_slab(PODIUM, "stone_granite", local_shape, 0.0, podium_height)
    landmark_shapes.add_banded_tower(
        model, profile, podium_height, architectural_height - ROOF_PLANT_HEIGHT_METERS, (architectural_height - podium_height) / (floors - 3),
        "curtain_wall_bronze", "spandrel_bronze", 0.7,
    )
    add_roof_plant(model, profile, architectural_height)
    model.notes.append(
        "Arc slab (chord 115 m, 20 m deep, hollow side south) and its place read off the aerial photo; 21 storeys published; "
        "height 80 m and the 15 m podium are estimates."
    )


def facade(vision, spandrel, **settings):
    values = {"vision": vision, "spandrel": spandrel}
    values.update(settings)
    return values


SILVER_BLUE_FINS = facade("curtain_wall_silver_blue", "spandrel_silver", fin_spacing=3.0)
BRONZE_GLASS = facade("curtain_wall_bronze", "spandrel_bronze", spandrel_height=0.7)
WHITE_GRID = facade("glass_dark", "frame_white", fin="frame_white", fin_spacing=4.5, fin_depth=0.3, spandrel_height=0.9)
STONE_GRID = facade("curtain_wall_charcoal", "spandrel_silver", fin="spandrel_silver", fin_spacing=4.2, fin_depth=0.5, spandrel_height=1.3)

# Every entry: key (as in signature_buildings_facts.json), builder or towers, where its outline comes from.
# Tower heights given here override the facts file (used where one record covers several towers).
SIGNATURE_BUILDINGS = [
    {"key": "citic_tower", "builder": build_citic_tower, "outline": "way/599547918"},
    {"key": "china_world_trade_center_tower_3a", "builder": build_china_world_tower_3a, "outline": "way/116944490"},
    {"key": "china_world_trade_center_tower_3b", "builder": build_china_world_tower_3b, "outline": "way/916885302"},
    {"key": "cctv_headquarters", "builder": build_cctv_headquarters, "outline": "relation/7820447"},
    {"key": "tvcc_mandarin_oriental", "builder": build_tvcc, "outline": (39.91556, 116.45778)},
    {"key": "china_world_tower_1", "towers": [dict(BRONZE_GLASS, outline="way/233523270")]},
    {"key": "china_world_tower_2", "towers": [dict(BRONZE_GLASS, outline="way/33459526")]},
    {"key": "china_world_hotel", "builder": build_china_world_hotel, "outline": "way/33459419"},
    {"key": "china_world_apartments", "towers": [
        dict(BRONZE_GLASS, outline="way/33459557"), dict(BRONZE_GLASS, outline="way/233523277"),
    ], "note": "North and South Lodge on their OpenStreetMap outlines; 30 storeys published, height 100 m estimated (SkyscraperPage: 106 m, unconfirmed)."},
    {"key": "beijing_yintai_centre", "facts_key": "beijing_yintai_centre_park_tower", "towers": [
        dict(STONE_GRID, outline="way/916885301", lantern_height=22.0),
        dict(STONE_GRID, outline="way/226280808", height=186.0, floors=42),
        dict(STONE_GRID, outline="way/226280809", height=186.0, floors=42),
    ]},
    {"key": "fortune_financial_center", "towers": [dict(
        SILVER_BLUE_FINS, outline="way/338085198", size=(41.0, 64.0), corner_radius=9.0,
        scale_controls=[(0.0, 1.0), (227.0, 1.0), (267.0, 0.8)],
    )], "note": "Plan 41 x 64 m from the OpenStreetMap outline; the narrowing of the top 40 m is estimated."},
    {"key": "jing_guang_centre", "towers": [dict(facade("curtain_wall_blue", "spandrel_silver"), outline="way/156297781")]},
    {"key": "beijing_tv_centre", "towers": [dict(
        facade("curtain_wall_blue_green", "steel_painted_white", fin="steel_painted_white", fin_spacing=10.0, fin_depth=0.8),
        outline=(39.90535, 116.4622), height=200.0, mast_top_height=239.0,
    )], "note": "Outline identified by position; roof at about 200 m is an estimate, the mast reaches 239 m. The braced frame is not modelled."},
    {"key": "peoples_daily_new_headquarters", "towers": [dict(
        facade("terracotta_gold", "terracotta_gold", fin="terracotta_gold", fin_spacing=3.0, fin_depth=0.4), outline=(39.91816, 116.4646),
        corner_radius=6.0, scale_controls=[(0.0, 0.92), (60.0, 1.0), (120.0, 0.86), (165.0, 0.52), (179.7, 0.2)],
    )], "note": "Plan from the OpenStreetMap outline; the bulging profile is estimated and the entrance arches are not modelled."},
    {"key": "samsung_china_headquarters", "towers": [dict(SILVER_BLUE_FINS, outline="way/764434414", size=(58.0, 50.0), corner_radius=5.0)],
     "note": "The OpenStreetMap outline is the plot edge; tower plan 58 x 50 m is an estimate. The diagonal folds and the sloped crown are not modelled."},
    {"key": "cp_center_zhengda", "towers": [
        dict(facade("curtain_wall_champagne", "spandrel_silver", fin_spacing=2.4), outline="way/662019986", corner_radius=7.0,
             scale_controls=[(0.0, 1.0), (215.0, 1.0), (238.0, 0.88)]),
        dict(facade("curtain_wall_champagne", "spandrel_silver", fin_spacing=2.4), outline="way/599547915", corner_radius=7.0,
             scale_controls=[(0.0, 1.0), (215.0, 1.0), (238.0, 0.88)]),
    ]},
    {"key": "sunshine_insurance_headquarters", "towers": [dict(
        facade("curtain_wall_silver", "frame_white", fin="frame_white", fin_spacing=3.0), outline=(39.91081, 116.45732), size=(60.0, 45.0), corner_radius=6.0,
    )], "note": "Outline identified by position and it is the plot edge; tower plan 60 x 45 m is an estimate."},
    {"key": "taikang_headquarters", "towers": [dict(SILVER_BLUE_FINS, outline=(39.90993, 116.46169), size=(46.0, 54.0), corner_radius=3.0)],
     "note": "The OpenStreetMap outline is the plot edge; tower plan 46 x 54 m is an estimate."},
    {"key": "china_life_financial_center", "towers": [dict(SILVER_BLUE_FINS, outline="way/764434361")]},
    {"key": "zhongxiu_tower", "towers": [dict(
        facade("curtain_wall_silver", "stone_light", fin="stone_light", fin_spacing=4.0, fin_depth=0.7), outline="way/764434416", size=(54.0, 58.0), corner_radius=2.0,
    )], "note": "The OpenStreetMap outline is the plot edge; tower plan 54 x 58 m is an estimate."},
    {"key": "beijing_kerry_centre", "towers": [
        dict(facade("curtain_wall_silver", "stone_granite", fin="stone_granite", fin_spacing=4.0), outline=(39.91292, 116.45424)),
        dict(facade("curtain_wall_silver", "stone_granite", fin="stone_granite", fin_spacing=4.0), outline=(39.91252, 116.45422)),
    ], "note": "The two office towers only, 123.5 m / 31 floors (CTBUH); the hotel and the apartment block are plain blocks."},
    {"key": "sk_tower", "towers": [dict(facade("curtain_wall_black_blue", "spandrel_dark", spandrel_height=0.6), outline="way/33459296")]},
    {"key": "china_central_place", "towers": [
        dict(facade("curtain_wall_blue_green", "spandrel_silver", spandrel_height=0.5), outline="way/289331433", height=135.0, floors=28),
        dict(facade("curtain_wall_blue_green", "spandrel_silver", spandrel_height=0.5), outline="way/289331434", height=151.0, floors=32),
        dict(facade("curtain_wall_blue_green", "spandrel_silver", spandrel_height=0.5), outline="way/289331435", height=167.0, floors=36),
    ], "note": "Heights rise from west to east: 135, 151, 167 m (CTBUH; storeys 28, 32, 36). The sloping tops are not modelled."},
    {"key": "core_zone_towers_2026", "towers": [
        dict(SILVER_BLUE_FINS, outline="way/971902535", size=(46.0, 46.0), corner_radius=4.0, height=140.0, floors=29),
        dict(SILVER_BLUE_FINS, outline="way/1559046233", size=(46.0, 46.0), corner_radius=4.0, height=140.0, floors=26),
        dict(SILVER_BLUE_FINS, outline="way/1559046231", size=(48.0, 48.0), corner_radius=4.0, height=160.0, floors=33),
        dict(SILVER_BLUE_FINS, outline="way/1559046232", size=(48.0, 48.0), corner_radius=4.0, height=160.0, floors=33),
    ], "note": "Plots Z3 (140 m), Z4 (140 m), Z5 and Z6 (160 m each), completed 2026. Heights published; the map has only the plot "
               "outlines, so the tower plans (46 to 48 m square) and the facade are estimates, and which of the three inner plots is "
               "Z4, Z5 or Z6 is read from their position, not confirmed."},
    {"key": "jianwai_soho", "towers": "jianwai_soho", "note": "All towers of the estate taken from OpenStreetMap with their tagged heights; white grid facade."},
]

# Jianwai SOHO: every mapped building of at least ten storeys inside this box (metres from the Guomao interchange).
JIANWAI_SOHO_BOX = (-830.0, -430.0, -60.0, -195.0)
JIANWAI_SOHO_MINIMUM_LEVELS = 10


def jianwai_soho_towers(site):
    towers = []
    box = shapely.geometry.box(*JIANWAI_SOHO_BOX)
    for record, shape in zip(site.records, site.shapes):
        if record["is_building_part"] or not shape.centroid.within(box):
            continue
        if (record["level_count"] or 0) < JIANWAI_SOHO_MINIMUM_LEVELS or not record["height_meters"]:
            continue
        towers.append(dict(WHITE_GRID, shape=shape, height=float(record["height_meters"]), floors=int(record["level_count"])))
    return towers


def build_entry(entry, site, facts_by_key):
    facts = facts_by_key.get(entry.get("facts_key", entry["key"]), {})
    display_name = f"{facts.get('name_english', entry['key'])} {facts.get('name_chinese', '')}".strip()
    model = BuildingModel(entry["key"], display_name)
    if "builder" in entry:
        site_shape = site.footprint(entry["outline"])
        origin = (site_shape.centroid.x, site_shape.centroid.y)
        entry["builder"](model, shapely.affinity.translate(site_shape, -origin[0], -origin[1]), facts)
        top_height = facts.get("architectural_height_meters")
        outline_sources = [entry["outline"]]
    else:
        towers = jianwai_soho_towers(site) if entry["towers"] == "jianwai_soho" else [dict(tower) for tower in entry["towers"]]
        for tower in towers:
            if "shape" not in tower:
                tower["shape"] = site.footprint(tower["outline"])
        whole_shape = shapely.ops.unary_union([tower["shape"] for tower in towers])
        origin = (whole_shape.centroid.x, whole_shape.centroid.y)
        top_height = 0.0
        for tower in towers:
            architectural_height = tower.get("height") or facts.get("architectural_height_meters")
            tower["roof_height"] = float(architectural_height)
            tower["floors"] = int(tower.get("floors") or facts.get("floors_above_ground") or round(architectural_height / 4.0))
            add_outline_tower(model, shapely.affinity.translate(tower["shape"], -origin[0], -origin[1]), tower)
            top_height = max(top_height, tower.get("mast_top_height") or architectural_height)
        outline_sources = [tower.get("outline", "OpenStreetMap outlines inside the estate") for tower in towers]
        model.notes.append(entry.get("note") or "Plan outline from OpenStreetMap, extruded to the published height; facade pattern simplified.")
    longitude, latitude = site.transformer.transform(origin[0] + site.origin_easting, origin[1] + site.origin_northing, direction="INVERSE")
    model.parameters = {
        "site_x_meters": round(origin[0], 2), "site_y_meters": round(origin[1], 2),
        "latitude": round(latitude, 6), "longitude": round(longitude, 6),
        "architectural_height_meters": float(top_height) if top_height else None,
        "floors_above_ground": facts.get("floors_above_ground"),
        "completion_year": facts.get("completion_year"),
        "architect": facts.get("architect"),
        "outline_source": "OpenStreetMap (ODbL): " + ", ".join(sorted({str(source) for source in outline_sources})),
    }
    usd_file = write_building_usd(model, MODEL_DIRECTORY / f"{entry['key']}.usdc")
    # The same model for the 3D view of the app (binary mesh, see building_templates/placement.py).
    LANDMARK_DIRECTORY.mkdir(parents=True, exist_ok=True)
    (LANDMARK_DIRECTORY / f"{entry['key']}.mesh").write_bytes(template_placement.encode_mesh_payload(model))
    minimum_corner, maximum_corner = model.bounding_box()
    footprint = (
        shapely.ops.unary_union([site.footprint(source) for source in outline_sources if not isinstance(source, str) or "/" in source])
        if "builder" in entry else whole_shape
    )
    replaced_context_building_ids = [
        record["osm_id"] for record, shape in zip(site.records, site.shapes)
        if shape.is_valid and shape.area > 0 and shape.intersection(footprint).area > 0.5 * shape.area
    ]
    return {
        "mesh_file": f"{entry['key']}.mesh", "replaced_context_building_ids": replaced_context_building_ids,
        "key": entry["key"], "display_name": display_name, "usd_file": f"signature_buildings/{usd_file.name}",
        "site_position_meters": [round(origin[0], 2), round(origin[1], 2)],
        "latitude": round(latitude, 6), "longitude": round(longitude, 6),
        "model_top_meters": round(float(maximum_corner[2]), 1),
        "model_size_meters": [round(float(maximum_corner[axis] - minimum_corner[axis]), 1) for axis in range(2)],
        "architectural_height_meters": top_height, "floors_above_ground": facts.get("floors_above_ground"),
        "completion_year": facts.get("completion_year"), "architect": facts.get("architect"),
        "triangle_count": model.triangle_count(), "how_modelled": " ".join(model.notes),
        "unconfirmed_facts": facts.get("unconfirmed", []), "sources": facts.get("sources", []),
        "footprint": footprint,
    }


def write_site_stages(catalogue):
    from pxr import Gf, UsdGeom

    assembly_file = project_paths.USD_DIRECTORY / "signature_buildings.usda"
    if assembly_file.exists():
        assembly_file.unlink()
    stage = usd_helpers.create_stage(
        assembly_file, "SignatureBuildings",
        documentation="Signature buildings of the Beijing CBD in the site frame: metres east / north of the Guomao interchange, Z up.",
    )
    for item in catalogue:
        building_xform = UsdGeom.Xform.Define(stage, f"/SignatureBuildings/{usd_helpers.valid_prim_name(item['key'])}")
        building_xform.AddTranslateOp().Set(Gf.Vec3d(item["site_position_meters"][0], item["site_position_meters"][1], 0.0))
        building_xform.GetPrim().GetReferences().AddReference(f"./{item['usd_file']}")
    stage.GetRootLayer().Save()

    context_file = project_paths.USD_DIRECTORY / "beijing_cbd_context.usdc"
    if context_file.exists():
        context_file.unlink()
    context_footprints = context_usd.write_site_context_layer(SITE_KEY, context_file, "Context")

    root_file = project_paths.USD_DIRECTORY / project_paths.ROOT_STAGE_FILE_NAME
    if root_file.exists():
        root_file.unlink()
    root_stage = usd_helpers.create_stage(
        root_file, "World",
        documentation="Beijing CBD around Guomao: city context with the signature buildings in place of their plain blocks.",
    )
    root_stage.DefinePrim("/World/Context", "Xform").GetReferences().AddReference(f"./{context_file.name}")
    root_stage.DefinePrim("/World/SignatureBuildings", "Xform").GetReferences().AddReference(f"./{assembly_file.name}")
    modelled_area = shapely.ops.unary_union([item["footprint"] for item in catalogue])
    switched_off_count = 0
    for prim_name, footprint in context_footprints.items():
        if footprint.is_valid and footprint.intersection(modelled_area).area > 0.5 * footprint.area:
            root_stage.OverridePrim(f"/World/Context/Buildings/{prim_name}").SetActive(False)
            switched_off_count += 1
    root_stage.GetRootLayer().Save()
    print(f"wrote {assembly_file.name}, {context_file.name}, {root_file.name} ({switched_off_count} context blocks switched off)")


def write_landmark_list(catalogue):
    """data/landmarks/landmarks.json: what the app needs to show the models in place of the plain city blocks."""
    project_paths.save_json(LANDMARK_DIRECTORY / "landmarks.json", {
        "note": "Detailed models of existing buildings. Positions in metres east / north of the site origin; meshes next to this file.",
        "landmarks": [
            {
                "key": item["key"], "display_name": item["display_name"], "mesh_file": item["mesh_file"],
                "site_position_meters": item["site_position_meters"], "top_height_meters": item["model_top_meters"],
                "replaced_context_building_ids": item["replaced_context_building_ids"],
            }
            for item in catalogue
        ],
    }, indent=1)


def write_catalogue(catalogue):
    write_landmark_list(catalogue)
    for item in catalogue:
        item.pop("footprint")
    project_paths.save_json(SCRIPT_DIRECTORY / "signature_buildings.json", {"buildings": catalogue}, indent=1)
    lines = [
        "# Signature buildings of the Beijing CBD — models",
        "",
        "One USD file per building in `usd/signature_buildings/`; all in place in `usd/signature_buildings.usda`; with the city "
        "around them in `usd/beijing_cbd_guomao.usda`. Positions are metres east / north of the Guomao interchange.",
        "Every model stands on its OpenStreetMap outline (ODbL). Read the last column: it says what is published and what is estimated.",
        "",
        "| Building | Height m | Floors | Year | East m | North m | How it was modelled |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for item in sorted(catalogue, key=lambda item: -(item["architectural_height_meters"] or 0)):
        lines.append(
            f"| {item['display_name']} | {item['architectural_height_meters'] or '–'} | {item['floors_above_ground'] or '–'} | "
            f"{item['completion_year'] or '–'} | {item['site_position_meters'][0]:.0f} | {item['site_position_meters'][1]:.0f} | {item['how_modelled']} |"
        )
    (SCRIPT_DIRECTORY / "signature_buildings.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


PREVIEW_VIEW_DIRECTION = (0.57, -0.79, 0.21)       # from the building towards the camera: south-south-east, a little above
PREVIEW_VIEW_DIRECTION_BY_KEY = {
    "cctv_headquarters": (-0.62, -0.75, 0.22),     # from the south-west, where the overhang is
    "jing_guang_centre": (0.69, -0.69, 0.21),      # towards the curved face
}
DISTRICT_VIEWS = {
    # name: camera position and target in metres from the Guomao interchange, lens in millimetres
    "district_from_south_west": {"position": [-1500.0, -1900.0, 950.0], "target": [200.0, 480.0, 110.0], "lens": 40},
    "district_from_south_east": {"position": [1900.0, -1500.0, 700.0], "target": [150.0, 520.0, 130.0], "lens": 40},
    "core_zone_from_west": {"position": [-900.0, 250.0, 260.0], "target": [300.0, 520.0, 190.0], "lens": 35},
}


def render_previews(catalogue, sample_count):
    """One picture per model, a contact sheet of them, and views of the whole district."""
    from PIL import Image, ImageDraw, ImageFont

    PREVIEW_DIRECTORY.mkdir(parents=True, exist_ok=True)
    jobs = []
    for item in catalogue:
        top_height = item["model_top_meters"]
        camera_distance = 2.9 * max(top_height, 0.9 * max(item["model_size_meters"]))
        target = [0.0, 0.0, 0.5 * top_height]
        view_direction = PREVIEW_VIEW_DIRECTION_BY_KEY.get(item["key"], PREVIEW_VIEW_DIRECTION)
        jobs.append({
            "files": [{"path": str(project_paths.USD_DIRECTORY / item["usd_file"])}],
            "output": str(PREVIEW_DIRECTORY / f"{item['key']}.png"), "samples": sample_count, "resolution_percentage": 70,
            "camera": {
                "position": [target[axis] + view_direction[axis] * camera_distance for axis in range(3)],
                "target": target, "lens": 50,
            },
        })
    root_file = project_paths.USD_DIRECTORY / project_paths.ROOT_STAGE_FILE_NAME
    if root_file.exists() and len(catalogue) == len(SIGNATURE_BUILDINGS):
        for view_name, camera in DISTRICT_VIEWS.items():
            jobs.append({
                "files": [{"path": str(root_file)}], "output": str(PREVIEW_DIRECTORY / f"{view_name}.png"),
                "samples": sample_count, "camera": camera,
            })
    jobs_file = PREVIEW_DIRECTORY / "render_jobs.json"
    jobs_file.write_text(json.dumps({"jobs": jobs}, indent=1), encoding="utf-8")
    blender_executable = next(candidate for candidate in BLENDER_EXECUTABLE_CANDIDATES if candidate and pathlib.Path(candidate).exists())
    subprocess.run([blender_executable, "--background", "--factory-startup", "--python", str(RENDER_SCRIPT_FILE), "--", str(jobs_file)],
                   check=True, stdout=subprocess.DEVNULL)
    write_contact_sheet(catalogue)


def write_contact_sheet(catalogue):
    """All preview pictures on one sheet, each with its name and model height."""
    from PIL import Image, ImageDraw, ImageFont

    tile_width, tile_height, label_height, column_count = 525, 350, 30, 4
    label_font = ImageFont.truetype("msyh.ttc", 16)
    row_count = -(-len(catalogue) // column_count)
    sheet = Image.new("RGB", (column_count * tile_width, row_count * (tile_height + label_height)), "#1d1f22")
    drawing = ImageDraw.Draw(sheet)
    for item_index, item in enumerate(catalogue):
        preview_file = PREVIEW_DIRECTORY / f"{item['key']}.png"
        if not preview_file.exists():
            continue
        preview = Image.open(preview_file).convert("RGB")
        preview.thumbnail((tile_width, tile_height))
        left = (item_index % column_count) * tile_width
        top = (item_index // column_count) * (tile_height + label_height)
        sheet.paste(preview, (left, top))
        drawing.text((left + 8, top + tile_height + 4), f"{item['display_name'][:44]}  {item['model_top_meters']:.0f} m", fill="#f0f0f0", font=label_font)
    sheet.save(PREVIEW_DIRECTORY / "contact_sheet.jpg", quality=90)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("keys", nargs="*", help="build only these buildings (the site stages are then left as they are)")
    parser.add_argument("--render", action="store_true", help="render a preview picture of every model with Blender")
    parser.add_argument("--samples", type=int, default=64)
    arguments = parser.parse_args()

    site = SiteFootprints()
    facts_by_key = {building["key"]: building for building in project_paths.load_json(FACTS_FILE)["buildings"]}
    catalogue = []
    for entry in SIGNATURE_BUILDINGS:
        if arguments.keys and entry["key"] not in arguments.keys:
            continue
        item = build_entry(entry, site, facts_by_key)
        catalogue.append(item)
        print(f"{item['key']}: top {item['model_top_meters']} m, plan {item['model_size_meters']}, {item['triangle_count']:,} triangles", flush=True)
    if not arguments.keys:
        write_site_stages(catalogue)
    if arguments.render:
        render_previews(catalogue, arguments.samples)
    if not arguments.keys:
        write_catalogue(catalogue)


if __name__ == "__main__":
    main()
