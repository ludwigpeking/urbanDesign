"""Shared procedural parts: slabs, columns, facade types, stairs, elevators, escalators, roof equipment, signs.

Wall parts are placed in a Frame (see geometry.py): 'along' runs along the wall line,
'outward' is the distance outside the wall line (negative = inside the building).
A storey is a pair (floor level, level of the floor above).
"""

import functools
import math
import threading

from station_toolkit.building_templates.geometry import (
    SLAB_EDGE_SETBACK_METERS, Frame, Rectangle, bay_count_for, evenly_spaced_positions, inset_rectangle,
    is_point_in_rectangles, rectangle_depth, outline_frames, rectangle_frames, rectangle_minus_openings, rectangle_width,
)

ELEVATOR_SHAFT_WIDTH_METERS = 2.5
ELEVATOR_SHAFT_DEPTH_METERS = 2.7
ELEVATOR_DOOR_WIDTH_METERS = 1.1
ELEVATOR_DOOR_HEIGHT_METERS = 2.1
STAIR_CELL_WIDTH_METERS = 2.9
STAIR_CELL_RUN_METERS = 6.0
ESCALATOR_INCLINE_RADIANS = math.radians(30)
ESCALATOR_LANDING_LENGTH_METERS = 2.4
ESCALATOR_BANK_WIDTH_METERS = 3.8
SEVEN_SEGMENTS_BY_CHARACTER = {
    "0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg",
    "5": "acdfg", "6": "acdefg", "7": "abc", "8": "abcdefg", "9": "abcdfg",
}


class FloorElevations(list):
    """Floor levels of a building. Asking for a level above the roof gives the roof level, so a part that is meant for
    upper floors gets no height and is left out when the building has only a few floors."""

    def __getitem__(self, level_index):
        if isinstance(level_index, int) and level_index >= len(self):
            level_index = len(self) - 1
        return list.__getitem__(self, level_index)


def floor_elevations(floor_count, ground_floor_height_meters, typical_floor_height_meters):
    """Floor levels from the ground floor up, with the roof level as the last entry."""
    elevations = FloorElevations([0.0])
    for floor_index in range(floor_count):
        elevations.append(elevations[-1] + (ground_floor_height_meters if floor_index == 0 else typical_floor_height_meters))
    return elevations


def storeys_between(elevations, first_floor_index=0, last_floor_index=None):
    last_floor_index = len(elevations) - 1 if last_floor_index is None else last_floor_index
    return [(elevations[floor_index], elevations[floor_index + 1]) for floor_index in range(first_floor_index, last_floor_index)]


# ---- structure ------------------------------------------------------------------------

def add_floor_slabs(model, rectangle, elevations, openings=(), slab_thickness_meters=0.25, material="concrete",
                    component="Structure", has_ground_slab=True, roof_openings=()):
    """Floor slabs at every level; shafts stay open except in the ground slab and (unless given) the roof."""
    for level_index, elevation in enumerate(elevations):
        is_ground = level_index == 0
        is_roof = level_index == len(elevations) - 1
        if is_ground and not has_ground_slab:
            continue
        level_openings = [] if is_ground else (roof_openings if is_roof else openings)
        slab_outline_rectangle = inset_rectangle(rectangle, SLAB_EDGE_SETBACK_METERS) if component == "Structure" else rectangle
        for slab_rectangle in rectangle_minus_openings(slab_outline_rectangle, level_openings):
            model.add_rectangle_box(component, material, slab_rectangle, elevation - slab_thickness_meters, elevation)


def add_columns(model, column_points, bottom, top, column_size_meters, material="concrete", is_round=False,
                component="Structure", exclusion_rectangles=()):
    for point_x, point_y in column_points:
        if is_point_in_rectangles(point_x, point_y, exclusion_rectangles, margin_meters=column_size_meters / 2):
            continue
        if is_round:
            model.add_cylinder(component, material, point_x, point_y, column_size_meters / 2, bottom, top, segment_count=16)
        else:
            half_size = column_size_meters / 2
            model.add_box(component, material, point_x - half_size, point_y - half_size, bottom, point_x + half_size, point_y + half_size, top)


def perimeter_column_points(rectangle, target_spacing_meters, inset_meters):
    west, south, east, north = (rectangle.west + inset_meters, rectangle.south + inset_meters,
                                rectangle.east - inset_meters, rectangle.north - inset_meters)
    x_positions = evenly_spaced_positions(west, east, target_spacing_meters)
    y_positions = evenly_spaced_positions(south, north, target_spacing_meters)
    points = [(position_x, south) for position_x in x_positions] + [(position_x, north) for position_x in x_positions]
    points += [(west, position_y) for position_y in y_positions[1:-1]] + [(east, position_y) for position_y in y_positions[1:-1]]
    return points


def grid_column_points(rectangle, target_spacing_meters, inset_meters):
    x_positions = evenly_spaced_positions(rectangle.west + inset_meters, rectangle.east - inset_meters, target_spacing_meters)
    y_positions = evenly_spaced_positions(rectangle.south + inset_meters, rectangle.north - inset_meters, target_spacing_meters)
    return [(position_x, position_y) for position_x in x_positions for position_y in y_positions]


def add_room_walls(model, rectangle, bottom, top, wall_thickness_meters=0.2, material="concrete", component="Core", omitted_sides=()):
    for side_name, frame in rectangle_frames(rectangle).items():
        if side_name not in omitted_sides:
            model.add_frame_box(component, material, frame, 0, frame.length_meters, -wall_thickness_meters, 0, bottom, top)


# ---- facade types ---------------------------------------------------------------------

facade_context = threading.local()


def splittable_facade(facade_function):
    """Marks a wall type that an infill module can take over.

    While a recorder is set in facade_context, every call is noted, and the recorder says which stretches of the wall
    are still built (a stretch where an infill module joins the building is left open). See infill.py."""
    @functools.wraps(facade_function)
    def build_facade(model, frame, along_start, along_end, *arguments, **options):
        recorder = getattr(facade_context, "recorder", None)
        if recorder is None:
            return facade_function(model, frame, along_start, along_end, *arguments, **options)
        result = None
        for stretch_start, stretch_end in recorder.record(facade_function, frame, along_start, along_end, arguments, options):
            result = facade_function(model, frame, stretch_start, stretch_end, *arguments, **options)
        return result
    return build_facade


@splittable_facade
def add_curtain_wall(model, frame, along_start, along_end, storeys, module_meters=1.8, fin_depth_meters=0.0,
                     glass_material="glass_office", spandrel_material="spandrel_glass", frame_material="aluminium",
                     spandrel_height_meters=0.9, component="Facade"):
    """Glass curtain wall: vision glass, spandrel band in front of each slab, mullions (optionally deep fins)."""
    if not storeys or along_end - along_start < 0.1:
        return
    for storey_bottom, storey_top in storeys:
        spandrel_bottom = max(storey_bottom + 0.5, storey_top - spandrel_height_meters)
        model.add_frame_box("Glazing", glass_material, frame, along_start, along_end, -0.04, -0.01, storey_bottom, spandrel_bottom)
        model.add_frame_box(component, spandrel_material, frame, along_start, along_end, -0.07, 0.0, spandrel_bottom, storey_top)
        for transom_elevation in (spandrel_bottom, storey_top):
            model.add_frame_box(component, frame_material, frame, along_start, along_end, 0.0, 0.05, transom_elevation - 0.03, transom_elevation + 0.03)
    wall_bottom = storeys[0][0]
    wall_top = storeys[-1][1]
    for mullion_position in evenly_spaced_positions(along_start, along_end, module_meters):
        model.add_frame_box(component, frame_material, frame, mullion_position - 0.03, mullion_position + 0.03,
                            -0.02, 0.07 + fin_depth_meters, wall_bottom, wall_top)


def add_outline_curtain_wall(model, outline, storeys, **curtain_wall_options):
    """Curtain wall on every edge of an outline (rounded, chamfered or folded plans)."""
    for frame in outline_frames(outline):
        add_curtain_wall(model, frame, 0, frame.length_meters, storeys, **curtain_wall_options)


def add_outline_band(model, component, material, outline, outward_start, outward_end, bottom, top):
    """Horizontal band following an outline (belt course, fascia, cornice)."""
    for frame in outline_frames(outline):
        model.add_frame_box(component, material, frame, -0.04, frame.length_meters + 0.04, outward_start, outward_end, bottom, top)


def add_outline_balustrade(model, outline, base_elevation, balustrade_type="glass", material="glass_clear", outward_position=0.0):
    for frame in outline_frames(outline):
        add_balustrade(model, frame, 0, frame.length_meters, outward_position, base_elevation, balustrade_type, material)


def add_tree(model, center_x, center_y, base_elevation, height_meters=5.0, crown_radius_meters=1.6, component="Entrance"):
    """Simple tree: trunk and a faceted crown."""
    trunk_height = height_meters * 0.45
    model.add_cylinder(component, "wood_dark", center_x, center_y, 0.12, base_elevation, base_elevation + trunk_height, segment_count=8)
    model.add_cylinder(component, "planting", center_x, center_y, crown_radius_meters * 0.75, base_elevation + trunk_height,
                       base_elevation + trunk_height + 0.5, segment_count=10)
    model.add_cylinder(component, "planting", center_x, center_y, crown_radius_meters, base_elevation + trunk_height + 0.5,
                       base_elevation + height_meters - 0.5, segment_count=10)
    model.add_cylinder(component, "planting", center_x, center_y, crown_radius_meters * 0.65, base_elevation + height_meters - 0.5,
                       base_elevation + height_meters, segment_count=10)


def add_planter(model, rectangle, base_elevation, plant_height_meters=0.6, wall_material="stone_light", component="Roof"):
    model.add_rectangle_box(component, wall_material, rectangle, base_elevation, base_elevation + 0.5)
    model.add_box(component, "planting", rectangle.west + 0.12, rectangle.south + 0.12, base_elevation + 0.5,
                  rectangle.east - 0.12, rectangle.north - 0.12, base_elevation + 0.5 + plant_height_meters)


@splittable_facade
def add_ribbon_wall(model, frame, along_start, along_end, storeys, wall_material="tile_white", glass_material="glass_office",
                    frame_material="aluminium", sill_height_meters=0.85, head_height_meters=2.65, module_meters=1.6,
                    wall_thickness_meters=0.25, component="Facade"):
    """Horizontal band windows between solid spandrel walls."""
    for storey_bottom, storey_top in storeys:
        sill_elevation = storey_bottom + sill_height_meters
        head_elevation = min(storey_bottom + head_height_meters, storey_top - 0.4)
        model.add_frame_box(component, wall_material, frame, along_start, along_end, -wall_thickness_meters, 0, storey_bottom, sill_elevation)
        model.add_frame_box(component, wall_material, frame, along_start, along_end, -wall_thickness_meters, 0, head_elevation, storey_top)
        model.add_frame_box("Glazing", glass_material, frame, along_start, along_end, -0.13, -0.10, sill_elevation, head_elevation)
        for frame_elevation in (sill_elevation, head_elevation - 0.05):
            model.add_frame_box(component, frame_material, frame, along_start, along_end, -0.14, -0.05, frame_elevation, frame_elevation + 0.05)
        for mullion_position in evenly_spaced_positions(along_start, along_end, module_meters):
            model.add_frame_box(component, frame_material, frame, mullion_position - 0.025, mullion_position + 0.025,
                                -0.14, -0.05, sill_elevation, head_elevation)


@splittable_facade
def add_punched_wall(model, frame, along_start, along_end, storeys, bay_width_meters=3.6, window_width_ratio=0.55,
                     sill_height_meters=0.9, head_height_meters=2.6, wall_material="tile_beige", glass_material="glass_office",
                     frame_material="aluminium", reveal_depth_meters=0.2, wall_thickness_meters=0.3, component="Facade"):
    """Solid wall with one recessed window per bay."""
    bay_count = bay_count_for(along_end - along_start, bay_width_meters)
    bay_width = (along_end - along_start) / bay_count
    window_width = bay_width * window_width_ratio
    for storey_bottom, storey_top in storeys:
        sill_elevation = storey_bottom + sill_height_meters
        head_elevation = min(storey_bottom + head_height_meters, storey_top - 0.35)
        model.add_frame_box(component, wall_material, frame, along_start, along_end, -wall_thickness_meters, 0, storey_bottom, sill_elevation)
        model.add_frame_box(component, wall_material, frame, along_start, along_end, -wall_thickness_meters, 0, head_elevation, storey_top)
        previous_window_end = along_start
        for bay_index in range(bay_count):
            window_start = along_start + bay_index * bay_width + (bay_width - window_width) / 2
            window_end = window_start + window_width
            model.add_frame_box(component, wall_material, frame, previous_window_end, window_start, -wall_thickness_meters, 0, sill_elevation, head_elevation)
            model.add_frame_box("Glazing", glass_material, frame, window_start, window_end,
                                -reveal_depth_meters - 0.03, -reveal_depth_meters, sill_elevation, head_elevation)
            window_center = (window_start + window_end) / 2
            model.add_frame_box(component, frame_material, frame, window_center - 0.025, window_center + 0.025,
                                -reveal_depth_meters - 0.04, -reveal_depth_meters + 0.04, sill_elevation, head_elevation)
            model.add_frame_box(component, frame_material, frame, window_start - 0.04, window_end + 0.04,
                                -reveal_depth_meters, 0.04, sill_elevation - 0.05, sill_elevation)
            previous_window_end = window_end
        model.add_frame_box(component, wall_material, frame, previous_window_end, along_end, -wall_thickness_meters, 0, sill_elevation, head_elevation)


@splittable_facade
def add_solid_wall(model, frame, along_start, along_end, bottom, top, material="panel_white", wall_thickness_meters=0.25,
                   joint_spacing_meters=None, joint_elevations=(), joint_material="joint_dark", component="Facade"):
    """Blank wall, optionally with vertical panel joints and horizontal joints at given levels."""
    model.add_frame_box(component, material, frame, along_start, along_end, -wall_thickness_meters, 0, bottom, top)
    if joint_spacing_meters:
        for joint_position in evenly_spaced_positions(along_start, along_end, joint_spacing_meters)[1:-1]:
            model.add_frame_box(component, joint_material, frame, joint_position - 0.012, joint_position + 0.012, 0, 0.006, bottom, top)
    for joint_elevation in joint_elevations:
        if bottom < joint_elevation < top:
            model.add_frame_box(component, joint_material, frame, along_start, along_end, 0, 0.006, joint_elevation - 0.012, joint_elevation + 0.012)


def add_slit_windows(model, frame, window_positions, storeys, window_width_meters=0.6, sill_height_meters=0.9,
                     head_height_meters=2.4, glass_material="glass_dark", frame_material="aluminium"):
    """Narrow windows laid onto a solid wall (stair and core walls)."""
    for storey_bottom, storey_top in storeys:
        head_elevation = min(storey_bottom + head_height_meters, storey_top - 0.3)
        for window_position in window_positions:
            model.add_frame_box("Glazing", glass_material, frame, window_position - window_width_meters / 2,
                                window_position + window_width_meters / 2, 0, 0.02, storey_bottom + sill_height_meters, head_elevation)
            model.add_frame_box("Facade", frame_material, frame, window_position - window_width_meters / 2 - 0.04,
                                window_position + window_width_meters / 2 + 0.04, 0, 0.05,
                                storey_bottom + sill_height_meters - 0.04, storey_bottom + sill_height_meters)


@splittable_facade
def add_shopfront(model, frame, along_start, along_end, bottom, top, bay_width_meters=6.0, glass_material="glass_clear",
                  frame_material="dark_metal", pier_material="stone_granite", sign_band_height_meters=0.0, sign_materials=(),
                  random_generator=None, canopy_depth_meters=0.0, canopy_material="dark_metal", component="Facade"):
    """Ground-floor shop glazing between piers, with an optional sign band and canopy above."""
    if along_end - along_start < 0.3:
        return
    bay_count = bay_count_for(along_end - along_start, bay_width_meters)
    bay_width = (along_end - along_start) / bay_count
    glass_top = top - sign_band_height_meters
    model.add_frame_box(component, pier_material, frame, along_start, along_end, -0.25, 0.02, bottom, bottom + 0.25)
    model.add_frame_box("Glazing", glass_material, frame, along_start, along_end, -0.15, -0.12, bottom + 0.25, glass_top)
    door_head_elevation = min(bottom + 2.6, glass_top - 0.3)
    model.add_frame_box(component, frame_material, frame, along_start, along_end, -0.17, -0.08, door_head_elevation, door_head_elevation + 0.08)
    for bay_index in range(bay_count + 1):
        pier_position = along_start + bay_index * bay_width
        model.add_frame_box(component, pier_material, frame, max(along_start, pier_position - 0.3), min(along_end, pier_position + 0.3),
                            -0.35, 0.06, bottom, top)
    for bay_index in range(bay_count):
        bay_start = along_start + bay_index * bay_width
        for mullion_fraction in (1 / 3, 2 / 3):
            mullion_position = bay_start + bay_width * mullion_fraction
            model.add_frame_box(component, frame_material, frame, mullion_position - 0.03, mullion_position + 0.03, -0.17, -0.08, bottom + 0.25, glass_top)
        if sign_band_height_meters > 0:
            sign_material = random_generator.choice(list(sign_materials)) if (random_generator and sign_materials) else "sign_white"
            model.add_frame_box("Signage", sign_material, frame, bay_start + 0.5, bay_start + bay_width - 0.5,
                                0.0, 0.12, glass_top + 0.12, top - 0.12)
    if sign_band_height_meters > 0:
        model.add_frame_box(component, pier_material, frame, along_start, along_end, -0.3, 0.0, glass_top, top)
    if canopy_depth_meters > 0:
        model.add_frame_box(component, canopy_material, frame, along_start, along_end, 0, canopy_depth_meters, glass_top - 0.18, glass_top)


def add_balustrade(model, frame, along_start, along_end, outward_position, base_elevation, balustrade_type="glass",
                   material=None, height_meters=1.15, component="Balconies"):
    """Balustrade along a wall-parallel line. Types: glass, concrete, bars."""
    if along_end - along_start < 0.05:
        return
    top_elevation = base_elevation + height_meters
    if balustrade_type == "concrete":
        model.add_frame_box(component, material or "concrete_painted_white", frame, along_start, along_end,
                            outward_position - 0.12, outward_position, base_elevation, top_elevation)
        model.add_frame_box(component, "aluminium", frame, along_start, along_end, outward_position - 0.14, outward_position + 0.02,
                            top_elevation, top_elevation + 0.04)
        return
    model.add_frame_box(component, "aluminium", frame, along_start, along_end, outward_position - 0.07, outward_position, top_elevation - 0.05, top_elevation)
    if balustrade_type == "glass":
        model.add_frame_box("Glazing", material or "glass_frosted", frame, along_start, along_end,
                            outward_position - 0.045, outward_position - 0.025, base_elevation + 0.1, top_elevation - 0.05)
        for post_position in evenly_spaced_positions(along_start, along_end, 1.5):
            model.add_frame_box(component, "aluminium", frame, post_position - 0.02, post_position + 0.02,
                                outward_position - 0.06, outward_position - 0.01, base_elevation, top_elevation - 0.05)
    else:
        bar_material = material or "steel_painted_white"
        model.add_frame_box(component, bar_material, frame, along_start, along_end, outward_position - 0.05, outward_position - 0.02,
                            base_elevation + 0.1, base_elevation + 0.14)
        for bar_position in evenly_spaced_positions(along_start, along_end, 0.14):
            model.add_frame_box(component, bar_material, frame, bar_position - 0.01, bar_position + 0.01,
                                outward_position - 0.045, outward_position - 0.025, base_elevation + 0.1, top_elevation - 0.05)


@splittable_facade
def add_balcony_wall(model, frame, along_start, along_end, storeys, unit_width_meters=6.5, balcony_depth_meters=1.8,
                     balustrade_type="glass", wall_material="tile_white", balustrade_material=None,
                     slab_material="concrete_painted_white", has_first_storey_balcony=True, has_air_conditioners=True):
    """Residential living-side facade: sliding windows, continuous balconies, unit partition boards, outdoor units."""
    if not storeys:
        return 0
    unit_count = bay_count_for(along_end - along_start, unit_width_meters)
    unit_width = (along_end - along_start) / unit_count
    window_layout = [(0.06, 0.48), (0.58, 0.90)]  # two sliding windows, as fractions of the unit width
    for storey_index, (storey_bottom, storey_top) in enumerate(storeys):
        window_head = min(storey_bottom + 2.15, storey_top - 0.4)
        model.add_frame_box("Facade", wall_material, frame, along_start, along_end, -0.2, 0, window_head, storey_top)
        for unit_index in range(unit_count):
            unit_start = along_start + unit_index * unit_width
            previous_end = unit_start
            for window_start_fraction, window_end_fraction in window_layout:
                window_start = unit_start + unit_width * window_start_fraction
                window_end = unit_start + unit_width * window_end_fraction
                model.add_frame_box("Facade", wall_material, frame, previous_end, window_start, -0.2, 0, storey_bottom, window_head)
                model.add_frame_box("Glazing", "glass_clear", frame, window_start, window_end, -0.13, -0.10, storey_bottom + 0.08, window_head)
                window_center = (window_start + window_end) / 2
                model.add_frame_box("Facade", "aluminium", frame, window_center - 0.03, window_center + 0.03, -0.14, -0.07, storey_bottom, window_head)
                model.add_frame_box("Facade", "aluminium", frame, window_start, window_end, -0.14, -0.07, storey_bottom, storey_bottom + 0.08)
                previous_end = window_end
            model.add_frame_box("Facade", wall_material, frame, previous_end, unit_start + unit_width, -0.2, 0, storey_bottom, window_head)
        if storey_index == 0 and not has_first_storey_balcony:
            continue
        model.add_frame_box("Balconies", slab_material, frame, along_start, along_end, 0, balcony_depth_meters, storey_bottom - 0.2, storey_bottom)
        add_balustrade(model, frame, along_start, along_end, balcony_depth_meters, storey_bottom, balustrade_type, balustrade_material)
        for unit_index in range(unit_count + 1):
            partition_position = along_start + unit_index * unit_width
            partition_position = min(max(partition_position, along_start + 0.02), along_end - 0.02)
            model.add_frame_box("Balconies", "panel_white", frame, partition_position - 0.02, partition_position + 0.02,
                                0, balcony_depth_meters - 0.13, storey_bottom, storey_top - 0.2)
        if has_air_conditioners:
            for unit_index in range(unit_count):
                unit_start = along_start + unit_index * unit_width
                model.add_frame_box("Balconies", "ac_unit", frame, unit_start + unit_width * 0.5, unit_start + unit_width * 0.5 + 0.8,
                                    0.08, 0.38, storey_bottom + 0.05, storey_bottom + 0.65)
    last_storey_top = storeys[-1][1]
    model.add_frame_box("Balconies", slab_material, frame, along_start, along_end, 0, balcony_depth_meters, last_storey_top - 0.2, last_storey_top)
    first_balcony_bottom = storeys[0][0] if has_first_storey_balcony else storeys[min(1, len(storeys) - 1)][0]
    for unit_index in range(1, unit_count):
        pipe_position = along_start + unit_index * unit_width + 0.12
        model.add_frame_box("Balconies", "aluminium", frame, pipe_position - 0.04, pipe_position + 0.04,
                            balcony_depth_meters - 0.24, balcony_depth_meters - 0.16, first_balcony_bottom - 0.2, last_storey_top)
    return unit_count


@splittable_facade
def add_gallery_corridor(model, frame, along_start, along_end, storeys, unit_width_meters=6.5, corridor_depth_meters=1.5,
                         wall_material="tile_white", door_materials=("door_blue",), balustrade_material="concrete_painted_white",
                         slab_material="concrete_painted_white"):
    """Residential access side: open gallery corridor (外廊下) with unit doors, grille windows and meter boxes."""
    if not storeys:
        return 0
    unit_count = bay_count_for(along_end - along_start, unit_width_meters)
    unit_width = (along_end - along_start) / unit_count
    for storey_index, (storey_bottom, storey_top) in enumerate(storeys):
        model.add_frame_box("Facade", wall_material, frame, along_start, along_end, -0.2, 0, storey_bottom, storey_top)
        model.add_frame_box("Balconies", slab_material, frame, along_start, along_end, 0, corridor_depth_meters, storey_bottom - 0.2, storey_bottom)
        if storey_index > 0:
            add_balustrade(model, frame, along_start, along_end, corridor_depth_meters, storey_bottom, "concrete", balustrade_material)
        door_material = door_materials[storey_index % len(door_materials)]
        for unit_index in range(unit_count):
            unit_start = along_start + unit_index * unit_width
            door_start = unit_start + unit_width * 0.14
            model.add_frame_box("Facade", "aluminium", frame, door_start - 0.05, door_start + 0.95, 0, 0.03, storey_bottom, storey_bottom + 2.1)
            model.add_frame_box("Facade", door_material, frame, door_start, door_start + 0.9, 0, 0.05, storey_bottom + 0.02, storey_bottom + 2.05)
            model.add_frame_box("Facade", "panel_silver", frame, door_start + 1.1, door_start + 1.6, 0, 0.04, storey_bottom + 0.3, storey_bottom + 2.0)
            window_start = unit_start + unit_width * 0.58
            window_end = unit_start + unit_width * 0.84
            model.add_frame_box("Glazing", "glass_dark", frame, window_start, window_end, 0, 0.02, storey_bottom + 1.0, storey_bottom + 2.0)
            for bar_position in evenly_spaced_positions(window_start, window_end, 0.13):
                model.add_frame_box("Facade", "aluminium", frame, bar_position - 0.008, bar_position + 0.008, 0.05, 0.065,
                                    storey_bottom + 0.97, storey_bottom + 2.03)
            for rail_elevation in (storey_bottom + 0.97, storey_bottom + 2.0):
                model.add_frame_box("Facade", "aluminium", frame, window_start - 0.03, window_end + 0.03, 0.02, 0.07, rail_elevation, rail_elevation + 0.03)
    last_storey_top = storeys[-1][1]
    model.add_frame_box("Balconies", slab_material, frame, along_start, along_end, 0, corridor_depth_meters + 0.2, last_storey_top - 0.2, last_storey_top)
    return unit_count


# ---- vertical circulation: stairs -----------------------------------------------------

def _add_flight(model, component, material, frame, along_low, along_high, across_start, across_end, low_elevation,
                high_elevation, has_treads):
    """One stair flight rising from along_low to along_high (along_high may be smaller than along_low)."""
    across_center = (across_start + across_end) / 2
    flight_width = abs(across_end - across_start)
    rise = high_elevation - low_elevation
    if not has_treads:
        start_point = frame.point(along_low, across_center) + (low_elevation,)
        end_point = frame.point(along_high, across_center) + (high_elevation,)
        model.add_inclined_slab(component, material, start_point, end_point, flight_width, 0.24)
        return
    riser_count = max(2, int(round(rise / 0.175)))
    riser_height = rise / riser_count
    tread_run = (along_high - along_low) / riser_count
    for riser_index in range(riser_count):
        tread_top = low_elevation + (riser_index + 1) * riser_height
        model.add_frame_box(component, material, frame, along_low + riser_index * tread_run, along_low + (riser_index + 1) * tread_run,
                            across_start, across_end, tread_top - riser_height - 0.1, tread_top)


def _add_flight_balustrade(model, component, material, frame, along_low, along_high, across_position, low_elevation, high_elevation):
    start_point = frame.point(along_low, across_position) + (low_elevation + 1.05,)
    end_point = frame.point(along_high, across_position) + (high_elevation + 1.05,)
    model.add_inclined_slab(component, material, start_point, end_point, 0.04, 0.95)


def add_dogleg_stair(model, rectangle, elevations, has_treads=False, material="concrete", has_balustrade=False,
                     balustrade_material="steel_painted_white", component="VerticalCirculation"):
    """Two-flight stair with half landings (折返し階段) filling the rectangle, from the first to the last level."""
    if rectangle_width(rectangle) >= rectangle_depth(rectangle):
        frame = Frame(rectangle.west, rectangle.south, 1, 0, 0, 1, rectangle_width(rectangle))
        across_size = rectangle_depth(rectangle)
    else:
        frame = Frame(rectangle.west, rectangle.south, 0, 1, 1, 0, rectangle_depth(rectangle))
        across_size = rectangle_width(rectangle)
    run_length = frame.length_meters
    landing_length = min(1.4, max(0.9, run_length * 0.22))
    lane_width = (across_size - 0.1) / 2
    for level_index, elevation in enumerate(elevations):
        model.add_frame_box(component, material, frame, 0, landing_length, 0, across_size, elevation - 0.2, elevation)
        if level_index == len(elevations) - 1:
            break
        next_elevation = elevations[level_index + 1]
        middle_elevation = (elevation + next_elevation) / 2
        _add_flight(model, component, material, frame, landing_length, run_length - landing_length, 0, lane_width,
                    elevation, middle_elevation, has_treads)
        model.add_frame_box(component, material, frame, run_length - landing_length, run_length, 0, across_size,
                            middle_elevation - 0.2, middle_elevation)
        _add_flight(model, component, material, frame, run_length - landing_length, landing_length, across_size - lane_width, across_size,
                    middle_elevation, next_elevation, has_treads)
        if has_balustrade:
            _add_flight_balustrade(model, component, balustrade_material, frame, landing_length, run_length - landing_length, 0.02, elevation, middle_elevation)
            _add_flight_balustrade(model, component, balustrade_material, frame, landing_length, run_length - landing_length, lane_width, elevation, middle_elevation)
            _add_flight_balustrade(model, component, balustrade_material, frame, run_length - landing_length, landing_length,
                                   across_size - 0.02, middle_elevation, next_elevation)
            _add_flight_balustrade(model, component, balustrade_material, frame, run_length - landing_length, landing_length,
                                   across_size - lane_width, middle_elevation, next_elevation)
            model.add_frame_box(component, balustrade_material, frame, run_length - 0.04, run_length, 0, across_size,
                                middle_elevation, middle_elevation + 1.05)
            model.add_frame_box(component, balustrade_material, frame, run_length - landing_length, run_length, 0, 0.04,
                                middle_elevation, middle_elevation + 1.05)
            model.add_frame_box(component, balustrade_material, frame, run_length - landing_length, run_length, across_size - 0.04, across_size,
                                middle_elevation, middle_elevation + 1.05)


def add_straight_stair(model, frame, along_low, along_high, across_start, across_end, low_elevation, high_elevation,
                       has_treads=True, material="concrete", has_balustrade=True, balustrade_material="steel_painted_white",
                       component="VerticalCirculation"):
    """Single straight flight in a frame ('outward' of the frame is used as the across direction)."""
    _add_flight(model, component, material, frame, along_low, along_high, across_start, across_end, low_elevation, high_elevation, has_treads)
    if has_balustrade:
        for across_position in (across_start + 0.02, across_end - 0.02):
            _add_flight_balustrade(model, component, balustrade_material, frame, along_low, along_high, across_position, low_elevation, high_elevation)


# ---- vertical circulation: elevators --------------------------------------------------

def add_elevator(model, shaft_rectangle, door_side, elevations, car_level_index=0, wall_material="concrete", is_glass=False,
                 overrun_height_meters=4.2, component="VerticalCirculation"):
    """Elevator shaft with landing doors at every level except the roof, and one car."""
    shaft_bottom = elevations[0] - 1.4
    shaft_top = elevations[-1] + overrun_height_meters
    wall_thickness = 0.06 if is_glass else 0.2
    for side_name, frame in rectangle_frames(shaft_rectangle).items():
        side_length = frame.length_meters
        if side_name != door_side:
            if is_glass:
                model.add_frame_box("Glazing", "glass_clear", frame, 0, side_length, -0.04, -0.02, elevations[0], shaft_top)
                for post_position in (0.05, side_length - 0.05):
                    model.add_frame_box(component, "stainless", frame, post_position - 0.05, post_position + 0.05, -0.1, 0, shaft_bottom, shaft_top)
                for ring_elevation in elevations:
                    model.add_frame_box(component, "stainless", frame, 0, side_length, -0.1, 0, ring_elevation - 0.15, ring_elevation)
            else:
                model.add_frame_box(component, wall_material, frame, 0, side_length, -wall_thickness, 0, shaft_bottom, shaft_top)
            continue
        door_start = (side_length - ELEVATOR_DOOR_WIDTH_METERS) / 2
        door_end = door_start + ELEVATOR_DOOR_WIDTH_METERS
        pier_material = "stainless" if is_glass else wall_material
        model.add_frame_box(component, pier_material, frame, 0, door_start, -0.2, 0, shaft_bottom, shaft_top)
        model.add_frame_box(component, pier_material, frame, door_end, side_length, -0.2, 0, shaft_bottom, shaft_top)
        model.add_frame_box(component, pier_material, frame, door_start, door_end, -0.2, 0, shaft_bottom, elevations[0])
        for level_index, elevation in enumerate(elevations[:-1]):
            door_head = elevation + ELEVATOR_DOOR_HEIGHT_METERS
            model.add_frame_box(component, "elevator_door", frame, door_start, door_end, -0.12, -0.07, elevation, door_head)
            model.add_frame_box(component, "dark_metal", frame, (door_start + door_end) / 2 - 0.006, (door_start + door_end) / 2 + 0.006,
                                -0.07, -0.065, elevation, door_head)
            model.add_frame_box(component, "stainless", frame, door_start - 0.08, door_end + 0.08, 0, 0.02, door_head, door_head + 0.1)
            model.add_frame_box(component, pier_material, frame, door_start, door_end, -0.2, 0, door_head, elevations[level_index + 1])
        model.add_frame_box(component, pier_material, frame, door_start, door_end, -0.2, 0, elevations[-1], shaft_top)
    model.add_box(component, "stainless" if is_glass else wall_material, shaft_rectangle.west, shaft_rectangle.south, shaft_top - 0.2,
                  shaft_rectangle.east, shaft_rectangle.north, shaft_top)
    car_level_index = min(car_level_index, len(elevations) - 2)
    car_floor = elevations[car_level_index]
    model.add_box(component, "elevator_car", shaft_rectangle.west + 0.35, shaft_rectangle.south + 0.35, car_floor + 0.02,
                  shaft_rectangle.east - 0.35, shaft_rectangle.north - 0.35, car_floor + 2.5)


# ---- vertical circulation: escalators -------------------------------------------------

def escalator_bank_rectangle(center_x, center_y, maximum_storey_height_meters, runs_along_x=True):
    """Floor opening needed by a criss-cross pair of escalators serving the given storey height."""
    bank_length = maximum_storey_height_meters / math.tan(ESCALATOR_INCLINE_RADIANS) + 2 * ESCALATOR_LANDING_LENGTH_METERS
    if runs_along_x:
        return Rectangle(center_x - bank_length / 2, center_y - ESCALATOR_BANK_WIDTH_METERS / 2,
                         center_x + bank_length / 2, center_y + ESCALATOR_BANK_WIDTH_METERS / 2)
    return Rectangle(center_x - ESCALATOR_BANK_WIDTH_METERS / 2, center_y - bank_length / 2,
                     center_x + ESCALATOR_BANK_WIDTH_METERS / 2, center_y + bank_length / 2)


def _add_escalator_unit(model, component, frame, along_low, along_high, across_center, low_elevation, high_elevation,
                        bank_start, bank_end):
    def world_point(along_position, across_position, elevation):
        return frame.point(along_position, across_position) + (elevation,)

    model.add_inclined_slab(component, "stainless", world_point(along_low, across_center, low_elevation),
                            world_point(along_high, across_center, high_elevation), 1.5, 0.9)
    model.add_inclined_slab(component, "escalator_step", world_point(along_low, across_center, low_elevation + 0.02),
                            world_point(along_high, across_center, high_elevation + 0.02), 1.0, 0.03)
    for side_offset in (-0.56, 0.56):
        model.add_inclined_slab("Glazing", "glass_clear", world_point(along_low, across_center + side_offset, low_elevation + 0.9),
                                world_point(along_high, across_center + side_offset, high_elevation + 0.9), 0.02, 0.9)
        model.add_inclined_slab(component, "handrail_black", world_point(along_low, across_center + side_offset, low_elevation + 0.96),
                                world_point(along_high, across_center + side_offset, high_elevation + 0.96), 0.08, 0.06)
    rises_forward = along_high > along_low
    lower_end = bank_start if rises_forward else bank_end
    upper_end = bank_end if rises_forward else bank_start
    model.add_frame_box(component, "stainless", frame, lower_end, along_low, across_center - 0.75, across_center + 0.75,
                        low_elevation - 0.3, low_elevation)
    model.add_frame_box(component, "stainless", frame, along_high, upper_end, across_center - 0.75, across_center + 0.75,
                        high_elevation - 0.9, high_elevation)


def add_escalator_bank(model, rectangle, elevations, component="VerticalCirculation"):
    """Criss-cross (scissor) pair of escalators in a floor opening, one up and one down per storey."""
    if rectangle_width(rectangle) >= rectangle_depth(rectangle):
        frame = Frame(rectangle.west, rectangle.south, 1, 0, 0, 1, rectangle_width(rectangle))
        across_size = rectangle_depth(rectangle)
    else:
        frame = Frame(rectangle.west, rectangle.south, 0, 1, 1, 0, rectangle_depth(rectangle))
        across_size = rectangle_width(rectangle)
    bank_length = frame.length_meters
    lane_centers = (across_size * 0.26, across_size * 0.74)
    for storey_index in range(len(elevations) - 1):
        low_elevation = elevations[storey_index]
        high_elevation = elevations[storey_index + 1]
        incline_run = min((high_elevation - low_elevation) / math.tan(ESCALATOR_INCLINE_RADIANS), bank_length - 3.0)
        incline_start = (bank_length - incline_run) / 2
        incline_end = incline_start + incline_run
        forward_lane, backward_lane = lane_centers if storey_index % 2 == 0 else reversed(lane_centers)
        _add_escalator_unit(model, component, frame, incline_start, incline_end, forward_lane, low_elevation, high_elevation, 0, bank_length)
        _add_escalator_unit(model, component, frame, incline_end, incline_start, backward_lane, low_elevation, high_elevation, 0, bank_length)
    for elevation in elevations[1:]:
        for across_position in (-0.03, across_size + 0.01):
            model.add_frame_box("Glazing", "glass_clear", frame, 0, bank_length, across_position, across_position + 0.02, elevation, elevation + 1.1)
            model.add_frame_box(component, "stainless", frame, 0, bank_length, across_position - 0.02, across_position + 0.04,
                                elevation + 1.1, elevation + 1.14)


# ---- core planning --------------------------------------------------------------------

class CorePlan:
    """Stairs, elevator shafts and service rooms of one core."""

    def __init__(self, rectangle):
        self.rectangle = rectangle
        self.stair_rectangles = []
        self.elevators = []  # (shaft rectangle, door side)
        self.service_rectangles = []

    @property
    def openings(self):
        return self.stair_rectangles + [shaft_rectangle for shaft_rectangle, _ in self.elevators]

    @property
    def enclosed_rectangles(self):
        return self.openings + self.service_rectangles


def _strip_rectangle(core_rectangle, lobby_side, along_start, along_end, across_start, across_end):
    """Rectangle from strip coordinates: along the core length, across measured from the lobby side."""
    if lobby_side == "front":
        return Rectangle(core_rectangle.west + along_start, core_rectangle.south + across_start,
                         core_rectangle.west + along_end, core_rectangle.south + across_end)
    if lobby_side == "back":
        return Rectangle(core_rectangle.west + along_start, core_rectangle.north - across_end,
                         core_rectangle.west + along_end, core_rectangle.north - across_start)
    if lobby_side == "left":
        return Rectangle(core_rectangle.west + across_start, core_rectangle.south + along_start,
                         core_rectangle.west + across_end, core_rectangle.south + along_end)
    return Rectangle(core_rectangle.east - across_end, core_rectangle.south + along_start,
                     core_rectangle.east - across_start, core_rectangle.south + along_end)


def plan_strip_core(core_rectangle, elevator_count, stair_count, lobby_side):
    """Core as a strip: stairs at the ends, one row of elevators facing the lobby side, service rooms between."""
    plan = CorePlan(core_rectangle)
    runs_along_x = lobby_side in ("front", "back")
    core_length = rectangle_width(core_rectangle) if runs_along_x else rectangle_depth(core_rectangle)
    core_across = rectangle_depth(core_rectangle) if runs_along_x else rectangle_width(core_rectangle)
    stair_across_start = max(0.0, core_across - STAIR_CELL_RUN_METERS)
    cursor = 0.0
    if stair_count >= 1:
        plan.stair_rectangles.append(_strip_rectangle(core_rectangle, lobby_side, 0, STAIR_CELL_WIDTH_METERS, stair_across_start, core_across))
        cursor = STAIR_CELL_WIDTH_METERS + 0.3
    far_end = core_length
    if stair_count >= 2:
        plan.stair_rectangles.append(_strip_rectangle(core_rectangle, lobby_side, core_length - STAIR_CELL_WIDTH_METERS, core_length,
                                                      stair_across_start, core_across))
        far_end = core_length - STAIR_CELL_WIDTH_METERS - 0.3
    fitting_elevator_count = max(1, min(elevator_count, int((far_end - cursor) / ELEVATOR_SHAFT_WIDTH_METERS)))
    for _ in range(fitting_elevator_count):
        plan.elevators.append((
            _strip_rectangle(core_rectangle, lobby_side, cursor, cursor + ELEVATOR_SHAFT_WIDTH_METERS,
                             core_across - ELEVATOR_SHAFT_DEPTH_METERS, core_across),
            lobby_side,
        ))
        cursor += ELEVATOR_SHAFT_WIDTH_METERS
    cursor += 0.3
    if far_end - cursor > 2.0 and core_across > 4.0:
        plan.service_rectangles.append(_strip_rectangle(core_rectangle, lobby_side, cursor, far_end, min(2.0, core_across - 3.0), core_across))
    return plan


def plan_center_core(core_rectangle, elevator_count):
    """Central core: two rows of elevators facing a central lobby, stairs at opposite corners, service rooms."""
    plan = CorePlan(core_rectangle)
    runs_along_x = rectangle_width(core_rectangle) >= rectangle_depth(core_rectangle)
    lobby_side = "front" if runs_along_x else "left"
    core_length = rectangle_width(core_rectangle) if runs_along_x else rectangle_depth(core_rectangle)
    core_across = rectangle_depth(core_rectangle) if runs_along_x else rectangle_width(core_rectangle)
    low_row_door_side, high_row_door_side = ("back", "front") if runs_along_x else ("right", "left")
    stair_run = min(core_across, max(STAIR_CELL_RUN_METERS - 0.4, core_across / 2))
    end_block_length = STAIR_CELL_WIDTH_METERS + 0.1
    plan.stair_rectangles.append(_strip_rectangle(core_rectangle, lobby_side, 0, STAIR_CELL_WIDTH_METERS, 0, stair_run))
    plan.stair_rectangles.append(_strip_rectangle(core_rectangle, lobby_side, core_length - STAIR_CELL_WIDTH_METERS, core_length,
                                                  core_across - stair_run, core_across))
    if core_across - stair_run > 1.5:
        plan.service_rectangles.append(_strip_rectangle(core_rectangle, lobby_side, 0, STAIR_CELL_WIDTH_METERS, stair_run + 0.1, core_across))
        plan.service_rectangles.append(_strip_rectangle(core_rectangle, lobby_side, core_length - STAIR_CELL_WIDTH_METERS, core_length,
                                                        0, core_across - stair_run - 0.1))
    row_capacity = max(1, int((core_length - 2 * end_block_length - 0.6) / ELEVATOR_SHAFT_WIDTH_METERS))
    row_elevator_count = max(1, min(row_capacity, math.ceil(elevator_count / 2)))
    row_start = (core_length - row_elevator_count * ELEVATOR_SHAFT_WIDTH_METERS) / 2
    for elevator_index in range(row_elevator_count):
        shaft_start = row_start + elevator_index * ELEVATOR_SHAFT_WIDTH_METERS
        plan.elevators.append((_strip_rectangle(core_rectangle, lobby_side, shaft_start, shaft_start + ELEVATOR_SHAFT_WIDTH_METERS,
                                                0, ELEVATOR_SHAFT_DEPTH_METERS), low_row_door_side))
        plan.elevators.append((_strip_rectangle(core_rectangle, lobby_side, shaft_start, shaft_start + ELEVATOR_SHAFT_WIDTH_METERS,
                                                core_across - ELEVATOR_SHAFT_DEPTH_METERS, core_across), high_row_door_side))
    return plan


def add_core(model, plan, elevations, has_stair_treads=False, wall_material="concrete", penthouse_height_meters=4.2,
             penthouse_material="panel_white"):
    """Geometry of a planned core, plus the rooftop penthouse (塔屋) above it."""
    roof_elevation = elevations[-1]
    for stair_rectangle in plan.stair_rectangles:
        add_room_walls(model, stair_rectangle, elevations[0], roof_elevation, 0.18, wall_material)
        inner_rectangle = Rectangle(stair_rectangle.west + 0.2, stair_rectangle.south + 0.2, stair_rectangle.east - 0.2, stair_rectangle.north - 0.2)
        add_dogleg_stair(model, inner_rectangle, elevations, has_treads=has_stair_treads)
    for elevator_index, (shaft_rectangle, door_side) in enumerate(plan.elevators):
        add_elevator(model, shaft_rectangle, door_side, elevations, car_level_index=(elevator_index * 3) % max(1, len(elevations) - 1),
                     wall_material=wall_material, overrun_height_meters=max(1.0, penthouse_height_meters - 0.3))
    for service_rectangle in plan.service_rectangles:
        add_room_walls(model, service_rectangle, elevations[0], roof_elevation, 0.15, wall_material)
    if penthouse_height_meters > 0:
        add_penthouse(model, plan.rectangle, roof_elevation, penthouse_height_meters, penthouse_material)


# ---- roof -----------------------------------------------------------------------------

def add_parapet(model, rectangle, roof_elevation, height_meters=0.9, thickness_meters=0.25, material="concrete", component="Roof"):
    for frame in rectangle_frames(rectangle).values():
        model.add_frame_box(component, material, frame, 0, frame.length_meters, -thickness_meters, 0, roof_elevation, roof_elevation + height_meters)
        model.add_frame_box(component, "aluminium", frame, -0.02, frame.length_meters + 0.02, -thickness_meters - 0.02, 0.03,
                            roof_elevation + height_meters, roof_elevation + height_meters + 0.04)


def add_roof_finish(model, rectangle, roof_elevation, material="roof_membrane", component="Roof"):
    model.add_rectangle_box(component, material, rectangle, roof_elevation, roof_elevation + 0.04)


def add_penthouse(model, rectangle, roof_elevation, height_meters, material="panel_white", component="Roof"):
    """Rooftop stair and elevator machine house (塔屋)."""
    model.add_rectangle_box(component, material, rectangle, roof_elevation, roof_elevation + height_meters)
    model.add_box(component, "concrete_dark", rectangle.west - 0.15, rectangle.south - 0.15, roof_elevation + height_meters,
                  rectangle.east + 0.15, rectangle.north + 0.15, roof_elevation + height_meters + 0.15)
    front_frame = rectangle_frames(rectangle)["front"]
    model.add_frame_box(component, "door_blue", front_frame, 0.6, 1.5, 0, 0.04, roof_elevation, roof_elevation + 2.0)
    if front_frame.length_meters > 4.5:
        model.add_frame_box(component, "louver", front_frame, 2.2, min(front_frame.length_meters - 0.6, 5.2), 0, 0.05,
                            roof_elevation + 0.6, roof_elevation + min(2.4, height_meters - 0.4))


def add_cooling_towers(model, tower_points, roof_elevation, radius_meters=1.5, component="Roof"):
    for point_x, point_y in tower_points:
        model.add_box(component, "dark_metal", point_x - radius_meters, point_y - radius_meters, roof_elevation,
                      point_x + radius_meters, point_y + radius_meters, roof_elevation + 0.4)
        model.add_cylinder(component, "panel_white", point_x, point_y, radius_meters, roof_elevation + 0.4, roof_elevation + 3.0, segment_count=20)
        model.add_cylinder(component, "dark_metal", point_x, point_y, radius_meters * 0.62, roof_elevation + 3.0, roof_elevation + 3.5, segment_count=20)


def add_mechanical_screen(model, rectangle, roof_elevation, height_meters, material="louver", component="Roof"):
    """Louvred screen wall around rooftop plant."""
    for frame in rectangle_frames(rectangle).values():
        model.add_frame_box(component, material, frame, 0, frame.length_meters, -0.08, 0, roof_elevation, roof_elevation + height_meters)
        slat_elevation = roof_elevation + 0.3
        while slat_elevation < roof_elevation + height_meters:
            model.add_frame_box(component, material, frame, 0, frame.length_meters, 0, 0.06, slat_elevation, slat_elevation + 0.08)
            slat_elevation += 0.45
        for post_position in evenly_spaced_positions(0, frame.length_meters, 3.6):
            model.add_frame_box(component, "dark_metal", frame, post_position - 0.06, post_position + 0.06, -0.2, -0.08,
                                roof_elevation, roof_elevation + height_meters)


def add_rooftop_units(model, rectangle, roof_elevation, random_generator, unit_spacing_meters=1.6, fill_ratio=0.7, component="Roof"):
    """Rows of air-conditioning outdoor units on steel rails."""
    position_y = rectangle.south + 0.5
    while position_y + 0.9 < rectangle.north:
        position_x = rectangle.west + 0.3
        model.add_box(component, "dark_metal", rectangle.west, position_y + 0.1, roof_elevation, rectangle.east, position_y + 0.2, roof_elevation + 0.3)
        model.add_box(component, "dark_metal", rectangle.west, position_y + 0.6, roof_elevation, rectangle.east, position_y + 0.7, roof_elevation + 0.3)
        while position_x + 1.1 < rectangle.east:
            if random_generator.random() < fill_ratio:
                model.add_box(component, "ac_unit", position_x, position_y, roof_elevation + 0.3, position_x + 1.0, position_y + 0.8, roof_elevation + 1.7)
                model.add_box(component, "dark_metal", position_x + 0.15, position_y - 0.01, roof_elevation + 0.5,
                              position_x + 0.85, position_y, roof_elevation + 1.5)
            position_x += unit_spacing_meters
        position_y += 2.4


def add_heliport(model, center_x, center_y, deck_elevation, radius_meters=7.0, component="Roof"):
    """Rooftop rescue heliport marking (ring and H), as on Japanese high-rise buildings."""
    model.add_arc_wall(component, "heliport_mark", center_x, center_y, radius_meters - 0.4, radius_meters, 0, 2 * math.pi,
                       deck_elevation, deck_elevation + 0.02, segment_count=40)
    letter_half_width = radius_meters * 0.3
    letter_half_height = radius_meters * 0.45
    for bar_x in (-letter_half_width, letter_half_width):
        model.add_box(component, "heliport_mark", center_x + bar_x - 0.25, center_y - letter_half_height, deck_elevation,
                      center_x + bar_x + 0.25, center_y + letter_half_height, deck_elevation + 0.02)
    model.add_box(component, "heliport_mark", center_x - letter_half_width, center_y - 0.25, deck_elevation,
                  center_x + letter_half_width, center_y + 0.25, deck_elevation + 0.02)


def add_water_tank(model, center_x, center_y, roof_elevation, tank_size_meters=3.0, stand_height_meters=2.2, component="Roof"):
    """Elevated panel water tank (高架水槽) on a steel stand."""
    half_size = tank_size_meters / 2
    for leg_x in (-half_size + 0.1, half_size - 0.1):
        for leg_y in (-half_size + 0.1, half_size - 0.1):
            model.add_box(component, "steel_painted_white", center_x + leg_x - 0.08, center_y + leg_y - 0.08, roof_elevation,
                          center_x + leg_x + 0.08, center_y + leg_y + 0.08, roof_elevation + stand_height_meters)
    model.add_box(component, "steel_painted_white", center_x - half_size, center_y - half_size, roof_elevation + stand_height_meters,
                  center_x + half_size, center_y + half_size, roof_elevation + stand_height_meters + 0.15)
    tank_bottom = roof_elevation + stand_height_meters + 0.15
    model.add_box(component, "water_tank", center_x - half_size + 0.1, center_y - half_size + 0.1, tank_bottom,
                  center_x + half_size - 0.1, center_y + half_size - 0.1, tank_bottom + tank_size_meters * 0.75)
    tank_frames = rectangle_frames(Rectangle(center_x - half_size + 0.1, center_y - half_size + 0.1, center_x + half_size - 0.1, center_y + half_size - 0.1))
    for frame in tank_frames.values():
        for joint_position in evenly_spaced_positions(0, frame.length_meters, 1.0)[1:-1]:
            model.add_frame_box(component, "aluminium", frame, joint_position - 0.02, joint_position + 0.02, 0, 0.02,
                                tank_bottom, tank_bottom + tank_size_meters * 0.75)


def add_roof_garden(model, rectangle, roof_elevation, random_generator, component="Roof"):
    """Paved roof terrace with planting beds and a pergola (department-store rooftop, 屋上庭園)."""
    model.add_rectangle_box(component, "paving", rectangle, roof_elevation + 0.04, roof_elevation + 0.1)
    bed_width = min(6.0, rectangle_width(rectangle) / 4)
    position_x = rectangle.west + 1.5
    while position_x + bed_width < rectangle.east - 1.5:
        bed_depth = random_generator.uniform(2.0, 3.5)
        for bed_south in (rectangle.south + 1.5, rectangle.north - 1.5 - bed_depth):
            model.add_box(component, "stone_light", position_x, bed_south, roof_elevation + 0.1, position_x + bed_width, bed_south + bed_depth, roof_elevation + 0.55)
            model.add_box(component, "planting", position_x + 0.15, bed_south + 0.15, roof_elevation + 0.55,
                          position_x + bed_width - 0.15, bed_south + bed_depth - 0.15, roof_elevation + random_generator.uniform(0.9, 1.6))
        position_x += bed_width + random_generator.uniform(2.5, 4.5)
    center_y = (rectangle.south + rectangle.north) / 2
    pergola_west = rectangle.west + rectangle_width(rectangle) * 0.3
    pergola_east = rectangle.west + rectangle_width(rectangle) * 0.7
    for post_x in evenly_spaced_positions(pergola_west, pergola_east, 3.0):
        for post_y in (center_y - 1.8, center_y + 1.8):
            model.add_box(component, "wood", post_x - 0.08, post_y - 0.08, roof_elevation + 0.1, post_x + 0.08, post_y + 0.08, roof_elevation + 2.8)
        model.add_box(component, "wood", post_x - 0.05, center_y - 2.3, roof_elevation + 2.8, post_x + 0.05, center_y + 2.3, roof_elevation + 2.98)
    for beam_y in (center_y - 1.8, center_y + 1.8):
        model.add_box(component, "wood", pergola_west - 0.4, beam_y - 0.06, roof_elevation + 2.62, pergola_east + 0.4, beam_y + 0.06, roof_elevation + 2.8)


# ---- signs and entrances --------------------------------------------------------------

def add_projecting_sign(model, frame, along_position, bottom, top, sign_materials, random_generator, projection_meters=1.0,
                        thickness_meters=0.3, sign_count=None, component="Signage"):
    """Vertical projecting sign column (袖看板): stacked tenant signs on a wall bracket."""
    sign_count = sign_count or max(1, int(round((top - bottom) / 1.6)))
    sign_height = (top - bottom) / sign_count
    model.add_frame_box(component, "dark_metal", frame, along_position - thickness_meters / 2, along_position + thickness_meters / 2,
                        0, 0.2 + projection_meters, bottom - 0.08, top + 0.08)
    for sign_index in range(sign_count):
        sign_material = random_generator.choice(list(sign_materials))
        model.add_frame_box(component, sign_material, frame, along_position - thickness_meters / 2 - 0.015, along_position + thickness_meters / 2 + 0.015,
                            0.25, 0.15 + projection_meters, bottom + sign_index * sign_height + 0.05, bottom + (sign_index + 1) * sign_height - 0.05)


def add_billboard(model, frame, along_start, along_end, bottom, height_meters, face_material="sign_white", outward_position=-0.6,
                  stand_height_meters=1.2, component="Signage"):
    """Billboard on a steel frame, facing outward of the frame (rooftop 広告塔 or wall sign)."""
    for post_position in evenly_spaced_positions(along_start + 0.2, along_end - 0.2, 2.5):
        model.add_frame_box(component, "dark_metal", frame, post_position - 0.06, post_position + 0.06,
                            outward_position - 0.5, outward_position - 0.38, bottom, bottom + stand_height_meters + height_meters)
        model.add_frame_box(component, "dark_metal", frame, post_position - 0.04, post_position + 0.04,
                            outward_position - 1.6, outward_position - 0.38, bottom, bottom + 0.1)
    model.add_frame_box(component, "dark_metal", frame, along_start, along_end, outward_position - 0.38, outward_position - 0.05,
                        bottom + stand_height_meters, bottom + stand_height_meters + height_meters)
    model.add_frame_box(component, face_material, frame, along_start + 0.1, along_end - 0.1, outward_position - 0.05, outward_position,
                        bottom + stand_height_meters + 0.1, bottom + stand_height_meters + height_meters - 0.1)


def add_wall_sign(model, frame, along_start, along_end, bottom, top, face_material, depth_meters=0.15, component="Signage"):
    model.add_frame_box(component, "dark_metal", frame, along_start - 0.04, along_end + 0.04, 0, depth_meters - 0.02, bottom - 0.04, top + 0.04)
    model.add_frame_box(component, face_material, frame, along_start, along_end, 0, depth_meters, bottom, top)


def add_seven_segment_text(model, frame, along_center, bottom, digit_height_meters, text, material="sign_black", component="Signage"):
    """Painted number on a wall (the block number on a danchi gable)."""
    digit_width = digit_height_meters * 0.5
    stroke = digit_height_meters * 0.12
    spacing = digit_width * 1.35
    text_start = along_center - (len(text) * spacing - (spacing - digit_width)) / 2
    for character_index, character in enumerate(text):
        left = text_start + character_index * spacing
        right = left + digit_width
        middle = bottom + digit_height_meters / 2
        top = bottom + digit_height_meters
        segment_boxes = {
            "a": (left, right, top - stroke, top), "g": (left, right, middle - stroke / 2, middle + stroke / 2),
            "d": (left, right, bottom, bottom + stroke),
            "f": (left, left + stroke, middle, top), "b": (right - stroke, right, middle, top),
            "e": (left, left + stroke, bottom, middle), "c": (right - stroke, right, bottom, middle),
        }
        for segment_name in SEVEN_SEGMENTS_BY_CHARACTER.get(character, ""):
            segment_start, segment_end, segment_bottom, segment_top = segment_boxes[segment_name]
            model.add_frame_box(component, material, frame, segment_start, segment_end, 0, 0.01, segment_bottom, segment_top)


def add_canopy(model, frame, along_start, along_end, elevation, depth_meters, material="dark_metal", thickness_meters=0.2,
               has_posts=False, glass_top=False, component="Entrance"):
    model.add_frame_box(component, material, frame, along_start, along_end, 0, depth_meters, elevation - thickness_meters, elevation)
    if glass_top:
        model.add_frame_box("Glazing", "glass_frosted", frame, along_start + 0.15, along_end - 0.15, 0.1, depth_meters - 0.15, elevation, elevation + 0.02)
    if has_posts:
        for post_position in (along_start + 0.2, along_end - 0.2):
            model.add_frame_box(component, "stainless", frame, post_position - 0.1, post_position + 0.1, depth_meters - 0.4, depth_meters - 0.2,
                                0, elevation - thickness_meters)


def add_entrance(model, frame, along_center, width_meters, bottom, height_meters=3.0, component="Entrance"):
    """Stainless portal with glass doors, laid over the ground-floor glazing."""
    along_start = along_center - width_meters / 2
    along_end = along_center + width_meters / 2
    model.add_frame_box(component, "stainless", frame, along_start - 0.15, along_start, -0.2, 0.3, bottom, bottom + height_meters)
    model.add_frame_box(component, "stainless", frame, along_end, along_end + 0.15, -0.2, 0.3, bottom, bottom + height_meters)
    model.add_frame_box(component, "stainless", frame, along_start - 0.15, along_end + 0.15, -0.2, 0.3, bottom + height_meters, bottom + height_meters + 0.2)
    for door_edge in evenly_spaced_positions(along_start, along_end, 1.1)[1:-1]:
        model.add_frame_box(component, "stainless", frame, door_edge - 0.025, door_edge + 0.025, -0.05, 0.05, bottom, bottom + height_meters)
    model.add_frame_box(component, "stainless", frame, along_start, along_end, -0.05, 0.05, bottom + 2.2, bottom + 2.28)
    model.add_frame_box("Glazing", "glass_clear", frame, along_start, along_end, -0.01, 0.01, bottom, bottom + height_meters)
