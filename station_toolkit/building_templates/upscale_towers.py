"""More articulated office and residential templates, after the vocabulary of recent large Japanese redevelopments:
tapering rounded super-tall towers on planted podiums, stone podiums at the old 31 m line with setback glass towers,
towers wrapped in flowing balcony bands, low terraced courtyard residences with deep eaves and timber screens."""

import math

from station_toolkit.building_templates import parts
from station_toolkit.building_templates.geometry import (
    BuildingModel, Frame, Rectangle, centered_rectangle, evenly_spaced_positions, inset_rectangle, outline_frames,
    points_along_outline, rectangle_area, rectangle_center, rectangle_depth, rectangle_frames, rectangle_width,
    rounded_rectangle_outline, scaled_outline,
)
from station_toolkit.building_templates.metrics import set_metrics
from station_toolkit.building_templates.office import elevator_count_for

import shapely.geometry


def outline_area(outline):
    return shapely.geometry.Polygon(outline).area


def center_core_rectangle(available_width_meters, available_depth_meters, elevator_count, margin_meters):
    """Central core sized for the elevators, leaving at least the margin of floor depth around it."""
    long_side = max(available_width_meters, available_depth_meters)
    short_side = min(available_width_meters, available_depth_meters)
    required_length = 2 * (parts.STAIR_CELL_WIDTH_METERS + 0.1) + math.ceil(elevator_count / 2) * parts.ELEVATOR_SHAFT_WIDTH_METERS + 1.2
    core_length = max(9.0, min(long_side - 2 * margin_meters, max(long_side * 0.42, required_length)))
    core_across = max(8.0, min(short_side - 2 * margin_meters, max(9.0, min(13.0, short_side * 0.32))))
    if available_width_meters >= available_depth_meters:
        return centered_rectangle(core_length, core_across)
    return centered_rectangle(core_across, core_length)


def supertall_profile_factor(height_fraction):
    """Plan size along the height: slightly drawn in at the base, widest at 30 %, tapering to the top."""
    if height_fraction < 0.3:
        return 1.0 - 0.05 * (1.0 - height_fraction / 0.3) ** 2
    return 1.0 - 0.2 * ((height_fraction - 0.3) / 0.7) ** 2


def build_mixed_use_supertall(width_meters, depth_meters, floor_count, random_generator):
    """Mixed-use super-tall: planted retail podium, rounded tower that swells and tapers, sky lobby, darker top zone, glass crown."""
    model = BuildingModel("office_mixed_use_supertall", "Mixed-use super-tall tower")
    podium_floor_count = 3
    elevations = parts.floor_elevations(floor_count, 7.5, 4.3)
    roof_elevation = elevations[-1]
    podium_rectangle = centered_rectangle(width_meters, depth_meters)
    podium_outline = rounded_rectangle_outline(podium_rectangle, 0.12 * min(width_meters, depth_meters), 4)
    tower_width = 0.76 * width_meters
    tower_depth = 0.76 * depth_meters

    def tower_outline(level_index):
        profile_factor = supertall_profile_factor(level_index / floor_count)
        return rounded_rectangle_outline(centered_rectangle(tower_width * profile_factor, tower_depth * profile_factor),
                                         0.26 * min(tower_width, tower_depth) * profile_factor, 6)

    def level_outline(level_index):
        return podium_outline if level_index <= podium_floor_count else tower_outline(level_index)

    gross_floor_area = sum(outline_area(level_outline(level_index + 1)) for level_index in range(floor_count))
    elevator_count = elevator_count_for(gross_floor_area, 6, 24)
    core_rectangle = center_core_rectangle(tower_width * 0.84, tower_depth * 0.84, elevator_count, 6.0)
    core_plan = parts.plan_center_core(core_rectangle, elevator_count)

    for level_index, elevation in enumerate(elevations):
        level_openings = core_plan.openings if 0 < level_index < floor_count else []
        model.add_polygon_slab("Structure", "concrete", level_outline(level_index), elevation - 0.3, elevation, level_openings)
    parts.add_core(model, core_plan, elevations, penthouse_height_meters=5.0)
    column_points = points_along_outline(tower_outline(floor_count), 8.0, 1.3)
    parts.add_columns(model, column_points, 0, roof_elevation, 1.0, is_round=True)

    sky_lobby_index = max(podium_floor_count + 2, int(floor_count * 0.72))
    for storey_index in range(floor_count):
        storey = [(elevations[storey_index], elevations[storey_index + 1])]
        if storey_index == 0:
            parts.add_outline_curtain_wall(model, podium_outline, storey, module_meters=3.0, glass_material="glass_clear",
                                           spandrel_material="stone_dark", frame_material="panel_bronze", spandrel_height_meters=0.9)
        elif storey_index < podium_floor_count:
            parts.add_outline_curtain_wall(model, podium_outline, storey, module_meters=1.5, fin_depth_meters=0.15, glass_material="glass_clear",
                                           spandrel_material="panel_bronze", frame_material="panel_bronze", spandrel_height_meters=0.8)
        elif storey_index == sky_lobby_index:
            parts.add_outline_curtain_wall(model, tower_outline(storey_index), storey, module_meters=2.4, glass_material="glass_clear",
                                           spandrel_material="panel_bronze", frame_material="panel_bronze", spandrel_height_meters=0.5)
        elif storey_index > sky_lobby_index:
            parts.add_outline_curtain_wall(model, tower_outline(storey_index), storey, module_meters=1.2, fin_depth_meters=0.12,
                                           glass_material="glass_dark", spandrel_material="spandrel_glass", spandrel_height_meters=0.8)
        else:
            parts.add_outline_curtain_wall(model, tower_outline(storey_index), storey, module_meters=1.6, fin_depth_meters=0.3)
    for band_index in (sky_lobby_index, sky_lobby_index + 1):
        parts.add_outline_band(model, "Facade", "panel_bronze", tower_outline(band_index), 0, 0.5, elevations[band_index] - 0.25, elevations[band_index] + 0.2)

    terrace_elevation = elevations[podium_floor_count]
    parts.add_outline_band(model, "Facade", "stone_light", podium_outline, -0.3, 0.25, terrace_elevation - 0.3, terrace_elevation + 0.35)
    parts.add_outline_balustrade(model, podium_outline, terrace_elevation + 0.35, outward_position=-0.05)
    model.add_polygon_slab("Roof", "paving", podium_outline, terrace_elevation, terrace_elevation + 0.05)
    terrace_tower_outline = tower_outline(podium_floor_count + 1)
    tower_half_width = max(point[0] for point in terrace_tower_outline)
    tower_half_depth = max(point[1] for point in terrace_tower_outline)
    front_strip_depth = depth_meters / 2 - tower_half_depth
    side_strip_width = width_meters / 2 - tower_half_width
    if front_strip_depth > 3.5:
        for side_sign in (-1, 1):
            planter_south = side_sign * (tower_half_depth + 1.2) if side_sign > 0 else -depth_meters / 2 + 1.6
            planter = Rectangle(-width_meters * 0.3, planter_south, width_meters * 0.3, planter_south + front_strip_depth - 2.8)
            parts.add_planter(model, planter, terrace_elevation + 0.05, 0.7)
            for tree_x in evenly_spaced_positions(planter.west + 2.0, planter.east - 2.0, 7.0):
                parts.add_tree(model, tree_x, (planter.south + planter.north) / 2, terrace_elevation + 0.55, 4.5, 1.5, component="Roof")
    if side_strip_width > 3.5:
        for side_sign in (-1, 1):
            planter_west = tower_half_width + 1.2 if side_sign > 0 else -width_meters / 2 + 1.6
            parts.add_planter(model, Rectangle(planter_west, -depth_meters * 0.25, planter_west + side_strip_width - 2.8, depth_meters * 0.25),
                              terrace_elevation + 0.05, 0.9)

    crown_height = 8.0
    crown_outline = tower_outline(floor_count)
    parts.add_outline_curtain_wall(model, crown_outline, [(roof_elevation, roof_elevation + crown_height)], module_meters=1.6, fin_depth_meters=0.3,
                                   glass_material="glass_office", spandrel_material="louver", spandrel_height_meters=0.7)
    parts.add_outline_band(model, "Roof", "aluminium", crown_outline, -0.3, 0.1, roof_elevation + crown_height, roof_elevation + crown_height + 0.2)
    model.add_polygon_slab("Roof", "roof_membrane", crown_outline, roof_elevation, roof_elevation + 0.04)

    corner_radius = 0.12 * min(width_meters, depth_meters)
    front_frame = Frame(podium_rectangle.west + corner_radius, podium_rectangle.south, 1, 0, 0, -1, width_meters - 2 * corner_radius)
    parts.add_entrance(model, front_frame, front_frame.length_meters / 2, 8.0, 0, 3.4)
    parts.add_canopy(model, front_frame, front_frame.length_meters / 2 - 8.0, front_frame.length_meters / 2 + 8.0, 4.6, 4.5,
                     material="panel_bronze", glass_top=True, has_posts=True)
    core_center_x, core_center_y = rectangle_center(core_rectangle)
    heliport_radius = min(rectangle_width(core_rectangle), rectangle_depth(core_rectangle)) / 2 - 0.4
    if heliport_radius >= 3.5:
        parts.add_heliport(model, core_center_x, core_center_y, roof_elevation + 5.16, heliport_radius)

    floor_areas = [outline_area(level_outline(level_index + 1)) for level_index in range(floor_count)]
    set_metrics(model, outline_area(podium_outline), floor_areas, roof_elevation + crown_height, len(core_plan.elevators),
                len(core_plan.stair_rectangles), core_area_per_floor_square_meters=rectangle_area(core_rectangle))
    model.notes.append("Zones from the ground: retail podium (3 floors) with roof terrace, offices, sky lobby, upper zone for hotel or residences.")
    return model


def build_setback_terrace_tower(width_meters, depth_meters, floor_count, random_generator):
    """Stone podium up to about 31 m, glass tower set back behind a roof garden, a second setback and a glass lantern on top."""
    model = BuildingModel("office_setback_terrace_tower", "Office tower on a stone podium with terraces")
    podium_floor_count = min(7, max(4, floor_count // 5))
    crown_floor_count = max(3, floor_count // 8)
    crown_start_index = floor_count - crown_floor_count
    elevations = parts.floor_elevations(floor_count, 6.5, 4.2)
    roof_elevation = elevations[-1]
    podium = centered_rectangle(width_meters, depth_meters)
    side_inset = max(6.0, min(12.0, 0.12 * width_meters))
    front_inset = max(5.0, min(9.0, 0.14 * depth_meters))
    tower = Rectangle(podium.west + side_inset, podium.south + front_inset, podium.east - side_inset, podium.north - 4.0)
    crown = inset_rectangle(tower, 3.0)
    podium_outline = rounded_rectangle_outline(podium, 0.0)
    tower_outline = rounded_rectangle_outline(tower, 4.0, 1)
    crown_outline = rounded_rectangle_outline(crown, 3.0, 1)

    def level_outline(level_index):
        if level_index <= podium_floor_count:
            return podium_outline
        return tower_outline if level_index <= crown_start_index else crown_outline

    floor_areas = [outline_area(level_outline(level_index + 1)) for level_index in range(floor_count)]
    elevator_count = elevator_count_for(sum(floor_areas), 6, 22)
    tower_center_x, tower_center_y = rectangle_center(tower)
    centered_core = center_core_rectangle(rectangle_width(crown), rectangle_depth(crown), elevator_count, 7.5)
    core_rectangle = Rectangle(centered_core.west + tower_center_x, centered_core.south + tower_center_y,
                               centered_core.east + tower_center_x, centered_core.north + tower_center_y)
    core_plan = parts.plan_center_core(core_rectangle, elevator_count)

    for level_index, elevation in enumerate(elevations):
        level_openings = core_plan.openings if 0 < level_index < floor_count else []
        model.add_polygon_slab("Structure", "concrete", level_outline(level_index), elevation - 0.3, elevation, level_openings)
    parts.add_core(model, core_plan, elevations, penthouse_height_meters=4.8, penthouse_material="stone_light")
    parts.add_columns(model, points_along_outline(crown_outline, 7.2, 1.0), 0, roof_elevation, 0.95)
    parts.add_columns(model, parts.perimeter_column_points(podium, 7.2, 0.9), 0, elevations[podium_floor_count], 0.9)

    podium_top = elevations[podium_floor_count]
    for side_name, frame in rectangle_frames(podium).items():
        parts.add_shopfront(model, frame, 0, frame.length_meters, 0, elevations[1], bay_width_meters=7.2, pier_material="stone_light",
                            frame_material="panel_bronze", canopy_depth_meters=2.0 if side_name == "front" else 0.0, canopy_material="panel_bronze")
        parts.add_punched_wall(model, frame, 0, frame.length_meters, parts.storeys_between(elevations, 1, podium_floor_count), bay_width_meters=3.6,
                               window_width_ratio=0.72, sill_height_meters=0.5, head_height_meters=3.5, wall_material="stone_light",
                               reveal_depth_meters=0.35, wall_thickness_meters=0.5)
        for pier_position in evenly_spaced_positions(0.4, frame.length_meters - 0.4, 7.2):
            model.add_frame_box("Facade", "stone_light", frame, pier_position - 0.4, pier_position + 0.4, 0, 0.22, elevations[1], podium_top)
        model.add_frame_box("Facade", "stone_light", frame, -0.5, frame.length_meters + 0.5, 0, 0.55, podium_top - 0.2, podium_top + 0.3)
        model.add_frame_box("Facade", "stone_light", frame, -0.25, frame.length_meters + 0.25, 0, 0.28, elevations[1] - 0.3, elevations[1] + 0.1)
        parts.add_balustrade(model, frame, 0, frame.length_meters, -0.3, podium_top + 0.3, "glass", "glass_clear")

    tower_storeys = parts.storeys_between(elevations, podium_floor_count, crown_start_index)
    parts.add_outline_curtain_wall(model, tower_outline, tower_storeys, module_meters=1.8, fin_depth_meters=0.2)
    for frame in outline_frames(tower_outline):
        if frame.length_meters > 9.0:
            for pier_position in evenly_spaced_positions(0.35, frame.length_meters - 0.35, 7.2):
                model.add_frame_box("Facade", "stone_light", frame, pier_position - 0.35, pier_position + 0.35, 0, 0.5,
                                    podium_top, elevations[crown_start_index] + 0.3)
    parts.add_outline_band(model, "Facade", "stone_light", tower_outline, 0, 0.55, elevations[crown_start_index] - 0.1, elevations[crown_start_index] + 0.3)
    parts.add_outline_balustrade(model, tower_outline, elevations[crown_start_index] + 0.3, outward_position=-0.2)
    crown_storeys = parts.storeys_between(elevations, crown_start_index)
    lantern_height = 6.0
    parts.add_outline_curtain_wall(model, crown_outline, crown_storeys + [(roof_elevation, roof_elevation + lantern_height)], module_meters=1.2,
                                   fin_depth_meters=0.25, glass_material="glass_office", spandrel_material="panel_bronze",
                                   spandrel_height_meters=0.7)
    parts.add_outline_band(model, "Roof", "panel_bronze", crown_outline, -0.3, 0.15, roof_elevation + lantern_height, roof_elevation + lantern_height + 0.25)

    model.add_polygon_slab("Roof", "paving", podium_outline, podium_top, podium_top + 0.05)
    garden = Rectangle(podium.west + 3.0, podium.south + 1.5, podium.east - 3.0, tower.south - 1.5)
    if rectangle_depth(garden) > 2.5:
        planter_west = garden.west
        while planter_west + 5.0 < garden.east:
            planter_length = random_generator.uniform(5.0, 9.0)
            planter = Rectangle(planter_west, garden.south, min(planter_west + planter_length, garden.east), garden.north)
            parts.add_planter(model, planter, podium_top + 0.05, 0.7)
            parts.add_tree(model, (planter.west + planter.east) / 2, (planter.south + planter.north) / 2, podium_top + 0.55, 5.0, 1.6, component="Roof")
            planter_west += planter_length + random_generator.uniform(2.5, 4.0)
    for side_west in (podium.west + 1.5, tower.east + 1.5):
        parts.add_planter(model, Rectangle(side_west, tower.south + 3.0, side_west + side_inset - 3.0, tower.north - 3.0), podium_top + 0.05, 0.9)
    second_terrace = elevations[crown_start_index]
    parts.add_planter(model, Rectangle(tower.west + 5.0, tower.south + 0.5, tower.east - 5.0, tower.south + 1.8), second_terrace, 0.8)
    parts.add_planter(model, Rectangle(tower.west + 5.0, tower.north - 1.8, tower.east - 5.0, tower.north - 0.5), second_terrace, 0.8)

    front_frame = rectangle_frames(podium)["front"]
    parts.add_entrance(model, front_frame, front_frame.length_meters / 2, 7.2, 0, 3.4)
    model.add_polygon_slab("Roof", "roof_membrane", crown_outline, roof_elevation, roof_elevation + 0.04)
    core_center_x, core_center_y = rectangle_center(core_rectangle)
    heliport_radius = min(rectangle_width(core_rectangle), rectangle_depth(core_rectangle)) / 2 - 0.4
    if heliport_radius >= 3.5:
        parts.add_heliport(model, core_center_x, core_center_y, roof_elevation + 4.96, heliport_radius)

    set_metrics(model, rectangle_area(podium), floor_areas, roof_elevation + lantern_height, len(core_plan.elevators),
                len(core_plan.stair_rectangles), core_area_per_floor_square_meters=rectangle_area(core_rectangle))
    model.notes.append(f"Podium of {podium_floor_count} floors ({podium_top:.0f} m), tower floors behind a roof garden, top {crown_floor_count} floors set back again.")
    return model


def build_luxury_residential_tower(width_meters, depth_meters, floor_count, random_generator):
    """Premium residential tower: rounded plan, white balcony bands whose depth flows around the tower, glazed sky lounge under a thin roof plate."""
    model = BuildingModel("residential_luxury_tower", "Luxury residential tower with flowing balconies")
    lounge_floor_count = 2
    maximum_balcony_depth = 2.2
    elevations = parts.floor_elevations(floor_count, 6.5, 3.3)
    roof_elevation = elevations[-1]
    body = centered_rectangle(width_meters - 2 * maximum_balcony_depth, depth_meters - 2 * maximum_balcony_depth)
    body_outline = rounded_rectangle_outline(body, 0.3 * min(rectangle_width(body), rectangle_depth(body)), 8)
    body_area = outline_area(body_outline)
    dwelling_unit_count = int(body_area * 0.78 / 115) * (floor_count - 1 - lounge_floor_count)
    elevator_count = max(3, min(8, math.ceil(dwelling_unit_count / 60) + 1))
    core_rectangle = center_core_rectangle(rectangle_width(body), rectangle_depth(body), elevator_count, 7.0)
    core_plan = parts.plan_center_core(core_rectangle, elevator_count)

    def balcony_outline(level_index):
        outline = []
        for point_x, point_y in body_outline:
            distance_from_center = math.hypot(point_x, point_y)
            angle = math.atan2(point_y, point_x)
            balcony_depth = 1.5 + 0.7 * math.sin(3 * angle + 0.45 * level_index)
            outline.append((point_x + point_x / distance_from_center * balcony_depth, point_y + point_y / distance_from_center * balcony_depth))
        return outline

    last_balcony_level = floor_count - lounge_floor_count
    for level_index, elevation in enumerate(elevations):
        level_openings = core_plan.openings if 0 < level_index < floor_count else []
        has_balcony = 1 <= level_index <= last_balcony_level
        outline = balcony_outline(level_index) if has_balcony else body_outline
        model.add_polygon_slab("Structure", "concrete_painted_white", outline, elevation - 0.25, elevation, level_openings)
        if has_balcony:
            parts.add_outline_band(model, "Balconies", "panel_white", outline, 0.0, 0.08, elevation - 0.5, elevation + 0.15)
            if level_index < last_balcony_level:
                parts.add_outline_balustrade(model, outline, elevation + 0.15, outward_position=0.02)
    parts.add_core(model, core_plan, elevations, penthouse_height_meters=4.0, penthouse_material="panel_white")
    corridor = Rectangle(core_rectangle.west - 1.6, core_rectangle.south - 1.6, core_rectangle.east + 1.6, core_rectangle.north + 1.6)
    parts.add_room_walls(model, corridor, elevations[1], roof_elevation, 0.15, "concrete_painted_white", component="Interior")
    parts.add_columns(model, points_along_outline(body_outline, 7.0, 0.7), 0, roof_elevation, 0.8, material="concrete_painted_white")

    parts.add_outline_curtain_wall(model, body_outline, [(0, elevations[1])], module_meters=2.4, glass_material="glass_clear",
                                   spandrel_material="stone_dark", frame_material="panel_bronze", spandrel_height_meters=0.8)
    parts.add_outline_band(model, "Facade", "stone_dark", body_outline, 0, 0.12, 0, 0.6)
    parts.add_outline_curtain_wall(model, body_outline, parts.storeys_between(elevations, 1, last_balcony_level), module_meters=1.5,
                                   glass_material="glass_office", spandrel_material="panel_white", spandrel_height_meters=0.45)
    parts.add_outline_curtain_wall(model, body_outline, parts.storeys_between(elevations, last_balcony_level), module_meters=2.0,
                                   glass_material="glass_clear", spandrel_material="panel_bronze", frame_material="panel_bronze", spandrel_height_meters=0.3)
    partition_step = max(1, int(round(8.0 / (shapely.geometry.Polygon(body_outline).length / len(body_outline)))))
    for point_index in range(0, len(body_outline), partition_step):
        point_x, point_y = body_outline[point_index]
        distance_from_center = math.hypot(point_x, point_y)
        radial_frame = Frame(point_x, point_y, point_x / distance_from_center, point_y / distance_from_center,
                             -point_y / distance_from_center, point_x / distance_from_center, maximum_balcony_depth)
        for level_index in range(1, last_balcony_level):
            angle = math.atan2(point_y, point_x)
            balcony_depth = 1.5 + 0.7 * math.sin(3 * angle + 0.45 * level_index)
            model.add_frame_box("Balconies", "panel_white", radial_frame, 0, balcony_depth - 0.1, -0.02, 0.02,
                                elevations[level_index], elevations[level_index + 1] - 0.25)

    model.add_polygon_slab("Roof", "panel_white", scaled_outline(body_outline, 1.07), roof_elevation, roof_elevation + 0.45)
    model.add_polygon_slab("Roof", "roof_membrane", scaled_outline(body_outline, 0.98), roof_elevation + 0.45, roof_elevation + 0.5)
    core_center_x, core_center_y = rectangle_center(core_rectangle)
    heliport_radius = min(rectangle_width(core_rectangle), rectangle_depth(core_rectangle)) / 2 - 0.4
    if heliport_radius >= 3.5:
        parts.add_heliport(model, core_center_x, core_center_y, roof_elevation + 4.16, heliport_radius)

    canopy_radius = max(5.0, 0.2 * width_meters)
    canopy_center_y = -depth_meters / 2 + maximum_balcony_depth - canopy_radius * 0.55
    model.add_cylinder("Entrance", "panel_white", 0, canopy_center_y, canopy_radius, 5.0, 5.3, segment_count=40)
    model.add_cylinder("Entrance", "paving", 0, canopy_center_y, canopy_radius + 1.5, 0.0, 0.03, segment_count=40)
    for column_angle_degrees in (200, 250, 290, 340):
        column_angle = math.radians(column_angle_degrees)
        model.add_cylinder("Entrance", "stainless", canopy_radius * 0.8 * math.cos(column_angle), canopy_center_y + canopy_radius * 0.8 * math.sin(column_angle),
                           0.14, 0, 5.0, segment_count=12)
    front_frame = Frame(-rectangle_width(body) * 0.2, body.south, 1, 0, 0, -1, rectangle_width(body) * 0.4)
    parts.add_entrance(model, front_frame, front_frame.length_meters / 2, 4.8, 0, 3.0)
    for tree_x in (-canopy_radius - 3.0, canopy_radius + 3.0):
        parts.add_tree(model, tree_x, canopy_center_y, 0, 6.0, 1.9)

    floor_areas = [body_area] * floor_count
    set_metrics(model, body_area, floor_areas, roof_elevation + 0.5, len(core_plan.elevators), len(core_plan.stair_rectangles),
                core_area_per_floor_square_meters=rectangle_area(corridor), dwelling_unit_count=dwelling_unit_count)
    model.notes.append("width and depth include the balconies; the top two floors are a glazed sky lounge without balconies.")
    return model


def build_terraced_court_residence(width_meters, depth_meters, floor_count, random_generator):
    """Low-rise premium residence: three wings around a garden court open to the south, stepped terraces, deep eaves, timber screens."""
    model = BuildingModel("residential_terraced_court", "Low-rise courtyard residence with terraces")
    elevations = parts.floor_elevations(floor_count, 3.6, 3.2)
    roof_elevation = elevations[-1]
    footprint = centered_rectangle(width_meters, depth_meters)
    wing_depth = max(11.0, min(15.0, 0.28 * min(width_meters, depth_meters)))
    eave_depth = 1.5
    terrace_step = 3.5
    bay_width = 3.6
    north_wing = Rectangle(footprint.west, footprint.north - wing_depth, footprint.east, footprint.north)

    def side_wing(is_west, storey_index):
        wing_south = footprint.south + max(0, storey_index - 1) * terrace_step
        wing_south = min(wing_south, north_wing.south - 8.0)
        if is_west:
            return Rectangle(footprint.west, wing_south, footprint.west + wing_depth, north_wing.south)
        return Rectangle(footprint.east - wing_depth, wing_south, footprint.east, north_wing.south)

    core_length = parts.STAIR_CELL_WIDTH_METERS + parts.ELEVATOR_SHAFT_WIDTH_METERS + 3.2
    core_plans = [
        parts.plan_strip_core(Rectangle(footprint.west + wing_depth, footprint.north - 6.2, footprint.west + wing_depth + core_length, footprint.north),
                              1, 1, lobby_side="front"),
        parts.plan_strip_core(Rectangle(footprint.east - wing_depth - core_length, footprint.north - 6.2, footprint.east - wing_depth, footprint.north),
                              1, 1, lobby_side="front"),
    ]
    openings = core_plans[0].openings + core_plans[1].openings
    parts.add_floor_slabs(model, north_wing, elevations, openings, slab_thickness_meters=0.22)
    for core_plan in core_plans:
        parts.add_core(model, core_plan, elevations, penthouse_height_meters=3.2, penthouse_material="stone_dark")

    floor_areas = []
    for storey_index in range(floor_count):
        storey_bottom, storey_top = elevations[storey_index], elevations[storey_index + 1]
        storey = [(storey_bottom, storey_top)]
        wings = [(north_wing, {"front": (wing_depth, width_meters - wing_depth), "back": None, "left": None, "right": None})]
        for is_west in (True, False):
            wing = side_wing(is_west, storey_index)
            wings.append((wing, {"front": None, "left": None, "right": None}))
            model.add_rectangle_box("Structure", "concrete", wing, storey_bottom - 0.22, storey_bottom)
        floor_areas.append(sum(rectangle_area(wing) for wing, _ in wings))
        for wing, wall_ranges in wings:
            eave = Rectangle(wing.west - eave_depth, wing.south - eave_depth, wing.east + eave_depth, wing.north + eave_depth)
            model.add_rectangle_box("Facade", "concrete_painted_white", eave, storey_top - 0.22, storey_top)
            wing_frames = rectangle_frames(wing)
            for side_name, wall_range in wall_ranges.items():
                frame = wing_frames[side_name]
                wall_start, wall_end = wall_range if wall_range else (0, frame.length_meters)
                parts.add_curtain_wall(model, frame, wall_start, wall_end, storey, module_meters=bay_width / 2, glass_material="glass_clear",
                                       spandrel_material="panel_white", frame_material="dark_metal", spandrel_height_meters=0.3)
                bay_count = max(1, int(round((wall_end - wall_start) / bay_width)))
                actual_bay_width = (wall_end - wall_start) / bay_count
                for bay_index in range(bay_count):
                    bay_start = wall_start + bay_index * actual_bay_width
                    if storey_index == 0 and bay_index % 2 == 0:
                        model.add_frame_box("Facade", "stone_dark", frame, bay_start, bay_start + actual_bay_width, -0.02, 0.12, storey_bottom, storey_top - 0.22)
                    elif storey_index > 0 and (bay_index + storey_index) % 3 == 0:
                        for slat_position in evenly_spaced_positions(bay_start + 0.1, bay_start + actual_bay_width - 0.1, 0.2):
                            model.add_frame_box("Facade", "wood", frame, slat_position - 0.025, slat_position + 0.025,
                                                eave_depth - 0.3, eave_depth - 0.18, storey_bottom, storey_top - 0.22)
                if storey_index > 0:
                    parts.add_balustrade(model, frame, wall_start, wall_end, eave_depth - 0.05, storey_bottom, "glass", "glass_clear")
        if storey_index >= 1:
            for is_west in (True, False):
                lower_wing = side_wing(is_west, storey_index - 1)
                current_wing = side_wing(is_west, storey_index)
                if current_wing.south - lower_wing.south > 1.0:
                    deck = Rectangle(lower_wing.west, lower_wing.south, lower_wing.east, current_wing.south)
                    model.add_rectangle_box("Balconies", "wood", deck, storey_bottom, storey_bottom + 0.04)
                    parts.add_planter(model, Rectangle(deck.west + 0.5, deck.south + 0.3, deck.east - 0.5, deck.south + 1.2), storey_bottom + 0.04, 0.8,
                                      component="Balconies")
                    parts.add_balustrade(model, rectangle_frames(deck)["front"], 0, wing_depth, -0.05, storey_bottom, "glass", "glass_clear")

    for wing in (north_wing, side_wing(True, floor_count - 1), side_wing(False, floor_count - 1)):
        parts.add_parapet(model, wing, roof_elevation, 0.4, material="concrete_painted_white")
        model.add_rectangle_box("Roof", "planting", inset_rectangle(wing, 1.2), roof_elevation, roof_elevation + 0.12)

    court = Rectangle(footprint.west + wing_depth + eave_depth, footprint.south, footprint.east - wing_depth - eave_depth, north_wing.south - eave_depth)
    model.add_rectangle_box("Entrance", "paving", court, -0.1, 0.02)
    pool = Rectangle(court.west + rectangle_width(court) * 0.3, court.south + rectangle_depth(court) * 0.45,
                     court.east - rectangle_width(court) * 0.3, court.south + rectangle_depth(court) * 0.7)
    model.add_rectangle_box("Entrance", "stone_dark", Rectangle(pool.west - 0.3, pool.south - 0.3, pool.east + 0.3, pool.north + 0.3), 0.02, 0.2)
    model.add_rectangle_box("Entrance", "glass_dark", pool, 0.2, 0.24)
    for tree_x in evenly_spaced_positions(court.west + 2.5, court.east - 2.5, 6.5):
        parts.add_tree(model, tree_x, court.south + rectangle_depth(court) * 0.22, 0.02, random_generator.uniform(5.5, 7.5), random_generator.uniform(1.6, 2.2))
        parts.add_tree(model, tree_x + 1.5, court.north - 2.5, 0.02, random_generator.uniform(4.5, 6.0), 1.5)
    gate_center_x = (court.west + court.east) / 2
    for wall_west, wall_east in ((court.west, gate_center_x - 2.5), (gate_center_x + 2.5, court.east)):
        model.add_box("Entrance", "stone_dark", wall_west, footprint.south - 0.3, 0, wall_east, footprint.south, 1.8)
    model.add_box("Entrance", "concrete_painted_white", gate_center_x - 4.0, footprint.south - 2.2, 2.9, gate_center_x + 4.0, footprint.south + 1.5, 3.1)
    for post_x in (gate_center_x - 3.6, gate_center_x + 3.6):
        model.add_box("Entrance", "wood", post_x - 0.12, footprint.south - 1.9, 0, post_x + 0.12, footprint.south - 1.66, 2.9)

    dwelling_unit_count = int(sum(floor_areas) * 0.82 / 120)
    set_metrics(model, floor_areas[0], floor_areas, roof_elevation + 3.2, 2, 2, core_area_per_floor_square_meters=2 * core_length * 6.2,
                dwelling_unit_count=dwelling_unit_count)
    return model
