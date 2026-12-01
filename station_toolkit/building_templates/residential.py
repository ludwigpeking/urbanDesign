"""Residential templates: tower mansion (タワーマンション), gallery-access slab block (片廊下型),
staircase-access walk-up block of a housing estate (階段室型団地)."""

import math

from station_toolkit.building_templates import parts
from station_toolkit.building_templates.geometry import (
    BuildingModel, Rectangle, bay_count_for, centered_rectangle, evenly_spaced_positions, inset_rectangle, rectangle_area,
    rectangle_center, rectangle_depth, rectangle_frames, rectangle_width,
)
from station_toolkit.building_templates.metrics import set_metrics


def build_tower_mansion(width_meters, depth_meters, floor_count, random_generator):
    """Residential tower: central core with inner corridor, flats around, wrap-around balconies, crown frame."""
    model = BuildingModel("residential_tower_mansion", "Residential tower (tower mansion)")
    elevations = parts.floor_elevations(floor_count, 5.2, 3.15)
    roof_elevation = elevations[-1]
    footprint = centered_rectangle(width_meters, depth_meters)
    balcony_depth = 1.8
    unit_width = 7.0
    units_per_floor = 2 * (bay_count_for(width_meters, unit_width) + bay_count_for(depth_meters, unit_width))
    dwelling_unit_count = units_per_floor * (floor_count - 1)
    elevator_count = max(2, min(8, math.ceil(dwelling_unit_count / 70) + 1))

    long_side = max(width_meters, depth_meters)
    short_side = min(width_meters, depth_meters)
    core_length = min(long_side - 14.0, max(11.5, min(18.0, long_side * 0.36)))
    core_across = min(short_side - 14.0, max(8.5, min(11.0, short_side * 0.28)))
    core_rectangle = centered_rectangle(core_length, core_across) if width_meters >= depth_meters else centered_rectangle(core_across, core_length)
    core_plan = parts.plan_center_core(core_rectangle, elevator_count)

    parts.add_floor_slabs(model, footprint, elevations, core_plan.openings)
    parts.add_core(model, core_plan, elevations, penthouse_height_meters=4.0, penthouse_material="tile_grey")
    corridor_rectangle = Rectangle(core_rectangle.west - 1.6, core_rectangle.south - 1.6, core_rectangle.east + 1.6, core_rectangle.north + 1.6)
    parts.add_room_walls(model, corridor_rectangle, elevations[1], roof_elevation, 0.15, "concrete_painted_white", component="Interior")

    frames = rectangle_frames(footprint)
    upper_storeys = parts.storeys_between(elevations, 1)
    for frame in frames.values():
        parts.add_shopfront(model, frame, 0, frame.length_meters, 0, elevations[1], bay_width_meters=unit_width, pier_material="stone_granite",
                            frame_material="dark_metal")
        parts.add_balcony_wall(model, frame, 0, frame.length_meters, upper_storeys, unit_width_meters=unit_width, balcony_depth_meters=balcony_depth,
                               balustrade_type="glass", wall_material="tile_white")

    crown_height = 3.6
    corner_pier_size = balcony_depth + 0.5
    for corner_x, direction_x in ((footprint.west, -1), (footprint.east, 1)):
        for corner_y, direction_y in ((footprint.south, -1), (footprint.north, 1)):
            pier_west, pier_east = sorted((corner_x - direction_x * 0.5, corner_x + direction_x * balcony_depth))
            pier_south, pier_north = sorted((corner_y - direction_y * 0.5, corner_y + direction_y * balcony_depth))
            model.add_box("Facade", "tile_grey", pier_west, pier_south, 0, pier_east, pier_north, roof_elevation + crown_height)
    crown_rectangle = Rectangle(footprint.west - balcony_depth, footprint.south - balcony_depth, footprint.east + balcony_depth, footprint.north + balcony_depth)
    for frame in rectangle_frames(crown_rectangle).values():
        model.add_frame_box("Roof", "tile_grey", frame, corner_pier_size, frame.length_meters - corner_pier_size, -0.6, 0,
                            roof_elevation + crown_height - 0.9, roof_elevation + crown_height)

    front_frame = frames["front"]
    parts.add_entrance(model, front_frame, front_frame.length_meters / 2, 4.4, 0, 2.9)
    parts.add_canopy(model, front_frame, front_frame.length_meters / 2 - 5.0, front_frame.length_meters / 2 + 5.0, 3.7, 4.2,
                     material="panel_bronze", has_posts=True)

    parts.add_parapet(model, footprint, roof_elevation, 1.2, material="tile_white")
    parts.add_roof_finish(model, footprint, roof_elevation)
    core_center_x, core_center_y = rectangle_center(core_rectangle)
    heliport_radius = min(rectangle_width(core_rectangle), rectangle_depth(core_rectangle)) / 2 - 0.4
    if heliport_radius >= 3.5:
        parts.add_heliport(model, core_center_x, core_center_y, roof_elevation + 4.16, heliport_radius)
    unit_strip = Rectangle(footprint.west + 2.0, footprint.south + 2.0, footprint.east - 2.0, core_rectangle.south - 2.5)
    if rectangle_depth(unit_strip) > 2.0:
        parts.add_rooftop_units(model, unit_strip, roof_elevation, random_generator, fill_ratio=0.5)

    set_metrics(model, rectangle_area(footprint), [rectangle_area(footprint)] * floor_count, roof_elevation + crown_height,
                len(core_plan.elevators), len(core_plan.stair_rectangles), core_area_per_floor_square_meters=rectangle_area(corridor_rectangle),
                dwelling_unit_count=dwelling_unit_count)
    model.notes.append("One of the elevators stands for the emergency elevator required above 31 m.")
    return model


def build_gallery_slab(width_meters, depth_meters, floor_count, random_generator):
    """Slab block of flats: open access gallery on the north, balconies on the south, elevator tower, outside escape stair."""
    model = BuildingModel("residential_gallery_slab", "Residential slab block, gallery access")
    elevations = parts.floor_elevations(floor_count, 3.2, 2.9)
    roof_elevation = elevations[-1]
    balcony_depth = 1.8
    corridor_depth = 1.5
    body = Rectangle(-width_meters / 2, -depth_meters / 2 + balcony_depth, width_meters / 2, depth_meters / 2 - corridor_depth)
    unit_width_target = 6.3
    unit_count_per_floor = bay_count_for(width_meters, unit_width_target)
    unit_width = width_meters / unit_count_per_floor
    dwelling_unit_count = unit_count_per_floor * floor_count
    elevator_count = max(1, min(3, math.ceil(dwelling_unit_count / 50)))
    all_storeys = parts.storeys_between(elevations)

    parts.add_floor_slabs(model, body, elevations, slab_thickness_meters=0.2)
    for wall_index in range(unit_count_per_floor + 1):
        wall_x = body.west + wall_index * unit_width
        wall_x = min(max(wall_x, body.west + 0.09), body.east - 0.09)
        model.add_box("Structure", "concrete", wall_x - 0.09, body.south, 0, wall_x + 0.09, body.north, roof_elevation)

    frames = rectangle_frames(body)
    parts.add_balcony_wall(model, frames["front"], 0, width_meters, all_storeys, unit_width_meters=unit_width, balcony_depth_meters=balcony_depth,
                           balustrade_type="concrete", wall_material="tile_white", balustrade_material="tile_beige")
    parts.add_gallery_corridor(model, frames["back"], 0, width_meters, all_storeys, unit_width_meters=unit_width, corridor_depth_meters=corridor_depth,
                               wall_material="tile_white", door_materials=("door_brown",), balustrade_material="tile_beige")
    for side_name in ("left", "right"):
        frame = frames[side_name]
        parts.add_solid_wall(model, frame, 0, frame.length_meters, 0, roof_elevation, "tile_beige", joint_elevations=elevations[1:-1])
        parts.add_slit_windows(model, frame, [frame.length_meters / 2], all_storeys, window_width_meters=0.8, sill_height_meters=1.0, head_height_meters=2.0)

    hedge_south = body.south - balcony_depth - 0.6
    model.add_box("Entrance", "planting", body.west + 0.5, hedge_south, 0, body.east - 0.5, hedge_south + 0.6, 1.1)

    tower_width = elevator_count * parts.ELEVATOR_SHAFT_WIDTH_METERS + parts.STAIR_CELL_WIDTH_METERS + 0.4
    tower_south = body.north + corridor_depth
    tower = Rectangle(-tower_width / 2, tower_south, tower_width / 2, tower_south + 6.2)
    stair_rectangle = Rectangle(tower.west, tower.south, tower.west + parts.STAIR_CELL_WIDTH_METERS, tower.north)
    parts.add_dogleg_stair(model, inset_rectangle(stair_rectangle, 0.2), elevations, has_treads=True)
    parts.add_room_walls(model, stair_rectangle, 0, roof_elevation + 3.4, 0.18, "tile_beige", component="Core", omitted_sides=("front",))
    parts.add_slit_windows(model, rectangle_frames(stair_rectangle)["back"], [parts.STAIR_CELL_WIDTH_METERS / 2], all_storeys, window_width_meters=0.7)
    for elevator_index in range(elevator_count):
        shaft_west = stair_rectangle.east + 0.4 + elevator_index * parts.ELEVATOR_SHAFT_WIDTH_METERS
        shaft = Rectangle(shaft_west, tower.south + 2.0, shaft_west + parts.ELEVATOR_SHAFT_WIDTH_METERS, tower.south + 2.0 + parts.ELEVATOR_SHAFT_DEPTH_METERS)
        parts.add_elevator(model, shaft, "front", elevations, car_level_index=elevator_index * 2, wall_material="tile_beige", overrun_height_meters=3.4)
    hall = Rectangle(stair_rectangle.east, tower.south, tower.east, tower.south + 2.0)
    for elevation in elevations:
        model.add_rectangle_box("Structure", "concrete_painted_white", hall, elevation - 0.2, elevation)
    model.add_box("Roof", "concrete_dark", tower.west - 0.2, tower.south - 0.2, roof_elevation + 3.4, tower.east + 0.2, tower.north + 0.2, roof_elevation + 3.6)
    parts.add_canopy(model, rectangle_frames(tower)["left"], 0, 6.2, 2.7, 2.0, material="concrete_painted_white")

    escape_stair_count = 2 if width_meters > 70 else 1
    for stair_index in range(escape_stair_count):
        stair_west = body.east + 0.1 if stair_index == 0 else body.west - 2.9
        escape_stair = Rectangle(stair_west, body.north + corridor_depth - 5.8, stair_west + 2.8, body.north + corridor_depth)
        parts.add_dogleg_stair(model, escape_stair, elevations, has_treads=True, material="steel_painted_white", has_balustrade=True)
        for post_x in (escape_stair.west, escape_stair.east):
            for post_y in (escape_stair.south, escape_stair.north):
                model.add_box("VerticalCirculation", "steel_painted_white", post_x - 0.07, post_y - 0.07, 0, post_x + 0.07, post_y + 0.07, roof_elevation + 1.1)

    parts.add_parapet(model, body, roof_elevation, 0.6, material="tile_white")
    parts.add_roof_finish(model, body, roof_elevation)
    parts.add_water_tank(model, body.west + width_meters * 0.3, (body.south + body.north) / 2, roof_elevation)

    floor_area = rectangle_area(body) + width_meters * corridor_depth + rectangle_area(tower)
    set_metrics(model, floor_area, [floor_area] * floor_count, roof_elevation + 3.6, elevator_count, 1 + escape_stair_count,
                core_area_per_floor_square_meters=rectangle_area(tower) + width_meters * corridor_depth, dwelling_unit_count=dwelling_unit_count)
    return model


def build_danchi_walkup(width_meters, depth_meters, floor_count, random_generator):
    """Housing-estate walk-up block: every staircase serves two flats per floor; painted block number on the gable."""
    model = BuildingModel("residential_danchi_walkup", "Residential walk-up block (danchi, staircase access)")
    elevations = parts.floor_elevations(floor_count, 2.75, 2.75)
    roof_elevation = elevations[-1]
    balcony_depth = 1.2
    stair_slot_width = 2.7
    body = Rectangle(-width_meters / 2, -depth_meters / 2 + balcony_depth, width_meters / 2, depth_meters / 2)
    module_count = max(1, int(round(width_meters / 15.9)))
    module_width = width_meters / module_count
    all_storeys = parts.storeys_between(elevations)
    wall_material = "concrete_painted_cream"

    stair_rectangles = []
    for module_index in range(module_count):
        stair_center_x = body.west + (module_index + 0.5) * module_width
        stair_rectangles.append(Rectangle(stair_center_x - stair_slot_width / 2, body.north - 5.2, stair_center_x + stair_slot_width / 2, body.north))
    parts.add_floor_slabs(model, body, elevations, stair_rectangles, slab_thickness_meters=0.2, roof_openings=())

    frames = rectangle_frames(body)
    parts.add_balcony_wall(model, frames["front"], 0, width_meters, all_storeys, unit_width_meters=module_width / 2, balcony_depth_meters=balcony_depth,
                           balustrade_type="bars", wall_material=wall_material, balustrade_material="steel_painted_green",
                           slab_material="concrete_painted_white", has_air_conditioners=True)

    back_frame = frames["back"]
    segment_start = 0.0
    for stair_rectangle in reversed(stair_rectangles):
        slot_start = body.east - stair_rectangle.east
        slot_end = body.east - stair_rectangle.west
        parts.add_punched_wall(model, back_frame, segment_start, slot_start, all_storeys, bay_width_meters=3.3, window_width_ratio=0.42,
                               sill_height_meters=1.0, head_height_meters=2.1, wall_material=wall_material, glass_material="glass_clear",
                               reveal_depth_meters=0.1, wall_thickness_meters=0.2)
        segment_start = slot_end
    parts.add_punched_wall(model, back_frame, segment_start, width_meters, all_storeys, bay_width_meters=3.3, window_width_ratio=0.42,
                           sill_height_meters=1.0, head_height_meters=2.1, wall_material=wall_material, glass_material="glass_clear",
                           reveal_depth_meters=0.1, wall_thickness_meters=0.2)

    for stair_rectangle in stair_rectangles:
        for wall_x in (stair_rectangle.west, stair_rectangle.east):
            model.add_box("Core", "concrete_painted_white", wall_x - 0.09, stair_rectangle.south, 0, wall_x + 0.09, stair_rectangle.north, roof_elevation)
        model.add_box("Core", "concrete_painted_white", stair_rectangle.west, stair_rectangle.south - 0.18, 0, stair_rectangle.east, stair_rectangle.south, roof_elevation)
        parts.add_dogleg_stair(model, Rectangle(stair_rectangle.west + 0.12, stair_rectangle.south + 0.05, stair_rectangle.east - 0.12, stair_rectangle.north - 0.1),
                               elevations[:-1], has_treads=True)
        for storey_bottom, storey_top in all_storeys[:-1]:
            landing_elevation = (storey_bottom + storey_top) / 2
            model.add_box("Facade", wall_material, stair_rectangle.west, stair_rectangle.north - 0.12, landing_elevation - 0.2,
                          stair_rectangle.east, stair_rectangle.north, landing_elevation + 1.1)
        model.add_box("Facade", wall_material, stair_rectangle.west, stair_rectangle.north - 0.2, roof_elevation - 1.2,
                      stair_rectangle.east, stair_rectangle.north, roof_elevation)
        model.add_box("Entrance", "concrete_painted_white", stair_rectangle.west - 0.4, stair_rectangle.north, 2.3,
                      stair_rectangle.east + 0.4, stair_rectangle.north + 1.3, 2.45)
        for floor_index, elevation in enumerate(elevations[:-1]):
            for door_x, door_material in ((stair_rectangle.west + 0.1, "door_green"), (stair_rectangle.east - 0.14, "door_green")):
                model.add_box("Facade", door_material, door_x, stair_rectangle.south + 0.15, elevation, door_x + 0.04, stair_rectangle.south + 1.0, elevation + 1.95)

    block_number = str(random_generator.randint(11, 48))
    for side_name in ("left", "right"):
        frame = frames[side_name]
        parts.add_solid_wall(model, frame, 0, frame.length_meters, 0, roof_elevation, wall_material)
        parts.add_slit_windows(model, frame, [frame.length_meters * 0.3], all_storeys, window_width_meters=0.9, sill_height_meters=1.0, head_height_meters=2.0,
                               glass_material="glass_clear")
        parts.add_seven_segment_text(model, frame, frame.length_meters * 0.62, roof_elevation - 3.3, 1.9, block_number, material="sign_black")
    for frame in frames.values():
        model.add_frame_box("Facade", "concrete_dark", frame, 0, frame.length_meters, 0, 0.015, 0, 0.45)

    eave_rectangle = Rectangle(body.west - 0.6, body.south - balcony_depth - 0.3, body.east + 0.6, body.north + 0.6)
    model.add_rectangle_box("Roof", "concrete_painted_white", eave_rectangle, roof_elevation, roof_elevation + 0.18)
    parts.add_roof_finish(model, inset_rectangle(eave_rectangle, 0.3), roof_elevation + 0.18)
    for stair_rectangle in stair_rectangles:
        hatch_x, hatch_y = rectangle_center(stair_rectangle)
        model.add_box("Roof", "panel_silver", hatch_x - 0.5, hatch_y - 0.5, roof_elevation + 0.18, hatch_x + 0.5, hatch_y + 0.5, roof_elevation + 0.5)
    parts.add_water_tank(model, body.west + module_width * 0.5 + 4.0, (body.south + body.north) / 2 - 1.0, roof_elevation + 0.2, tank_size_meters=2.4,
                         stand_height_meters=1.6)

    floor_area = rectangle_area(body)
    set_metrics(model, floor_area, [floor_area] * floor_count, roof_elevation + 0.2, 0, module_count,
                core_area_per_floor_square_meters=module_count * stair_slot_width * 5.2, dwelling_unit_count=module_count * 2 * floor_count)
    model.notes.append("Walk-up type without elevator, limited to five floors.")
    return model
