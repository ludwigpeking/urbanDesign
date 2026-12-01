"""Department-store templates: terminal department store over a station concourse (ターミナルデパート),
classic stone-faced city department store (百貨店), fashion building with a corner drum (ファッションビル)."""

import math

from station_toolkit.building_templates import parts
from station_toolkit.building_templates.geometry import (
    BuildingModel, Frame, Rectangle, centered_rectangle, evenly_spaced_positions, inset_rectangle, rectangle_area,
    rectangle_center, rectangle_depth, rectangle_frames, rectangle_width,
)
from station_toolkit.building_templates.materials import SIGN_MATERIALS
from station_toolkit.building_templates.metrics import set_metrics

SALES_FLOOR_AREA_PER_ESCALATOR_BANK_SQUARE_METERS = 3500.0
SALES_FLOOR_AREA_PER_ELEVATOR_SQUARE_METERS = 9000.0
COLUMN_SPACING_METERS = 9.0
BACK_CORE_DEPTH_METERS = 7.0
CORNER_STAIR_WIDTH_METERS = 3.3
CORNER_STAIR_RUN_METERS = 6.6


def plan_store_circulation(footprint, elevations, bank_center_y=None, escalator_bank_limit=3):
    """Escalator banks in the middle, elevator-and-stair cores in the back corners, escape stairs in the front corners."""
    floor_count = len(elevations) - 1
    floor_area = rectangle_area(footprint)
    width_meters = rectangle_width(footprint)
    maximum_storey_height = max(upper - lower for lower, upper in zip(elevations[:-1], elevations[1:]))
    bank_count = max(1, min(escalator_bank_limit, int(round(floor_area / SALES_FLOOR_AREA_PER_ESCALATOR_BANK_SQUARE_METERS))))
    center_x, center_y = rectangle_center(footprint)
    bank_center_y = center_y if bank_center_y is None else bank_center_y
    bank_rectangles = []
    for bank_index in range(bank_count):
        bank_center_x = footprint.west + width_meters * (bank_index + 0.5) / bank_count
        bank_rectangles.append(parts.escalator_bank_rectangle(bank_center_x, bank_center_y, maximum_storey_height, runs_along_x=True))

    elevator_count_per_core = max(1, min(4, math.ceil(floor_area * floor_count / SALES_FLOOR_AREA_PER_ELEVATOR_SQUARE_METERS / 2)))
    core_length = min(width_meters / 2 - 1.0, parts.STAIR_CELL_WIDTH_METERS + elevator_count_per_core * parts.ELEVATOR_SHAFT_WIDTH_METERS + 6.0)
    core_plans = [
        parts.plan_strip_core(Rectangle(footprint.west, footprint.north - BACK_CORE_DEPTH_METERS, footprint.west + core_length, footprint.north),
                              elevator_count_per_core, 1, lobby_side="front"),
        parts.plan_strip_core(Rectangle(footprint.east - core_length, footprint.north - BACK_CORE_DEPTH_METERS, footprint.east, footprint.north),
                              elevator_count_per_core, 1, lobby_side="front"),
    ]
    front_stair_rectangles = [
        Rectangle(footprint.west + 0.4, footprint.south + 0.4, footprint.west + 0.4 + CORNER_STAIR_WIDTH_METERS, footprint.south + 0.4 + CORNER_STAIR_RUN_METERS),
        Rectangle(footprint.east - 0.4 - CORNER_STAIR_WIDTH_METERS, footprint.south + 0.4, footprint.east - 0.4, footprint.south + 0.4 + CORNER_STAIR_RUN_METERS),
    ]
    return bank_rectangles, core_plans, front_stair_rectangles


def add_store_circulation(model, elevations, bank_rectangles, core_plans, front_stair_rectangles, penthouse_material="panel_white"):
    roof_elevation = elevations[-1]
    for bank_rectangle in bank_rectangles:
        parts.add_escalator_bank(model, bank_rectangle, elevations[:-1])
    for core_plan in core_plans:
        parts.add_core(model, core_plan, elevations, penthouse_height_meters=4.5, penthouse_material=penthouse_material)
    for stair_rectangle in front_stair_rectangles:
        parts.add_room_walls(model, stair_rectangle, 0, roof_elevation, 0.18, "concrete")
        parts.add_dogleg_stair(model, inset_rectangle(stair_rectangle, 0.2), elevations)


def circulation_openings(bank_rectangles, core_plans, front_stair_rectangles):
    openings = list(bank_rectangles) + list(front_stair_rectangles)
    for core_plan in core_plans:
        openings += core_plan.openings
    return openings


def circulation_counts(elevations, bank_rectangles, core_plans, front_stair_rectangles):
    elevator_count = sum(len(core_plan.elevators) for core_plan in core_plans)
    stair_count = sum(len(core_plan.stair_rectangles) for core_plan in core_plans) + len(front_stair_rectangles)
    escalator_count = 2 * len(bank_rectangles) * (len(elevations) - 2)
    core_area = sum(rectangle_area(core_plan.rectangle) for core_plan in core_plans)
    core_area += sum(rectangle_area(rectangle) for rectangle in list(bank_rectangles) + list(front_stair_rectangles))
    return elevator_count, stair_count, escalator_count, core_area


def add_store_columns(model, footprint, roof_elevation, exclusion_rectangles, material="concrete_painted_white"):
    column_points = parts.grid_column_points(footprint, COLUMN_SPACING_METERS, 0.8)
    parts.add_columns(model, column_points, 0, roof_elevation, 0.9, material=material, exclusion_rectangles=exclusion_rectangles)


def add_store_roof(model, footprint, roof_elevation, random_generator, parapet_material, garden_depth_ratio=0.55):
    parts.add_parapet(model, footprint, roof_elevation, 1.4, material=parapet_material)
    parts.add_roof_finish(model, footprint, roof_elevation)
    garden_north = footprint.south + rectangle_depth(footprint) * garden_depth_ratio
    garden_rectangle = Rectangle(footprint.west + 5.0, footprint.south + 2.0, footprint.east - 5.0, garden_north)
    if rectangle_width(garden_rectangle) > 12 and rectangle_depth(garden_rectangle) > 8:
        parts.add_roof_garden(model, garden_rectangle, roof_elevation, random_generator)
    plant_rectangle = Rectangle(footprint.west + rectangle_width(footprint) * 0.3, garden_north + 2.0,
                                footprint.east - rectangle_width(footprint) * 0.3, footprint.north - 2.0)
    if rectangle_width(plant_rectangle) > 8 and rectangle_depth(plant_rectangle) > 6:
        parts.add_mechanical_screen(model, plant_rectangle, roof_elevation, 3.6)
        tower_y = (plant_rectangle.south + plant_rectangle.north) / 2
        parts.add_cooling_towers(model, [(position_x, tower_y) for position_x in
                                         evenly_spaced_positions(plant_rectangle.west + 2.5, plant_rectangle.east - 2.5, 4.5)], roof_elevation)


def build_terminal_department_store(width_meters, depth_meters, floor_count, random_generator):
    """Station department store: a public concourse passes through the ground floor; blank upper walls with hanging banners."""
    model = BuildingModel("department_store_terminal", "Terminal department store over a station concourse")
    elevations = parts.floor_elevations(floor_count, 6.0, 5.0)
    roof_elevation = elevations[-1]
    footprint = centered_rectangle(width_meters, depth_meters)
    bank_rectangles, core_plans, front_stair_rectangles = plan_store_circulation(footprint, elevations)
    openings = circulation_openings(bank_rectangles, core_plans, front_stair_rectangles)
    parts.add_floor_slabs(model, footprint, elevations, openings, slab_thickness_meters=0.3)
    add_store_circulation(model, elevations, bank_rectangles, core_plans, front_stair_rectangles, penthouse_material="tile_beige")

    concourse_width = min(12.0, width_meters * 0.16)
    concourse_center_x = footprint.west + width_meters * 0.3
    concourse = Rectangle(concourse_center_x - concourse_width / 2, footprint.south, concourse_center_x + concourse_width / 2, footprint.north)
    exclusion_rectangles = openings + [core_plan.rectangle for core_plan in core_plans] + [inset_rectangle(concourse, 0.6)]
    add_store_columns(model, footprint, roof_elevation, exclusion_rectangles)
    model.add_rectangle_box("Entrance", "paving", concourse, 0.0, 0.03)
    model.add_box("Entrance", "tile_beige", concourse_center_x - 0.6, footprint.south, 0.03, concourse_center_x + 0.6, footprint.north, 0.04)
    concourse_wall_frames = [
        Frame(concourse.west, footprint.north, 0, -1, 1, 0, depth_meters),
        Frame(concourse.east, footprint.south, 0, 1, -1, 0, depth_meters),
    ]
    for frame in concourse_wall_frames:
        parts.add_shopfront(model, frame, 0, depth_meters, 0, elevations[1] - 0.3, bay_width_meters=COLUMN_SPACING_METERS, pier_material="stone_light",
                            sign_band_height_meters=0.9, sign_materials=("sign_white",), random_generator=random_generator, frame_material="stainless")
    for sign_y in evenly_spaced_positions(footprint.south + 6, footprint.north - 6, 12.0):
        model.add_box("Signage", "sign_blue", concourse.west + 2.0, sign_y - 0.08, 3.6, concourse.east - 2.0, sign_y + 0.08, 4.3)
        for hanger_x in (concourse.west + 2.3, concourse.east - 2.3):
            model.add_box("Signage", "dark_metal", hanger_x - 0.02, sign_y - 0.02, 4.3, hanger_x + 0.02, sign_y + 0.02, elevations[1] - 0.3)

    frames = rectangle_frames(footprint)
    restaurant_floor_count = 2 if floor_count >= 7 else 1
    blank_storeys = parts.storeys_between(elevations, 2, floor_count - restaurant_floor_count)
    restaurant_storeys = parts.storeys_between(elevations, floor_count - restaurant_floor_count)
    for side_name, frame in frames.items():
        frame_length = frame.length_meters
        if side_name == "front":
            concourse_start, concourse_end = concourse.west - footprint.west, concourse.east - footprint.west
        elif side_name == "back":
            concourse_start, concourse_end = footprint.east - concourse.east, footprint.east - concourse.west
        else:
            concourse_start = concourse_end = None
        ground_segments = [(0, frame_length)] if concourse_start is None else [(0, concourse_start), (concourse_end, frame_length)]
        for segment_start, segment_end in ground_segments:
            if side_name == "back":
                parts.add_solid_wall(model, frame, segment_start, segment_end, 0, elevations[1], "tile_beige", joint_spacing_meters=3.0)
                for dock_position in evenly_spaced_positions(segment_start + 4, segment_end - 4, 9.0):
                    model.add_frame_box("Facade", "panel_silver", frame, dock_position - 1.8, dock_position + 1.8, 0, 0.05, 0, 4.2)
            else:
                parts.add_shopfront(model, frame, segment_start, segment_end, 0, elevations[1], bay_width_meters=COLUMN_SPACING_METERS,
                                    pier_material="stone_light", frame_material="stainless")
        if concourse_start is not None:
            for portal_position in (concourse_start, concourse_end):
                model.add_frame_box("Entrance", "stone_dark", frame, portal_position - 0.5, portal_position + 0.5, -0.6, 0.15, 0, elevations[1])
            model.add_frame_box("Entrance", "stone_dark", frame, concourse_start, concourse_end, -0.6, 0.15, elevations[1] - 0.9, elevations[1])
            parts.add_wall_sign(model, frame, concourse_start + 1.5, concourse_end - 1.5, elevations[1] - 0.75, elevations[1] - 0.15, "sign_blue", depth_meters=0.22)
        if side_name != "back":
            parts.add_canopy(model, frame, 0, frame_length, elevations[1] - 1.2, 2.4, material="panel_bronze", thickness_meters=0.25)
            parts.add_curtain_wall(model, frame, 0, frame_length, [(elevations[1], elevations[2])], module_meters=3.0, glass_material="glass_clear",
                                   spandrel_material="panel_bronze", frame_material="panel_bronze", spandrel_height_meters=1.0)
        else:
            parts.add_solid_wall(model, frame, 0, frame_length, elevations[1], elevations[2], "tile_beige", joint_spacing_meters=3.0)
        if blank_storeys:
            parts.add_solid_wall(model, frame, 0, frame_length, blank_storeys[0][0], blank_storeys[-1][1], "tile_beige", joint_spacing_meters=3.0,
                                 joint_elevations=[storey[0] for storey in blank_storeys[1:]])
            slit_positions = evenly_spaced_positions(COLUMN_SPACING_METERS / 2, frame_length - COLUMN_SPACING_METERS / 2, COLUMN_SPACING_METERS)
            parts.add_slit_windows(model, frame, slit_positions, blank_storeys, window_width_meters=0.8, sill_height_meters=0.8, head_height_meters=4.0)
        parts.add_ribbon_wall(model, frame, 0, frame_length, restaurant_storeys, wall_material="tile_beige", sill_height_meters=0.9,
                              head_height_meters=3.7, module_meters=1.8)

    front_frame = frames["front"]
    if blank_storeys:
        banner_bottom = blank_storeys[0][0] + 1.0
        banner_top = blank_storeys[-1][1] - 1.5
        banner_start = front_frame.length_meters * 0.52
        for banner_index, banner_position in enumerate(evenly_spaced_positions(banner_start, front_frame.length_meters * 0.86, 4.5)):
            model.add_frame_box("Signage", "banner_cream", front_frame, banner_position - 0.9, banner_position + 0.9, 0.08, 0.11, banner_bottom, banner_top)
            header_material = ("sign_red", "sign_blue", "sign_green", "sign_orange")[banner_index % 4]
            model.add_frame_box("Signage", header_material, front_frame, banner_position - 0.9, banner_position + 0.9, 0.08, 0.12,
                                banner_top - 2.6, banner_top)
            model.add_frame_box("Signage", "dark_metal", front_frame, banner_position - 1.0, banner_position + 1.0, 0, 0.14, banner_top, banner_top + 0.08)
        parts.add_wall_sign(model, front_frame, front_frame.length_meters * 0.08, front_frame.length_meters * 0.08 + min(12.0, width_meters * 0.2),
                            banner_top - 3.2, banner_top, "sign_red", depth_meters=0.3)
    parts.add_billboard(model, front_frame, front_frame.length_meters * 0.6, front_frame.length_meters * 0.6 + min(16.0, width_meters * 0.25),
                        roof_elevation, 3.2, face_material="sign_white", outward_position=-1.0)
    add_store_roof(model, footprint, roof_elevation, random_generator, "tile_beige")

    elevator_count, stair_count, escalator_count, core_area = circulation_counts(elevations, bank_rectangles, core_plans, front_stair_rectangles)
    set_metrics(model, rectangle_area(footprint), [rectangle_area(footprint)] * floor_count, roof_elevation + 4.5, elevator_count, stair_count,
                escalator_count, core_area_per_floor_square_meters=core_area)
    model.notes.append("The concourse at ground level is a public passage toward the station, open at both ends.")
    return model


def add_classical_dressing(model, frame, bay_width_meters, elevations, floor_count, stone_material):
    """Pilasters, belt course and cornices of a stone-faced facade."""
    attic_elevation = elevations[floor_count - 1]
    roof_elevation = elevations[-1]
    for pilaster_position in evenly_spaced_positions(0.45, frame.length_meters - 0.45, bay_width_meters):
        model.add_frame_box("Facade", stone_material, frame, pilaster_position - 0.45, pilaster_position + 0.45, 0, 0.28, elevations[2], attic_elevation - 0.5)
        model.add_frame_box("Facade", stone_material, frame, pilaster_position - 0.55, pilaster_position + 0.55, 0, 0.36, attic_elevation - 0.9, attic_elevation - 0.5)
        model.add_frame_box("Facade", stone_material, frame, pilaster_position - 0.55, pilaster_position + 0.55, 0, 0.36, elevations[2], elevations[2] + 0.5)
    model.add_frame_box("Facade", stone_material, frame, -0.3, frame.length_meters + 0.3, 0, 0.3, elevations[2] - 0.4, elevations[2])
    model.add_frame_box("Facade", stone_material, frame, -0.5, frame.length_meters + 0.5, 0, 0.5, attic_elevation - 0.5, attic_elevation - 0.25)
    model.add_frame_box("Facade", stone_material, frame, -0.85, frame.length_meters + 0.85, 0, 0.85, attic_elevation - 0.25, attic_elevation + 0.15)
    model.add_frame_box("Facade", stone_material, frame, -0.5, frame.length_meters + 0.5, 0, 0.5, roof_elevation + 0.9, roof_elevation + 1.3)


def build_classic_department_store(width_meters, depth_meters, floor_count, random_generator):
    """City department store in the pre-war tradition: stone base, pilasters, cornice, central atrium with grand stair, rooftop tower."""
    model = BuildingModel("department_store_classic", "Classic city department store")
    elevations = parts.floor_elevations(floor_count, 5.6, 4.6)
    roof_elevation = elevations[-1]
    footprint = centered_rectangle(width_meters, depth_meters)
    stone_material = "stone_light"
    atrium = centered_rectangle(min(14.0, width_meters * 0.22), min(10.0, depth_meters * 0.22), 0, -depth_meters * 0.06)
    bank_center_y = atrium.north + 6.0
    bank_rectangles, core_plans, front_stair_rectangles = plan_store_circulation(footprint, elevations, bank_center_y=bank_center_y, escalator_bank_limit=2)
    openings = circulation_openings(bank_rectangles, core_plans, front_stair_rectangles) + [atrium]
    parts.add_floor_slabs(model, footprint, elevations, openings, slab_thickness_meters=0.3, roof_openings=[atrium])
    add_store_circulation(model, elevations, bank_rectangles, core_plans, front_stair_rectangles, penthouse_material=stone_material)
    exclusion_rectangles = openings + [core_plan.rectangle for core_plan in core_plans]
    add_store_columns(model, footprint, roof_elevation, exclusion_rectangles, material="stone_light")

    for elevation in elevations[1:-1]:
        for frame in rectangle_frames(atrium).values():
            parts.add_balustrade(model, frame, 0, frame.length_meters, 0.08, elevation, "glass", "glass_clear", component="Interior")
    stair_frame = Frame(-2.6, atrium.south - 0.5, 0, 1, 1, 0, rectangle_depth(atrium))
    parts.add_straight_stair(model, stair_frame, 0.5, rectangle_depth(atrium) - 1.0, 0, 5.2, 0, elevations[1], material="stone_light",
                             balustrade_material="panel_bronze")
    model.add_box("VerticalCirculation", "stone_light", -2.6, atrium.north - 1.5, elevations[1] - 0.3, 2.6, atrium.north + 0.2, elevations[1])
    lantern = Rectangle(atrium.west - 0.8, atrium.south - 0.8, atrium.east + 0.8, atrium.north + 0.8)
    for frame in rectangle_frames(lantern).values():
        parts.add_curtain_wall(model, frame, 0, frame.length_meters, [(roof_elevation, roof_elevation + 3.0)], module_meters=1.5, glass_material="glass_clear",
                               spandrel_material="panel_bronze", frame_material="panel_bronze", spandrel_height_meters=0.4)
    model.add_rectangle_box("Glazing", "glass_frosted", lantern, roof_elevation + 3.0, roof_elevation + 3.05)
    for rib_x in evenly_spaced_positions(lantern.west, lantern.east, 1.5):
        model.add_box("Roof", "panel_bronze", rib_x - 0.04, lantern.south, roof_elevation + 3.05, rib_x + 0.04, lantern.north, roof_elevation + 3.15)

    frames = rectangle_frames(footprint)
    bay_width = (width_meters - 0.9) / max(1, int(round((width_meters - 0.9) / 6.5)))
    middle_storeys = parts.storeys_between(elevations, 2, floor_count - 1)
    attic_storeys = parts.storeys_between(elevations, floor_count - 1)
    awning_materials = ("awning_navy", "awning_green", "awning_red")
    awning_material = awning_materials[random_generator.randrange(len(awning_materials))]
    for side_name, frame in frames.items():
        frame_length = frame.length_meters
        side_bay_width = (frame_length - 0.9) / max(1, int(round((frame_length - 0.9) / 6.5)))
        if side_name == "back":
            parts.add_punched_wall(model, frame, 0, frame_length, parts.storeys_between(elevations), bay_width_meters=side_bay_width, window_width_ratio=0.3,
                                   wall_material=stone_material, sill_height_meters=1.2, head_height_meters=3.0)
            model.add_frame_box("Facade", stone_material, frame, 0, frame_length, -0.3, 0, roof_elevation, roof_elevation + 1.3)
            continue
        parts.add_shopfront(model, frame, 0.45, frame_length - 0.45, 0, elevations[1], bay_width_meters=side_bay_width, pier_material=stone_material,
                            frame_material="panel_bronze")
        for bay_start in evenly_spaced_positions(0.45, frame_length - 0.45, side_bay_width)[:-1]:
            model.add_frame_box("Entrance", awning_material, frame, bay_start + 0.5, bay_start + side_bay_width - 0.5, 0.05, 1.5, 3.55, 3.7)
            model.add_frame_box("Entrance", awning_material, frame, bay_start + 0.5, bay_start + side_bay_width - 0.5, 1.44, 1.5, 3.25, 3.55)
        parts.add_punched_wall(model, frame, 0, frame_length, [(elevations[1], elevations[2])], bay_width_meters=side_bay_width, window_width_ratio=0.62,
                               wall_material=stone_material, sill_height_meters=0.7, head_height_meters=3.8)
        parts.add_punched_wall(model, frame, 0, frame_length, middle_storeys, bay_width_meters=side_bay_width, window_width_ratio=0.46,
                               wall_material=stone_material, sill_height_meters=0.9, head_height_meters=3.5)
        parts.add_punched_wall(model, frame, 0, frame_length, attic_storeys, bay_width_meters=side_bay_width, window_width_ratio=0.34,
                               wall_material=stone_material, sill_height_meters=1.0, head_height_meters=3.0)
        model.add_frame_box("Facade", stone_material, frame, 0, frame_length, -0.3, 0, roof_elevation, roof_elevation + 1.3)
        add_classical_dressing(model, frame, side_bay_width, elevations, floor_count, stone_material)

    front_frame = frames["front"]
    entrance_position = front_frame.length_meters / 2
    parts.add_entrance(model, front_frame, entrance_position, min(3 * bay_width - 1.2, 9.0), 0, 3.6)
    parts.add_canopy(model, front_frame, entrance_position - 1.5 * bay_width, entrance_position + 1.5 * bay_width, 4.6, 2.6, material="panel_bronze",
                     thickness_meters=0.3)
    parts.add_wall_sign(model, front_frame, entrance_position - 3.0, entrance_position + 3.0, 4.75, 5.35, "panel_bronze", depth_meters=0.2)

    tower_size = min(9.0, width_meters * 0.14)
    tower = Rectangle(-tower_size / 2, footprint.south + 1.0, tower_size / 2, footprint.south + 1.0 + tower_size)
    tower_height = 9.5
    for frame in rectangle_frames(tower).values():
        parts.add_punched_wall(model, frame, 0, frame.length_meters, [(roof_elevation, roof_elevation + tower_height)], bay_width_meters=tower_size / 2,
                               window_width_ratio=0.4, wall_material=stone_material, sill_height_meters=3.0, head_height_meters=7.5)
        model.add_frame_box("Roof", stone_material, frame, -0.4, frame.length_meters + 0.4, 0, 0.4, roof_elevation + tower_height - 0.5, roof_elevation + tower_height)
    model.add_rectangle_box("Roof", "roof_tile_dark", inset_rectangle(tower, 0.8), roof_elevation + tower_height, roof_elevation + tower_height + 1.6)
    model.add_cylinder("Roof", "stainless", 0, footprint.south + 1.0 + tower_size / 2, 0.08, roof_elevation + tower_height + 1.6, roof_elevation + tower_height + 8.0, segment_count=8)

    parts.add_roof_finish(model, footprint, roof_elevation)
    garden_rectangle = Rectangle(footprint.west + 4.0, atrium.north + 12.0, footprint.east - 4.0, footprint.north - BACK_CORE_DEPTH_METERS - 3.0)
    if rectangle_depth(garden_rectangle) > 7 and rectangle_width(garden_rectangle) > 12:
        parts.add_roof_garden(model, garden_rectangle, roof_elevation, random_generator)
    parts.add_cooling_towers(model, [(footprint.west + 6.0, footprint.south + 6.0), (footprint.east - 6.0, footprint.south + 6.0)], roof_elevation)

    elevator_count, stair_count, escalator_count, core_area = circulation_counts(elevations, bank_rectangles, core_plans, front_stair_rectangles)
    floor_area = rectangle_area(footprint) - rectangle_area(atrium)
    set_metrics(model, rectangle_area(footprint), [rectangle_area(footprint)] + [floor_area] * (floor_count - 1), roof_elevation + tower_height,
                elevator_count, stair_count + 1, escalator_count, core_area_per_floor_square_meters=core_area)
    return model


def build_fashion_building(width_meters, depth_meters, floor_count, random_generator):
    """Fashion building of a shopping district: blank panel walls for signs and a video screen, glazed corner drum, see-through elevators."""
    model = BuildingModel("department_store_fashion_building", "Fashion building with corner drum")
    elevations = parts.floor_elevations(floor_count, 5.5, 4.5)
    roof_elevation = elevations[-1]
    footprint = centered_rectangle(width_meters, depth_meters)
    drum_radius = max(5.0, min(9.0, min(width_meters, depth_meters) * 0.22))
    drum_center_x = footprint.east - 0.6 * drum_radius
    drum_center_y = footprint.south + 0.6 * drum_radius
    drum_cut_length = 1.4 * drum_radius

    maximum_storey_height = 5.5
    bank_length = maximum_storey_height / math.tan(parts.ESCALATOR_INCLINE_RADIANS) + 2 * parts.ESCALATOR_LANDING_LENGTH_METERS
    slot_start = max(4.5, min(width_meters * 0.16, width_meters - drum_cut_length - bank_length - 1.0))
    bank_rectangle = Rectangle(footprint.west + slot_start, footprint.south + 1.0, footprint.west + slot_start + bank_length,
                               footprint.south + 1.0 + parts.ESCALATOR_BANK_WIDTH_METERS)
    elevator_count = max(2, min(4, math.ceil(rectangle_area(footprint) * floor_count / 6000)))
    core_length = min(width_meters, 2 * parts.STAIR_CELL_WIDTH_METERS + elevator_count * parts.ELEVATOR_SHAFT_WIDTH_METERS + 4.0)
    core_plan = parts.plan_strip_core(Rectangle(footprint.east - core_length, footprint.north - BACK_CORE_DEPTH_METERS, footprint.east, footprint.north),
                                      elevator_count, 2, lobby_side="front")
    openings = core_plan.openings + [bank_rectangle]
    parts.add_floor_slabs(model, footprint, elevations, openings, slab_thickness_meters=0.3)
    parts.add_escalator_bank(model, bank_rectangle, elevations[:-1])
    parts.add_core(model, core_plan, elevations, penthouse_height_meters=4.5, penthouse_material="panel_dark")
    column_points = parts.grid_column_points(footprint, 8.4, 0.8)
    drum_exclusion = Rectangle(drum_center_x - drum_radius, drum_center_y - drum_radius, drum_center_x + drum_radius, drum_center_y + drum_radius)
    parts.add_columns(model, column_points, 0, roof_elevation, 0.85, material="concrete_painted_white",
                      exclusion_rectangles=openings + [core_plan.rectangle, drum_exclusion])

    drum_top = roof_elevation + 4.0
    model.add_cylinder("Glazing", "glass_office", drum_center_x, drum_center_y, drum_radius, elevations[1], drum_top, segment_count=40)
    model.add_cylinder("Glazing", "glass_clear", drum_center_x, drum_center_y, drum_radius - 0.05, 0.3, elevations[1], segment_count=40)
    model.add_cylinder("Entrance", "stone_dark", drum_center_x, drum_center_y, drum_radius + 0.05, 0, 0.3, segment_count=40)
    for elevation in elevations[1:]:
        model.add_cylinder("Structure", "concrete", drum_center_x, drum_center_y, drum_radius - 0.2, elevation - 0.3, elevation, segment_count=40)
        model.add_arc_wall("Facade", "panel_silver", drum_center_x, drum_center_y, drum_radius - 0.02, drum_radius + 0.08, 0, 2 * math.pi,
                           elevation - 0.9, elevation + 0.1, segment_count=40)
    model.add_arc_wall("Signage", "screen_display", drum_center_x, drum_center_y, drum_radius, drum_radius + 0.14, 0, 2 * math.pi,
                       roof_elevation + 0.6, drum_top - 0.4, segment_count=40)
    model.add_cylinder("Roof", "panel_dark", drum_center_x, drum_center_y, drum_radius + 0.1, drum_top, drum_top + 0.25, segment_count=40)
    model.add_arc_wall("Entrance", "panel_dark", drum_center_x, drum_center_y, drum_radius, drum_radius + 1.8, 0, 2 * math.pi,
                       elevations[1] - 1.3, elevations[1] - 1.0, segment_count=40)
    for mullion_index in range(20):
        mullion_angle = 2 * math.pi * mullion_index / 20
        model.add_cylinder("Facade", "aluminium", drum_center_x + (drum_radius + 0.04) * math.cos(mullion_angle),
                           drum_center_y + (drum_radius + 0.04) * math.sin(mullion_angle), 0.05, 0.3, drum_top, segment_count=6)

    frames = rectangle_frames(footprint)
    upper_storeys = parts.storeys_between(elevations, 1)
    joint_elevations = elevations[2:-1]
    wall_top = roof_elevation + 1.4
    front_frame = frames["front"]
    front_end = width_meters - drum_cut_length
    parts.add_shopfront(model, front_frame, 0, front_end, 0, elevations[1], bay_width_meters=6.0, pier_material="panel_dark", frame_material="dark_metal",
                        sign_band_height_meters=1.0, sign_materials=SIGN_MATERIALS, random_generator=random_generator, canopy_depth_meters=1.0)
    slot_end = slot_start + bank_length
    parts.add_solid_wall(model, front_frame, 0, slot_start, elevations[1], wall_top, "panel_white", joint_spacing_meters=1.5, joint_elevations=joint_elevations)
    parts.add_curtain_wall(model, front_frame, slot_start, slot_end, upper_storeys, module_meters=1.5, glass_material="glass_clear",
                           spandrel_material="panel_dark", frame_material="dark_metal", spandrel_height_meters=0.5)
    model.add_frame_box("Facade", "panel_white", front_frame, slot_start, slot_end, -0.25, 0, roof_elevation, wall_top)
    parts.add_solid_wall(model, front_frame, slot_end, front_end, elevations[1], wall_top, "panel_white", joint_spacing_meters=1.5, joint_elevations=joint_elevations)
    if front_end - slot_end > 5.0:
        screen_bottom = elevations[min(3, floor_count - 1)]
        screen_top = min(roof_elevation - 1.0, screen_bottom + max(6.0, (roof_elevation - screen_bottom) * 0.5))
        parts.add_wall_sign(model, front_frame, slot_end + 1.0, front_end - 1.0, screen_bottom, screen_top, "screen_display", depth_meters=0.3)
    sign_height = min(1.6, (roof_elevation - elevations[2]) / 8)
    for sign_index in range(min(6, floor_count - 2)):
        sign_bottom = elevations[2] + 0.6 + sign_index * (sign_height + 0.5)
        parts.add_wall_sign(model, front_frame, 0.6, slot_start - 0.6, sign_bottom, sign_bottom + sign_height,
                            random_generator.choice(SIGN_MATERIALS), depth_meters=0.18)

    right_frame = frames["right"]
    parts.add_shopfront(model, right_frame, drum_cut_length, depth_meters, 0, elevations[1], bay_width_meters=6.0, pier_material="panel_dark",
                        frame_material="dark_metal", sign_band_height_meters=1.0, sign_materials=SIGN_MATERIALS, random_generator=random_generator)
    parts.add_solid_wall(model, right_frame, drum_cut_length, depth_meters, elevations[1], wall_top, "panel_white", joint_spacing_meters=1.5,
                         joint_elevations=joint_elevations)
    parts.add_slit_windows(model, right_frame, evenly_spaced_positions(drum_cut_length + 3.0, depth_meters - 3.0, 6.0), upper_storeys,
                           window_width_meters=0.5, sill_height_meters=0.5, head_height_meters=3.8)
    for side_name, wall_material in (("left", "panel_white"), ("back", "alc_panel")):
        frame = frames[side_name]
        parts.add_solid_wall(model, frame, 0, frame.length_meters, 0, wall_top, wall_material, joint_spacing_meters=1.5, joint_elevations=elevations[1:-1])
        parts.add_slit_windows(model, frame, evenly_spaced_positions(4.0, frame.length_meters - 4.0, 7.0), upper_storeys, window_width_meters=0.5,
                               sill_height_meters=0.5, head_height_meters=3.8)

    glass_elevator_south = footprint.south + min(depth_meters * 0.3, 8.0)
    for elevator_index in range(2):
        shaft_south = glass_elevator_south + elevator_index * parts.ELEVATOR_SHAFT_WIDTH_METERS
        shaft = Rectangle(footprint.west - parts.ELEVATOR_SHAFT_DEPTH_METERS, shaft_south, footprint.west, shaft_south + parts.ELEVATOR_SHAFT_WIDTH_METERS)
        parts.add_elevator(model, shaft, "right", elevations, car_level_index=2 + elevator_index * 3, is_glass=True, overrun_height_meters=3.0)

    parts.add_roof_finish(model, footprint, roof_elevation)
    parts.add_billboard(model, front_frame, 1.0, max(6.0, slot_start + bank_length * 0.5), roof_elevation + 1.4, 4.0,
                        face_material=random_generator.choice(("sign_red", "sign_pink", "sign_blue")), outward_position=-0.8)
    plant_rectangle = Rectangle(footprint.west + 3.0, footprint.south + depth_meters * 0.35, footprint.east - core_length - 2.0, footprint.north - 3.0)
    if rectangle_width(plant_rectangle) > 6 and rectangle_depth(plant_rectangle) > 5:
        parts.add_rooftop_units(model, plant_rectangle, roof_elevation, random_generator, fill_ratio=0.65)

    elevator_total = len(core_plan.elevators) + 2
    core_area = rectangle_area(core_plan.rectangle) + rectangle_area(bank_rectangle)
    set_metrics(model, rectangle_area(footprint), [rectangle_area(footprint)] * floor_count, drum_top, elevator_total, len(core_plan.stair_rectangles),
                2 * (floor_count - 1), core_area_per_floor_square_meters=core_area)
    return model
