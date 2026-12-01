"""Literal models of the station elements that are not buildings: platforms with canopies, drop-offs, passages, parks.

The 3D view of the app shows them in its "literal" mode, in place of the coloured blocks of the diagram.
Every model is built from the drawn shape of one element, in metres, Z up, with z = 0 at the base of the element.
Platforms and drop-offs are laid out in a frame turned to their long side; the answer says where the model stands
(centre and rotation). Everything that covers the element from above has the component "Canopy", so that the view
can hide it together with the roofs.
"""

import json
import math
import random
import struct
import zlib

import shapely
import shapely.affinity
import shapely.geometry
import shapely.ops
import shapely.prepared

from station_toolkit.building_templates import parts, placement
from station_toolkit.building_templates.geometry import BOX_FACES, BuildingModel, Frame, evenly_spaced_positions
from station_toolkit.building_templates.materials import MATERIALS

DETAILED_ELEMENT_TYPES = ("platform", "dropoff", "passage", "green")
CANOPY_COMPONENT = "Canopy"

PLATFORM_CANOPY_BAY_METERS = 9.0
PLATFORM_CANOPY_CLEAR_HEIGHT_METERS = 4.3
PLATFORM_CANOPY_RISE_PER_METER = 0.12
PLATFORM_MINIMUM_CANOPY_WIDTH_METERS = 3.0
LANE_WIDTH_METERS = 3.5
CAR_LENGTH_METERS = 4.6
CAR_WIDTH_METERS = 1.8
CAR_BODY_MATERIALS = ("car_white", "car_white", "car_silver", "car_silver", "car_black", "car_blue", "car_red", "car_taxi_yellow")
PASSAGE_PORTAL_SPACING_METERS = 6.0
PASSAGE_MULLION_SPACING_METERS = 3.0
MOVING_WALKWAY_MINIMUM_SEGMENT_METERS = 40.0
PARK_SQUARE_METERS_PER_TREE = 80.0
PARK_MAXIMUM_TREE_COUNT = 350
PARK_TREE_SPACING_METERS = 4.5


# ---- shapes and frames ----------------------------------------------------------------------------------------

def shape_from_rings(polygons):
    """Shapely shape of the rings the app sends ({"exterior": [...], "interiors": [...]} per polygon)."""
    parts_of_shape = []
    for polygon in polygons:
        if len(polygon["exterior"]) < 3:
            continue
        part = shapely.geometry.Polygon(polygon["exterior"], polygon.get("interiors") or [])
        if not part.is_valid:
            part = part.buffer(0)
        if not part.is_empty:
            parts_of_shape.append(part)
    return shapely.ops.unary_union(parts_of_shape) if parts_of_shape else shapely.geometry.Polygon()


def polygons_of(shape):
    if shape.is_empty:
        return []
    if shape.geom_type == "Polygon":
        return [shape]
    return [part for part in getattr(shape, "geoms", []) if part.geom_type == "Polygon" and not part.is_empty]


def long_side_angle_radians(shape):
    """Direction of the long side of the smallest rectangle around the shape."""
    rectangle = shape.minimum_rotated_rectangle
    if rectangle.geom_type != "Polygon":
        return 0.0
    corners = list(rectangle.exterior.coords)
    longest_side = max(
        ((corners[corner_index], corners[corner_index + 1]) for corner_index in range(2)),
        key=lambda side: math.dist(side[0], side[1]),
    )
    return math.atan2(longest_side[1][1] - longest_side[0][1], longest_side[1][0] - longest_side[0][0])


def shape_in_local_frame(shape, center_point, angle_radians):
    moved_shape = shapely.affinity.translate(shape, -center_point[0], -center_point[1])
    return shapely.affinity.rotate(moved_shape, -angle_radians, origin=(0, 0), use_radians=True)


def widest_cross_section(shape, position_x):
    """(lowest y, highest y) of the longest piece of the shape on the line x = position_x, or None."""
    _, lowest_y, _, highest_y = shape.bounds
    crossing = shape.intersection(shapely.geometry.LineString([(position_x, lowest_y - 1), (position_x, highest_y + 1)]))
    pieces = [crossing] if crossing.geom_type == "LineString" else [
        piece for piece in getattr(crossing, "geoms", []) if piece.geom_type == "LineString"
    ]
    pieces = [piece for piece in pieces if not piece.is_empty]
    if not pieces:
        return None
    longest_piece = max(pieces, key=lambda piece: piece.length)
    return min(longest_piece.coords[0][1], longest_piece.coords[-1][1]), max(longest_piece.coords[0][1], longest_piece.coords[-1][1])


def frame_at(point, direction_x, direction_y, length_meters=0.0):
    """Frame whose 'along' is the given direction and whose 'outward' points to its left."""
    return Frame(point[0], point[1], direction_x, direction_y, -direction_y, direction_x, length_meters)


def stations_along_line(line, spacing_meters, margin_meters=0.0):
    """Evenly spaced (point, direction x, direction y, distance) along a shapely line."""
    usable_length = line.length - 2 * margin_meters
    if usable_length <= 0:
        return []
    station_count = max(1, int(round(usable_length / spacing_meters)))
    stations = []
    for station_index in range(station_count + 1):
        distance = margin_meters + usable_length * station_index / station_count
        point = line.interpolate(distance)
        before = line.interpolate(max(0.0, distance - 0.5))
        after = line.interpolate(min(line.length, distance + 0.5))
        direction_length = math.hypot(after.x - before.x, after.y - before.y)
        if direction_length < 1e-6:
            continue
        stations.append(((point.x, point.y), (after.x - before.x) / direction_length, (after.y - before.y) / direction_length, distance))
    return stations


# ---- small objects --------------------------------------------------------------------------------------------

def add_sheet(model, component, material, top_corners, thickness_meters):
    """Thin slab under four (x, y, z) corners given counter-clockwise seen from above; it may be inclined or twisted."""
    bottom_corners = [(corner[0], corner[1], corner[2] - thickness_meters) for corner in top_corners]
    model.add_convex_polyhedron(component, material, bottom_corners + list(top_corners), BOX_FACES)


def add_beam(model, component, material, start_point, end_point, width_meters, depth_meters):
    """Beam whose top runs from start_point to end_point (x, y, z)."""
    model.add_inclined_slab(component, material, start_point, end_point, width_meters, depth_meters)


def add_bench(model, frame, along_center, outward_center, base_elevation, length_meters=1.8, component="Furniture"):
    half_length = length_meters / 2
    model.add_frame_box(component, "wood", frame, along_center - half_length, along_center + half_length,
                        outward_center - 0.24, outward_center + 0.24, base_elevation + 0.38, base_elevation + 0.45)
    for leg_position in (along_center - half_length + 0.2, along_center + half_length - 0.2):
        model.add_frame_box(component, "dark_metal", frame, leg_position - 0.04, leg_position + 0.04,
                            outward_center - 0.2, outward_center + 0.2, base_elevation, base_elevation + 0.38)


def add_lamp_post(model, center_x, center_y, base_elevation, height_meters=4.2, component="Furniture"):
    model.add_cylinder(component, "dark_metal", center_x, center_y, 0.07, base_elevation, base_elevation + height_meters, segment_count=8)
    model.add_cylinder(component, "sign_white", center_x, center_y, 0.28, base_elevation + height_meters,
                       base_elevation + height_meters + 0.18, segment_count=10)


def add_tree(model, center_x, center_y, base_elevation, height_meters, crown_radius_meters, crown_material, component="Planting"):
    trunk_height = height_meters * 0.4
    crown_height = height_meters - trunk_height
    model.add_cylinder(component, "wood_dark", center_x, center_y, 0.14, base_elevation, base_elevation + trunk_height + 0.3, segment_count=6)
    crown_rings = ((0.0, 0.25, 0.7), (0.25, 0.7, 1.0), (0.7, 1.0, 0.6))
    for ring_start, ring_end, ring_radius_ratio in crown_rings:
        model.add_cylinder(component, crown_material, center_x, center_y, crown_radius_meters * ring_radius_ratio,
                           base_elevation + trunk_height + crown_height * ring_start,
                           base_elevation + trunk_height + crown_height * ring_end, segment_count=9)


def add_car(model, frame, along_center, outward_center, base_elevation, body_material, component="Vehicles"):
    """Simple car that looks along the frame."""
    half_length = CAR_LENGTH_METERS / 2
    half_width = CAR_WIDTH_METERS / 2
    model.add_frame_box(component, body_material, frame, along_center - half_length, along_center + half_length,
                        outward_center - half_width, outward_center + half_width, base_elevation + 0.28, base_elevation + 0.86)
    model.add_frame_box(component, "glass_dark", frame, along_center - half_length * 0.5, along_center + half_length * 0.42,
                        outward_center - half_width + 0.1, outward_center + half_width - 0.1, base_elevation + 0.86, base_elevation + 1.38)
    model.add_frame_box(component, body_material, frame, along_center - half_length * 0.44, along_center + half_length * 0.36,
                        outward_center - half_width + 0.14, outward_center + half_width - 0.14, base_elevation + 1.38, base_elevation + 1.44)
    for wheel_along in (along_center - half_length * 0.62, along_center + half_length * 0.62):
        for wheel_outward in (outward_center - half_width - 0.02, outward_center + half_width - 0.2):
            model.add_frame_box(component, "handrail_black", frame, wheel_along - 0.33, wheel_along + 0.33,
                                wheel_outward, wheel_outward + 0.22, base_elevation, base_elevation + 0.66)
    if body_material == "car_taxi_yellow":
        model.add_frame_box(component, "sign_white", frame, along_center - 0.2, along_center + 0.2,
                            outward_center - 0.35, outward_center + 0.35, base_elevation + 1.44, base_elevation + 1.6)


# ---- platform with a butterfly canopy -------------------------------------------------------------------------

def build_platform(model, shape, height_meters, random_generator, has_canopy=True):
    """Platform slab with edge strips, and a canopy on a middle row of columns that follows the width of the platform.

    A platform under a station roof (has_canopy False) gets no canopy of its own.
    """
    deck_elevation = max(height_meters, 0.3)
    model.add_shape_slab("Structure", "concrete", shape, 0.0, deck_elevation - 0.06)
    model.add_shape_slab("Surface", "paving", shape.buffer(-0.35, join_style=2), deck_elevation - 0.06, deck_elevation)
    model.add_shape_slab("Surface", "road_marking", shape.difference(shape.buffer(-0.35, join_style=2)), deck_elevation - 0.06, deck_elevation + 0.005)
    tactile_strip = shape.buffer(-0.9, join_style=2).difference(shape.buffer(-1.3, join_style=2))
    model.add_shape_slab("Surface", "tactile_yellow", tactile_strip, deck_elevation, deck_elevation + 0.02)
    if not has_canopy:
        return

    west, _, east, _ = shape.bounds
    if east - west < 2 * PLATFORM_CANOPY_BAY_METERS:
        return
    valley_elevation = deck_elevation + PLATFORM_CANOPY_CLEAR_HEIGHT_METERS
    stations = []
    for position_x in evenly_spaced_positions(west + 2.5, east - 2.5, PLATFORM_CANOPY_BAY_METERS):
        cross_section = widest_cross_section(shape, position_x)
        if cross_section is None or cross_section[1] - cross_section[0] < PLATFORM_MINIMUM_CANOPY_WIDTH_METERS:
            stations.append(None)
            continue
        half_width = (cross_section[1] - cross_section[0]) / 2 - 0.25
        stations.append({
            "x": position_x, "center_y": (cross_section[0] + cross_section[1]) / 2, "half_width": half_width,
            "edge_elevation": valley_elevation + 0.3 + PLATFORM_CANOPY_RISE_PER_METER * half_width,
        })

    for station_index, station in enumerate(stations):
        if station is None:
            continue
        position_x, center_y, half_width = station["x"], station["center_y"], station["half_width"]
        model.add_cylinder(CANOPY_COMPONENT, "steel_painted_white", position_x, center_y, 0.22, deck_elevation, valley_elevation - 0.2, segment_count=12)
        for side in (-1, 1):
            arm_reach = half_width * 0.8
            arm_end_elevation = valley_elevation + (station["edge_elevation"] - valley_elevation) * 0.8 - 0.16
            add_beam(model, CANOPY_COMPONENT, "steel_painted_white", (position_x, center_y + side * 0.15, valley_elevation - 1.3),
                     (position_x, center_y + side * arm_reach, arm_end_elevation), 0.24, 0.3)
        if station_index % 2 == 1:
            bench_frame = frame_at((position_x, center_y), 1.0, 0.0)
            add_bench(model, bench_frame, PLATFORM_CANOPY_BAY_METERS / 2, 0.0, deck_elevation)
        if station_index % 4 == 2:
            sign_top = valley_elevation - 0.9
            model.add_box(CANOPY_COMPONENT, "sign_blue", position_x - 0.06, center_y - 1.3, sign_top - 0.5, position_x + 0.06, center_y + 1.3, sign_top)
            for rod_y in (center_y - 1.1, center_y + 1.1):
                model.add_box(CANOPY_COMPONENT, "dark_metal", position_x - 0.02, rod_y - 0.02, sign_top, position_x + 0.02, rod_y + 0.02, valley_elevation - 0.2)

    # Roof: one bay between every two columns, and an overhang past the first and last column of a run.
    roof_stations = []
    for station_index, station in enumerate(stations):
        if station is None:
            roof_stations.append(None)
            continue
        if station_index == 0 or stations[station_index - 1] is None:
            roof_stations.append(dict(station, x=station["x"] - 2.0))
        roof_stations.append(station)
        if station_index == len(stations) - 1 or stations[station_index + 1] is None:
            roof_stations.append(dict(station, x=station["x"] + 2.0))
    for first_station, second_station in zip(roof_stations, roof_stations[1:]):
        if first_station is None or second_station is None:
            continue
        for side in (-1, 1):
            def roof_point(station, width_ratio):
                elevation = valley_elevation + (station["edge_elevation"] - valley_elevation) * width_ratio
                return (station["x"], station["center_y"] + side * station["half_width"] * width_ratio, elevation)
            for inner_ratio, outer_ratio, material in ((0.0, 0.3, "arcade_roof_translucent"), (0.3, 1.0, "panel_white")):
                corners = [roof_point(first_station, inner_ratio), roof_point(second_station, inner_ratio),
                           roof_point(second_station, outer_ratio), roof_point(first_station, outer_ratio)]
                if side < 0:
                    corners.reverse()
                add_sheet(model, CANOPY_COMPONENT, material, corners, 0.12)
        add_beam(model, CANOPY_COMPONENT, "steel_painted_white",
                 (first_station["x"], first_station["center_y"], valley_elevation - 0.14),
                 (second_station["x"], second_station["center_y"], valley_elevation - 0.14), 0.36, 0.4)


# ---- drop-off / pick-up ---------------------------------------------------------------------------------------

def build_dropoff(model, shape, height_meters, random_generator):
    """Roadway with lanes and standing cars, and a kerb with a canopy along one long side (both sides when it is deep)."""
    road_elevation = max(height_meters - 0.02, 0.05)
    kerb_elevation = road_elevation + 0.17
    west, south, east, north = shape.bounds
    depth_meters = north - south
    kerb_width = min(4.0, depth_meters * 0.3)
    kerb_sides = [1, -1] if depth_meters > 24 else [1]

    kerb_strips = []
    for side in kerb_sides:
        strip_box = shapely.geometry.box(west, north - kerb_width, east, north) if side > 0 else shapely.geometry.box(west, south, east, south + kerb_width)
        kerb_strips.append((side, shape.intersection(strip_box)))
    kerb_shape = shapely.ops.unary_union([strip for _, strip in kerb_strips])
    road_shape = shape.difference(kerb_shape)
    model.add_shape_slab("Surface", "asphalt", shape, 0.0, road_elevation)
    model.add_shape_slab("Surface", "paving", kerb_shape.buffer(-0.15, join_style=2), road_elevation, kerb_elevation)
    model.add_shape_slab("Surface", "stone_granite", kerb_shape.difference(kerb_shape.buffer(-0.15, join_style=2)), road_elevation, kerb_elevation + 0.005)

    def add_marking(marking_box):
        if road_shape.contains(marking_box):
            model.add_shape_slab("Surface", "road_marking", marking_box, road_elevation, road_elevation + 0.015)

    road_south = south + (kerb_width if -1 in kerb_sides else 0.0)
    road_north = north - kerb_width
    lane_count = max(1, int((road_north - road_south) / LANE_WIDTH_METERS))
    lane_width = (road_north - road_south) / lane_count
    for lane_line_index in range(1, lane_count):
        line_y = road_south + lane_line_index * lane_width
        dash_start = west + 1.0
        while dash_start + 3.0 < east:
            add_marking(shapely.geometry.box(dash_start, line_y - 0.075, dash_start + 3.0, line_y + 0.075))
            dash_start += 6.0
    crossing_center_x = (west + east) / 2
    if east - west > 30:
        for stripe_index in range(-3, 4):
            stripe_x = crossing_center_x + stripe_index * 1.0
            add_marking(shapely.geometry.box(stripe_x - 0.25, road_south + 0.3, stripe_x + 0.25, road_north - 0.3))

    # Cars: most stand in the lane beside a kerb, a few drive in the lanes further out.
    car_frame = frame_at((0.0, 0.0), 1.0, 0.0)
    for lane_index in range(lane_count):
        lane_center_y = road_south + (lane_index + 0.5) * lane_width
        is_beside_kerb = lane_index == lane_count - 1 or (lane_index == 0 and -1 in kerb_sides)
        car_probability = 0.6 if is_beside_kerb else 0.12
        car_center_x = west + 4.0 + random_generator.uniform(0.0, 3.0)
        while car_center_x + CAR_LENGTH_METERS / 2 < east - 1.0:
            is_near_crossing = east - west > 30 and abs(car_center_x - crossing_center_x) < 7.0
            car_box = shapely.geometry.box(car_center_x - CAR_LENGTH_METERS / 2, lane_center_y - CAR_WIDTH_METERS / 2,
                                           car_center_x + CAR_LENGTH_METERS / 2, lane_center_y + CAR_WIDTH_METERS / 2)
            if not is_near_crossing and random_generator.random() < car_probability and road_shape.contains(car_box):
                add_car(model, car_frame, car_center_x, lane_center_y, road_elevation, random_generator.choice(CAR_BODY_MATERIALS))
            car_center_x += CAR_LENGTH_METERS + 1.6 + random_generator.uniform(0.0, 2.5)

    for side, strip in kerb_strips:
        if strip.is_empty or kerb_width < 1.5:
            continue
        kerb_center_y = north - kerb_width / 2 if side > 0 else south + kerb_width / 2
        kerb_edge_y = north - kerb_width if side > 0 else south + kerb_width
        canopy_elevation = kerb_elevation + 4.2
        cantilever_box = (shapely.geometry.box(west, kerb_edge_y - 2.5, east, north) if side > 0
                          else shapely.geometry.box(west, south, east, kerb_edge_y + 2.5))
        canopy_shape = shape.intersection(cantilever_box).buffer(-0.3, join_style=2)
        model.add_shape_slab(CANOPY_COMPONENT, "panel_white", canopy_shape, canopy_elevation, canopy_elevation + 0.3)
        model.add_shape_slab(CANOPY_COMPONENT, "arcade_roof_translucent", canopy_shape.buffer(-1.0, join_style=2),
                             canopy_elevation + 0.3, canopy_elevation + 0.36)
        for column_index, column_x in enumerate(evenly_spaced_positions(west + 2.0, east - 2.0, 8.0)):
            if not strip.contains(shapely.geometry.Point(column_x, kerb_center_y).buffer(0.4)):
                continue
            model.add_cylinder(CANOPY_COMPONENT, "steel_painted_white", column_x, kerb_center_y, 0.2, kerb_elevation, canopy_elevation, segment_count=12)
            if column_index % 2 == 0:
                add_bench(model, car_frame, column_x + 3.0, kerb_center_y + side * 0.6, kerb_elevation)
        for bollard_x in evenly_spaced_positions(west + 1.0, east - 1.0, 3.0):
            bollard_y = kerb_edge_y + side * 0.4
            if strip.contains(shapely.geometry.Point(bollard_x, bollard_y)):
                model.add_cylinder("Furniture", "stainless", bollard_x, bollard_y, 0.09, kerb_elevation, kerb_elevation + 0.8, segment_count=8)
        for totem_x in (west + 3.0, east - 3.0):
            if strip.contains(shapely.geometry.Point(totem_x, kerb_center_y - side * 0.8)):
                model.add_box("Furniture", "sign_blue", totem_x - 0.35, kerb_center_y - side * 0.8 - 0.08, kerb_elevation,
                              totem_x + 0.35, kerb_center_y - side * 0.8 + 0.08, kerb_elevation + 2.6)


# ---- passage --------------------------------------------------------------------------------------------------

def build_passage(model, shape, height_meters, center_line_points, width_meters, random_generator):
    """Glazed walkway along the drawn centre line: floor, walls, portal frames, roof, and moving walkways on long runs."""
    floor_elevation = 0.25
    ceiling_elevation = max(3.0, height_meters - 0.5)
    roof_elevation = max(height_meters, ceiling_elevation + 0.3)
    model.add_shape_slab("Structure", "floor_finish", shape, 0.0, floor_elevation)
    model.add_shape_slab(CANOPY_COMPONENT, "panel_white", shape.buffer(0.3, join_style=2), ceiling_elevation, roof_elevation)

    center_line = shapely.geometry.LineString(center_line_points) if len(center_line_points) >= 2 else None
    wall_band = shape.difference(shape.buffer(-0.14, join_style=2))
    if center_line is not None:
        # The two ends of the passage stay open.
        for end_point, neighbour_point in ((center_line_points[0], center_line_points[1]), (center_line_points[-1], center_line_points[-2])):
            direction_length = math.dist(end_point, neighbour_point) or 1.0
            across_x = -(neighbour_point[1] - end_point[1]) / direction_length
            across_y = (neighbour_point[0] - end_point[0]) / direction_length
            opening_half_width = max(width_meters / 2 - 0.5, 0.5)
            opening_line = shapely.geometry.LineString([
                (end_point[0] - across_x * opening_half_width, end_point[1] - across_y * opening_half_width),
                (end_point[0] + across_x * opening_half_width, end_point[1] + across_y * opening_half_width),
            ])
            wall_band = wall_band.difference(opening_line.buffer(0.6, cap_style=2))
    model.add_shape_slab("Facade", "panel_silver", wall_band, floor_elevation, 1.0)
    model.add_shape_slab("Glazing", "glass_clear", wall_band.buffer(-0.04, join_style=2), 1.0, ceiling_elevation - 0.45)
    model.add_shape_slab("Facade", "panel_white", wall_band, ceiling_elevation - 0.45, ceiling_elevation)
    if center_line is None:
        return

    guide_strip = center_line.buffer(0.15, cap_style=2).intersection(shape)
    model.add_shape_slab("Surface", "tactile_yellow", guide_strip, floor_elevation, floor_elevation + 0.02)
    side_offset = width_meters / 2 - 0.07
    for point, direction_x, direction_y, _ in stations_along_line(center_line, PASSAGE_MULLION_SPACING_METERS, 1.5):
        for side in (-1, 1):
            mullion_x = point[0] - direction_y * side * side_offset
            mullion_y = point[1] + direction_x * side * side_offset
            model.add_cylinder("Facade", "aluminium", mullion_x, mullion_y, 0.06, 1.0, ceiling_elevation - 0.45, segment_count=6)
    portal_offset = width_meters / 2 - 0.32
    for station_index, (point, direction_x, direction_y, _) in enumerate(stations_along_line(center_line, PASSAGE_PORTAL_SPACING_METERS, 1.0)):
        side_points = [(point[0] - direction_y * side * portal_offset, point[1] + direction_x * side * portal_offset) for side in (-1, 1)]
        for side_point in side_points:
            model.add_cylinder("Structure", "steel_painted_white", side_point[0], side_point[1], 0.15, floor_elevation, ceiling_elevation - 0.05, segment_count=10)
        add_beam(model, "Structure", "steel_painted_white", (side_points[0][0], side_points[0][1], ceiling_elevation - 0.02),
                 (side_points[1][0], side_points[1][1], ceiling_elevation - 0.02), 0.28, 0.4)
        if station_index % 5 == 2 and ceiling_elevation > 3.4:
            sign_half_width = min(1.6, width_meters / 2 - 1.0)
            if sign_half_width > 0.6:
                add_beam(model, "Furniture", "sign_blue",
                         (point[0] + direction_y * sign_half_width, point[1] - direction_x * sign_half_width, ceiling_elevation - 0.55),
                         (point[0] - direction_y * sign_half_width, point[1] + direction_x * sign_half_width, ceiling_elevation - 0.55), 0.1, 0.45)

    if width_meters >= 7.0:
        for start_point, end_point in zip(center_line_points, center_line_points[1:]):
            segment_length = math.dist(start_point, end_point)
            if segment_length < MOVING_WALKWAY_MINIMUM_SEGMENT_METERS:
                continue
            frame = frame_at(start_point, (end_point[0] - start_point[0]) / segment_length, (end_point[1] - start_point[1]) / segment_length, segment_length)
            for belt_inner, belt_outer in ((0.6, 1.7), (-1.7, -0.6)):
                model.add_frame_box("Furniture", "escalator_step", frame, 8.0, segment_length - 8.0, belt_inner + 0.05, belt_outer - 0.05,
                                    floor_elevation, floor_elevation + 0.06)
                for balustrade_position in (belt_inner + 0.05, belt_outer):
                    parts.add_balustrade(model, frame, 8.0, segment_length - 8.0, balustrade_position, floor_elevation, "glass",
                                         "glass_clear", height_meters=1.0, component="Furniture")


# ---- park -----------------------------------------------------------------------------------------------------

def build_park(model, shape, height_meters, random_generator):
    """Lawn with a kerb, a winding path along the long side, a cross path, a round place with a pond, trees, benches, lamps."""
    lawn_elevation = max(height_meters, 0.1)
    path_elevation = lawn_elevation + 0.04
    inner_shape = shape.buffer(-0.25, join_style=2)
    model.add_shape_slab("Surface", "lawn", shape, 0.0, lawn_elevation)
    model.add_shape_slab("Surface", "stone_light", shape.difference(inner_shape), lawn_elevation, lawn_elevation + 0.1)
    if shape.area < 60 or inner_shape.is_empty:
        for _ in range(2):
            point = inner_shape.representative_point() if not inner_shape.is_empty else shape.representative_point()
            add_tree(model, point.x + random_generator.uniform(-1, 1), point.y + random_generator.uniform(-1, 1), lawn_elevation,
                     random_generator.uniform(5, 7), random_generator.uniform(1.6, 2.2), "tree_crown")
        return

    west, south, east, north = shape.bounds
    axis_angle = long_side_angle_radians(shape)
    axis_x, axis_y = math.cos(axis_angle), math.sin(axis_angle)
    center_point = shape.centroid if shape.contains(shape.centroid) else shape.representative_point()
    half_length = math.hypot(east - west, north - south) / 2
    short_side = max(4.0, min(shape.minimum_rotated_rectangle.exterior.length / 2 - half_length, half_length))
    wave_amplitude = min(0.12 * short_side, 8.0)
    main_path_points = []
    sample_count = max(8, int(half_length / 3))
    for sample_index in range(-sample_count, sample_count + 1):
        along = half_length * sample_index / sample_count
        across = wave_amplitude * math.sin(math.pi * 2.0 * sample_index / sample_count)
        main_path_points.append((center_point.x + axis_x * along - axis_y * across, center_point.y + axis_y * along + axis_x * across))
    main_path = shapely.geometry.LineString(main_path_points)
    cross_path = shapely.geometry.LineString([
        (center_point.x - axis_y * half_length, center_point.y + axis_x * half_length),
        (center_point.x + axis_y * half_length, center_point.y - axis_x * half_length),
    ])
    place_radius = max(3.0, min(9.0, math.sqrt(shape.area) / 8))
    place = center_point.buffer(place_radius, 24)
    path_width = 3.0 if shape.area > 1500 else 2.0
    paths = shapely.ops.unary_union([main_path.buffer(path_width / 2), cross_path.buffer(path_width / 2 * 0.8), place])
    if shape.area > 4000:
        loop_distance = min(10.0, short_side / 4)
        loop_outer = shape.buffer(-loop_distance, join_style=1)
        paths = shapely.ops.unary_union([paths, loop_outer.difference(loop_outer.buffer(-2.2, join_style=1))])
    paths = paths.intersection(inner_shape)
    model.add_shape_slab("Surface", "paving", paths, lawn_elevation, path_elevation)

    if inner_shape.contains(place):
        pond_rim = center_point.buffer(place_radius * 0.5, 24).difference(center_point.buffer(place_radius * 0.42, 24))
        model.add_shape_slab("Furniture", "stone_light", pond_rim, path_elevation, path_elevation + 0.45)
        model.add_cylinder("Furniture", "water", center_point.x, center_point.y, place_radius * 0.42, path_elevation, path_elevation + 0.35, segment_count=24)

    main_path_inside = main_path.intersection(inner_shape.buffer(-1.0))
    for path_piece in ([main_path_inside] if main_path_inside.geom_type == "LineString" else list(getattr(main_path_inside, "geoms", []))):
        if path_piece.geom_type != "LineString" or path_piece.length < 8:
            continue
        for station_index, (point, direction_x, direction_y, _) in enumerate(stations_along_line(path_piece, 12.0, 3.0)):
            if place.buffer(1.5).contains(shapely.geometry.Point(point)):
                continue
            side = 1 if station_index % 2 == 0 else -1
            frame = frame_at(point, direction_x, direction_y)
            add_bench(model, frame, 0.0, side * (path_width / 2 + 0.5), lawn_elevation)
            if station_index % 2 == 0:
                lamp_x = point[0] + direction_y * side * (path_width / 2 + 0.5)
                lamp_y = point[1] - direction_x * side * (path_width / 2 + 0.5)
                if inner_shape.contains(shapely.geometry.Point(lamp_x, lamp_y)):
                    add_lamp_post(model, lamp_x, lamp_y, lawn_elevation)

    # Trees: random places on the lawn, clear of the paths and not too close to each other.
    planting_area = inner_shape.buffer(-2.0).difference(paths.buffer(1.8))
    tree_count = int(min(PARK_MAXIMUM_TREE_COUNT, max(3, shape.area / PARK_SQUARE_METERS_PER_TREE)))
    if planting_area.is_empty:
        return
    prepared_planting_area = shapely.prepared.prep(planting_area)
    occupied_cells = {}
    placed_tree_count = 0
    for _ in range(tree_count * 12):
        if placed_tree_count >= tree_count:
            break
        tree_x = random_generator.uniform(west, east)
        tree_y = random_generator.uniform(south, north)
        cell = (int(tree_x // PARK_TREE_SPACING_METERS), int(tree_y // PARK_TREE_SPACING_METERS))
        is_too_close = any(
            math.dist((tree_x, tree_y), other_tree) < PARK_TREE_SPACING_METERS
            for cell_x in range(cell[0] - 1, cell[0] + 2) for cell_y in range(cell[1] - 1, cell[1] + 2)
            for other_tree in occupied_cells.get((cell_x, cell_y), [])
        )
        if is_too_close or not prepared_planting_area.contains(shapely.geometry.Point(tree_x, tree_y)):
            continue
        occupied_cells.setdefault(cell, []).append((tree_x, tree_y))
        placed_tree_count += 1
        add_tree(model, tree_x, tree_y, lawn_elevation, random_generator.uniform(5.0, 9.5), random_generator.uniform(1.8, 3.2),
                 random_generator.choice(("tree_crown", "tree_crown", "tree_crown_dark")))


# ---- oval station: hall in the middle, platform cover around it (Beijing South) --------------------------------
# Laid out after the aerial photo of Beijing South: an oval hall roof with a straight glazed band from tip to tip
# that is waisted in the middle; around it the ring road in a dark gap; outside it two crescent platform covers in
# two tiers each, with rows of dark roof-light slots that run parallel to the platforms.

COVER_STRIP_COUNT = 64
COVER_PANEL_LENGTH_METERS = 12.0
COVER_THICKNESS_METERS = 0.5
# Heights above the ground. Approximate: the real hall roof peaks at about 40 m, the platform cover ends at about 16.5 m.
HALL_ROOF_PEAK_HEIGHT_METERS = 40.0
HALL_ROOF_EDGE_HEIGHT_METERS = 27.0
HALL_FLOOR_HEIGHT_METERS = 9.0
# The roof reaches out over the kerb of the ring road, about as far as the middle of the ring viaduct.
HALL_ROOF_OVERHANG_METERS = 14.0
HALL_ROOF_STRIP_COUNT = 48
HALL_ROOF_SIDE_PANEL_COUNT = 4
HALL_SKYLIGHT_PANEL_COUNT = 4
HALL_SKYLIGHT_HALF_WIDTH_AT_MIDDLE_METERS = 18.0
HALL_SKYLIGHT_HALF_WIDTH_AT_TIPS_METERS = 31.0
HALL_VENTILATOR_SPACING_METERS = 26.0
COVER_INNER_TIER_HEIGHTS_METERS = (27.0, 23.5)
COVER_OUTER_TIER_HEIGHTS_METERS = (21.5, 16.5)
COVER_INNER_TIER_SHARE = 0.5
# Dark gap between the hall roof and the platform cover, through which the ring road shows.
RING_ROAD_GAP_METERS = 11.0
ROOF_LIGHT_SLOT_WIDTH_METERS = 2.8
# Hall outline when the sketch has no hall element under the roof: shares of the half sizes of the oval.
DEFAULT_HALL_ACROSS_TRACKS_SHARE = 0.84
DEFAULT_HALL_ALONG_TRACKS_SHARE = 0.3


def cross_section_pieces(shape, position_x):
    """All (lowest y, highest y) pieces of the shape on the line x = position_x, from low y to high y."""
    _, lowest_y, _, highest_y = shape.bounds
    crossing = shape.intersection(shapely.geometry.LineString([(position_x, lowest_y - 1), (position_x, highest_y + 1)]))
    pieces = [crossing] if crossing.geom_type == "LineString" else [
        piece for piece in getattr(crossing, "geoms", []) if piece.geom_type == "LineString"
    ]
    spans = [
        (min(piece.coords[0][1], piece.coords[-1][1]), max(piece.coords[0][1], piece.coords[-1][1]))
        for piece in pieces if not piece.is_empty
    ]
    return sorted(span for span in spans if span[1] - span[0] > 0.5)


def build_station_hall(model, hall_shape, local_height):
    """The station house: an oval hall with glass walls from the elevated floor up, under a shallow dome that reaches
    out over the ring road. A glazed band runs along the long axis of the oval from tip to tip, narrowest in the middle."""
    hall_center = hall_shape.centroid.coords[0]
    axis_angle = long_side_angle_radians(hall_shape)
    # Hall frame: the first coordinate runs along the long axis of the oval, the second across it.
    roof_shape = shape_in_local_frame(hall_shape.buffer(HALL_ROOF_OVERHANG_METERS, 24), hall_center, axis_angle)
    cosine, sine = math.cos(axis_angle), math.sin(axis_angle)

    def model_point(along, across, height_above_ground):
        return (hall_center[0] + along * cosine - across * sine, hall_center[1] + along * sine + across * cosine,
                local_height(height_above_ground))

    low_along, low_across, high_along, high_across = roof_shape.bounds
    half_length = (high_along - low_along) / 2
    half_width = (high_across - low_across) / 2
    middle_along = (low_along + high_along) / 2
    middle_across = (low_across + high_across) / 2

    def roof_height(along, across):
        radius_share_squared = ((along - middle_along) / half_length) ** 2 + ((across - middle_across) / half_width) ** 2
        return HALL_ROOF_EDGE_HEIGHT_METERS + (HALL_ROOF_PEAK_HEIGHT_METERS - HALL_ROOF_EDGE_HEIGHT_METERS) * (1 - min(1.0, radius_share_squared))

    def skylight_half_width(along):
        tip_share = min(1.0, abs(along - middle_along) / half_length)
        return HALL_SKYLIGHT_HALF_WIDTH_AT_MIDDLE_METERS + (
            HALL_SKYLIGHT_HALF_WIDTH_AT_TIPS_METERS - HALL_SKYLIGHT_HALF_WIDTH_AT_MIDDLE_METERS) * tip_share ** 2

    def across_positions(along):
        """Panel edges across the roof at this place: (positions, index of the first and of the last skylight edge)."""
        span = widest_cross_section(roof_shape, along)
        if span is None:
            return None
        band_low = max(span[0], middle_across - skylight_half_width(along))
        band_high = min(span[1], middle_across + skylight_half_width(along))
        positions = [span[0] + (band_low - span[0]) * panel_index / HALL_ROOF_SIDE_PANEL_COUNT for panel_index in range(HALL_ROOF_SIDE_PANEL_COUNT)]
        positions += [band_low + (band_high - band_low) * panel_index / HALL_SKYLIGHT_PANEL_COUNT for panel_index in range(HALL_SKYLIGHT_PANEL_COUNT)]
        positions += [band_high + (span[1] - band_high) * panel_index / HALL_ROOF_SIDE_PANEL_COUNT for panel_index in range(HALL_ROOF_SIDE_PANEL_COUNT + 1)]
        return positions

    strip_positions = [
        low_along + (high_along - low_along) * (0.006 + 0.988 * strip_index / HALL_ROOF_STRIP_COUNT)
        for strip_index in range(HALL_ROOF_STRIP_COUNT + 1)
    ]
    strip_edges = [across_positions(along) for along in strip_positions]
    first_skylight_edge = HALL_ROOF_SIDE_PANEL_COUNT
    last_skylight_edge = HALL_ROOF_SIDE_PANEL_COUNT + HALL_SKYLIGHT_PANEL_COUNT
    for strip_index in range(HALL_ROOF_STRIP_COUNT):
        start_along, end_along = strip_positions[strip_index], strip_positions[strip_index + 1]
        start_edges, end_edges = strip_edges[strip_index], strip_edges[strip_index + 1]
        if start_edges is None or end_edges is None:
            continue
        for edge_index in range(len(start_edges) - 1):
            is_skylight = first_skylight_edge <= edge_index < last_skylight_edge
            corners = [
                (start_along, start_edges[edge_index]), (end_along, end_edges[edge_index]),
                (end_along, end_edges[edge_index + 1]), (start_along, start_edges[edge_index + 1]),
            ]
            if abs(corners[0][1] - corners[3][1]) < 0.05 and abs(corners[1][1] - corners[2][1]) < 0.05:
                continue
            add_sheet(model, CANOPY_COMPONENT, "photovoltaic_glass" if is_skylight else "roof_metal_beige",
                      [model_point(along, across, roof_height(along, across)) for along, across in corners], COVER_THICKNESS_METERS)
        # Glazing bars of the band: one across it at every strip, and one along each of its panel edges.
        for edge_index in range(first_skylight_edge, last_skylight_edge + 1):
            bar_start = model_point(start_along, start_edges[edge_index], roof_height(start_along, start_edges[edge_index]) + 0.12)
            bar_end = model_point(end_along, end_edges[edge_index], roof_height(end_along, end_edges[edge_index]) + 0.12)
            add_beam(model, CANOPY_COMPONENT, "steel_painted_white", bar_start, bar_end, 0.5 if first_skylight_edge < edge_index < last_skylight_edge else 0.9, 0.3)
        for edge_index in range(first_skylight_edge, last_skylight_edge):
            bar_start = model_point(start_along, start_edges[edge_index], roof_height(start_along, start_edges[edge_index]) + 0.12)
            bar_end = model_point(start_along, start_edges[edge_index + 1], roof_height(start_along, start_edges[edge_index + 1]) + 0.12)
            add_beam(model, CANOPY_COMPONENT, "steel_painted_white", bar_start, bar_end, 0.35, 0.3)
        # Dark eave along both edges of the roof.
        for edge_index in (0, len(start_edges) - 1):
            eave_start = model_point(start_along, start_edges[edge_index], roof_height(start_along, start_edges[edge_index]) + 0.2)
            eave_end = model_point(end_along, end_edges[edge_index], roof_height(end_along, end_edges[edge_index]) + 0.2)
            add_beam(model, CANOPY_COMPONENT, "panel_dark", eave_start, eave_end, 0.8, 1.4)

    # Round ventilators in rows beside the glazed band, as on the real roof.
    ventilator_count = int(2 * half_length * 0.86 // HALL_VENTILATOR_SPACING_METERS)
    for ventilator_index in range(ventilator_count):
        along = middle_along + (ventilator_index - (ventilator_count - 1) / 2) * HALL_VENTILATOR_SPACING_METERS
        span = widest_cross_section(roof_shape, along)
        if span is None:
            continue
        for side in (-1, 1):
            for side_share in (0.3, 0.72):
                band_edge = middle_across + side * skylight_half_width(along)
                roof_edge = span[1] if side > 0 else span[0]
                if (roof_edge - band_edge) * side < 14.0:
                    continue
                across = band_edge + (roof_edge - band_edge) * side_share
                center = model_point(along, across, roof_height(along, across))
                model.add_cylinder(CANOPY_COMPONENT, "aluminium", center[0], center[1], 1.5, center[2] - 0.1, center[2] + 0.7, segment_count=12)

    # Glass wall of the hall with posts, and the floor, so that the house reads as a volume when the roof is hidden.
    wall_shape = shape_in_local_frame(hall_shape.buffer(2.0, 16), hall_center, axis_angle)
    wall_boundary = wall_shape.exterior
    wall_point_count = max(24, int(wall_boundary.length // 9.0))
    wall_points = [wall_boundary.interpolate(point_index / wall_point_count, normalized=True).coords[0] for point_index in range(wall_point_count)]
    wall_bottom = local_height(HALL_FLOOR_HEIGHT_METERS)
    for point_index in range(wall_point_count):
        first_point = wall_points[point_index]
        second_point = wall_points[(point_index + 1) % wall_point_count]
        first_top = roof_height(first_point[0], first_point[1]) - COVER_THICKNESS_METERS
        second_top = roof_height(second_point[0], second_point[1]) - COVER_THICKNESS_METERS
        outer_corners = [
            model_point(first_point[0], first_point[1], HALL_FLOOR_HEIGHT_METERS), model_point(second_point[0], second_point[1], HALL_FLOOR_HEIGHT_METERS),
            model_point(second_point[0], second_point[1], second_top), model_point(first_point[0], first_point[1], first_top),
        ]
        inner_corners = [
            model_point(0.997 * first_point[0], 0.997 * first_point[1], HALL_FLOOR_HEIGHT_METERS),
            model_point(0.997 * second_point[0], 0.997 * second_point[1], HALL_FLOOR_HEIGHT_METERS),
            model_point(0.997 * second_point[0], 0.997 * second_point[1], second_top),
            model_point(0.997 * first_point[0], 0.997 * first_point[1], first_top),
        ]
        model.add_convex_polyhedron("Facade", "glass_office", outer_corners + inner_corners, BOX_FACES)
        post = model_point(first_point[0], first_point[1], first_top)
        model.add_cylinder("Facade", "steel_painted_white", post[0], post[1], 0.4, wall_bottom, post[2], segment_count=10)
    model.add_shape_slab("Structure", "stone_light", hall_shape, wall_bottom - 0.6, wall_bottom)
    return hall_shape.buffer(HALL_ROOF_OVERHANG_METERS, 24)


def build_platform_cover(model, cover_shape, outline_shape, hall_center_y, local_height):
    """The cover over the platforms: what is left of the oval beside the hall roof and the ring road, as two crescents.
    Each falls away from the hall in two tiers with a step between them, and carries rows of dark roof-light slots
    that run along the tracks (y), parallel to the platforms."""
    west, _, east, _ = outline_shape.bounds
    ground_height = local_height(0.0)

    def piece_height(piece_share):
        """Height above the ground along a piece; piece_share runs from 0 (hall side) to 1 (outer edge)."""
        if piece_share <= COVER_INNER_TIER_SHARE:
            tier_share = piece_share / COVER_INNER_TIER_SHARE
            return COVER_INNER_TIER_HEIGHTS_METERS[0] + (COVER_INNER_TIER_HEIGHTS_METERS[1] - COVER_INNER_TIER_HEIGHTS_METERS[0]) * tier_share
        tier_share = (piece_share - COVER_INNER_TIER_SHARE) / (1 - COVER_INNER_TIER_SHARE)
        return COVER_OUTER_TIER_HEIGHTS_METERS[0] + (COVER_OUTER_TIER_HEIGHTS_METERS[1] - COVER_OUTER_TIER_HEIGHTS_METERS[0]) * tier_share ** 1.3

    def oriented(piece):
        """(hall side y, outer y) of a piece."""
        return piece if abs(piece[0] - hall_center_y) < abs(piece[1] - hall_center_y) else (piece[1], piece[0])

    def piece_point(position_x, piece, piece_share, lift_meters=0.0, is_outer_tier=None):
        hall_side_y, outer_y = oriented(piece)
        height_share = piece_share
        if is_outer_tier is True:
            height_share = max(piece_share, COVER_INNER_TIER_SHARE + 1e-6)
        elif is_outer_tier is False:
            height_share = min(piece_share, COVER_INNER_TIER_SHARE)
        return (position_x, hall_side_y + (outer_y - hall_side_y) * piece_share, local_height(piece_height(height_share)) + lift_meters)

    def add_cover_panel(material, corners):
        # add_sheet wants the corners counter-clockwise seen from above.
        signed_area = sum(
            corners[corner_index][0] * corners[(corner_index + 1) % 4][1] - corners[(corner_index + 1) % 4][0] * corners[corner_index][1]
            for corner_index in range(4)
        )
        add_sheet(model, CANOPY_COMPONENT, material, corners if signed_area > 0 else list(reversed(corners)), COVER_THICKNESS_METERS)

    strip_positions = [west + (east - west) * (0.008 + 0.984 * strip_index / COVER_STRIP_COUNT) for strip_index in range(COVER_STRIP_COUNT + 1)]
    strip_pieces = [cross_section_pieces(cover_shape, position_x) for position_x in strip_positions]
    for strip_index in range(COVER_STRIP_COUNT):
        start_x, end_x = strip_positions[strip_index], strip_positions[strip_index + 1]
        start_pieces, end_pieces = strip_pieces[strip_index], strip_pieces[strip_index + 1]
        if not start_pieces or len(start_pieces) != len(end_pieces):
            continue
        for start_piece, end_piece in zip(start_pieces, end_pieces):
            piece_length = max(start_piece[1] - start_piece[0], end_piece[1] - end_piece[0])
            for is_outer_tier, tier_start_share, tier_end_share in (
                    (False, 0.0, COVER_INNER_TIER_SHARE), (True, COVER_INNER_TIER_SHARE, 1.0)):
                tier_length = piece_length * (tier_end_share - tier_start_share)
                panel_count = max(1, int(round(tier_length / COVER_PANEL_LENGTH_METERS)))
                for panel_index in range(panel_count):
                    low_share = tier_start_share + (tier_end_share - tier_start_share) * panel_index / panel_count
                    high_share = tier_start_share + (tier_end_share - tier_start_share) * (panel_index + 1) / panel_count
                    add_cover_panel("panel_white", [
                        piece_point(start_x, start_piece, low_share, is_outer_tier=is_outer_tier),
                        piece_point(end_x, end_piece, low_share, is_outer_tier=is_outer_tier),
                        piece_point(end_x, end_piece, high_share, is_outer_tier=is_outer_tier),
                        piece_point(start_x, start_piece, high_share, is_outer_tier=is_outer_tier),
                    ])
                # A dark roof-light slot along the tracks in every second strip, over the middle part of the tier.
                if strip_index % 2 == 0 and tier_length > 14.0:
                    middle_x = (start_x + end_x) / 2
                    middle_piece = ((start_piece[0] + end_piece[0]) / 2, (start_piece[1] + end_piece[1]) / 2)
                    slot_shares = [tier_start_share + (tier_end_share - tier_start_share) * slot_share for slot_share in (0.2, 0.4, 0.6, 0.8)]
                    for slot_start_share, slot_end_share in zip(slot_shares, slot_shares[1:]):
                        add_beam(model, CANOPY_COMPONENT, "glass_dark",
                                 piece_point(middle_x, middle_piece, slot_start_share, 0.14, is_outer_tier),
                                 piece_point(middle_x, middle_piece, slot_end_share, 0.14, is_outer_tier),
                                 ROOF_LIGHT_SLOT_WIDTH_METERS, 0.14)
            # Step between the two tiers, and a fascia at the hall side and at the outer edge.
            step_top_start = piece_point(start_x, start_piece, COVER_INNER_TIER_SHARE, 0.1, False)
            step_top_end = piece_point(end_x, end_piece, COVER_INNER_TIER_SHARE, 0.1, False)
            add_beam(model, CANOPY_COMPONENT, "panel_dark", step_top_start, step_top_end, 0.6,
                     COVER_INNER_TIER_HEIGHTS_METERS[1] - COVER_OUTER_TIER_HEIGHTS_METERS[0] + 0.6)
            for edge_share in (0.0, 1.0):
                add_beam(model, CANOPY_COMPONENT, "panel_dark", piece_point(start_x, start_piece, edge_share, 0.3),
                         piece_point(end_x, end_piece, edge_share, 0.3), 0.8, 1.6)
            # Columns: near both edges and under the step in every fourth strip.
            if strip_index % 4 == 0 and start_piece[1] - start_piece[0] > 8.0:
                for column_share in (0.05, COVER_INNER_TIER_SHARE - 0.03, 0.95):
                    column_point = piece_point(start_x, start_piece, column_share)
                    model.add_cylinder("Structure", "steel_painted_white", column_point[0], column_point[1], 0.6, ground_height,
                                       column_point[2] - COVER_THICKNESS_METERS, segment_count=12)


def build_oval_station_shell(model, shape, base_elevation_meters, hall_shape=None):
    """Existing oval station like Beijing South. The station house is the smaller oval in the middle (hall_shape); an
    elevated ring road runs around it; the outer oval is only the cover over the platforms.

    x of the given shapes runs across the tracks, y along them. The plans follow the drawn outlines; the heights are
    approximate. Heights in the model count from the base elevation of the element.
    """
    def local_height(height_above_ground):
        return height_above_ground - base_elevation_meters

    west, south, east, north = shape.bounds
    if hall_shape is None or hall_shape.is_empty or not hall_shape.intersects(shape):
        unit_circle = shapely.geometry.Point((west + east) / 2, (south + north) / 2).buffer(1.0, 32)
        hall_shape = shapely.affinity.scale(
            unit_circle, DEFAULT_HALL_ACROSS_TRACKS_SHARE * (east - west) / 2, DEFAULT_HALL_ALONG_TRACKS_SHARE * (north - south) / 2
        )
    hall_polygon = max(polygons_of(hall_shape), key=lambda part: part.area)
    hall_polygon = shapely.geometry.Polygon(hall_polygon.exterior)
    hall_roof_shape = build_station_hall(model, hall_polygon, local_height)
    cover_shape = shape.difference(hall_roof_shape.buffer(RING_ROAD_GAP_METERS, 16))
    build_platform_cover(model, cover_shape, shape, hall_polygon.centroid.y, local_height)


# ---- one element ----------------------------------------------------------------------------------------------

LITERAL_MODEL_BUILDERS = ("oval_station_shell",)


def build_detail_model(request):
    """request: {"element_type", "id", "polygons", "center_line", "width_meters", "height_meters"} (world coordinates).

    Returns (model, placement of the model in the world).
    """
    element_type = request["element_type"]
    literal_model = request.get("literal_model")
    if literal_model and literal_model not in LITERAL_MODEL_BUILDERS:
        raise ValueError(f"unknown literal model {literal_model}")
    if not literal_model and element_type not in DETAILED_ELEMENT_TYPES:
        raise ValueError(f"no literal model for element type {element_type}")
    world_shape = shape_from_rings(request["polygons"])
    if world_shape.is_empty:
        raise ValueError("the element has no area")
    random_generator = random.Random(zlib.crc32(str(request.get("id", "")).encode("utf-8")))
    height_meters = float(request.get("height_meters") or 0.0)
    is_turned_to_long_side = bool(literal_model) or element_type in ("platform", "dropoff")
    center_point = world_shape.minimum_rotated_rectangle.centroid.coords[0] if is_turned_to_long_side else world_shape.centroid.coords[0]
    angle_radians = long_side_angle_radians(world_shape) if is_turned_to_long_side else 0.0
    if literal_model == "oval_station_shell":
        # x of the model runs across the tracks, y along them: the direction of the platforms when the sketch gives
        # it, otherwise the long axis of the oval.
        if request.get("track_direction_degrees") is not None:
            angle_radians = math.radians(float(request["track_direction_degrees"]))
        angle_radians += math.pi / 2
    local_shape = shape_in_local_frame(world_shape, center_point, angle_radians)

    model = BuildingModel("site_" + element_type, element_type)
    if literal_model == "oval_station_shell":
        hall_world_shape = shape_from_rings(request.get("hall_polygons") or [])
        hall_local_shape = None if hall_world_shape.is_empty else shape_in_local_frame(hall_world_shape, center_point, angle_radians)
        build_oval_station_shell(model, local_shape, float(request.get("base_elevation_meters") or 0.0), hall_local_shape)
    elif element_type == "platform":
        build_platform(model, local_shape, height_meters, random_generator, has_canopy=not request.get("is_under_roof"))
    elif element_type == "dropoff":
        build_dropoff(model, local_shape, height_meters, random_generator)
    elif element_type == "passage":
        center_line_points = [(point[0] - center_point[0], point[1] - center_point[1]) for point in (request.get("center_line") or [])]
        build_passage(model, local_shape, height_meters, center_line_points, float(request.get("width_meters") or 8.0), random_generator)
    else:
        build_park(model, local_shape, height_meters, random_generator)
    model.separate_coplanar_faces()
    model_placement = {
        "center_x": round(center_point[0], 3), "center_y": round(center_point[1], 3),
        "rotation_degrees": round(math.degrees(angle_radians), 4),
    }
    return model, model_placement


def encode_detail_payload(model, model_placement):
    """Binary mesh like placement.encode_mesh_payload; every batch also says whether it belongs to the canopy."""
    batches = []
    float_blocks = []
    float_offset = 0
    for is_canopy in (False, True):
        part_model = BuildingModel(model.template_key, model.display_name)
        part_model.batches = {
            batch_key: batch for batch_key, batch in model.batches.items() if (batch_key[0] == CANOPY_COMPONENT) == is_canopy
        }
        if not part_model.batches:
            continue
        for material_name, triangles in sorted(placement.triangles_by_material(part_model).items()):
            material_properties = MATERIALS[material_name]
            batches.append({
                "material": material_name,
                "color": material_properties["color"],
                "opacity": float(material_properties.get("opacity", 1.0)),
                "emissive_strength": float(material_properties.get("emissive_strength", 0.0)),
                "roughness": float(material_properties.get("roughness", 0.85)),
                "metallic": float(material_properties.get("metallic", 0.0)),
                "is_roof": is_canopy,
                "float_offset": float_offset,
                "float_count": int(triangles.size),
            })
            float_blocks.append(triangles.tobytes())
            float_offset += int(triangles.size)
    header = json.dumps(dict(model_placement, batches=batches), ensure_ascii=True).encode("ascii")
    header += b" " * (-len(header) % 4)
    return struct.pack("<I", len(header)) + header + b"".join(float_blocks)


def detail_mesh_payload(request):
    return encode_detail_payload(*build_detail_model(request))
