"""Office templates that take the drawn outline itself as their floor plate.

The other templates are rectangles (the rest of a drawn outline is filled with infill modules). These types follow the
outline: a wall on every edge, columns along the outline, the core in the largest rectangle that fits inside the plan.
Without an outline (the template library) they are built on a sample plot with one corner cut off.
"""

import math

import shapely.geometry
import shapely.geometry.polygon

from station_toolkit.building_templates import parts
from station_toolkit.building_templates.geometry import (
    SLAB_EDGE_SETBACK_METERS, BuildingModel, Rectangle, evenly_spaced_positions, inset_rectangle, largest_axis_aligned_rectangle,
    outline_frames, rectangle_area, rectangle_center, rectangle_depth, rectangle_width,
)
from station_toolkit.building_templates.metrics import set_metrics
from station_toolkit.building_templates.office import COLUMN_SPACING_METERS, elevator_count_for

MINIMUM_WALL_LENGTH_METERS = 0.6
OUTLINE_SIMPLIFICATION_METERS = 0.3
# Clear office depth kept between the core and the outside wall; smaller values are tried when the plan is narrow.
CORE_MARGIN_STEPS_METERS = (9.0, 7.0, 5.0, 3.0, 1.5, 0.4)
MINIMUM_CORE_LENGTH_METERS = 8.0
MINIMUM_CORE_ACROSS_METERS = 6.0
CENTER_CORE_MINIMUM_ACROSS_METERS = 9.0
CENTER_CORE_MINIMUM_LENGTH_METERS = 14.0
STRIP_CORE_ACROSS_METERS = 6.4
COURTYARD_WING_DEPTH_METERS = 15.0
MINIMUM_COURTYARD_AREA_SQUARE_METERS = 250.0
MINIMUM_TOWER_AREA_SQUARE_METERS = 500.0


# ---- plan helpers ----------------------------------------------------------------------

def polygons_of(shape):
    if shape.is_empty:
        return []
    if shape.geom_type == "Polygon":
        return [shape]
    return [part for part in getattr(shape, "geoms", []) if part.geom_type == "Polygon" and not part.is_empty]


def largest_polygon_of(shape):
    polygons = polygons_of(shape)
    return max(polygons, key=lambda polygon: polygon.area) if polygons else None


def sample_outline(width_meters, depth_meters):
    """Plot of the template library: a rectangle with the back right corner cut off at an angle."""
    half_width, half_depth = width_meters / 2, depth_meters / 2
    return [(-half_width, -half_depth), (half_width, -half_depth), (half_width, depth_meters * 0.08),
            (width_meters * 0.12, half_depth), (-half_width, half_depth)]


def plan_shape(local_outline, width_meters, depth_meters):
    """The floor plate as one clean polygon, counter-clockwise."""
    shape = shapely.geometry.Polygon(local_outline or sample_outline(width_meters, depth_meters))
    if not shape.is_valid:
        shape = shape.buffer(0)
    shape = largest_polygon_of(shape.simplify(OUTLINE_SIMPLIFICATION_METERS))
    return shapely.geometry.polygon.orient(shapely.geometry.Polygon(shape.exterior), 1.0)


def wall_frames(shape):
    """One wall frame per edge of the shape. 'Outward' points out of the building, also along a courtyard."""
    frames = []
    for polygon in polygons_of(shape):
        # Exterior counter-clockwise, courtyards clockwise: the outside is then always on the right of the walking direction.
        oriented_polygon = shapely.geometry.polygon.orient(polygon, 1.0)
        for ring in [oriented_polygon.exterior] + list(oriented_polygon.interiors):
            frames.extend(frame for frame in outline_frames(list(ring.coords)[:-1]) if frame.length_meters >= MINIMUM_WALL_LENGTH_METERS)
    return frames


def front_frame_of(frames):
    """The wall that faces the front (-Y) the most, long walls first."""
    return max(frames, key=lambda frame: frame.length_meters * max(0.0, -frame.outward_y) + 1e-6 * frame.length_meters)


def perimeter_column_points(shape, target_spacing_meters, inset_meters):
    points = []
    for polygon in polygons_of(shape.buffer(-inset_meters, join_style=2)):
        for ring in [polygon.exterior] + list(polygon.interiors):
            column_count = max(3, int(round(ring.length / target_spacing_meters)))
            for column_index in range(column_count):
                point = ring.interpolate(ring.length * column_index / column_count)
                points.append((point.x, point.y))
    return points


def interior_column_points(shape, target_spacing_meters, inset_meters):
    inner_shape = shape.buffer(-inset_meters, join_style=2)
    if inner_shape.is_empty:
        return []
    west, south, east, north = inner_shape.bounds
    points = []
    for position_x in evenly_spaced_positions(west, east, target_spacing_meters):
        for position_y in evenly_spaced_positions(south, north, target_spacing_meters):
            if inner_shape.contains(shapely.geometry.Point(position_x, position_y)):
                points.append((position_x, position_y))
    return points


def plan_core(shape, elevator_count, is_at_back=False):
    """Core in the largest rectangle that fits inside the plan with office space around it; None when nothing fits."""
    available_rectangle = None
    for margin_meters in CORE_MARGIN_STEPS_METERS:
        inner_polygon = largest_polygon_of(shape.buffer(-margin_meters, join_style=2))
        if inner_polygon is None:
            continue
        candidate_rectangle = Rectangle(*largest_axis_aligned_rectangle(inner_polygon))
        candidate_sides = sorted((rectangle_width(candidate_rectangle), rectangle_depth(candidate_rectangle)))
        if candidate_sides[0] >= MINIMUM_CORE_ACROSS_METERS and candidate_sides[1] >= MINIMUM_CORE_LENGTH_METERS:
            available_rectangle = candidate_rectangle
            break
    if available_rectangle is None:
        return None
    runs_along_x = rectangle_width(available_rectangle) >= rectangle_depth(available_rectangle)
    available_length = rectangle_width(available_rectangle) if runs_along_x else rectangle_depth(available_rectangle)
    available_across = rectangle_depth(available_rectangle) if runs_along_x else rectangle_width(available_rectangle)
    is_center_core = (available_across >= CENTER_CORE_MINIMUM_ACROSS_METERS and available_length >= CENTER_CORE_MINIMUM_LENGTH_METERS
                      and not is_at_back)
    if is_center_core:
        required_length = 2 * (parts.STAIR_CELL_WIDTH_METERS + 0.1) + math.ceil(elevator_count / 2) * parts.ELEVATOR_SHAFT_WIDTH_METERS + 1.2
        core_length = min(available_length, max(required_length, CENTER_CORE_MINIMUM_LENGTH_METERS))
        core_across = min(available_across, max(CENTER_CORE_MINIMUM_ACROSS_METERS, min(13.0, math.sqrt(shape.area) * 0.25)))
    else:
        stair_count = 2 if available_length >= 14.0 else 1
        required_length = stair_count * 3.2 + elevator_count * parts.ELEVATOR_SHAFT_WIDTH_METERS + 2.6
        core_length = min(available_length, required_length)
        core_across = min(available_across, STRIP_CORE_ACROSS_METERS)
    center_x, center_y = rectangle_center(available_rectangle)
    core_width, core_depth = (core_length, core_across) if runs_along_x else (core_across, core_length)
    if is_at_back and runs_along_x:
        center_y = available_rectangle.north - core_depth / 2
    core_rectangle = Rectangle(center_x - core_width / 2, center_y - core_depth / 2, center_x + core_width / 2, center_y + core_depth / 2)
    if is_center_core:
        return parts.plan_center_core(core_rectangle, elevator_count)
    return parts.plan_strip_core(core_rectangle, elevator_count, stair_count, "front" if runs_along_x else "left")


def add_plan_slabs(model, shape_by_level, elevations, openings):
    """One slab per level with the plan of that level; shafts stay open between the ground slab and the roof."""
    for level_index, elevation in enumerate(elevations):
        slab_shape = shape_by_level[level_index].buffer(-SLAB_EDGE_SETBACK_METERS, join_style=2)
        if 0 < level_index < len(elevations) - 1:
            for opening in openings:
                slab_shape = slab_shape.difference(shapely.geometry.box(opening.west, opening.south, opening.east, opening.north))
        model.add_shape_slab("Structure", "concrete", slab_shape, elevation - 0.25, elevation)


def add_plan_parapet(model, shape, elevation, height_meters, material, thickness_meters=0.25):
    for frame in wall_frames(shape):
        model.add_frame_box("Roof", material, frame, 0, frame.length_meters, -thickness_meters, 0, elevation, elevation + height_meters)
        model.add_frame_box("Roof", "aluminium", frame, -0.02, frame.length_meters + 0.02, -thickness_meters - 0.02, 0.03,
                            elevation + height_meters, elevation + height_meters + 0.04)


def add_plan_roof_finish(model, shape, elevation, material="roof_membrane", inset_meters=0.25):
    model.add_shape_slab("Roof", material, shape.buffer(-inset_meters, join_style=2), elevation, elevation + 0.04)


def add_corner_posts(model, shape, bottom, top, material="aluminium", post_size_meters=0.24):
    """A slim post where two curtain walls meet, so that the glass does not end in an open edge."""
    for polygon in polygons_of(shape):
        for ring in [polygon.exterior] + list(polygon.interiors):
            for point_x, point_y in list(ring.coords)[:-1]:
                model.add_box("Facade", material, point_x - post_size_meters / 2, point_y - post_size_meters / 2, bottom,
                              point_x + post_size_meters / 2, point_y + post_size_meters / 2, top)


def add_core_and_roof_plant(model, core_plan, elevations, penthouse_height_meters):
    """The core with its penthouse, and cooling towers beside it. Returns (elevator count, stair count, core area)."""
    if core_plan is None:
        model.notes.append("The outline is too small for a core; the building has no stairs or elevators.")
        return 0, 0, 0.0
    parts.add_core(model, core_plan, elevations, penthouse_height_meters=penthouse_height_meters)
    return len(core_plan.elevators), len(core_plan.stair_rectangles), rectangle_area(core_plan.rectangle)


def add_cooling_towers_inside(model, shape, core_plan, roof_elevation, tower_count):
    """Cooling towers on free roof area: on the points of a coarse grid that are clear of the edge and of the core."""
    excluded_rectangles = [inset_rectangle(core_plan.rectangle, -2.5)] if core_plan else []
    tower_points = []
    for point_x, point_y in interior_column_points(shape, 4.4, 4.0):
        is_clear = all(not (rectangle.west < point_x < rectangle.east and rectangle.south < point_y < rectangle.north)
                       for rectangle in excluded_rectangles)
        if is_clear:
            tower_points.append((point_x, point_y))
        if len(tower_points) == tower_count:
            break
    parts.add_cooling_towers(model, tower_points, roof_elevation)


def plan_notes(model, local_outline):
    if local_outline:
        model.notes.append("Follows the drawn outline: a wall on every edge, the core in the largest rectangle inside the plan.")
    else:
        model.notes.append("Shown on a sample plot; in a scheme it takes the outline that is drawn.")


# ---- templates -------------------------------------------------------------------------

def build_polygon_curtain_tower(width_meters, depth_meters, floor_count, random_generator, local_outline=None):
    """Glass office tower whose floor plate is the drawn outline, with a centre core."""
    model = BuildingModel("office_polygon_curtain_tower", "Office tower, shaped to the plot")
    elevations = parts.floor_elevations(floor_count, 7.2, 4.2)
    roof_elevation = elevations[-1]
    shape = plan_shape(local_outline, width_meters, depth_meters)
    elevator_count = elevator_count_for(shape.area * floor_count, 2, 24)
    core_plan = plan_core(shape, elevator_count)

    add_plan_slabs(model, [shape] * len(elevations), elevations, core_plan.openings if core_plan else [])
    column_points = perimeter_column_points(shape, COLUMN_SPACING_METERS, 0.9)
    parts.add_columns(model, column_points, 0, roof_elevation, 0.9, exclusion_rectangles=core_plan.enclosed_rectangles if core_plan else ())
    parts.add_columns(model, column_points, 0, elevations[1] - 0.9, 1.15, material="stone_granite")
    elevator_total, stair_total, core_area = add_core_and_roof_plant(model, core_plan, elevations, 5.0)

    crown_height = 5.5
    frames = wall_frames(shape)
    for frame in frames:
        parts.add_curtain_wall(model, frame, 0, frame.length_meters, [(0, elevations[1])], module_meters=3.6,
                               glass_material="glass_clear", spandrel_material="stone_dark", frame_material="stainless", spandrel_height_meters=0.9)
        parts.add_curtain_wall(model, frame, 0, frame.length_meters, parts.storeys_between(elevations, 1), module_meters=1.8, fin_depth_meters=0.28)
        parts.add_curtain_wall(model, frame, 0, frame.length_meters, [(roof_elevation, roof_elevation + crown_height)], module_meters=1.8,
                               fin_depth_meters=0.28, spandrel_material="louver", spandrel_height_meters=crown_height - 0.5,
                               glass_material="spandrel_glass")
    add_corner_posts(model, shape, 0, roof_elevation + crown_height)

    front_frame = front_frame_of(frames)
    entrance_width = min(7.2, front_frame.length_meters * 0.5)
    parts.add_entrance(model, front_frame, front_frame.length_meters / 2, entrance_width, 0, 3.2)
    canopy_half_length = min(6.5, front_frame.length_meters * 0.45)
    parts.add_canopy(model, front_frame, front_frame.length_meters / 2 - canopy_half_length, front_frame.length_meters / 2 + canopy_half_length,
                     4.3, 3.6, material="stainless", glass_top=True, has_posts=True)

    add_plan_roof_finish(model, shape, roof_elevation)
    add_cooling_towers_inside(model, shape, core_plan, roof_elevation, 4)
    set_metrics(model, shape.area, [shape.area] * floor_count, roof_elevation + crown_height, elevator_total, stair_total,
                core_area_per_floor_square_meters=core_area)
    plan_notes(model, local_outline)
    return model


def build_polygon_ribbon_block(width_meters, depth_meters, floor_count, random_generator, local_outline=None):
    """Tiled office block with ribbon windows on every edge of the drawn outline; shop glazing on the front."""
    model = BuildingModel("office_polygon_ribbon_block", "Office block with ribbon windows, shaped to the plot")
    elevations = parts.floor_elevations(floor_count, 4.8, 3.9)
    roof_elevation = elevations[-1]
    shape = plan_shape(local_outline, width_meters, depth_meters)
    elevator_count = elevator_count_for(shape.area * floor_count, 1, 8)
    core_plan = plan_core(shape, elevator_count, is_at_back=True)

    add_plan_slabs(model, [shape] * len(elevations), elevations, core_plan.openings if core_plan else [])
    excluded_rectangles = core_plan.enclosed_rectangles if core_plan else ()
    parts.add_columns(model, perimeter_column_points(shape, COLUMN_SPACING_METERS, 0.7), 0, roof_elevation, 0.8, exclusion_rectangles=excluded_rectangles)
    parts.add_columns(model, interior_column_points(shape, 9.0, 6.0), 0, roof_elevation, 0.8, exclusion_rectangles=excluded_rectangles)
    elevator_total, stair_total, core_area = add_core_and_roof_plant(model, core_plan, elevations, 4.2)

    frames = wall_frames(shape)
    front_frame = front_frame_of(frames)
    for frame in frames:
        is_front = frame is front_frame
        if is_front:
            parts.add_shopfront(model, frame, 0, frame.length_meters, 0, elevations[1], bay_width_meters=COLUMN_SPACING_METERS,
                                pier_material="stone_dark", canopy_depth_meters=1.2)
        parts.add_ribbon_wall(model, frame, 0, frame.length_meters, parts.storeys_between(elevations, 1 if is_front else 0),
                              wall_material="tile_white", module_meters=1.6)
        for pier_position in evenly_spaced_positions(0.5, frame.length_meters - 0.5, COLUMN_SPACING_METERS):
            model.add_frame_box("Facade", "tile_white", frame, pier_position - 0.45, pier_position + 0.45, 0, 0.14,
                                elevations[1] if is_front else 0, roof_elevation)
    entrance_position = front_frame.length_meters / 2
    entrance_width = min(3.6, front_frame.length_meters * 0.5)
    parts.add_entrance(model, front_frame, entrance_position, entrance_width, 0, 2.8)
    parts.add_wall_sign(model, front_frame, entrance_position - entrance_width / 2, entrance_position + entrance_width / 2,
                        elevations[1] - 1.0, elevations[1] - 0.3, "sign_black")

    add_plan_parapet(model, shape, roof_elevation, 1.0, "tile_white")
    add_plan_roof_finish(model, shape, roof_elevation)
    add_cooling_towers_inside(model, shape, core_plan, roof_elevation, 2)
    set_metrics(model, shape.area, [shape.area] * floor_count, roof_elevation + 1.0, elevator_total, stair_total,
                core_area_per_floor_square_meters=core_area)
    plan_notes(model, local_outline)
    return model


def build_polygon_setback_tower(width_meters, depth_meters, floor_count, random_generator, local_outline=None):
    """Stone podium on the full outline, a glass tower above it set back behind a roof terrace on every side."""
    model = BuildingModel("office_polygon_setback_tower", "Office tower on a podium, shaped to the plot")
    elevations = parts.floor_elevations(floor_count, 6.0, 4.2)
    roof_elevation = elevations[-1]
    podium_shape = plan_shape(local_outline, width_meters, depth_meters)
    west, south, east, north = podium_shape.bounds
    setback_meters = min(8.0, 0.14 * min(east - west, north - south))
    tower_shape = largest_polygon_of(podium_shape.buffer(-setback_meters, join_style=2).simplify(OUTLINE_SIMPLIFICATION_METERS))
    podium_floor_count = min(floor_count, max(2, round(floor_count * 0.2)))
    if tower_shape is None or tower_shape.area < MINIMUM_TOWER_AREA_SQUARE_METERS or podium_floor_count >= floor_count:
        tower_shape, podium_floor_count = podium_shape, floor_count
        model.notes.append("The plot is too small (or the building too low) for a set-back tower: every floor has the full outline.")
    has_tower = podium_floor_count < floor_count
    podium_elevation = elevations[podium_floor_count]
    floor_shapes = [podium_shape if floor_index < podium_floor_count else tower_shape for floor_index in range(floor_count)]
    gross_floor_area = sum(floor_shape.area for floor_shape in floor_shapes)
    elevator_count = elevator_count_for(gross_floor_area, 2, 24)
    core_plan = plan_core(tower_shape, elevator_count)

    # A slab has the plan of the floor below it (the podium roof is as wide as the podium).
    shape_by_level = [floor_shapes[0]] + floor_shapes
    add_plan_slabs(model, shape_by_level, elevations, core_plan.openings if core_plan else [])
    excluded_rectangles = core_plan.enclosed_rectangles if core_plan else ()
    parts.add_columns(model, perimeter_column_points(podium_shape, COLUMN_SPACING_METERS, 0.9), 0, podium_elevation, 0.9,
                      exclusion_rectangles=excluded_rectangles)
    if has_tower:
        parts.add_columns(model, perimeter_column_points(tower_shape, COLUMN_SPACING_METERS, 0.9), 0, roof_elevation, 0.9,
                          exclusion_rectangles=excluded_rectangles)
    elevator_total, stair_total, core_area = add_core_and_roof_plant(model, core_plan, elevations, 5.0)

    # Podium: stone piers and punched windows above a glazed ground floor.
    podium_frames = wall_frames(podium_shape)
    front_frame = front_frame_of(podium_frames)
    for frame in podium_frames:
        parts.add_shopfront(model, frame, 0, frame.length_meters, 0, elevations[1], bay_width_meters=COLUMN_SPACING_METERS,
                            pier_material="stone_light", canopy_depth_meters=1.0 if frame is front_frame else 0.0)
        parts.add_punched_wall(model, frame, 0, frame.length_meters, parts.storeys_between(elevations, 1, podium_floor_count),
                               bay_width_meters=3.6, wall_material="stone_light")
        model.add_frame_box("Facade", "stone_light", frame, -0.1, frame.length_meters + 0.1, 0, 0.3, podium_elevation - 0.35, podium_elevation + 0.1)
    entrance_width = min(6.0, front_frame.length_meters * 0.5)
    parts.add_entrance(model, front_frame, front_frame.length_meters / 2, entrance_width, 0, 3.2)

    crown_height = 4.5 if has_tower else 0.0
    if has_tower:
        add_plan_parapet(model, podium_shape, podium_elevation, 1.1, "stone_light")
        terrace_shape = podium_shape.buffer(-0.25, join_style=2).difference(tower_shape.buffer(0.1, join_style=2))
        model.add_shape_slab("Roof", "paving", terrace_shape, podium_elevation, podium_elevation + 0.05)
        planter_ring = podium_shape.buffer(-0.6, join_style=2).difference(podium_shape.buffer(-min(2.4, setback_meters * 0.4), join_style=2))
        model.add_shape_slab("Roof", "planting", planter_ring, podium_elevation + 0.05, podium_elevation + 0.5)
        for frame in wall_frames(tower_shape):
            parts.add_curtain_wall(model, frame, 0, frame.length_meters, parts.storeys_between(elevations, podium_floor_count),
                                   module_meters=1.8, fin_depth_meters=0.2)
            parts.add_curtain_wall(model, frame, 0, frame.length_meters, [(roof_elevation, roof_elevation + crown_height)], module_meters=1.8,
                                   fin_depth_meters=0.2, spandrel_material="louver", spandrel_height_meters=crown_height - 0.5,
                                   glass_material="spandrel_glass")
        add_corner_posts(model, tower_shape, podium_elevation, roof_elevation + crown_height)
    else:
        add_plan_parapet(model, podium_shape, roof_elevation, 1.1, "stone_light")
    add_plan_roof_finish(model, tower_shape, roof_elevation)
    add_cooling_towers_inside(model, tower_shape, core_plan, roof_elevation, 4)
    set_metrics(model, podium_shape.area, [floor_shape.area for floor_shape in floor_shapes], roof_elevation + max(crown_height, 1.1),
                elevator_total, stair_total, core_area_per_floor_square_meters=core_area)
    plan_notes(model, local_outline)
    return model


def build_polygon_courtyard_block(width_meters, depth_meters, floor_count, random_generator, local_outline=None):
    """Office wings of one depth along every edge of the drawn outline, around a planted courtyard."""
    model = BuildingModel("office_polygon_courtyard_block", "Office block around a courtyard, shaped to the plot")
    elevations = parts.floor_elevations(floor_count, 4.8, 4.0)
    roof_elevation = elevations[-1]
    outer_shape = plan_shape(local_outline, width_meters, depth_meters)
    courtyard_shape = largest_polygon_of(outer_shape.buffer(-COURTYARD_WING_DEPTH_METERS, join_style=2).simplify(0.5))
    if courtyard_shape is None or courtyard_shape.area < MINIMUM_COURTYARD_AREA_SQUARE_METERS:
        courtyard_shape = None
        shape = outer_shape
        model.notes.append(f"The plot is too small for a courtyard between wings {COURTYARD_WING_DEPTH_METERS:.0f} m deep: the block is solid.")
    else:
        courtyard_shape = shapely.geometry.Polygon(courtyard_shape.exterior)
        shape = outer_shape.difference(courtyard_shape)

    # One core for about every 2,500 m2 of floor plate, each in the widest free part of the wings.
    core_count = max(1, min(4, round(shape.area / 2500.0)))
    elevator_count_per_core = max(1, math.ceil(elevator_count_for(shape.area * floor_count, 2, 16) / core_count))
    core_plans = []
    free_shape = shape
    for _ in range(core_count):
        core_plan = plan_core(free_shape, elevator_count_per_core, is_at_back=True) if not free_shape.is_empty else None
        if core_plan is None:
            break
        core_plans.append(core_plan)
        core_rectangle = core_plan.rectangle
        free_shape = free_shape.difference(shapely.geometry.box(*core_rectangle).buffer(22.0))
    openings = [opening for core_plan in core_plans for opening in core_plan.openings]
    excluded_rectangles = [rectangle for core_plan in core_plans for rectangle in core_plan.enclosed_rectangles]

    add_plan_slabs(model, [shape] * len(elevations), elevations, openings)
    parts.add_columns(model, perimeter_column_points(shape, COLUMN_SPACING_METERS, 0.7), 0, roof_elevation, 0.75, exclusion_rectangles=excluded_rectangles)
    elevator_total = stair_total = 0
    core_area = 0.0
    for core_plan in core_plans:
        parts.add_core(model, core_plan, elevations, penthouse_height_meters=4.2)
        elevator_total += len(core_plan.elevators)
        stair_total += len(core_plan.stair_rectangles)
        core_area += rectangle_area(core_plan.rectangle)
    if not core_plans:
        model.notes.append("The outline is too small for a core; the building has no stairs or elevators.")

    # Street side: stone walls with punched windows. Courtyard side: glass.
    street_frames = wall_frames(outer_shape)
    front_frame = front_frame_of(street_frames)
    for frame in street_frames:
        is_front = frame is front_frame
        if is_front:
            parts.add_shopfront(model, frame, 0, frame.length_meters, 0, elevations[1], bay_width_meters=COLUMN_SPACING_METERS,
                                pier_material="stone_granite", canopy_depth_meters=1.2)
        parts.add_punched_wall(model, frame, 0, frame.length_meters, parts.storeys_between(elevations, 1 if is_front else 0),
                               bay_width_meters=3.6, wall_material="tile_beige")
    entrance_width = min(4.8, front_frame.length_meters * 0.5)
    parts.add_entrance(model, front_frame, front_frame.length_meters / 2, entrance_width, 0, 3.0)
    if courtyard_shape is not None:
        courtyard_frames = [frame for frame in wall_frames(shape) if courtyard_shape.buffer(0.5).contains(shapely.geometry.Point(frame.point(frame.length_meters / 2, 0)))]
        for frame in courtyard_frames:
            parts.add_curtain_wall(model, frame, 0, frame.length_meters, parts.storeys_between(elevations), module_meters=1.8,
                                   glass_material="glass_clear")
        model.add_shape_slab("Entrance", "paving", courtyard_shape.buffer(-0.1, join_style=2), 0.0, 0.06)
        lawn_shape = courtyard_shape.buffer(-3.0, join_style=2)
        if not lawn_shape.is_empty:
            model.add_shape_slab("Entrance", "planting", lawn_shape, 0.06, 0.3)
            for tree_x, tree_y in interior_column_points(courtyard_shape, 8.0, 4.5)[:12]:
                parts.add_tree(model, tree_x, tree_y, 0.3)

    add_plan_parapet(model, shape, roof_elevation, 1.0, "tile_beige")
    add_plan_roof_finish(model, shape, roof_elevation)
    set_metrics(model, shape.area, [shape.area] * floor_count, roof_elevation + 1.0, elevator_total, stair_total,
                core_area_per_floor_square_meters=core_area)
    plan_notes(model, local_outline)
    return model
