"""Stadium templates.

Round indoor arena after Madison Square Garden in New York (opened 1968): a circular drum of about 130 m diameter and
about 46 m height, clad in precast concrete panels with vertical ribs over a glazed base, a seating bowl in two tiers
around the event floor, a ring concourse behind the seats and a shallow dished roof hung from a perimeter ring.
"""

import math

import shapely.geometry

from station_toolkit.building_templates import parts
from station_toolkit.building_templates.geometry import (
    SLAB_EDGE_SETBACK_METERS, BuildingModel, Frame, Rectangle, centered_rectangle, outline_frames,
)
from station_toolkit.building_templates.metrics import set_metrics

MADISON_SQUARE_GARDEN_DIAMETER_METERS = 129.5
FACADE_PANEL_COUNT = 96
RING_SEGMENT_COUNT = 60
SEAT_ROW_DEPTH_METERS = 0.9
SEAT_WIDTH_METERS = 0.5
EVENT_FLOOR_LENGTH_METERS = 61.0
EVENT_FLOOR_WIDTH_METERS = 26.0
COURT_LENGTH_METERS = 28.7
COURT_WIDTH_METERS = 15.2
ROOF_SAG_METERS = 5.5
ROOF_RING_COUNT = 9
ROOF_SCREEN_HEIGHT_METERS = 3.5


def circle_points(radius_meters, point_count, start_angle_radians=0.0):
    return [
        (radius_meters * math.cos(start_angle_radians + 2 * math.pi * point_index / point_count),
         radius_meters * math.sin(start_angle_radians + 2 * math.pi * point_index / point_count))
        for point_index in range(point_count)
    ]


def add_ring(model, component, material, inner_radius_meters, outer_radius_meters, bottom, top, segment_count=RING_SEGMENT_COUNT):
    """Flat ring around the centre, made of one four-sided piece per segment."""
    if outer_radius_meters - inner_radius_meters < 0.01 or top - bottom < 0.001:
        return
    inner_points = circle_points(inner_radius_meters, segment_count)
    outer_points = circle_points(outer_radius_meters, segment_count)
    for segment_index in range(segment_count):
        next_index = (segment_index + 1) % segment_count
        model.add_prism(component, material,
                        [inner_points[segment_index], outer_points[segment_index], outer_points[next_index], inner_points[next_index]],
                        bottom, top)


def add_seating_tier(model, inner_radius_meters, outer_radius_meters, bottom_elevation, top_elevation, seat_material):
    """Stepped seating rows rising outward; returns the number of seats."""
    row_count = max(1, int((outer_radius_meters - inner_radius_meters) / SEAT_ROW_DEPTH_METERS))
    if top_elevation - bottom_elevation < 0.5:
        return 0
    row_rise = (top_elevation - bottom_elevation) / row_count
    seat_count = 0
    for row_index in range(row_count):
        row_inner_radius = inner_radius_meters + row_index * SEAT_ROW_DEPTH_METERS
        row_elevation = bottom_elevation + (row_index + 1) * row_rise
        add_ring(model, "SeatingBowl", "concrete", row_inner_radius, row_inner_radius + SEAT_ROW_DEPTH_METERS,
                 row_elevation - row_rise - 0.45, row_elevation)
        add_ring(model, "SeatingBowl", seat_material, row_inner_radius + 0.3, row_inner_radius + SEAT_ROW_DEPTH_METERS - 0.05,
                 row_elevation, row_elevation + 0.42)
        seat_count += int(2 * math.pi * (row_inner_radius + 0.5) / SEAT_WIDTH_METERS * 0.9)
    return seat_count


def build_round_arena(width_meters, depth_meters, floor_count, random_generator):
    """Round indoor arena on the footprint of Madison Square Garden. The diameter is the smaller of width and depth."""
    model = BuildingModel("stadium_round_arena", "Round indoor arena (Madison Square Garden footprint)")
    diameter = min(width_meters, depth_meters)
    radius = diameter / 2
    elevations = parts.floor_elevations(floor_count, 7.5, 7.0)
    roof_elevation = elevations[-1]
    wall_top = roof_elevation + ROOF_SCREEN_HEIGHT_METERS
    concourse_inner_radius = radius * 0.80
    lower_tier_inner_radius = max(radius * 0.50, min(radius * 0.62, EVENT_FLOOR_LENGTH_METERS / 2 + 3.0))
    lower_tier_outer_radius = radius * 0.72
    upper_tier_inner_radius = radius * 0.66
    footprint_shape = shapely.geometry.Point(0, 0).buffer(radius - SLAB_EDGE_SETBACK_METERS, 32)

    # vertical circulation in the ring concourse: escalator banks on the two axes, stairs on the diagonals, elevators by the entrance
    maximum_storey_height = max(storey_top - storey_bottom for storey_bottom, storey_top in parts.storeys_between(elevations))
    circulation_radius = (concourse_inner_radius + radius) / 2
    bank_rectangles = [
        parts.escalator_bank_rectangle(circulation_radius, 0, maximum_storey_height, runs_along_x=False),
        parts.escalator_bank_rectangle(-circulation_radius, 0, maximum_storey_height, runs_along_x=False),
        parts.escalator_bank_rectangle(0, circulation_radius, maximum_storey_height, runs_along_x=True),
    ]
    stair_rectangles = [
        centered_rectangle(parts.STAIR_CELL_WIDTH_METERS, parts.STAIR_CELL_RUN_METERS,
                           circulation_radius * math.cos(angle), circulation_radius * math.sin(angle))
        for angle in (math.radians(45), math.radians(135), math.radians(225), math.radians(315))
    ]
    elevator_rectangles = [
        centered_rectangle(parts.ELEVATOR_SHAFT_WIDTH_METERS, parts.ELEVATOR_SHAFT_DEPTH_METERS,
                           circulation_radius * math.cos(angle), circulation_radius * math.sin(angle))
        for angle in (math.radians(250), math.radians(258), math.radians(282), math.radians(290))
    ]
    shaft_rectangles = bank_rectangles + stair_rectangles + elevator_rectangles

    # floors: full disc at ground level, ring concourses above, open to the bowl
    model.add_shape_slab("Structure", "concrete", footprint_shape, -0.3, 0.0)
    concourse_shape = footprint_shape.difference(shapely.geometry.Point(0, 0).buffer(concourse_inner_radius, 32))
    for shaft_rectangle in shaft_rectangles:
        concourse_shape = concourse_shape.difference(shapely.geometry.box(*shaft_rectangle))
    for floor_level in elevations[1:-1]:
        model.add_shape_slab("Structure", "concrete", concourse_shape, floor_level - 0.3, floor_level)
        add_ring(model, "Interior", "floor_finish", concourse_inner_radius + 0.2, concourse_inner_radius + 0.5, floor_level, floor_level + 1.1)
    column_ring_points = circle_points(concourse_inner_radius + 0.6, 24, math.radians(7.5)) + circle_points(radius - 1.2, 48, math.radians(3.75))
    parts.add_columns(model, column_ring_points, 0, roof_elevation, 0.9, is_round=True, exclusion_rectangles=shaft_rectangles)
    for bank_rectangle in bank_rectangles:
        parts.add_escalator_bank(model, bank_rectangle, elevations[:-1])
    for stair_rectangle in stair_rectangles:
        parts.add_dogleg_stair(model, stair_rectangle, elevations[:-1], has_balustrade=True)
    for elevator_index, elevator_rectangle in enumerate(elevator_rectangles):
        parts.add_elevator(model, elevator_rectangle, "back", elevations[:-1], car_level_index=elevator_index % max(1, floor_count - 1),
                           overrun_height_meters=2.5)

    # event floor, court and the two seating tiers
    add_ring(model, "EventFloor", "floor_finish", 0.0, lower_tier_inner_radius, 0.0, 0.06, segment_count=48)
    model.add_box("EventFloor", "court_wood", -COURT_LENGTH_METERS / 2, -COURT_WIDTH_METERS / 2, 0.06,
                  COURT_LENGTH_METERS / 2, COURT_WIDTH_METERS / 2, 0.1)
    for line_rectangle in (Rectangle(-0.06, -COURT_WIDTH_METERS / 2, 0.06, COURT_WIDTH_METERS / 2),
                           Rectangle(-COURT_LENGTH_METERS / 2, -0.06, -COURT_LENGTH_METERS / 2 + 5.8, 0.06),
                           Rectangle(COURT_LENGTH_METERS / 2 - 5.8, -0.06, COURT_LENGTH_METERS / 2, 0.06)):
        model.add_rectangle_box("EventFloor", "sign_white", line_rectangle, 0.1, 0.105)
    add_ring(model, "EventFloor", "panel_white", lower_tier_inner_radius - 0.15, lower_tier_inner_radius, 0.06, 1.2)
    lower_tier_top = min(elevations[2], roof_elevation - 6.0)
    seat_count = add_seating_tier(model, lower_tier_inner_radius, lower_tier_outer_radius, 1.2, lower_tier_top, "seat_blue")
    upper_tier_top = elevations[max(3, floor_count - 1)] + 2.5 if floor_count >= 4 else roof_elevation - 2.5
    upper_tier_bottom = lower_tier_top + 3.2
    if upper_tier_top - upper_tier_bottom > 2.0:
        add_ring(model, "SeatingBowl", "panel_dark", upper_tier_inner_radius - 0.2, upper_tier_inner_radius, upper_tier_bottom - 1.2, upper_tier_bottom + 1.0)
        seat_count += add_seating_tier(model, upper_tier_inner_radius, concourse_inner_radius, upper_tier_bottom, upper_tier_top, "seat_teal")
    add_ring(model, "SeatingBowl", "screen_display", upper_tier_inner_radius - 0.26, upper_tier_inner_radius - 0.2,
             upper_tier_bottom - 0.9, upper_tier_bottom + 0.1)

    # scoreboard hung over the centre of the floor
    scoreboard_bottom = max(lower_tier_top + 4.0, roof_elevation - ROOF_SAG_METERS - 9.0)
    model.add_box("Interior", "panel_dark", -5.0, -5.0, scoreboard_bottom, 5.0, 5.0, scoreboard_bottom + 5.5)
    for screen_frame in outline_frames([(-5.0, -5.0), (5.0, -5.0), (5.0, 5.0), (-5.0, 5.0)]):
        model.add_frame_box("Interior", "screen_display", screen_frame, 0.5, 9.5, 0.0, 0.08, scoreboard_bottom + 0.6, scoreboard_bottom + 4.9)
    for rod_x, rod_y in ((-4.0, -4.0), (4.0, -4.0), (4.0, 4.0), (-4.0, 4.0)):
        model.add_cylinder("Interior", "dark_metal", rod_x, rod_y, 0.06, scoreboard_bottom + 5.5, roof_elevation - ROOF_SAG_METERS + 0.5, segment_count=6)

    # drum facade: glazed base, precast panels with a rib at every joint, a band of windows under the roof
    facade_outline = circle_points(radius, FACADE_PANEL_COUNT, -math.pi / 2 - math.pi / FACADE_PANEL_COUNT)
    upper_storeys = parts.storeys_between(elevations, 1)
    for frame in outline_frames(facade_outline):
        panel_length = frame.length_meters
        parts.add_curtain_wall(model, frame, 0, panel_length, [(0.0, elevations[1])], module_meters=panel_length / 2,
                               glass_material="glass_clear", spandrel_material="stone_dark", frame_material="dark_metal",
                               spandrel_height_meters=1.4)
        if len(upper_storeys) >= 2:
            parts.add_solid_wall(model, frame, 0, panel_length, elevations[1], elevations[-2], "precast_tan", wall_thickness_meters=0.3)
            parts.add_ribbon_wall(model, frame, 0, panel_length, upper_storeys[-1:], wall_material="precast_tan", glass_material="glass_dark",
                                  sill_height_meters=1.6, head_height_meters=4.6, module_meters=panel_length, wall_thickness_meters=0.3)
        elif upper_storeys:
            parts.add_solid_wall(model, frame, 0, panel_length, elevations[1], roof_elevation, "precast_tan", wall_thickness_meters=0.3)
        parts.add_solid_wall(model, frame, 0, panel_length, roof_elevation, wall_top, "precast_tan", wall_thickness_meters=0.3)
        model.add_frame_box("Facade", "precast_rib", frame, -0.18, 0.18, 0.0, 0.55, elevations[1], wall_top + 0.3)
    add_ring(model, "Facade", "precast_rib", radius - 0.35, radius + 0.45, wall_top, wall_top + 0.5, segment_count=FACADE_PANEL_COUNT)
    add_ring(model, "Facade", "stone_dark", radius - 0.1, radius + 0.7, elevations[1] - 0.45, elevations[1], segment_count=FACADE_PANEL_COUNT)

    # dished roof hung from the perimeter ring, with the plant drum in the middle
    add_ring(model, "Roof", "concrete", radius - 2.6, radius - 0.3, roof_elevation - 1.0, roof_elevation + 0.6, segment_count=FACADE_PANEL_COUNT)
    roof_outer_radius = radius - 2.6
    plant_radius = radius * 0.16
    for ring_index in range(ROOF_RING_COUNT):
        ring_inner_radius = roof_outer_radius * ring_index / ROOF_RING_COUNT
        ring_outer_radius = roof_outer_radius * (ring_index + 1) / ROOF_RING_COUNT
        middle_radius_ratio = (ring_inner_radius + ring_outer_radius) / 2 / roof_outer_radius
        ring_elevation = roof_elevation - ROOF_SAG_METERS * (1 - middle_radius_ratio ** 2)
        add_ring(model, "Roof", "roof_membrane", ring_inner_radius, ring_outer_radius + 0.02, ring_elevation - 0.35, ring_elevation, segment_count=48)
    for cable_index in range(24):
        cable_angle = 2 * math.pi * cable_index / 24
        cable_frame = Frame(0.0, 0.0, math.cos(cable_angle), math.sin(cable_angle), -math.sin(cable_angle), math.cos(cable_angle), roof_outer_radius)
        for ring_index in range(ROOF_RING_COUNT):
            ring_inner_radius = roof_outer_radius * ring_index / ROOF_RING_COUNT
            ring_outer_radius = roof_outer_radius * (ring_index + 1) / ROOF_RING_COUNT
            middle_radius_ratio = (ring_inner_radius + ring_outer_radius) / 2 / roof_outer_radius
            ring_elevation = roof_elevation - ROOF_SAG_METERS * (1 - middle_radius_ratio ** 2)
            if ring_inner_radius >= plant_radius:
                model.add_frame_box("Roof", "panel_silver", cable_frame, ring_inner_radius, ring_outer_radius, -0.12, 0.12, ring_elevation, ring_elevation + 0.12)
    plant_bottom = roof_elevation - ROOF_SAG_METERS
    model.add_cylinder("Roof", "louver", 0.0, 0.0, plant_radius, plant_bottom, plant_bottom + 4.5, segment_count=32)
    model.add_cylinder("Roof", "panel_silver", 0.0, 0.0, plant_radius + 0.3, plant_bottom + 4.5, plant_bottom + 4.8, segment_count=32)
    parts.add_cooling_towers(model, circle_points(plant_radius * 0.55, 4, math.radians(45)), plant_bottom + 4.8)

    # main entrance on the front (-Y): canopy and marquee
    entrance_half_width = min(16.0, radius * 0.3)
    entrance_frame = Frame(-entrance_half_width, -radius - 0.5, 1, 0, 0, -1, 2 * entrance_half_width)
    parts.add_canopy(model, entrance_frame, 0, 2 * entrance_half_width, 5.6, 7.0, material="dark_metal", has_posts=True)
    parts.add_entrance(model, entrance_frame, entrance_half_width, min(14.0, entrance_half_width * 1.2), 0.0, height_meters=3.2)
    model.add_frame_box("Signage", "panel_dark", entrance_frame, 2.0, 2 * entrance_half_width - 2.0, 6.6, 7.0, 5.6, 9.4)
    model.add_frame_box("Signage", "screen_display", entrance_frame, 2.4, 2 * entrance_half_width - 2.4, 7.0, 7.08, 6.0, 9.0)

    footprint_area = math.pi * radius ** 2
    concourse_area = math.pi * (radius ** 2 - concourse_inner_radius ** 2)
    set_metrics(model, footprint_area, [footprint_area] + [concourse_area] * (floor_count - 1), wall_top + 0.5, len(elevator_rectangles),
                len(stair_rectangles), escalator_count=2 * len(bank_rectangles) * max(1, floor_count - 1))
    model.metrics["seat_count"] = int(seat_count)
    model.notes.append(
        f"Round arena of {diameter:.0f} m diameter with about {int(round(seat_count, -2)):,} seats in two tiers. "
        "The diameter is the smaller of width and depth. The front with the entrance canopy faces -Y."
    )
    return model
