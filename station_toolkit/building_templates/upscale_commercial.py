"""More articulated department-store and retail templates, after the vocabulary of recent Japanese commercial projects:
luxury stores made of individual brand fronts under layered eaves, station complexes with a glazed vertical "urban core"
and a pedestrian deck, long malls carrying a rooftop park under steel arches, small flagship shops in a lattice of glass."""

import math

from station_toolkit.building_templates import department_store, parts
from station_toolkit.building_templates.geometry import (
    BuildingModel, Frame, Rectangle, centered_rectangle, evenly_spaced_positions, inset_rectangle, rectangle_area,
    rectangle_center, rectangle_depth, rectangle_frames, rectangle_minus_openings, rectangle_width,
)
from station_toolkit.building_templates.materials import SIGN_MATERIALS
from station_toolkit.building_templates.metrics import set_metrics

BRAND_FRONT_STYLES = ("luminous_grid", "bronze_fins", "stone_portal", "gold_lattice", "white_panel")


def add_diagonal_lattice(model, frame, along_start, along_end, bottom, top, diamond_width_meters, diamond_height_meters, material,
                         bar_size_meters=0.16, bar_depth_meters=0.3, outward_position=0.15, component="Facade"):
    """Diamond lattice of inclined bars in front of a wall."""
    wall_height = top - bottom
    horizontal_shift = wall_height * diamond_width_meters / diamond_height_meters
    line_start = along_start - horizontal_shift
    while line_start < along_end + horizontal_shift:
        for direction in (1, -1):
            # Line from (line_start, bottom) to (line_start + direction * horizontal_shift, top), clipped to the wall.
            if direction > 0:
                first_fraction = max(0.0, (along_start - line_start) / horizontal_shift)
                last_fraction = min(1.0, (along_end - line_start) / horizontal_shift)
            else:
                first_fraction = max(0.0, (line_start - along_end) / horizontal_shift)
                last_fraction = min(1.0, (line_start - along_start) / horizontal_shift)
            if last_fraction - first_fraction > 0.02:
                start_point = frame.point(line_start + direction * horizontal_shift * first_fraction, outward_position) + (bottom + wall_height * first_fraction + bar_size_meters / 2,)
                end_point = frame.point(line_start + direction * horizontal_shift * last_fraction, outward_position) + (bottom + wall_height * last_fraction + bar_size_meters / 2,)
                model.add_inclined_slab(component, material, start_point, end_point, bar_depth_meters, bar_size_meters)
        line_start += diamond_width_meters


def add_brand_front(model, frame, along_start, along_end, top, style, random_generator):
    """One brand's own facade inside the base of a luxury store."""
    unit_center = (along_start + along_end) / 2
    inner_start = along_start + 0.3
    inner_end = along_end - 0.3
    for pier_position in (along_start, along_end):
        model.add_frame_box("Facade", "stone_dark", frame, pier_position - 0.3, pier_position + 0.3, -0.3, 0.12, 0, top)
    model.add_frame_box("Facade", "stone_dark", frame, along_start, along_end, -0.3, 0.12, top - 0.35, top)
    wall_top = top - 0.35
    if style == "luminous_grid":
        model.add_frame_box("Glazing", "glass_frosted", frame, inner_start, inner_end, -0.1, -0.06, 0.3, wall_top)
        for grid_position in evenly_spaced_positions(inner_start, inner_end, 1.2):
            model.add_frame_box("Facade", "aluminium", frame, grid_position - 0.015, grid_position + 0.015, -0.06, -0.02, 0.3, wall_top)
        for grid_elevation in evenly_spaced_positions(0.3, wall_top, 1.2):
            model.add_frame_box("Facade", "aluminium", frame, inner_start, inner_end, -0.06, -0.02, grid_elevation - 0.015, grid_elevation + 0.015)
    elif style == "bronze_fins":
        model.add_frame_box("Glazing", "glass_clear", frame, inner_start, inner_end, -0.1, -0.07, 0.3, wall_top)
        for fin_position in evenly_spaced_positions(inner_start, inner_end, 0.45):
            model.add_frame_box("Facade", "panel_bronze", frame, fin_position - 0.03, fin_position + 0.03, -0.05, 0.32, 3.6, wall_top)
        model.add_frame_box("Facade", "panel_bronze", frame, inner_start, inner_end, -0.05, 0.36, 3.45, 3.6)
    elif style == "stone_portal":
        window_start = unit_center - (inner_end - inner_start) * 0.22
        window_end = unit_center + (inner_end - inner_start) * 0.22
        window_top = max(4.5, wall_top - 1.6)
        model.add_frame_box("Facade", "stone_light", frame, inner_start, window_start, -0.3, 0.04, 0, wall_top)
        model.add_frame_box("Facade", "stone_light", frame, window_end, inner_end, -0.3, 0.04, 0, wall_top)
        model.add_frame_box("Facade", "stone_light", frame, window_start, window_end, -0.3, 0.04, window_top, wall_top)
        model.add_frame_box("Glazing", "glass_clear", frame, window_start, window_end, -0.28, -0.25, 0.3, window_top)
        for frame_position in (window_start, window_end):
            model.add_frame_box("Facade", "panel_bronze", frame, frame_position - 0.06, frame_position + 0.06, -0.3, 0.1, 0, window_top + 0.06)
        model.add_frame_box("Facade", "panel_bronze", frame, window_start, window_end, -0.3, 0.1, window_top, window_top + 0.12)
    elif style == "gold_lattice":
        model.add_frame_box("Glazing", "glass_dark", frame, inner_start, inner_end, -0.1, -0.07, 0.3, wall_top)
        add_diagonal_lattice(model, frame, inner_start, inner_end, 3.6, wall_top, 1.6, 2.4, "panel_bronze", bar_size_meters=0.07, bar_depth_meters=0.1, outward_position=0.0)
        model.add_frame_box("Facade", "panel_bronze", frame, inner_start, inner_end, -0.05, 0.1, 3.5, 3.6)
    else:
        model.add_frame_box("Facade", "panel_white", frame, inner_start, inner_end, -0.3, 0.02, 0, wall_top)
        for joint_position in evenly_spaced_positions(inner_start, inner_end, 1.2)[1:-1]:
            model.add_frame_box("Facade", "joint_dark", frame, joint_position - 0.01, joint_position + 0.01, 0.02, 0.026, 0, wall_top)
        window_start = unit_center - (inner_end - inner_start) * 0.3
        window_end = unit_center + (inner_end - inner_start) * 0.3
        window_bottom = min(4.2, wall_top - 2.5)
        model.add_frame_box("Facade", "sign_black", frame, window_start - 0.12, window_end + 0.12, 0.02, 0.3, window_bottom - 0.12, wall_top - 0.9)
        model.add_frame_box("Glazing", "glass_clear", frame, window_start, window_end, 0.3, 0.32, window_bottom, wall_top - 1.02)
    parts.add_entrance(model, frame, unit_center, 2.4, 0, 2.9)
    sign_material = "panel_bronze" if style in ("stone_portal", "white_panel") else "sign_white"
    model.add_frame_box("Signage", sign_material, frame, unit_center - 1.3, unit_center + 1.3, 0.12, 0.2, top - 0.3, top - 0.05)


def build_luxury_flagship_store(width_meters, depth_meters, floor_count, random_generator):
    """Luxury store: a base of individual brand fronts of different heights and materials, upper floors behind stacked metal eaves, roof garden."""
    model = BuildingModel("department_store_luxury_flagship", "Luxury store with brand fronts and layered eaves")
    elevations = parts.floor_elevations(floor_count, 6.0, 5.0)
    roof_elevation = elevations[-1]
    footprint = centered_rectangle(width_meters, depth_meters)
    base_floor_count = max(1, min(4, floor_count - 3))
    base_top = elevations[base_floor_count]
    bank_rectangles, core_plans, front_stair_rectangles = department_store.plan_store_circulation(footprint, elevations)
    openings = department_store.circulation_openings(bank_rectangles, core_plans, front_stair_rectangles)
    parts.add_floor_slabs(model, footprint, elevations, openings, slab_thickness_meters=0.3)
    department_store.add_store_circulation(model, elevations, bank_rectangles, core_plans, front_stair_rectangles, penthouse_material="panel_dark")
    department_store.add_store_columns(model, footprint, roof_elevation, openings + [core_plan.rectangle for core_plan in core_plans])

    frames = rectangle_frames(footprint)
    upper_storeys = parts.storeys_between(elevations, base_floor_count)
    brand_count = 0
    for side_name in ("front", "left", "right"):
        frame = frames[side_name]
        frame_length = frame.length_meters
        unit_start = 0.0
        while unit_start < frame_length - 0.01:
            unit_width = random_generator.uniform(12.0, 18.0)
            if frame_length - (unit_start + unit_width) < 9.0:
                unit_width = frame_length - unit_start
            unit_top = elevations[random_generator.randint(min(2, base_floor_count), base_floor_count)]
            add_brand_front(model, frame, unit_start, unit_start + unit_width, unit_top, random_generator.choice(BRAND_FRONT_STYLES), random_generator)
            parts.add_solid_wall(model, frame, unit_start, unit_start + unit_width, unit_top, base_top, "stone_dark", wall_thickness_meters=0.3)
            unit_start += unit_width
            brand_count += 1
        parts.add_curtain_wall(model, frame, 0, frame_length, upper_storeys, module_meters=1.5, glass_material="glass_office",
                               spandrel_material="spandrel_glass", spandrel_height_meters=1.2)
        for storey_bottom, _ in upper_storeys:
            model.add_frame_box("Facade", "panel_silver", frame, -1.3, frame_length + 1.3, 0, 1.3, storey_bottom - 0.1, storey_bottom + 0.02)
            model.add_frame_box("Facade", "panel_silver", frame, -0.7, frame_length + 0.7, 0, 0.7, storey_bottom + 2.5, storey_bottom + 2.58)
        model.add_frame_box("Facade", "panel_silver", frame, -1.7, frame_length + 1.7, 0, 1.7, roof_elevation + 1.3, roof_elevation + 1.45)
    back_frame = frames["back"]
    parts.add_solid_wall(model, back_frame, 0, width_meters, 0, roof_elevation + 1.4, "tile_grey", joint_spacing_meters=3.0, joint_elevations=elevations[1:-1])
    for dock_position in evenly_spaced_positions(width_meters * 0.3, width_meters * 0.7, 9.0):
        model.add_frame_box("Facade", "panel_silver", back_frame, dock_position - 1.8, dock_position + 1.8, 0, 0.05, 0, 4.2)
    department_store.add_store_roof(model, footprint, roof_elevation, random_generator, "stone_dark", garden_depth_ratio=0.68)

    elevator_count, stair_count, escalator_count, core_area = department_store.circulation_counts(elevations, bank_rectangles, core_plans, front_stair_rectangles)
    set_metrics(model, rectangle_area(footprint), [rectangle_area(footprint)] * floor_count, roof_elevation + 4.5, elevator_count, stair_count,
                escalator_count, core_area_per_floor_square_meters=core_area, shop_unit_count=brand_count)
    return model


def pleated_outline(rectangle, fold_width_meters, fold_depth_meters):
    """Counter-clockwise sawtooth outline around a rectangle (folded glass facade)."""
    corners = [(rectangle.west, rectangle.south), (rectangle.east, rectangle.south), (rectangle.east, rectangle.north), (rectangle.west, rectangle.north)]
    outline = []
    for corner_index, start_corner in enumerate(corners):
        end_corner = corners[(corner_index + 1) % 4]
        side_x = end_corner[0] - start_corner[0]
        side_y = end_corner[1] - start_corner[1]
        side_length = math.hypot(side_x, side_y)
        fold_count = max(1, int(round(side_length / fold_width_meters)))
        outward_x, outward_y = side_y / side_length, -side_x / side_length
        for fold_index in range(fold_count):
            fold_start_fraction = fold_index / fold_count
            fold_peak_fraction = (fold_index + 0.7) / fold_count
            outline.append((start_corner[0] + side_x * fold_start_fraction, start_corner[1] + side_y * fold_start_fraction))
            outline.append((start_corner[0] + side_x * fold_peak_fraction + outward_x * fold_depth_meters,
                            start_corner[1] + side_y * fold_peak_fraction + outward_y * fold_depth_meters))
    return outline


def circle_outline(center_x, center_y, radius_meters, segment_count=40):
    return [(center_x + radius_meters * math.cos(2 * math.pi * segment_index / segment_count),
             center_y + radius_meters * math.sin(2 * math.pi * segment_index / segment_count)) for segment_index in range(segment_count)]


def build_urban_core_station_complex(width_meters, depth_meters, floor_count, random_generator):
    """Station-front complex: shops on a pedestrian deck, a glazed drum with escalators linking street, deck and terrace, pleated glass floors above."""
    model = BuildingModel("department_store_urban_core", "Station complex with urban core and pedestrian deck")
    elevations = parts.floor_elevations(floor_count, 6.0, 4.8)
    roof_elevation = elevations[-1]
    lower_floor_count = min(6, max(4, floor_count // 2))
    lower_top = elevations[lower_floor_count]
    deck_depth = 6.0
    upper_setback = 8.0
    footprint = centered_rectangle(width_meters, depth_meters)
    body = Rectangle(footprint.west, footprint.south + deck_depth, footprint.east, footprint.north)
    upper = Rectangle(body.west, body.south + upper_setback, body.east, body.north)
    drum_radius = max(8.6, min(11.0, 0.14 * min(width_meters, depth_meters)))
    drum_center_x = body.east - 0.55 * drum_radius
    drum_center_y = body.south + 0.55 * drum_radius
    drum_cut_length = 1.385 * drum_radius

    bank_rectangles, core_plans, front_stair_rectangles = department_store.plan_store_circulation(body, elevations, escalator_bank_limit=2)
    front_stair_rectangles = front_stair_rectangles[:1]
    drum_bank = parts.escalator_bank_rectangle(drum_center_x - 0.6, drum_center_y + 0.4, 6.0, runs_along_x=True)
    openings = department_store.circulation_openings(bank_rectangles, core_plans, front_stair_rectangles)
    upper_outline = pleated_outline(upper, 6.0, 1.1)
    drum_slab_outline = circle_outline(drum_center_x, drum_center_y, drum_radius - 0.3)
    for level_index, elevation in enumerate(elevations):
        level_openings = openings if 0 < level_index < floor_count else []
        if level_index <= lower_floor_count:
            for slab_rectangle in rectangle_minus_openings(body, level_openings + ([drum_bank] if 0 < level_index else [])):
                model.add_rectangle_box("Structure", "concrete", slab_rectangle, elevation - 0.3, elevation)
            if 0 < level_index:
                model.add_polygon_slab("Structure", "concrete", drum_slab_outline, elevation - 0.3, elevation, [drum_bank, body])
        else:
            model.add_polygon_slab("Structure", "concrete", upper_outline, elevation - 0.3, elevation, level_openings)
    department_store.add_store_circulation(model, elevations, bank_rectangles, core_plans, front_stair_rectangles, penthouse_material="panel_white")
    parts.add_escalator_bank(model, drum_bank, elevations[:lower_floor_count + 1])
    drum_exclusion = Rectangle(drum_center_x - drum_radius, drum_center_y - drum_radius, drum_center_x + drum_radius, drum_center_y + drum_radius)
    exclusions = openings + [core_plan.rectangle for core_plan in core_plans] + [drum_exclusion]
    column_points = parts.grid_column_points(upper, 9.0, 0.9)
    parts.add_columns(model, column_points, 0, roof_elevation, 0.9, material="concrete_painted_white", exclusion_rectangles=exclusions)
    front_column_points = [(position_x, body.south + 0.9) for position_x in evenly_spaced_positions(body.west + 0.9, body.east - drum_cut_length, 9.0)]
    parts.add_columns(model, front_column_points, 0, lower_top, 0.9, material="concrete_painted_white", exclusion_rectangles=exclusions)

    drum_top = lower_top + 1.2
    model.add_cylinder("Glazing", "glass_clear", drum_center_x, drum_center_y, drum_radius, 0.3, drum_top, segment_count=40)
    model.add_cylinder("Entrance", "stone_dark", drum_center_x, drum_center_y, drum_radius + 0.05, 0, 0.3, segment_count=40)
    for mullion_index in range(24):
        mullion_angle = 2 * math.pi * mullion_index / 24
        model.add_cylinder("Facade", "stainless", drum_center_x + (drum_radius + 0.05) * math.cos(mullion_angle),
                           drum_center_y + (drum_radius + 0.05) * math.sin(mullion_angle), 0.06, 0.3, drum_top, segment_count=6)
    for elevation in elevations[1:lower_floor_count + 1]:
        model.add_arc_wall("Facade", "stainless", drum_center_x, drum_center_y, drum_radius - 0.02, drum_radius + 0.1, 0, 2 * math.pi,
                           elevation - 0.35, elevation + 0.05, segment_count=40)
    canopy_elevation = lower_top + 4.6
    model.add_cylinder("Roof", "panel_white", drum_center_x, drum_center_y, drum_radius + 2.4, canopy_elevation, canopy_elevation + 0.3, segment_count=48)
    for column_index in range(6):
        column_angle = 2 * math.pi * column_index / 6 + 0.3
        model.add_cylinder("Roof", "stainless", drum_center_x + (drum_radius - 1.4) * math.cos(column_angle),
                           drum_center_y + (drum_radius - 1.4) * math.sin(column_angle), 0.15, lower_top, canopy_elevation, segment_count=10)

    body_frames = rectangle_frames(body)
    wall_storeys = parts.storeys_between(elevations, 2, lower_floor_count)
    for side_name, frame in body_frames.items():
        wall_start, wall_end = 0.0, frame.length_meters
        if side_name == "front":
            wall_end = frame.length_meters - drum_cut_length
        elif side_name == "right":
            wall_start = drum_cut_length
        if side_name == "back":
            parts.add_solid_wall(model, frame, wall_start, wall_end, 0, lower_top, "tile_grey", joint_spacing_meters=3.0, joint_elevations=elevations[1:lower_floor_count])
            continue
        for storey_index in (0, 1):
            parts.add_shopfront(model, frame, wall_start, wall_end, elevations[storey_index], elevations[storey_index + 1], bay_width_meters=9.0,
                                pier_material="panel_white", frame_material="dark_metal", sign_band_height_meters=0.9, sign_materials=SIGN_MATERIALS,
                                random_generator=random_generator)
        if wall_storeys:
            parts.add_solid_wall(model, frame, wall_start, wall_end, elevations[2], lower_top + 1.2, "panel_white", joint_spacing_meters=1.5,
                                 joint_elevations=elevations[3:lower_floor_count + 1])
            parts.add_slit_windows(model, frame, evenly_spaced_positions(wall_start + 4.5, wall_end - 4.5, 9.0), wall_storeys, window_width_meters=1.0,
                                   sill_height_meters=0.4, head_height_meters=4.2, glass_material="glass_office")
    front_frame = body_frames["front"]
    front_wall_end = front_frame.length_meters - drum_cut_length
    if wall_storeys and front_wall_end > 30:
        parts.add_wall_sign(model, front_frame, front_wall_end * 0.55, front_wall_end * 0.55 + min(14.0, front_wall_end * 0.3),
                            elevations[2] + 1.5, lower_top - 1.0, "screen_display", depth_meters=0.3)
        parts.add_wall_sign(model, front_frame, 3.0, 3.0 + min(10.0, front_wall_end * 0.2), lower_top - 3.6, lower_top - 1.0, "sign_red", depth_meters=0.25)

    deck_elevation = elevations[1]
    deck = Rectangle(footprint.west, footprint.south, body.east - drum_cut_length + 2.0, body.south)
    stair_run = round(deck_elevation / 0.165) * 0.3
    stair_west = deck.west + max(6.0, rectangle_width(deck) * 0.18)
    stair_opening = Rectangle(stair_west, deck.south, stair_west + stair_run, deck.south + 2.4)
    for slab_rectangle in rectangle_minus_openings(deck, [stair_opening]):
        model.add_rectangle_box("Structure", "concrete", slab_rectangle, deck_elevation - 0.5, deck_elevation)
        model.add_rectangle_box("Balconies", "paving", slab_rectangle, deck_elevation, deck_elevation + 0.04)
    parts.add_straight_stair(model, Frame(stair_west, deck.south + 0.1, 1, 0, 0, 1, stair_run), 0, stair_run, 0, 2.2, 0, deck_elevation,
                             material="concrete", balustrade_material="steel_painted_white")
    deck_frames = rectangle_frames(deck)
    parts.add_balustrade(model, deck_frames["front"], 0, rectangle_width(deck), -0.05, deck_elevation, "glass", "glass_clear")
    parts.add_balustrade(model, deck_frames["left"], 0, deck_depth, -0.05, deck_elevation, "glass", "glass_clear")
    inner_edge_frame = Frame(stair_west, deck.south + 2.4, 1, 0, 0, -1, stair_run)
    parts.add_balustrade(model, inner_edge_frame, 0, stair_run, 0.07, deck_elevation, "glass", "glass_clear")
    for column_x in evenly_spaced_positions(deck.west + 1.0, deck.east - 1.0, 9.0):
        model.add_cylinder("Structure", "concrete_painted_white", column_x, deck.south + 3.2, 0.35, 0, deck_elevation - 0.5, segment_count=14)
        model.add_cylinder("Entrance", "stainless", column_x, deck.south + 2.9, 0.09, deck_elevation, deck_elevation + 3.5, segment_count=8)
    model.add_box("Entrance", "steel_painted_white", deck.west, deck.south + 2.6, deck_elevation + 3.5, deck.east, body.south, deck_elevation + 3.62)
    model.add_box("Glazing", "glass_frosted", deck.west + 0.2, deck.south + 2.8, deck_elevation + 3.62, deck.east - 0.2, body.south - 0.1, deck_elevation + 3.65)

    terrace = Rectangle(body.west, body.south, body.east - drum_cut_length, upper.south)
    model.add_rectangle_box("Roof", "wood", terrace, lower_top, lower_top + 0.04)
    parts.add_balustrade(model, front_frame, 0, front_wall_end, -0.3, lower_top + 1.2, "glass", "glass_clear", height_meters=0.5)
    planter_west = terrace.west + 2.0
    while planter_west + 6.0 < terrace.east:
        planter = Rectangle(planter_west, terrace.south + 1.2, planter_west + random_generator.uniform(4.0, 7.0), terrace.south + 3.4)
        parts.add_planter(model, planter, lower_top + 0.04, 0.6)
        parts.add_tree(model, (planter.west + planter.east) / 2, (planter.south + planter.north) / 2, lower_top + 0.54, 4.2, 1.4, component="Roof")
        planter_west = planter.east + random_generator.uniform(3.0, 5.0)

    parts.add_outline_curtain_wall(model, upper_outline, parts.storeys_between(elevations, lower_floor_count), module_meters=1.5,
                                   glass_material="glass_office", spandrel_material="spandrel_glass", spandrel_height_meters=1.0)
    observation_height = 4.2
    parts.add_outline_curtain_wall(model, upper_outline, [(roof_elevation, roof_elevation + observation_height)], module_meters=1.5,
                                   glass_material="glass_clear", spandrel_material="spandrel_glass", spandrel_height_meters=0.5)
    model.add_polygon_slab("Roof", "paving", upper_outline, roof_elevation, roof_elevation + 0.05)
    roof_planter = Rectangle(upper.west + 4.0, upper.south + 3.0, upper.east - 4.0, upper.south + 5.5)
    parts.add_planter(model, roof_planter, roof_elevation + 0.05, 0.7)
    for tree_x in evenly_spaced_positions(roof_planter.west + 2.0, roof_planter.east - 2.0, 8.0):
        parts.add_tree(model, tree_x, roof_planter.south + 1.25, roof_elevation + 0.55, 3.6, 1.3, component="Roof")

    elevator_count, stair_count, escalator_count, core_area = department_store.circulation_counts(elevations, bank_rectangles, core_plans, front_stair_rectangles)
    floor_areas = [rectangle_area(body)] * lower_floor_count + [rectangle_area(upper)] * (floor_count - lower_floor_count)
    set_metrics(model, rectangle_area(footprint), floor_areas, roof_elevation + observation_height, elevator_count, stair_count + 1,
                escalator_count + 2 * lower_floor_count, core_area_per_floor_square_meters=core_area + rectangle_area(drum_bank))
    model.notes.append(f"Shops on floors 1-{lower_floor_count} with the pedestrian deck at the second floor; offices or hotel above; roof observation deck.")
    return model


def build_rooftop_park_mall(width_meters, depth_meters, floor_count, random_generator):
    """Long low mall with open galleries to the street and a public park on the roof under a row of steel arches."""
    model = BuildingModel("retail_rooftop_park_mall", "Linear mall with rooftop park")
    elevations = parts.floor_elevations(floor_count, 5.0, 4.5)
    roof_elevation = elevations[-1]
    footprint = centered_rectangle(width_meters, depth_meters)
    gallery_depth = 4.0
    shop_zone = Rectangle(footprint.west, footprint.south + gallery_depth, footprint.east, footprint.north)
    core_count = max(2, int(round(width_meters / 70.0)))
    core_length = parts.STAIR_CELL_WIDTH_METERS + 2 * parts.ELEVATOR_SHAFT_WIDTH_METERS + 3.4
    core_plans = []
    for core_index in range(core_count):
        core_center_x = footprint.west + width_meters * (core_index + 0.5) / core_count
        core_plans.append(parts.plan_strip_core(Rectangle(core_center_x - core_length / 2, footprint.north - 7.0, core_center_x + core_length / 2, footprint.north),
                                                2, 1, lobby_side="front"))
    bank_count = max(1, int(round(width_meters / 110.0)))
    bank_rectangles = []
    for bank_index in range(bank_count):
        bank_center_x = footprint.west + width_meters * (bank_index + 0.5) / bank_count + 12.0
        bank_rectangles.append(parts.escalator_bank_rectangle(bank_center_x, footprint.south + gallery_depth / 2, 5.0, runs_along_x=True))
    stair_run = round(5.0 / 0.165) * 0.3
    stair_openings = [Rectangle(footprint.west + 3.0, footprint.south + 0.2, footprint.west + 3.0 + stair_run, footprint.south + 2.2),
                      Rectangle(footprint.east - 3.0 - stair_run, footprint.south + 0.2, footprint.east - 3.0, footprint.south + 2.2)]
    gallery_openings = bank_rectangles + stair_openings
    core_openings = [opening for core_plan in core_plans for opening in core_plan.openings]
    parts.add_floor_slabs(model, footprint, elevations, core_openings + gallery_openings, slab_thickness_meters=0.3, roof_openings=gallery_openings)
    for core_plan in core_plans:
        parts.add_core(model, core_plan, elevations, penthouse_height_meters=3.6, penthouse_material="concrete")
    for bank_rectangle in bank_rectangles:
        parts.add_escalator_bank(model, bank_rectangle, elevations)
    for stair_index, stair_opening in enumerate(stair_openings):
        for storey_index, (storey_bottom, storey_top) in enumerate(parts.storeys_between(elevations)):
            storey_run = round((storey_top - storey_bottom) / 0.165) * 0.3
            rises_eastward = (storey_index + stair_index) % 2 == 0
            origin_x = stair_opening.west if rises_eastward else stair_opening.east
            stair_frame = Frame(origin_x, stair_opening.south, 1 if rises_eastward else -1, 0, 0, 1, storey_run)
            parts.add_straight_stair(model, stair_frame, 0, storey_run, 0, 2.0, storey_bottom, storey_top, material="concrete",
                                     balustrade_material="steel_painted_white")

    passage_half_width = 4.5
    frames = rectangle_frames(shop_zone)
    front_frame = frames["front"]
    shop_unit_count = 0
    for storey_index, (storey_bottom, storey_top) in enumerate(parts.storeys_between(elevations)):
        segments = [(0, width_meters)] if storey_index > 0 else [(0, width_meters / 2 - passage_half_width), (width_meters / 2 + passage_half_width, width_meters)]
        for segment_start, segment_end in segments:
            parts.add_shopfront(model, front_frame, segment_start, segment_end, storey_bottom, storey_top - 0.3, bay_width_meters=8.0, pier_material="concrete",
                                frame_material="dark_metal", sign_band_height_meters=0.8, sign_materials=SIGN_MATERIALS, random_generator=random_generator)
            shop_unit_count += max(1, int(round((segment_end - segment_start) / 8.0)))
        if storey_index > 0:
            parts.add_balustrade(model, rectangle_frames(footprint)["front"], 0, width_meters, -0.05, storey_bottom, "glass", "glass_clear")
        for side_name in ("left", "right"):
            parts.add_punched_wall(model, frames[side_name], 0, frames[side_name].length_meters, [(storey_bottom, storey_top)], bay_width_meters=6.0,
                                   window_width_ratio=0.4, sill_height_meters=1.0, head_height_meters=3.2, wall_material="concrete", wall_thickness_meters=0.25)
    for side_x in (footprint.west, footprint.east - 0.25):
        model.add_box("Facade", "concrete", side_x, footprint.south, 0, side_x + 0.25, shop_zone.south, roof_elevation)
    for wall_x in (-passage_half_width - 0.25, passage_half_width):
        model.add_box("Facade", "concrete", wall_x, shop_zone.south, 0, wall_x + 0.25, footprint.north, elevations[1] - 0.3)
    back_frame = frames["back"]
    for segment_start, segment_end in ((0, width_meters / 2 - passage_half_width), (width_meters / 2 + passage_half_width, width_meters)):
        parts.add_solid_wall(model, back_frame, segment_start, segment_end, 0, elevations[1], "tile_grey", joint_spacing_meters=3.0)
    parts.add_solid_wall(model, back_frame, 0, width_meters, elevations[1], roof_elevation, "tile_grey", joint_spacing_meters=3.0, joint_elevations=elevations[2:-1])
    parts.add_slit_windows(model, back_frame, evenly_spaced_positions(4.0, width_meters - 4.0, 8.0), parts.storeys_between(elevations, 1),
                           window_width_meters=1.2, sill_height_meters=1.0, head_height_meters=3.0)
    column_points = [(position_x, footprint.south + 0.4) for position_x in evenly_spaced_positions(footprint.west + 0.4, footprint.east - 0.4, 8.0)]
    parts.add_columns(model, column_points, 0, roof_elevation, 0.5, material="steel_painted_white", is_round=True, exclusion_rectangles=gallery_openings)

    park = inset_rectangle(footprint, 0.6)
    parts.add_parapet(model, footprint, roof_elevation, 0.5, material="concrete")
    parts.add_balustrade(model, rectangle_frames(footprint)["front"], 0, width_meters, -0.35, roof_elevation + 0.5, "glass", "glass_clear", height_meters=0.7)
    for path_rectangle in rectangle_minus_openings(park, gallery_openings):
        model.add_rectangle_box("Roof", "paving", path_rectangle, roof_elevation, roof_elevation + 0.05)
    lawn_south = footprint.south + gallery_depth + 2.0
    lawn_north = footprint.north - 8.5
    plot_west = park.west + 2.0
    plot_kinds = ("lawn", "lawn", "court", "lawn", "sand", "pavilion")
    plot_index = 0
    while plot_west + 10.0 < park.east and lawn_north - lawn_south > 4.0:
        plot_length = min(random_generator.uniform(14.0, 24.0), park.east - 2.0 - plot_west)
        plot = Rectangle(plot_west, lawn_south, plot_west + plot_length, lawn_north)
        plot_kind = plot_kinds[plot_index % len(plot_kinds)]
        if plot_kind == "lawn":
            model.add_rectangle_box("Roof", "planting", plot, roof_elevation + 0.05, roof_elevation + 0.18)
            for tree_x in evenly_spaced_positions(plot.west + 2.5, plot.east - 2.5, 7.0):
                parts.add_tree(model, tree_x, plot.north - 1.8, roof_elevation + 0.15, random_generator.uniform(3.4, 4.6), 1.4, component="Roof")
        elif plot_kind == "court":
            model.add_rectangle_box("Roof", "mortar_green", plot, roof_elevation + 0.05, roof_elevation + 0.08)
            for fence_frame in rectangle_frames(plot).values():
                parts.add_balustrade(model, fence_frame, 0, fence_frame.length_meters, 0.0, roof_elevation + 0.08, "bars", "steel_painted_green", height_meters=2.4)
        elif plot_kind == "sand":
            model.add_rectangle_box("Roof", "mortar_ochre", plot, roof_elevation + 0.05, roof_elevation + 0.12)
        else:
            pavilion = Rectangle(plot.west + 2.0, plot.south + 1.0, plot.east - 2.0, plot.north - 1.0)
            for pavilion_frame in rectangle_frames(pavilion).values():
                parts.add_curtain_wall(model, pavilion_frame, 0, pavilion_frame.length_meters, [(roof_elevation + 0.05, roof_elevation + 3.4)], module_meters=1.5,
                                       glass_material="glass_clear", spandrel_material="wood", frame_material="dark_metal", spandrel_height_meters=0.4)
            model.add_box("Roof", "wood", pavilion.west - 1.0, pavilion.south - 1.0, roof_elevation + 3.4, pavilion.east + 1.0, pavilion.north + 1.0, roof_elevation + 3.6)
        plot_west += plot_length + 3.0
        plot_index += 1

    arch_rise = 6.0
    arch_segment_count = 10
    arch_south = footprint.south + 0.4
    arch_north = footprint.north - 0.4
    arch_points = [(arch_south + (arch_north - arch_south) * segment_index / arch_segment_count,
                    roof_elevation + 0.5 + arch_rise * math.sin(math.pi * segment_index / arch_segment_count)) for segment_index in range(arch_segment_count + 1)]
    for arch_x in evenly_spaced_positions(footprint.west + 1.0, footprint.east - 1.0, 8.0):
        for (start_y, start_elevation), (end_y, end_elevation) in zip(arch_points[:-1], arch_points[1:]):
            model.add_inclined_slab("Roof", "steel_painted_white", (arch_x, start_y, start_elevation + 0.3), (arch_x, end_y, end_elevation + 0.3), 0.28, 0.3)
    for arch_y, arch_elevation in arch_points[2:-2:2]:
        model.add_box("Roof", "steel_painted_white", footprint.west + 1.0, arch_y - 0.06, arch_elevation + 0.3, footprint.east - 1.0, arch_y + 0.06, arch_elevation + 0.42)

    core_area = sum(rectangle_area(core_plan.rectangle) for core_plan in core_plans) + sum(rectangle_area(rectangle) for rectangle in gallery_openings)
    set_metrics(model, rectangle_area(footprint), [rectangle_area(footprint)] * floor_count, roof_elevation + arch_rise + 0.8,
                sum(len(core_plan.elevators) for core_plan in core_plans), len(core_plans) + len(stair_openings), 2 * bank_count * floor_count,
                core_area_per_floor_square_meters=core_area, shop_unit_count=shop_unit_count)
    model.notes.append("width_meters is the length along the street. A road passage crosses the ground floor in the middle. The roof is a public park.")
    return model


def build_flagship_boutique(width_meters, depth_meters, floor_count, random_generator):
    """Small flagship shop on a corner lot: clear glass skin on two sides behind a white diamond lattice, floating floors, glass roof pavilion."""
    model = BuildingModel("retail_flagship_boutique", "Flagship boutique with lattice glass facade")
    elevations = parts.floor_elevations(floor_count, 5.0, 4.2)
    roof_elevation = elevations[-1]
    footprint = centered_rectangle(width_meters, depth_meters)
    core_depth = 6.2
    elevator_count = 2 if width_meters > 16 else 1
    core_plan = parts.plan_strip_core(Rectangle(footprint.west, footprint.north - core_depth, footprint.east, footprint.north), elevator_count, 1, lobby_side="front")
    stair_strip_south = footprint.south + 2.2
    longest_run = round(5.0 / 0.17) * 0.28
    has_feature_stair = depth_meters - core_depth - 2.2 - longest_run > 1.5 and width_meters >= 10
    openings = list(core_plan.openings)
    feature_opening = Rectangle(footprint.west + 0.7, stair_strip_south, footprint.west + 2.5, stair_strip_south + longest_run + 0.3)
    if has_feature_stair:
        openings.append(feature_opening)
    floor_plate = Rectangle(footprint.west, footprint.south + 0.6, footprint.east - 0.6, footprint.north)
    parts.add_floor_slabs(model, floor_plate, elevations, openings, slab_thickness_meters=0.28, material="concrete_painted_white")
    model.add_rectangle_box("Entrance", "stone_dark", footprint, -0.1, 0.02)
    parts.add_core(model, core_plan, elevations, penthouse_height_meters=3.4, penthouse_material="panel_dark")
    if has_feature_stair:
        for storey_index, (storey_bottom, storey_top) in enumerate(parts.storeys_between(elevations)[:-1]):
            storey_run = round((storey_top - storey_bottom) / 0.17) * 0.28
            rises_northward = storey_index % 2 == 0
            origin_y = feature_opening.south if rises_northward else feature_opening.south + storey_run
            stair_frame = Frame(footprint.west + 0.8, origin_y, 0, 1 if rises_northward else -1, 1, 0, storey_run)
            parts.add_straight_stair(model, stair_frame, 0, storey_run, 0, 1.6, storey_bottom, storey_top, material="stone_light",
                                     balustrade_material="glass_clear")
    column_points = [(position_x, position_y) for position_x in (footprint.west + width_meters * 0.38, footprint.east - 1.6)
                     for position_y in evenly_spaced_positions(footprint.south + 1.6, footprint.north - core_depth - 1.5, 7.0)]
    parts.add_columns(model, column_points, 0, roof_elevation, 0.45, material="concrete_painted_white", is_round=True, exclusion_rectangles=openings)

    frames = rectangle_frames(footprint)
    skin_top = roof_elevation + 1.1
    for side_name in ("front", "right"):
        frame = frames[side_name]
        model.add_frame_box("Glazing", "glass_clear", frame, 0.1, frame.length_meters - 0.1, -0.06, -0.03, 0.4, skin_top)
        model.add_frame_box("Facade", "stone_dark", frame, 0, frame.length_meters, -0.2, 0.05, 0, 0.4)
        add_diagonal_lattice(model, frame, 0.1, frame.length_meters - 0.1, 0.4, skin_top, 3.0, 4.2, "panel_white", bar_size_meters=0.18,
                             bar_depth_meters=0.34, outward_position=0.17)
        model.add_frame_box("Facade", "panel_white", frame, 0, frame.length_meters, 0, 0.34, skin_top, skin_top + 0.22)
        for edge_position in (0.0, frame.length_meters):
            model.add_frame_box("Facade", "panel_white", frame, edge_position - 0.12, edge_position + 0.12, 0, 0.34, 0.4, skin_top)
    for side_name in ("left", "back"):
        frame = frames[side_name]
        parts.add_solid_wall(model, frame, 0, frame.length_meters, 0, skin_top, "panel_dark", joint_spacing_meters=1.2, joint_elevations=elevations[1:-1])

    front_frame = frames["front"]
    portal_center = width_meters * 0.5
    portal_half_width = min(2.4, width_meters * 0.2)
    for portal_position in (portal_center - portal_half_width, portal_center + portal_half_width):
        model.add_frame_box("Entrance", "stone_dark", front_frame, portal_position - 0.2, portal_position + 0.2, -0.3, 0.6, 0, 4.2)
    model.add_frame_box("Entrance", "stone_dark", front_frame, portal_center - portal_half_width - 0.2, portal_center + portal_half_width + 0.2, -0.3, 0.6, 3.9, 4.3)
    parts.add_entrance(model, front_frame, portal_center, 2 * portal_half_width - 0.5, 0, 3.4)
    model.add_frame_box("Signage", "sign_white", front_frame, portal_center - 1.2, portal_center + 1.2, 0.6, 0.66, 3.98, 4.22)

    parts.add_roof_finish(model, floor_plate, roof_elevation)
    pavilion_depth = min(8.0, (depth_meters - core_depth) * 0.6)
    pavilion_height = 3.6
    pavilion_points = []
    for position_x in (footprint.west + 0.8, footprint.east - 1.4):
        pavilion_points += [
            (position_x, footprint.south + 1.2, roof_elevation), (position_x, footprint.south + 1.2 + pavilion_depth, roof_elevation),
            (position_x, footprint.south + 1.2 + pavilion_depth, roof_elevation + pavilion_height), (position_x, footprint.south + 1.2, roof_elevation + 1.0),
        ]
    model.add_convex_polyhedron("Glazing", "glass_clear", pavilion_points,
                                [(0, 1, 2, 3), (4, 5, 6, 7), (0, 4, 7, 3), (1, 5, 6, 2), (3, 7, 6, 2), (0, 4, 5, 1)])
    for rib_x in evenly_spaced_positions(footprint.west + 0.8, footprint.east - 1.4, 2.4):
        model.add_inclined_slab("Roof", "panel_white", (rib_x, footprint.south + 1.2, roof_elevation + 1.1),
                                (rib_x, footprint.south + 1.2 + pavilion_depth, roof_elevation + pavilion_height + 0.1), 0.1, 0.14)
    unit_rectangle = Rectangle(footprint.west + 1.0, footprint.south + 2.5 + pavilion_depth, footprint.east - 1.5, footprint.north - core_depth - 0.8)
    if rectangle_depth(unit_rectangle) > 1.5:
        parts.add_rooftop_units(model, unit_rectangle, roof_elevation, random_generator, fill_ratio=0.7)

    set_metrics(model, rectangle_area(footprint), [rectangle_area(floor_plate)] * floor_count, roof_elevation + pavilion_height,
                len(core_plan.elevators), len(core_plan.stair_rectangles) + (1 if has_feature_stair else 0),
                core_area_per_floor_square_meters=width_meters * core_depth, shop_unit_count=1)
    if not has_feature_stair:
        model.notes.append("Too small for the open feature stair along the side wall at this size; circulation is in the back core only.")
    return model
