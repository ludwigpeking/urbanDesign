"""Infill modules: let a rectangular building template fill an outline of any shape.

The template itself (with its core, stairs, elevators and escalators) is built as a rectangle inside the outline.
Every part of the outline that the rectangle leaves over - usually a triangle or a wedge - becomes an infill module:
floor slabs at the floor levels of the template, columns, a roof, and on its outer edges the same wall type that the
template has on the side where the module joins it. The template wall is left open where a module joins, so that the
floors run through.

All coordinates here are in the local frame of the template (origin at the centre of the rectangle, front at -Y).
"""

import collections
import inspect

import numpy
import shapely
import shapely.geometry

from station_toolkit.building_templates import catalogue, parts
from station_toolkit.building_templates.geometry import (
    SLAB_EDGE_SETBACK_METERS, Rectangle, centered_rectangle, outline_frames, rectangle_frames,
)

MINIMUM_MODULE_AREA_SQUARE_METERS = 6.0
MINIMUM_MODULE_THICKNESS_METERS = 0.6
MINIMUM_WALL_LENGTH_METERS = 0.3
WALL_LINE_TOLERANCE_METERS = 0.3
SIDE_NAMES = ("front", "right", "back", "left")
INFILL_SLAB_THICKNESS_METERS = 0.25
INFILL_COLUMN_SPACING_METERS = 7.2
INFILL_COLUMN_SIZE_METERS = 0.6
INFILL_COLUMN_INSET_METERS = 0.9
INFILL_PARAPET_HEIGHT_METERS = 0.9

FacadeCall = collections.namedtuple("FacadeCall", ["facade_function", "frame", "along_start", "along_end", "arguments", "options"])
InfillModule = collections.namedtuple("InfillModule", ["shape", "contact_stretches_by_side", "outer_frames"])


def position_on_side(frame, side_frame):
    """Where a wall frame sits on the line of a side frame: (position of the frame origin, direction +1 or -1), or None."""
    if frame.outward_x * side_frame.outward_x + frame.outward_y * side_frame.outward_y < 0.999:
        return None
    offset_x = frame.origin_x - side_frame.origin_x
    offset_y = frame.origin_y - side_frame.origin_y
    if abs(offset_x * side_frame.outward_x + offset_y * side_frame.outward_y) > WALL_LINE_TOLERANCE_METERS:
        return None
    direction = 1.0 if frame.along_x * side_frame.along_x + frame.along_y * side_frame.along_y > 0 else -1.0
    return offset_x * side_frame.along_x + offset_y * side_frame.along_y, direction


class FacadeRecorder:
    """Notes every wall the template builds, and leaves the walls open where infill modules join the rectangle."""

    def __init__(self, side_frames, modules):
        self.calls = []
        self.open_stretches = [
            (side_frames[side_name], stretch_start, stretch_end)
            for module in modules
            for side_name, stretches in module.contact_stretches_by_side.items()
            for stretch_start, stretch_end in stretches
        ]

    def record(self, facade_function, frame, along_start, along_end, arguments, options):
        self.calls.append(FacadeCall(facade_function, frame, along_start, along_end, arguments, options))
        built_stretches = [(along_start, along_end)]
        for side_frame, open_start, open_end in self.open_stretches:
            position = position_on_side(frame, side_frame)
            if position is None:
                continue
            origin_position, direction = position
            gap_start, gap_end = sorted(((open_start - origin_position) * direction, (open_end - origin_position) * direction))
            remaining_stretches = []
            for stretch_start, stretch_end in built_stretches:
                if gap_end <= stretch_start or gap_start >= stretch_end:
                    remaining_stretches.append((stretch_start, stretch_end))
                    continue
                remaining_stretches.append((stretch_start, gap_start))
                remaining_stretches.append((gap_end, stretch_end))
            built_stretches = [stretch for stretch in remaining_stretches if stretch[1] - stretch[0] >= MINIMUM_WALL_LENGTH_METERS]
        return built_stretches


def polygons_of(shape):
    if shape.is_empty:
        return []
    if shape.geom_type == "Polygon":
        return [shape]
    return [part for part in getattr(shape, "geoms", []) if part.geom_type == "Polygon" and not part.is_empty]


def plan_infill_modules(local_outline, body_rectangle):
    """The parts of the outline outside the template rectangle that are large enough to build."""
    footprint = shapely.geometry.Polygon(local_outline)
    if not footprint.is_valid:
        footprint = max(polygons_of(footprint.buffer(0)), key=lambda polygon: polygon.area, default=None)
        if footprint is None:
            return []
    body_shape = shapely.geometry.box(*body_rectangle)
    side_frames = rectangle_frames(body_rectangle)
    modules = []
    for piece in polygons_of(footprint.difference(body_shape)):
        piece = shapely.geometry.polygon.orient(piece.simplify(0.02), 1.0)
        if piece.is_empty or piece.area < MINIMUM_MODULE_AREA_SQUARE_METERS:
            continue
        if 2 * piece.area / piece.length < MINIMUM_MODULE_THICKNESS_METERS:
            continue
        contact_stretches_by_side = {}
        for side_name, side_frame in side_frames.items():
            side_line = shapely.geometry.LineString([side_frame.point(0, 0), side_frame.point(side_frame.length_meters, 0)])
            shared_lines = piece.boundary.intersection(side_line.buffer(0.02, cap_style=2))
            stretches = []
            for shared_line in getattr(shared_lines, "geoms", [shared_lines]):
                if shared_line.is_empty or shared_line.geom_type != "LineString":
                    continue
                positions = [
                    (point_x - side_frame.origin_x) * side_frame.along_x + (point_y - side_frame.origin_y) * side_frame.along_y
                    for point_x, point_y in shared_line.coords
                ]
                if max(positions) - min(positions) >= MINIMUM_WALL_LENGTH_METERS:
                    stretches.append((max(0.0, min(positions)), min(side_frame.length_meters, max(positions))))
            if stretches:
                contact_stretches_by_side[side_name] = stretches
        outer_frames = []
        for frame in outline_frames(list(piece.exterior.coords)[:-1]):
            edge_middle = shapely.geometry.Point(frame.point(frame.length_meters / 2, 0))
            if body_shape.boundary.distance(edge_middle) > 0.03:
                outer_frames.append(frame)
        modules.append(InfillModule(piece, contact_stretches_by_side, outer_frames))
    return modules


def vertical_parts(call):
    """(storeys, bottom, top) of a recorded wall; storeys is empty for a wall without floor divisions."""
    bound_arguments = inspect.signature(call.facade_function).bind(
        None, call.frame, call.along_start, call.along_end, *call.arguments, **call.options
    ).arguments
    storeys = list(bound_arguments.get("storeys") or [])
    if storeys:
        return storeys, storeys[0][0], storeys[-1][1]
    if "bottom" in bound_arguments and "top" in bound_arguments:
        return [], bound_arguments["bottom"], bound_arguments["top"]
    return [], 0.0, 0.0


def walls_for_module(module, calls, side_frames):
    """The recorded template walls that the outer edges of a module repeat: the walls of the side it joins."""
    joined_side_names = sorted(
        module.contact_stretches_by_side,
        key=lambda side_name: -sum(stretch_end - stretch_start for stretch_start, stretch_end in module.contact_stretches_by_side[side_name]),
    )
    candidates = []
    blank_wall_candidates = []
    for side_name in joined_side_names + [side_name for side_name in ("right", "left", "back", "front") if side_name not in joined_side_names]:
        side_frame = side_frames[side_name]
        contact_stretches = module.contact_stretches_by_side.get(side_name, [(0.0, side_frame.length_meters)])
        for call in calls:
            position = position_on_side(call.frame, side_frame)
            if position is None:
                continue
            origin_position, direction = position
            wall_start, wall_end = sorted((origin_position + direction * call.along_start, origin_position + direction * call.along_end))
            shared_length = sum(max(0.0, min(wall_end, stretch_end) - max(wall_start, stretch_start)) for stretch_start, stretch_end in contact_stretches)
            if shared_length > 0.2:
                candidates.append((shared_length, call))
        # A side with only blank walls (a party wall) is passed over while another side offers walls with windows.
        if any(vertical_parts(call)[0] for _, call in candidates):
            break
        blank_wall_candidates = blank_wall_candidates or candidates
        candidates = []
    candidates = candidates or blank_wall_candidates
    if not candidates:
        # A template without straight walls on its sides: repeat its longest walls.
        candidates = [(call.along_end - call.along_start, call) for call in calls]
    chosen_calls = []
    chosen_ranges = []
    for _, call in sorted(candidates, key=lambda candidate: -candidate[0]):
        _, bottom, top = vertical_parts(call)
        if top - bottom < 0.1:
            continue
        if all(min(top, chosen_top) - max(bottom, chosen_bottom) <= 0.1 for chosen_bottom, chosen_top in chosen_ranges):
            chosen_calls.append(call)
            chosen_ranges.append((bottom, top))
    return chosen_calls


def structural_levels(model):
    """Heights at which the template has structural slab surfaces."""
    height_arrays = [numpy.vstack(batch["points"])[:, 2] for (component, _), batch in model.batches.items() if component == "Structure" and batch["points"]]
    return numpy.unique(numpy.round(numpy.concatenate(height_arrays), 2)) if height_arrays else numpy.zeros(0)


def floor_levels_for(chosen_calls, all_calls, slab_levels):
    wall_bottom = min(vertical_parts(call)[1] for call in chosen_calls)
    wall_top = max(vertical_parts(call)[2] for call in chosen_calls)
    levels = {level for call in chosen_calls for storey in vertical_parts(call)[0] for level in storey}
    if not levels:
        levels = {
            level for call in all_calls for storey in vertical_parts(call)[0] for level in storey
            if wall_bottom - 0.01 <= level <= wall_top + 0.01
        }
    levels = sorted({round(level, 3) for level in levels})
    # A level counts as a floor only where the template has a slab (the top of a roof screen is not a floor).
    floor_levels = [level for level in levels if len(slab_levels) and numpy.min(numpy.abs(slab_levels - level)) < 0.03]
    if len(floor_levels) < 2:
        floor_levels = levels
    if len(floor_levels) < 2:
        floor_levels = [wall_bottom, wall_top]
    return floor_levels, wall_top


def remove_faces_inside(model, shape, top_elevation):
    """Drops template faces that would stand inside an infill module (balconies, canopies, signs, trees on that side)."""
    for batch_key in list(model.batches):
        batch = model.batches[batch_key]
        face_vertex_counts = numpy.asarray(batch["face_vertex_counts"], dtype="int64")
        if not len(face_vertex_counts):
            continue
        points = numpy.vstack(batch["points"])
        face_vertex_indices = numpy.asarray(batch["face_vertex_indices"], dtype="int64")
        face_starts = numpy.concatenate(([0], numpy.cumsum(face_vertex_counts)[:-1]))
        face_centers = numpy.add.reduceat(points[face_vertex_indices], face_starts, axis=0) / face_vertex_counts[:, None]
        is_removed = shapely.contains_xy(shape, face_centers[:, 0], face_centers[:, 1]) & (face_centers[:, 2] < top_elevation)
        if not is_removed.any():
            continue
        if is_removed.all():
            del model.batches[batch_key]
            continue
        batch["points"] = [points]
        batch["face_vertex_counts"] = face_vertex_counts[~is_removed].tolist()
        batch["face_vertex_indices"] = face_vertex_indices[numpy.repeat(~is_removed, face_vertex_counts)].tolist()


def add_shape_slab(model, component, material, shape, body_rectangle, bottom, top):
    for polygon in polygons_of(shape):
        if polygon.area < 0.05:
            continue
        polygon = shapely.geometry.polygon.orient(polygon, 1.0)
        # Only a module that surrounds the template has a hole, and that hole is the template rectangle.
        openings = [body_rectangle] if len(polygon.interiors) else []
        model.add_polygon_slab(component, material, list(polygon.exterior.coords)[:-1], bottom, top, openings)


def add_infill_module(model, module, chosen_calls, floor_levels, wall_top, body_rectangle):
    body_shape = shapely.geometry.box(*body_rectangle)
    # The floor ends behind the wall face on the outer edges and runs up to the slab edge of the template.
    whole_floor = module.shape.union(body_shape).buffer(-SLAB_EDGE_SETBACK_METERS, join_style=2)
    slab_body_rectangle = Rectangle(
        body_rectangle.west + SLAB_EDGE_SETBACK_METERS, body_rectangle.south + SLAB_EDGE_SETBACK_METERS,
        body_rectangle.east - SLAB_EDGE_SETBACK_METERS, body_rectangle.north - SLAB_EDGE_SETBACK_METERS,
    )
    slab_shape = whole_floor.difference(shapely.geometry.box(*slab_body_rectangle)).intersection(module.shape.buffer(SLAB_EDGE_SETBACK_METERS + 0.01, join_style=2))
    roof_elevation = floor_levels[-1]
    for floor_level in floor_levels:
        add_shape_slab(model, "InfillStructure", "concrete", slab_shape, slab_body_rectangle, floor_level - INFILL_SLAB_THICKNESS_METERS, floor_level)
    add_shape_slab(model, "InfillRoof", "roof_membrane", slab_shape, slab_body_rectangle, roof_elevation, roof_elevation + 0.04)

    column_points = []
    for column_line_shape in polygons_of(module.shape.buffer(-INFILL_COLUMN_INSET_METERS, join_style=2)):
        column_line = column_line_shape.exterior
        column_count = max(3, int(round(column_line.length / INFILL_COLUMN_SPACING_METERS)))
        for column_index in range(column_count):
            column_point = column_line.interpolate(column_line.length * column_index / column_count)
            if body_shape.distance(column_point) > 0.6:
                column_points.append((column_point.x, column_point.y))
    parts.add_columns(model, column_points, floor_levels[0], roof_elevation - INFILL_SLAB_THICKNESS_METERS, INFILL_COLUMN_SIZE_METERS,
                      component="InfillStructure")

    for frame in module.outer_frames:
        if frame.length_meters < MINIMUM_WALL_LENGTH_METERS:
            continue
        for call in chosen_calls:
            call.facade_function(model, frame, 0.0, frame.length_meters, *call.arguments, **call.options)
        if wall_top < roof_elevation + 0.3:
            model.add_frame_box("InfillRoof", "concrete", frame, 0, frame.length_meters, -0.25, 0,
                                roof_elevation, roof_elevation + INFILL_PARAPET_HEIGHT_METERS)
            model.add_frame_box("InfillRoof", "aluminium", frame, -0.02, frame.length_meters + 0.02, -0.27, 0.03,
                                roof_elevation + INFILL_PARAPET_HEIGHT_METERS, roof_elevation + INFILL_PARAPET_HEIGHT_METERS + 0.04)


def build_with_infill(template_key, width_meters, depth_meters, floor_count, random_seed, local_outline):
    """The template as a rectangle of the given size, plus infill modules up to the outline."""
    (used_width, used_depth, _), _ = catalogue.resolve_size(template_key, width_meters, depth_meters, floor_count)
    body_rectangle = centered_rectangle(used_width, used_depth)
    side_frames = rectangle_frames(body_rectangle)
    modules = plan_infill_modules(local_outline, body_rectangle)
    recorder = FacadeRecorder(side_frames, modules)
    parts.facade_context.recorder = recorder
    try:
        model = catalogue.build_template(template_key, width_meters, depth_meters, floor_count, random_seed, is_complete=False)
    finally:
        parts.facade_context.recorder = None

    slab_levels = structural_levels(model)
    planned_modules = []
    for module in modules:
        chosen_calls = walls_for_module(module, recorder.calls, side_frames)
        if not chosen_calls:
            model.notes.append("An infill module was left out: this template has no wall type to repeat.")
            continue
        floor_levels, wall_top = floor_levels_for(chosen_calls, recorder.calls, slab_levels)
        planned_modules.append((module, chosen_calls, floor_levels, wall_top))
    for module, _, floor_levels, wall_top in planned_modules:
        remove_faces_inside(model, module.shape.buffer(-0.05), max(wall_top, floor_levels[-1]) + 0.5)
    infill_floor_area = 0.0
    for module, chosen_calls, floor_levels, wall_top in planned_modules:
        add_infill_module(model, module, chosen_calls, floor_levels, wall_top, body_rectangle)
        infill_floor_area += module.shape.area * (len(floor_levels) - 1)
    model.parameters["infill_module_count"] = len(planned_modules)
    model.parameters["infill_footprint_area_square_meters"] = round(sum(module.shape.area for module, _, _, _ in planned_modules), 1)
    model.parameters["infill_floor_area_square_meters"] = round(infill_floor_area, 1)
    model.separate_coplanar_faces()
    return model
