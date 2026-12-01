"""Retail templates: narrow multi-tenant building (雑居ビル), covered shopping street with shophouses
(アーケード商店街), low-rise terraced mall with open-air decks (テラス型商業施設)."""

import math

from station_toolkit.building_templates import parts
from station_toolkit.building_templates.geometry import (
    BuildingModel, Frame, Rectangle, centered_rectangle, evenly_spaced_positions, inset_rectangle, rectangle_area,
    rectangle_depth, rectangle_frames, rectangle_minus_openings, rectangle_width,
)
from station_toolkit.building_templates.materials import SIGN_MATERIALS
from station_toolkit.building_templates.metrics import set_metrics

SHOPHOUSE_WALL_MATERIALS = ("mortar_ochre", "tile_white", "tile_brown", "mortar_green", "concrete_painted_white", "panel_silver", "wood_dark", "tile_beige")
AWNING_MATERIALS = ("awning_red", "awning_green", "awning_navy")


def build_zakkyo_building(width_meters, depth_meters, floor_count, random_generator):
    """Narrow multi-tenant building: one tenant per floor, sign on every floor, visible stair and one elevator at the street."""
    model = BuildingModel("retail_zakkyo_building", "Multi-tenant pencil building (zakkyo)")
    elevations = parts.floor_elevations(floor_count, 3.8, 3.4)
    roof_elevation = elevations[-1]
    footprint = centered_rectangle(width_meters, depth_meters)
    stair_bay_width = 3.0
    stair_rectangle = Rectangle(footprint.east - 2.8, footprint.south + 0.35, footprint.east - 0.2, footprint.south + 5.95)
    elevator_count = 2 if rectangle_area(footprint) > 260 else 1
    shaft_rectangles = []
    for elevator_index in range(elevator_count):
        shaft_south = stair_rectangle.north + 0.3 + elevator_index * 2.6
        shaft_rectangles.append(Rectangle(footprint.east - 2.75, shaft_south, footprint.east - 0.2, shaft_south + 2.5))
    openings = [stair_rectangle] + shaft_rectangles
    hall_north = shaft_rectangles[-1].north + 0.2

    parts.add_floor_slabs(model, footprint, elevations, openings, slab_thickness_meters=0.22)
    parts.add_dogleg_stair(model, stair_rectangle, elevations, has_treads=True, material="concrete_painted_white", has_balustrade=True)
    for elevator_index, shaft_rectangle in enumerate(shaft_rectangles):
        parts.add_elevator(model, shaft_rectangle, "left", elevations, car_level_index=1 + elevator_index * 2, overrun_height_meters=3.0)
    partition_x = footprint.east - stair_bay_width
    model.add_box("Core", "concrete_painted_white", partition_x - 0.06, footprint.south + 1.6, 0, partition_x + 0.06, stair_rectangle.north, roof_elevation)

    frames = rectangle_frames(footprint)
    front_frame = frames["front"]
    tenant_end = width_meters - stair_bay_width
    upper_storeys = parts.storeys_between(elevations, 1)
    parts.add_shopfront(model, front_frame, 0.2, tenant_end, 0, elevations[1], bay_width_meters=max(3.0, tenant_end), pier_material="tile_grey",
                        sign_band_height_meters=0.9, sign_materials=SIGN_MATERIALS, random_generator=random_generator, canopy_depth_meters=0.8)
    parts.add_curtain_wall(model, front_frame, 0.2, tenant_end, upper_storeys, module_meters=1.2, glass_material="glass_office",
                           spandrel_material="panel_dark", frame_material="dark_metal", spandrel_height_meters=0.95)
    for storey_bottom, storey_top in upper_storeys:
        parts.add_wall_sign(model, front_frame, 0.5, tenant_end - 0.4, storey_top - 0.85, storey_top - 0.12,
                            random_generator.choice(SIGN_MATERIALS), depth_meters=0.12)
    parts.add_curtain_wall(model, front_frame, tenant_end, width_meters - 0.2, parts.storeys_between(elevations), module_meters=1.3,
                           glass_material="glass_clear", spandrel_material="panel_dark", frame_material="dark_metal", spandrel_height_meters=0.3)
    parts.add_entrance(model, front_frame, tenant_end + (stair_bay_width - 0.2) / 2, 1.5, 0, 2.3)
    directory_start = tenant_end + 0.15
    for sign_index in range(min(floor_count, 8)):
        model.add_frame_box("Signage", random_generator.choice(SIGN_MATERIALS), front_frame, directory_start, directory_start + 0.45, 0.02, 0.08,
                            2.5 + sign_index * 0.14, 2.62 + sign_index * 0.14)
    for pier_position, pier_width in ((0.1, 0.2), (tenant_end, 0.24), (width_meters - 0.1, 0.2)):
        model.add_frame_box("Facade", "tile_grey", front_frame, pier_position - pier_width / 2, pier_position + pier_width / 2, -0.3, 0.1, 0, roof_elevation + 1.0)
    parts.add_projecting_sign(model, front_frame, 0.3, elevations[1] + 0.4, roof_elevation - 0.4, SIGN_MATERIALS, random_generator, projection_meters=0.9)

    all_storeys = parts.storeys_between(elevations)
    for side_name in ("left", "right"):
        frame = frames[side_name]
        parts.add_solid_wall(model, frame, 0, frame.length_meters, 0, roof_elevation + 1.0, "alc_panel", wall_thickness_meters=0.15,
                             joint_spacing_meters=0.6, joint_elevations=elevations[1:-1])
    left_frame = frames["left"]
    parts.add_slit_windows(model, left_frame, [left_frame.length_meters * 0.35], all_storeys, window_width_meters=0.8, sill_height_meters=1.1, head_height_meters=2.1)
    back_frame = frames["back"]
    parts.add_solid_wall(model, back_frame, 0, width_meters, 0, roof_elevation + 1.0, "alc_panel", wall_thickness_meters=0.15, joint_spacing_meters=0.6,
                         joint_elevations=elevations[1:-1])
    parts.add_slit_windows(model, back_frame, [width_meters * 0.3], all_storeys, window_width_meters=1.1, sill_height_meters=1.0, head_height_meters=2.2)
    duct_position = width_meters * 0.72
    model.add_frame_box("Facade", "panel_silver", back_frame, duct_position - 0.3, duct_position + 0.3, 0, 0.5, 2.6, roof_elevation + 2.2)
    for storey_bottom, _ in all_storeys[1:]:
        for unit_position in (0.5, width_meters * 0.5):
            model.add_frame_box("Facade", "dark_metal", back_frame, unit_position, unit_position + 0.9, 0, 0.42, storey_bottom + 0.22, storey_bottom + 0.28)
            model.add_frame_box("Facade", "ac_unit", back_frame, unit_position + 0.05, unit_position + 0.85, 0.05, 0.4, storey_bottom + 0.28, storey_bottom + 0.9)

    parts.add_roof_finish(model, footprint, roof_elevation)
    penthouse = Rectangle(partition_x, footprint.south + 0.3, footprint.east - 0.15, hall_north)
    parts.add_penthouse(model, penthouse, roof_elevation, 3.3, material="alc_panel")
    parts.add_water_tank(model, footprint.west + 2.2, footprint.north - 2.4, roof_elevation, tank_size_meters=2.2, stand_height_meters=1.8)
    unit_rectangle = Rectangle(footprint.west + 0.8, footprint.south + 2.5, partition_x - 0.6, footprint.north - 5.0)
    if rectangle_width(unit_rectangle) > 1.5 and rectangle_depth(unit_rectangle) > 1.5:
        parts.add_rooftop_units(model, unit_rectangle, roof_elevation, random_generator, fill_ratio=0.8)
    parts.add_billboard(model, front_frame, 0.3, tenant_end, roof_elevation + 1.0, 3.4, face_material=random_generator.choice(SIGN_MATERIALS[1:7]),
                        outward_position=-0.35)

    core_area = rectangle_area(stair_rectangle) + sum(rectangle_area(shaft_rectangle) for shaft_rectangle in shaft_rectangles) + 6.0
    set_metrics(model, rectangle_area(footprint), [rectangle_area(footprint)] * floor_count, roof_elevation + 5.4, elevator_count, 1,
                core_area_per_floor_square_meters=core_area, shop_unit_count=floor_count)
    return model


def add_gable_roof(model, rectangle, eave_elevation, rise_meters, material="roof_tile_dark", overhang_meters=0.35):
    """Pitched roof with the ridge along X."""
    south = rectangle.south - overhang_meters
    north = rectangle.north + overhang_meters
    ridge_y = (south + north) / 2
    points = []
    for position_x in (rectangle.west, rectangle.east):
        points += [(position_x, south, eave_elevation), (position_x, north, eave_elevation), (position_x, ridge_y, eave_elevation + rise_meters)]
    model.add_convex_polyhedron("Roof", material, points, [(0, 1, 2), (3, 4, 5), (0, 3, 5, 2), (1, 4, 5, 2), (0, 1, 4, 3)])


def add_shophouse(model, lot, street_side, storey_count, random_generator):
    """One shophouse of the shopping street: shop at ground level, dwelling or storage above, steep inner stair."""
    elevations = parts.floor_elevations(storey_count, 3.3, 2.8)
    roof_elevation = elevations[-1]
    wall_material = random_generator.choice(SHOPHOUSE_WALL_MATERIALS)
    frames = rectangle_frames(lot)
    street_frame = frames[street_side]
    rear_side = "back" if street_side == "front" else "front"
    frontage = street_frame.length_meters
    if street_side == "front":
        stair_frame = Frame(lot.west + 0.2, lot.north - 0.3, 0, -1, 1, 0, 4.4)
        stair_opening = Rectangle(lot.west + 0.2, lot.north - 4.5, lot.west + 1.1, lot.north - 0.3)
    else:
        stair_frame = Frame(lot.west + 0.2, lot.south + 0.3, 0, 1, 1, 0, 4.4)
        stair_opening = Rectangle(lot.west + 0.2, lot.south + 0.3, lot.west + 1.1, lot.south + 4.5)
    parts.add_floor_slabs(model, lot, elevations, [stair_opening], slab_thickness_meters=0.15)
    for storey_bottom, storey_top in parts.storeys_between(elevations)[:-1]:
        parts.add_straight_stair(model, stair_frame, 0.6, 4.0, 0, 0.85, storey_bottom, storey_top, material="wood", has_balustrade=False)

    for side_name in ("left", "right"):
        parts.add_solid_wall(model, frames[side_name], 0, frames[side_name].length_meters, 0, roof_elevation, wall_material, wall_thickness_meters=0.15)
    rear_frame = frames[rear_side]
    parts.add_solid_wall(model, rear_frame, 0, frontage, 0, roof_elevation, wall_material, wall_thickness_meters=0.15)
    parts.add_slit_windows(model, rear_frame, [frontage * 0.6], parts.storeys_between(elevations), window_width_meters=0.9, sill_height_meters=1.0,
                           head_height_meters=2.0, glass_material="glass_clear")

    is_open_front = random_generator.random() < 0.3
    frame_material = random_generator.choice(("dark_metal", "wood_dark", "aluminium"))
    parts.add_shopfront(model, street_frame, 0.15, frontage - 0.15, 0, elevations[1], bay_width_meters=frontage, pier_material=wall_material,
                        frame_material=frame_material, sign_band_height_meters=0.75, sign_materials=SIGN_MATERIALS, random_generator=random_generator)
    if is_open_front:
        model.add_frame_box("Signage", "noren_indigo", street_frame, frontage * 0.2, frontage * 0.8, 0.04, 0.06, 1.95, 2.55)
    if random_generator.random() < 0.6:
        awning_material = random_generator.choice(AWNING_MATERIALS)
        model.add_frame_box("Entrance", awning_material, street_frame, 0.3, frontage - 0.3, 0.02, 1.1, 2.45, 2.52)
        model.add_frame_box("Entrance", awning_material, street_frame, 0.3, frontage - 0.3, 1.06, 1.1, 2.2, 2.45)
    upper_storeys = parts.storeys_between(elevations, 1)
    if upper_storeys:
        if random_generator.random() < 0.5:
            parts.add_punched_wall(model, street_frame, 0, frontage, upper_storeys, bay_width_meters=frontage / 2, window_width_ratio=0.55,
                                   sill_height_meters=0.9, head_height_meters=2.1, wall_material=wall_material, glass_material="glass_clear",
                                   reveal_depth_meters=0.08, wall_thickness_meters=0.15)
        else:
            parts.add_ribbon_wall(model, street_frame, 0, frontage, upper_storeys, wall_material=wall_material, glass_material="glass_clear",
                                  sill_height_meters=0.9, head_height_meters=2.1, module_meters=0.9, wall_thickness_meters=0.15)
        model.add_frame_box("Facade", "ac_unit", street_frame, frontage * 0.1, frontage * 0.1 + 0.8, 0.03, 0.33, elevations[1] + 0.15, elevations[1] + 0.7)
        if random_generator.random() < 0.45:
            parts.add_projecting_sign(model, street_frame, frontage - 0.3, elevations[1] + 0.3, roof_elevation - 0.2, SIGN_MATERIALS, random_generator,
                                      projection_meters=0.6, thickness_meters=0.2, sign_count=max(1, storey_count - 1))
    if random_generator.random() < 0.5:
        parts.add_parapet(model, lot, roof_elevation, 0.5, thickness_meters=0.15, material=wall_material)
        parts.add_roof_finish(model, lot, roof_elevation)
    else:
        add_gable_roof(model, lot, roof_elevation, 1.3)
    return rectangle_area(lot)


def build_shotengai_arcade(width_meters, depth_meters, floor_count, random_generator):
    """Covered shopping street: two rows of narrow shophouses under a translucent arched arcade roof with entrance gates."""
    model = BuildingModel("retail_shotengai_arcade", "Covered shopping street (shotengai arcade)")
    street_half_width = 3.5
    arcade_spring_elevation = 7.0
    arcade_rise = 1.7
    shophouse_count = 0
    floor_areas = [0.0] * floor_count
    for row_south, row_north, street_side in ((street_half_width, depth_meters / 2, "front"), (-depth_meters / 2, -street_half_width, "back")):
        lot_west = -width_meters / 2
        while lot_west < width_meters / 2 - 0.01:
            frontage = random_generator.uniform(4.5, 7.5)
            if width_meters / 2 - (lot_west + frontage) < 4.0:
                frontage = width_meters / 2 - lot_west
            storey_count = random_generator.randint(2, floor_count) if floor_count > 2 else floor_count
            lot_depth_reduction = random_generator.choice((0.0, 0.0, 1.5, 3.0))
            if street_side == "front":
                lot = Rectangle(lot_west, row_south, lot_west + frontage, row_north - lot_depth_reduction)
            else:
                lot = Rectangle(lot_west, row_south + lot_depth_reduction, lot_west + frontage, row_north)
            lot_area = add_shophouse(model, lot, street_side, storey_count, random_generator)
            for floor_index in range(storey_count):
                floor_areas[floor_index] += lot_area
            shophouse_count += 1
            lot_west += frontage

    street = Rectangle(-width_meters / 2, -street_half_width, width_meters / 2, street_half_width)
    model.add_rectangle_box("Entrance", "paving", street, -0.1, 0.02)
    model.add_box("Entrance", "tile_beige", street.west, -0.6, 0.02, street.east, 0.6, 0.03)
    arch_segment_count = 8
    arch_points = []
    for segment_index in range(arch_segment_count + 1):
        arch_points.append((
            -street_half_width + 2 * street_half_width * segment_index / arch_segment_count,
            arcade_spring_elevation + arcade_rise * math.sin(math.pi * segment_index / arch_segment_count),
        ))
    for (start_y, start_elevation), (end_y, end_elevation) in zip(arch_points[:-1], arch_points[1:]):
        model.add_inclined_slab("Roof", "arcade_roof_translucent", (0, start_y, start_elevation + 0.12), (0, end_y, end_elevation + 0.12), width_meters, 0.04)
    frame_positions = evenly_spaced_positions(-width_meters / 2 + 0.3, width_meters / 2 - 0.3, 6.0)
    for frame_x in frame_positions:
        for post_y in (-street_half_width + 0.12, street_half_width - 0.12):
            model.add_box("Structure", "steel_painted_white", frame_x - 0.1, post_y - 0.1, 0, frame_x + 0.1, post_y + 0.1, arcade_spring_elevation)
        for (start_y, start_elevation), (end_y, end_elevation) in zip(arch_points[:-1], arch_points[1:]):
            model.add_inclined_slab("Structure", "steel_painted_white", (frame_x, start_y, start_elevation + 0.08), (frame_x, end_y, end_elevation + 0.08), 0.14, 0.22)
        model.add_box("Structure", "steel_painted_white", frame_x - 0.04, -street_half_width, arcade_spring_elevation - 0.1,
                      frame_x + 0.04, street_half_width, arcade_spring_elevation)
        model.add_box("Signage", "banner_cream", frame_x - 0.02, -0.5, arcade_spring_elevation - 1.9, frame_x + 0.02, 0.5, arcade_spring_elevation - 0.4)
        model.add_box("Signage", random_generator.choice(("sign_red", "sign_green", "sign_blue")), frame_x - 0.025, -0.5, arcade_spring_elevation - 0.8,
                      frame_x + 0.025, 0.5, arcade_spring_elevation - 0.4)
    for arch_y, arch_elevation in arch_points:
        model.add_box("Structure", "steel_painted_white", -width_meters / 2, arch_y - 0.04, arch_elevation, width_meters / 2, arch_y + 0.04, arch_elevation + 0.1)
    for lantern_y in (-street_half_width + 0.5, street_half_width - 0.5):
        model.add_box("Signage", "dark_metal", -width_meters / 2, lantern_y - 0.01, 4.28, width_meters / 2, lantern_y + 0.01, 4.3)
        for lantern_x in evenly_spaced_positions(-width_meters / 2 + 2.0, width_meters / 2 - 2.0, 3.0):
            model.add_cylinder("Signage", "lantern_red", lantern_x, lantern_y, 0.18, 3.8, 4.26, segment_count=10)
    for gate_x in (-width_meters / 2 - 0.4, width_meters / 2 + 0.4):
        for post_y in (-street_half_width - 0.2, street_half_width + 0.2):
            model.add_box("Entrance", "steel_painted_white", gate_x - 0.2, post_y - 0.2, 0, gate_x + 0.2, post_y + 0.2, 6.4)
        model.add_box("Signage", "sign_red", gate_x - 0.25, -street_half_width - 0.4, 4.7, gate_x + 0.25, street_half_width + 0.4, 6.4)
        model.add_box("Signage", "sign_white", gate_x - 0.28, -street_half_width + 0.8, 4.95, gate_x + 0.28, street_half_width - 0.8, 6.15)

    set_metrics(model, floor_areas[0] + rectangle_area(street), floor_areas, arcade_spring_elevation + arcade_rise, 0, shophouse_count,
                shop_unit_count=shophouse_count)
    model.notes.append("width_meters is the length of the street; depth_meters spans both shop rows and the 7 m street between them.")
    return model


def build_terrace_mall(width_meters, depth_meters, floor_count, random_generator):
    """Low-rise mall stepping back floor by floor: shops open onto planted decks linked by outdoor stairs."""
    model = BuildingModel("retail_terrace_mall", "Terraced open-air mall")
    elevations = parts.floor_elevations(floor_count, 4.5, 4.2)
    roof_elevation = elevations[-1]
    forecourt_depth = 2.3
    west, east, north = -width_meters / 2, width_meters / 2, depth_meters / 2
    setback = max(3.5, min(6.0, depth_meters * 0.12))
    if floor_count > 1:
        setback = min(setback, (depth_meters - forecourt_depth - 15.0) / (floor_count - 1))

    def front_line_of(storey_index):
        return -depth_meters / 2 + forecourt_depth + storey_index * setback

    top_storey = Rectangle(west, front_line_of(floor_count - 1), east, north)
    core_length = 2 * parts.STAIR_CELL_WIDTH_METERS + 2 * parts.ELEVATOR_SHAFT_WIDTH_METERS + 3.4
    core_plan = parts.plan_strip_core(Rectangle(west, north - 7.0, west + core_length, north), 2, 2, lobby_side="front")
    bank_rectangle = parts.escalator_bank_rectangle(width_meters * 0.15, north - 12.5, 4.5, runs_along_x=True)
    has_escalators = bank_rectangle.south > top_storey.south + 1.0 and bank_rectangle.east < east - 1.0 and floor_count > 1
    openings = core_plan.openings + ([bank_rectangle] if has_escalators else [])

    for level_index, elevation in enumerate(elevations):
        level_rectangle = Rectangle(west, front_line_of(max(level_index - 1, 0)), east, north)
        level_openings = openings if 0 < level_index < floor_count else []
        for slab_rectangle in rectangle_minus_openings(level_rectangle, level_openings):
            model.add_rectangle_box("Structure", "concrete", slab_rectangle, elevation - 0.3, elevation)
    model.add_box("Entrance", "paving", west, -depth_meters / 2, -0.1, east, front_line_of(0), 0.02)
    if has_escalators:
        parts.add_escalator_bank(model, bank_rectangle, elevations[:-1])
    parts.add_core(model, core_plan, elevations, penthouse_height_meters=3.8, penthouse_material="concrete")
    column_points = parts.grid_column_points(top_storey, 7.5, 0.8)
    parts.add_columns(model, column_points, 0, roof_elevation, 0.7, exclusion_rectangles=openings + [core_plan.rectangle])

    stair_center_x = -width_meters * 0.2
    stair_gaps_by_level = {}
    for storey_index in range(floor_count):
        storey_bottom, storey_top = elevations[storey_index], elevations[storey_index + 1]
        storey_rectangle = Rectangle(west, front_line_of(storey_index), east, north)
        storey_frames = rectangle_frames(storey_rectangle)
        parts.add_shopfront(model, storey_frames["front"], 0, width_meters, storey_bottom, storey_top, bay_width_meters=7.5, pier_material="concrete",
                            frame_material="dark_metal", sign_band_height_meters=0.8, sign_materials=SIGN_MATERIALS, random_generator=random_generator,
                            canopy_depth_meters=1.4)
        for side_name in ("left", "right"):
            frame = storey_frames[side_name]
            parts.add_punched_wall(model, frame, 0, frame.length_meters, [(storey_bottom, storey_top)], bay_width_meters=6.0, window_width_ratio=0.4,
                                   sill_height_meters=1.0, head_height_meters=3.0, wall_material="concrete", wall_thickness_meters=0.25)
        if storey_index + 1 < floor_count:
            rise = storey_top - storey_bottom
            run_length = round(rise / 0.165) * 0.3
            rises_eastward = storey_index % 2 == 0
            stair_origin_x = stair_center_x - run_length / 2 if rises_eastward else stair_center_x + run_length / 2
            stair_frame = Frame(stair_origin_x, front_line_of(storey_index) - 2.0, 1 if rises_eastward else -1, 0, 0, 1, run_length)
            parts.add_straight_stair(model, stair_frame, 0, run_length, 0, 1.9, storey_bottom, storey_top, material="concrete",
                                     balustrade_material="steel_painted_white")
            model.add_frame_box("VerticalCirculation", "concrete", stair_frame, run_length, run_length + 1.6, 0, 2.0, storey_top - 0.25, storey_top)
            landing_x_values = sorted((stair_frame.point(run_length, 0)[0], stair_frame.point(run_length + 1.6, 0)[0]))
            stair_gaps_by_level[storey_index + 1] = (landing_x_values[0] - west, landing_x_values[1] - west)
    back_frame = rectangle_frames(Rectangle(west, front_line_of(0), east, north))["back"]
    parts.add_punched_wall(model, back_frame, 0, width_meters, parts.storeys_between(elevations), bay_width_meters=6.0, window_width_ratio=0.3,
                           sill_height_meters=1.2, head_height_meters=3.0, wall_material="concrete", wall_thickness_meters=0.25)

    for level_index in range(1, floor_count):
        elevation = elevations[level_index]
        deck = Rectangle(west, front_line_of(level_index - 1), east, front_line_of(level_index))
        model.add_rectangle_box("Balconies", "wood", deck, elevation, elevation + 0.04)
        edge_frame = Frame(west, deck.south, 1, 0, 0, -1, width_meters)
        gap_start, gap_end = stair_gaps_by_level.get(level_index, (0.0, 0.0))
        for segment_start, segment_end in ((0, gap_start), (gap_end, width_meters)):
            parts.add_balustrade(model, edge_frame, segment_start, segment_end, 0.0, elevation, "glass", "glass_clear")
        for end_x in (west, east - 0.1):
            model.add_box("Balconies", "concrete", end_x, deck.south, elevation, end_x + 0.1, deck.north, elevation + 1.1)
        planter_x = west + 2.0
        while planter_x + 4.0 < east - 1.0:
            planter_length = random_generator.uniform(2.5, 4.5)
            is_clear_of_stair = planter_x + planter_length - west < gap_start - 0.5 or planter_x - west > gap_end + 0.5
            if is_clear_of_stair:
                model.add_box("Balconies", "stone_light", planter_x, deck.south + 0.2, elevation + 0.04, planter_x + planter_length, deck.south + 1.0, elevation + 0.6)
                model.add_box("Balconies", "planting", planter_x + 0.1, deck.south + 0.3, elevation + 0.6, planter_x + planter_length - 0.1, deck.south + 0.9,
                              elevation + random_generator.uniform(0.9, 1.5))
            planter_x += planter_length + random_generator.uniform(3.0, 6.0)

    shaft_south = top_storey.south + 1.5
    glass_shaft = Rectangle(east, shaft_south, east + parts.ELEVATOR_SHAFT_DEPTH_METERS, shaft_south + parts.ELEVATOR_SHAFT_WIDTH_METERS)
    parts.add_elevator(model, glass_shaft, "left", elevations, car_level_index=1, is_glass=True, overrun_height_meters=3.0)

    parts.add_parapet(model, top_storey, roof_elevation, 1.1, material="concrete")
    parts.add_roof_finish(model, top_storey, roof_elevation)
    garden_rectangle = Rectangle(west + 3.0, top_storey.south + 1.5, east - 3.0, min(top_storey.south + 10.0, north - 9.0))
    if rectangle_depth(garden_rectangle) > 5 and rectangle_width(garden_rectangle) > 12:
        parts.add_roof_garden(model, garden_rectangle, roof_elevation, random_generator)
    totem_x = east - 2.0
    model.add_box("Signage", "dark_metal", totem_x - 0.6, -depth_meters / 2 + 0.3, 0, totem_x + 0.6, -depth_meters / 2 + 0.7, 6.5)
    for sign_index in range(5):
        model.add_box("Signage", random_generator.choice(SIGN_MATERIALS), totem_x - 0.5, -depth_meters / 2 + 0.26, 1.4 + sign_index * 1.0,
                      totem_x + 0.5, -depth_meters / 2 + 0.3, 2.2 + sign_index * 1.0)

    floor_areas = [width_meters * (north - front_line_of(storey_index)) for storey_index in range(floor_count)]
    escalator_count = 2 * (floor_count - 1) if has_escalators else 0
    set_metrics(model, width_meters * depth_meters, floor_areas, roof_elevation + 3.8, len(core_plan.elevators) + 1,
                len(core_plan.stair_rectangles) + max(0, floor_count - 1), escalator_count,
                core_area_per_floor_square_meters=rectangle_area(core_plan.rectangle))
    if not has_escalators:
        model.notes.append("Too shallow for the inner escalator bank at this size; the decks are linked by outdoor stairs and elevators only.")
    return model
