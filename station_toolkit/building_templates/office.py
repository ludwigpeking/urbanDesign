"""Office templates after the four core types of Japanese office planning:
centre core (センターコア), side core (片寄せコア), double core (ダブルコア), separated core (分離コア)."""

import math

from station_toolkit.building_templates import parts
from station_toolkit.building_templates.geometry import (
    BuildingModel, Rectangle, centered_rectangle, evenly_spaced_positions, inset_rectangle, rectangle_area,
    rectangle_center, rectangle_depth, rectangle_frames, rectangle_width,
)
from station_toolkit.building_templates.metrics import set_metrics

OFFICE_AREA_PER_ELEVATOR_SQUARE_METERS = 3000.0
COLUMN_SPACING_METERS = 7.2


def elevator_count_for(gross_floor_area_square_meters, minimum_count, maximum_count):
    return max(minimum_count, min(maximum_count, math.ceil(gross_floor_area_square_meters / OFFICE_AREA_PER_ELEVATOR_SQUARE_METERS)))


def build_center_core_tower(width_meters, depth_meters, floor_count, random_generator):
    """High-rise office tower with a central core, column-free floor ring and finned curtain wall."""
    model = BuildingModel("office_center_core_tower", "Office tower, centre core")
    elevations = parts.floor_elevations(floor_count, 7.2, 4.2)
    roof_elevation = elevations[-1]
    footprint = centered_rectangle(width_meters, depth_meters)
    gross_floor_area = rectangle_area(footprint) * floor_count
    elevator_count = elevator_count_for(gross_floor_area, 4, 24)

    long_side = max(width_meters, depth_meters)
    short_side = min(width_meters, depth_meters)
    required_core_length = 2 * (parts.STAIR_CELL_WIDTH_METERS + 0.1) + math.ceil(elevator_count / 2) * parts.ELEVATOR_SHAFT_WIDTH_METERS + 1.2
    core_length = min(long_side - 18.0, max(long_side * 0.4, required_core_length))
    core_across = min(short_side - 18.0, max(9.0, min(13.0, short_side * 0.3)))
    core_rectangle = centered_rectangle(core_length, core_across) if width_meters >= depth_meters else centered_rectangle(core_across, core_length)
    core_plan = parts.plan_center_core(core_rectangle, elevator_count)

    parts.add_floor_slabs(model, footprint, elevations, core_plan.openings)
    column_points = parts.perimeter_column_points(footprint, COLUMN_SPACING_METERS, 0.75)
    parts.add_columns(model, column_points, 0, roof_elevation, 0.9)
    parts.add_columns(model, column_points, 0, elevations[1] - 0.9, 1.15, material="stone_granite")
    parts.add_core(model, core_plan, elevations, penthouse_height_meters=5.0)

    crown_height = 5.5
    for frame in rectangle_frames(footprint).values():
        parts.add_curtain_wall(model, frame, 0, frame.length_meters, [(0, elevations[1])], module_meters=3.6,
                               glass_material="glass_clear", spandrel_material="stone_dark", frame_material="stainless", spandrel_height_meters=0.9)
        parts.add_curtain_wall(model, frame, 0, frame.length_meters, parts.storeys_between(elevations, 1), module_meters=1.8, fin_depth_meters=0.28)
        parts.add_curtain_wall(model, frame, 0, frame.length_meters, [(roof_elevation, roof_elevation + crown_height)], module_meters=1.8,
                               fin_depth_meters=0.28, spandrel_material="louver", spandrel_height_meters=crown_height - 0.5,
                               glass_material="spandrel_glass")
    for corner_x in (footprint.west, footprint.east):
        for corner_y in (footprint.south, footprint.north):
            model.add_box("Facade", "aluminium", corner_x - 0.12, corner_y - 0.12, 0, corner_x + 0.12, corner_y + 0.12, roof_elevation + crown_height)

    front_frame = rectangle_frames(footprint)["front"]
    parts.add_entrance(model, front_frame, front_frame.length_meters / 2, 7.2, 0, 3.2)
    parts.add_canopy(model, front_frame, front_frame.length_meters / 2 - 6.5, front_frame.length_meters / 2 + 6.5, 4.3, 3.6,
                     material="stainless", glass_top=True, has_posts=True)

    parts.add_roof_finish(model, footprint, roof_elevation)
    core_center_x, core_center_y = rectangle_center(core_rectangle)
    tower_offset = min(rectangle_width(footprint), rectangle_depth(footprint)) / 2 - 5.0
    if width_meters >= depth_meters:
        cooling_tower_points = [(-width_meters / 2 + 5 + 4.2 * tower_index, 0) for tower_index in range(2)]
        cooling_tower_points += [(width_meters / 2 - 5 - 4.2 * tower_index, 0) for tower_index in range(2)]
    else:
        cooling_tower_points = [(0, -depth_meters / 2 + 5 + 4.2 * tower_index) for tower_index in range(2)]
        cooling_tower_points += [(0, depth_meters / 2 - 5 - 4.2 * tower_index) for tower_index in range(2)]
    parts.add_cooling_towers(model, cooling_tower_points, roof_elevation)
    heliport_radius = min(rectangle_width(core_rectangle), rectangle_depth(core_rectangle)) / 2 - 0.4
    if heliport_radius >= 3.5 and tower_offset > 0:
        parts.add_heliport(model, core_center_x, core_center_y, roof_elevation + 5.16, heliport_radius)

    set_metrics(model, rectangle_area(footprint), [rectangle_area(footprint)] * floor_count, roof_elevation + crown_height,
                len(core_plan.elevators), len(core_plan.stair_rectangles), core_area_per_floor_square_meters=rectangle_area(core_rectangle))
    if floor_count > 20:
        model.notes.append("Above 20 floors the elevators would be split into low-rise and high-rise banks; the model shows them in one group.")
    return model


def build_side_core_midrise(width_meters, depth_meters, floor_count, random_generator):
    """Mid-rise tenant office with the core along the back and ribbon windows to the street."""
    model = BuildingModel("office_side_core_midrise", "Office mid-rise, side core")
    elevations = parts.floor_elevations(floor_count, 4.8, 3.9)
    roof_elevation = elevations[-1]
    footprint = centered_rectangle(width_meters, depth_meters)
    gross_floor_area = rectangle_area(footprint) * floor_count
    stair_count = 2 if width_meters >= 18 else 1
    elevator_count = elevator_count_for(gross_floor_area, 1, 6)
    core_length = min(width_meters, max(width_meters * 0.55, stair_count * 3.2 + elevator_count * parts.ELEVATOR_SHAFT_WIDTH_METERS + 2.6))
    core_depth = 6.4
    core_rectangle = Rectangle(-core_length / 2, footprint.north - core_depth, core_length / 2, footprint.north)
    core_plan = parts.plan_strip_core(core_rectangle, elevator_count, stair_count, lobby_side="front")

    parts.add_floor_slabs(model, footprint, elevations, core_plan.openings)
    column_x_positions = evenly_spaced_positions(footprint.west + 0.6, footprint.east - 0.6, COLUMN_SPACING_METERS)
    column_y_positions = [footprint.south + 0.6, footprint.north - 0.6]
    if depth_meters > 22:
        column_y_positions.insert(1, footprint.north - core_depth - 2.4)
    column_points = [(position_x, position_y) for position_x in column_x_positions for position_y in column_y_positions]
    parts.add_columns(model, column_points, 0, roof_elevation, 0.8, exclusion_rectangles=core_plan.enclosed_rectangles)
    parts.add_core(model, core_plan, elevations, penthouse_height_meters=4.2)

    frames = rectangle_frames(footprint)
    upper_storeys = parts.storeys_between(elevations, 1)
    front_frame = frames["front"]
    parts.add_shopfront(model, front_frame, 0, front_frame.length_meters, 0, elevations[1], bay_width_meters=COLUMN_SPACING_METERS,
                        pier_material="stone_dark", canopy_depth_meters=1.2)
    parts.add_ribbon_wall(model, front_frame, 0, front_frame.length_meters, upper_storeys, wall_material="tile_white")
    for side_name in ("left", "right"):
        parts.add_ribbon_wall(model, frames[side_name], 0, frames[side_name].length_meters, parts.storeys_between(elevations), wall_material="tile_white",
                              module_meters=1.6)
    for side_name in ("front", "left", "right"):
        frame = frames[side_name]
        for pier_position in evenly_spaced_positions(0.6, frame.length_meters - 0.6, COLUMN_SPACING_METERS):
            model.add_frame_box("Facade", "tile_white", frame, pier_position - 0.45, pier_position + 0.45, 0, 0.14,
                                elevations[1] if side_name == "front" else 0, roof_elevation)
    back_frame = frames["back"]
    parts.add_solid_wall(model, back_frame, 0, back_frame.length_meters, 0, roof_elevation, "tile_white",
                         joint_spacing_meters=3.6, joint_elevations=elevations[1:-1])
    back_window_positions = evenly_spaced_positions(2.0, back_frame.length_meters - 2.0, 5.4)
    parts.add_slit_windows(model, back_frame, back_window_positions, parts.storeys_between(elevations), window_width_meters=0.9)

    entrance_position = front_frame.length_meters / 2
    parts.add_entrance(model, front_frame, entrance_position, 3.6, 0, 2.8)
    parts.add_wall_sign(model, front_frame, entrance_position - 1.8, entrance_position + 1.8, elevations[1] - 1.0, elevations[1] - 0.3, "sign_black")

    parts.add_parapet(model, footprint, roof_elevation, 1.0, material="tile_white")
    parts.add_roof_finish(model, footprint, roof_elevation)
    plant_rectangle = Rectangle(footprint.west + 2.5, footprint.south + 2.5, footprint.east - 2.5, min(footprint.south + 10.5, footprint.north - core_depth - 1.5))
    if rectangle_depth(plant_rectangle) > 4 and rectangle_width(plant_rectangle) > 6:
        parts.add_mechanical_screen(model, plant_rectangle, roof_elevation, 2.6)
        parts.add_rooftop_units(model, inset_rectangle(plant_rectangle, 0.8), roof_elevation, random_generator)
        cooling_center_y = (plant_rectangle.south + plant_rectangle.north) / 2
        if rectangle_width(plant_rectangle) > 14:
            parts.add_cooling_towers(model, [(plant_rectangle.east - 2.6, cooling_center_y)], roof_elevation, radius_meters=1.3)

    set_metrics(model, rectangle_area(footprint), [rectangle_area(footprint)] * floor_count, roof_elevation + 4.2,
                len(core_plan.elevators), len(core_plan.stair_rectangles), core_area_per_floor_square_meters=rectangle_area(core_rectangle))
    return model


def build_double_core_slab(width_meters, depth_meters, floor_count, random_generator):
    """Office slab with a core at each end and a wide column-free floor between them."""
    model = BuildingModel("office_double_core_slab", "Office slab, double core")
    elevations = parts.floor_elevations(floor_count, 5.4, 4.1)
    roof_elevation = elevations[-1]
    footprint = centered_rectangle(width_meters, depth_meters)
    gross_floor_area = rectangle_area(footprint) * floor_count
    elevator_count_per_core = max(1, math.ceil(elevator_count_for(gross_floor_area, 2, 16) / 2))
    core_length = max(8.5, min(12.0, width_meters * 0.13))
    west_core_rectangle = Rectangle(footprint.west, footprint.south, footprint.west + core_length, footprint.north)
    east_core_rectangle = Rectangle(footprint.east - core_length, footprint.south, footprint.east, footprint.north)
    core_plans = [
        parts.plan_strip_core(west_core_rectangle, elevator_count_per_core, 1, lobby_side="right"),
        parts.plan_strip_core(east_core_rectangle, elevator_count_per_core, 1, lobby_side="left"),
    ]
    openings = core_plans[0].openings + core_plans[1].openings
    enclosed_rectangles = core_plans[0].enclosed_rectangles + core_plans[1].enclosed_rectangles

    parts.add_floor_slabs(model, footprint, elevations, openings)
    column_x_positions = evenly_spaced_positions(footprint.west + core_length, footprint.east - core_length, COLUMN_SPACING_METERS)
    column_points = [(position_x, position_y) for position_x in column_x_positions for position_y in (footprint.south + 0.7, footprint.north - 0.7)]
    parts.add_columns(model, column_points, 0, roof_elevation, 0.9, exclusion_rectangles=enclosed_rectangles)
    for core_plan in core_plans:
        parts.add_core(model, core_plan, elevations, penthouse_height_meters=4.5, penthouse_material="stone_light")

    frames = rectangle_frames(footprint)
    all_storeys = parts.storeys_between(elevations)
    joint_elevations = elevations[1:-1]
    for side_name in ("front", "back"):
        frame = frames[side_name]
        glass_start = core_length
        glass_end = frame.length_meters - core_length
        parts.add_curtain_wall(model, frame, glass_start, glass_end, [(0, elevations[1])], module_meters=3.6, glass_material="glass_clear",
                               spandrel_material="stone_dark", frame_material="stainless")
        parts.add_curtain_wall(model, frame, glass_start, glass_end, parts.storeys_between(elevations, 1), module_meters=1.6,
                               fin_depth_meters=0.08, spandrel_height_meters=1.0)
        for wall_start, wall_end in ((0, glass_start), (glass_end, frame.length_meters)):
            parts.add_solid_wall(model, frame, wall_start, wall_end, 0, roof_elevation + 1.2, "stone_light", joint_spacing_meters=1.5,
                                 joint_elevations=joint_elevations)
            parts.add_slit_windows(model, frame, [(wall_start + wall_end) / 2], all_storeys, window_width_meters=0.7)
    for side_name in ("left", "right"):
        frame = frames[side_name]
        parts.add_solid_wall(model, frame, 0, frame.length_meters, 0, roof_elevation + 1.2, "stone_light", joint_spacing_meters=1.5,
                             joint_elevations=joint_elevations)
        parts.add_slit_windows(model, frame, evenly_spaced_positions(3.0, frame.length_meters - 3.0, 6.0), all_storeys, window_width_meters=0.7)

    front_frame = frames["front"]
    parts.add_entrance(model, front_frame, front_frame.length_meters / 2, 6.0, 0, 3.0)
    parts.add_canopy(model, front_frame, front_frame.length_meters / 2 - 5, front_frame.length_meters / 2 + 5, 3.9, 3.0, material="stainless")

    middle_rectangle = Rectangle(footprint.west + core_length, footprint.south, footprint.east - core_length, footprint.north)
    for side_name in ("front", "back"):
        frame = rectangle_frames(middle_rectangle)[side_name]
        model.add_frame_box("Roof", "aluminium", frame, 0, frame.length_meters, -0.25, 0, roof_elevation, roof_elevation + 1.2)
    parts.add_roof_finish(model, footprint, roof_elevation)
    plant_rectangle = inset_rectangle(middle_rectangle, 3.0)
    if rectangle_width(plant_rectangle) > 8 and rectangle_depth(plant_rectangle) > 6:
        parts.add_mechanical_screen(model, plant_rectangle, roof_elevation, 3.4)
        tower_y = (plant_rectangle.south + plant_rectangle.north) / 2
        tower_count = max(1, min(4, int(rectangle_width(plant_rectangle) / 12)))
        parts.add_cooling_towers(model, [(position_x, tower_y) for position_x in
                                         evenly_spaced_positions(plant_rectangle.west + 3, plant_rectangle.east - 3, max(4.0, rectangle_width(plant_rectangle) / tower_count))],
                                 roof_elevation)

    set_metrics(model, rectangle_area(footprint), [rectangle_area(footprint)] * floor_count, roof_elevation + 4.5,
                sum(len(core_plan.elevators) for core_plan in core_plans), sum(len(core_plan.stair_rectangles) for core_plan in core_plans),
                core_area_per_floor_square_meters=2 * rectangle_area(west_core_rectangle))
    return model


def build_separated_core(width_meters, depth_meters, floor_count, random_generator):
    """Open office block with a detached core tower linked by bridges; deep eaves and outside downpipes."""
    model = BuildingModel("office_separated_core", "Office block, separated core")
    elevations = parts.floor_elevations(floor_count, 5.0, 4.0)
    roof_elevation = elevations[-1]
    core_depth = 8.0
    gap_depth = 3.5
    eave_depth = 1.2
    office_depth = depth_meters - core_depth - gap_depth
    office_rectangle = Rectangle(-width_meters / 2, -depth_meters / 2, width_meters / 2, -depth_meters / 2 + office_depth)
    gross_floor_area = rectangle_area(office_rectangle) * floor_count
    elevator_count = elevator_count_for(gross_floor_area, 2, 6)
    core_width = min(width_meters, max(11.0, min(18.0, 2 * 3.2 + elevator_count * parts.ELEVATOR_SHAFT_WIDTH_METERS + 3.0)))
    core_rectangle = Rectangle(-core_width / 2, depth_meters / 2 - core_depth, core_width / 2, depth_meters / 2)
    core_plan = parts.plan_strip_core(core_rectangle, elevator_count, 2, lobby_side="front")

    parts.add_floor_slabs(model, office_rectangle, elevations)
    parts.add_floor_slabs(model, core_rectangle, elevations, core_plan.openings)
    column_points = parts.perimeter_column_points(office_rectangle, COLUMN_SPACING_METERS, 0.8)
    parts.add_columns(model, column_points, 0, roof_elevation, 0.85, is_round=True)
    parts.add_core(model, core_plan, elevations, penthouse_height_meters=4.5, penthouse_material="tile_brown")

    office_frames = rectangle_frames(office_rectangle)
    for frame in office_frames.values():
        parts.add_curtain_wall(model, frame, 0, frame.length_meters, [(0, elevations[1])], module_meters=3.6, glass_material="glass_clear",
                               spandrel_material="panel_dark", frame_material="dark_metal", spandrel_height_meters=0.6)
        parts.add_curtain_wall(model, frame, 0, frame.length_meters, parts.storeys_between(elevations, 1), module_meters=1.8,
                               spandrel_material="panel_dark", frame_material="dark_metal", spandrel_height_meters=0.7)
        for level_index, elevation in enumerate(elevations[1:], start=1):
            model.add_frame_box("Facade", "concrete_painted_white", frame, -eave_depth, frame.length_meters + eave_depth, 0, eave_depth,
                                elevation - 0.16, elevation)
            if level_index < len(elevations) - 1:
                model.add_frame_box("Facade", "aluminium", frame, 0, frame.length_meters, eave_depth - 0.35, eave_depth - 0.05,
                                    elevation + 2.75, elevation + 2.79)
        for pipe_position in evenly_spaced_positions(0.8, frame.length_meters - 0.8, COLUMN_SPACING_METERS):
            pipe_x, pipe_y = frame.point(pipe_position, eave_depth - 0.12)
            model.add_cylinder("Facade", "stainless", pipe_x, pipe_y, 0.07, 0, roof_elevation, segment_count=10)
            for elevation in elevations[1:]:
                model.add_cylinder("Facade", "stainless", pipe_x, pipe_y, 0.16, elevation, elevation + 0.25, segment_count=10)

    core_frames = rectangle_frames(core_rectangle)
    all_storeys = parts.storeys_between(elevations)
    for side_name, frame in core_frames.items():
        parts.add_solid_wall(model, frame, 0, frame.length_meters, 0, roof_elevation + 1.0, "tile_brown", joint_elevations=elevations[1:-1])
        if side_name != "front":
            parts.add_slit_windows(model, frame, evenly_spaced_positions(1.6, frame.length_meters - 1.6, 4.0), all_storeys, window_width_meters=0.6)

    bridge_width = min(7.0, core_width - 3.0)
    bridge_rectangle = Rectangle(-bridge_width / 2, office_rectangle.north, bridge_width / 2, core_rectangle.south)
    for elevation in elevations:
        model.add_rectangle_box("Structure", "concrete", bridge_rectangle, elevation - 0.25, elevation)
    for side_name in ("left", "right"):
        frame = rectangle_frames(bridge_rectangle)[side_name]
        parts.add_curtain_wall(model, frame, 0, frame.length_meters, all_storeys, module_meters=1.75, glass_material="glass_clear",
                               spandrel_material="panel_dark", frame_material="dark_metal", spandrel_height_meters=0.5)

    front_frame = office_frames["front"]
    parts.add_entrance(model, front_frame, front_frame.length_meters / 2, 5.0, 0, 3.0)
    parts.add_parapet(model, office_rectangle, roof_elevation, 0.5, material="concrete_painted_white")
    parts.add_roof_finish(model, office_rectangle, roof_elevation)
    plant_rectangle = inset_rectangle(office_rectangle, 3.5)
    if rectangle_width(plant_rectangle) > 8 and rectangle_depth(plant_rectangle) > 5:
        parts.add_mechanical_screen(model, plant_rectangle, roof_elevation, 2.6)
        parts.add_rooftop_units(model, inset_rectangle(plant_rectangle, 0.8), roof_elevation, random_generator, fill_ratio=0.6)

    floor_area = rectangle_area(office_rectangle) + rectangle_area(core_rectangle) + rectangle_area(bridge_rectangle)
    set_metrics(model, floor_area, [floor_area] * floor_count, roof_elevation + 4.5, len(core_plan.elevators), len(core_plan.stair_rectangles),
                core_area_per_floor_square_meters=rectangle_area(core_rectangle) + rectangle_area(bridge_rectangle))
    return model
