"""Mesh collector and plan helpers for the procedural building templates.

Local building coordinates: metres, Z up, origin at the centre of the footprint at
ground level. X runs along the street frontage, the front of the building faces -Y.
"""

import collections
import math

import mapbox_earcut
import numpy
import shapely
import shapely.geometry
import shapely.geometry.polygon

from station_toolkit.building_templates.coplanar_ranks import COPLANAR_RANK_BY_MATERIAL
from station_toolkit.building_templates.materials import MATERIALS

Rectangle = collections.namedtuple("Rectangle", ["west", "south", "east", "north"])

MINIMUM_SIZE_METERS = 1e-6
# Structural slabs end this far behind the wall line, so that a slab edge never lies in the same plane as a wall face
# (two faces in one plane flicker in every renderer).
SLAB_EDGE_SETBACK_METERS = 0.08
# Faces of two materials in one plane flicker as well (a parapet flush with the wall below it, a floor finish on a slab).
# Every solid is therefore swollen by a hair, by a distance that belongs to its material, so that flush faces of
# different materials end up a few millimetres apart. Materials that share a plane somewhere have different ranks
# (coplanar_ranks.py, measured by building_templates/check_coplanar_faces.py). All swell distances together stay below
# one centimetre, so that the swelling does not bring faces together that were a centimetre or more apart.
SWELL_STEP_METERS = 0.0011
SWELL_DISTANCE_METERS_BY_MATERIAL = {
    material_name: COPLANAR_RANK_BY_MATERIAL.get(material_name, 0) * SWELL_STEP_METERS for material_name in MATERIALS
}
INSCRIBED_RECTANGLE_CELL_COUNT = 48
# Corner order of a box: 0-3 bottom ring and 4-7 top ring, both counter-clockwise seen from above.
BOX_FACES = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


def centered_rectangle(width_meters, depth_meters, center_x=0.0, center_y=0.0):
    return Rectangle(
        center_x - width_meters / 2, center_y - depth_meters / 2,
        center_x + width_meters / 2, center_y + depth_meters / 2,
    )


def rectangle_width(rectangle):
    return rectangle.east - rectangle.west


def rectangle_depth(rectangle):
    return rectangle.north - rectangle.south


def rectangle_area(rectangle):
    return rectangle_width(rectangle) * rectangle_depth(rectangle)


def rectangle_center(rectangle):
    return ((rectangle.west + rectangle.east) / 2, (rectangle.south + rectangle.north) / 2)


def inset_rectangle(rectangle, inset_meters):
    return Rectangle(
        rectangle.west + inset_meters, rectangle.south + inset_meters,
        rectangle.east - inset_meters, rectangle.north - inset_meters,
    )


def is_point_in_rectangles(point_x, point_y, rectangles, margin_meters=0.0):
    for rectangle in rectangles:
        if (rectangle.west - margin_meters <= point_x <= rectangle.east + margin_meters
                and rectangle.south - margin_meters <= point_y <= rectangle.north + margin_meters):
            return True
    return False


def rectangle_minus_openings(rectangle, openings):
    """Rectangles that cover the given rectangle except the openings (floor slab with shafts)."""
    x_breaks = {rectangle.west, rectangle.east}
    y_breaks = {rectangle.south, rectangle.north}
    clipped_openings = []
    for opening in openings:
        clipped_opening = Rectangle(
            max(opening.west, rectangle.west), max(opening.south, rectangle.south),
            min(opening.east, rectangle.east), min(opening.north, rectangle.north),
        )
        if clipped_opening.east - clipped_opening.west > MINIMUM_SIZE_METERS and clipped_opening.north - clipped_opening.south > MINIMUM_SIZE_METERS:
            clipped_openings.append(clipped_opening)
            x_breaks.update((clipped_opening.west, clipped_opening.east))
            y_breaks.update((clipped_opening.south, clipped_opening.north))
    x_breaks = sorted(x_breaks)
    y_breaks = sorted(y_breaks)
    remaining_rectangles = []
    for row_south, row_north in zip(y_breaks[:-1], y_breaks[1:]):
        row_center_y = (row_south + row_north) / 2
        run_start = None
        for cell_west, cell_east in zip(x_breaks[:-1], x_breaks[1:]):
            is_open = is_point_in_rectangles((cell_west + cell_east) / 2, row_center_y, clipped_openings)
            if not is_open and run_start is None:
                run_start = cell_west
            if is_open and run_start is not None:
                remaining_rectangles.append(Rectangle(run_start, row_south, cell_west, row_north))
                run_start = None
        if run_start is not None:
            remaining_rectangles.append(Rectangle(run_start, row_south, x_breaks[-1], row_north))
    return remaining_rectangles


def largest_axis_aligned_rectangle(shape):
    """Largest rectangle with sides along X and Y that fits inside the shape: (west, south, east, north)."""
    west, south, east, north = shape.bounds
    tolerant_shape = shape.buffer(1e-4 * max(east - west, north - south, 1.0))
    x_positions = numpy.linspace(west, east, INSCRIBED_RECTANGLE_CELL_COUNT + 1)
    y_positions = numpy.linspace(south, north, INSCRIBED_RECTANGLE_CELL_COUNT + 1)
    grid_x, grid_y = numpy.meshgrid(x_positions, y_positions)
    is_corner_inside = shapely.contains_xy(tolerant_shape, grid_x, grid_y)
    is_cell_inside = is_corner_inside[:-1, :-1] & is_corner_inside[1:, :-1] & is_corner_inside[:-1, 1:] & is_corner_inside[1:, 1:]

    # Largest rectangle of inside cells: for every row, the largest rectangle under the histogram of inside-cell columns.
    best_cell_count = 0
    best_cells = None
    column_heights = [0] * INSCRIBED_RECTANGLE_CELL_COUNT
    for row_index in range(INSCRIBED_RECTANGLE_CELL_COUNT):
        for column_index in range(INSCRIBED_RECTANGLE_CELL_COUNT):
            column_heights[column_index] = column_heights[column_index] + 1 if is_cell_inside[row_index, column_index] else 0
        open_columns = []
        for column_index in range(INSCRIBED_RECTANGLE_CELL_COUNT + 1):
            current_height = column_heights[column_index] if column_index < INSCRIBED_RECTANGLE_CELL_COUNT else 0
            while open_columns and column_heights[open_columns[-1]] >= current_height:
                rectangle_height = column_heights[open_columns.pop()]
                first_column = open_columns[-1] + 1 if open_columns else 0
                if rectangle_height * (column_index - first_column) > best_cell_count:
                    best_cell_count = rectangle_height * (column_index - first_column)
                    best_cells = (first_column, row_index - rectangle_height + 1, column_index, row_index + 1)
            open_columns.append(column_index)
    if best_cells is None:
        center = shape.representative_point()
        return center.x - 0.5, center.y - 0.5, center.x + 0.5, center.y + 0.5
    sides = [x_positions[best_cells[0]], y_positions[best_cells[1]], x_positions[best_cells[2]], y_positions[best_cells[3]]]

    def fits(candidate_sides):
        return tolerant_shape.contains(shapely.geometry.box(*candidate_sides))

    for _ in range(20):
        if fits(sides):
            break
        center_x, center_y = (sides[0] + sides[2]) / 2, (sides[1] + sides[3]) / 2
        sides = [center_x + (sides[0] - center_x) * 0.97, center_y + (sides[1] - center_y) * 0.97,
                 center_x + (sides[2] - center_x) * 0.97, center_y + (sides[3] - center_y) * 0.97]
    # The cells are coarse: push every side outward as far as it still fits.
    cell_sizes = ((east - west) / INSCRIBED_RECTANGLE_CELL_COUNT, (north - south) / INSCRIBED_RECTANGLE_CELL_COUNT)
    for _ in range(2):
        for side_index, outward_sign in enumerate((-1, -1, 1, 1)):
            fitting_distance, failing_distance = 0.0, 1.5 * cell_sizes[side_index % 2]
            for _ in range(12):
                tried_distance = (fitting_distance + failing_distance) / 2
                tried_sides = list(sides)
                tried_sides[side_index] += outward_sign * tried_distance
                if fits(tried_sides):
                    fitting_distance = tried_distance
                else:
                    failing_distance = tried_distance
            sides[side_index] += outward_sign * fitting_distance
    return tuple(float(side) for side in sides)


def evenly_spaced_positions(start, end, target_spacing_meters):
    """Positions from start to end (both included) with a spacing close to the target."""
    span = end - start
    interval_count = max(1, int(round(span / target_spacing_meters)))
    return [start + span * index / interval_count for index in range(interval_count + 1)]


def bay_count_for(length_meters, target_bay_width_meters):
    return max(1, int(round(length_meters / target_bay_width_meters)))


class Frame:
    """Horizontal local frame: 'along' runs along a wall, 'outward' points out of the building."""

    def __init__(self, origin_x, origin_y, along_x, along_y, outward_x, outward_y, length_meters=0.0):
        self.origin_x = origin_x
        self.origin_y = origin_y
        self.along_x = along_x
        self.along_y = along_y
        self.outward_x = outward_x
        self.outward_y = outward_y
        self.length_meters = length_meters
        self.is_right_handed = (along_x * outward_y - along_y * outward_x) > 0

    def point(self, along_meters, outward_meters):
        return (
            self.origin_x + self.along_x * along_meters + self.outward_x * outward_meters,
            self.origin_y + self.along_y * along_meters + self.outward_y * outward_meters,
        )

    def shifted(self, along_meters=0.0, outward_meters=0.0, length_meters=None):
        origin_x, origin_y = self.point(along_meters, outward_meters)
        return Frame(
            origin_x, origin_y, self.along_x, self.along_y, self.outward_x, self.outward_y,
            self.length_meters - along_meters if length_meters is None else length_meters,
        )


WORLD_FRAME = Frame(0.0, 0.0, 1.0, 0.0, 0.0, 1.0)


def rectangle_frames(rectangle):
    """Wall frames of a rectangle, walking counter-clockwise: front (south), right, back, left."""
    return {
        "front": Frame(rectangle.west, rectangle.south, 1, 0, 0, -1, rectangle_width(rectangle)),
        "right": Frame(rectangle.east, rectangle.south, 0, 1, 1, 0, rectangle_depth(rectangle)),
        "back": Frame(rectangle.east, rectangle.north, -1, 0, 0, 1, rectangle_width(rectangle)),
        "left": Frame(rectangle.west, rectangle.north, 0, -1, -1, 0, rectangle_depth(rectangle)),
    }


def rounded_rectangle_outline(rectangle, corner_radius_meters, segments_per_corner=6):
    """Counter-clockwise outline of a rectangle with rounded corners (one segment per corner = chamfered)."""
    corner_radius = min(corner_radius_meters, rectangle_width(rectangle) / 2 - 0.01, rectangle_depth(rectangle) / 2 - 0.01)
    if corner_radius <= 0.01:
        return [(rectangle.west, rectangle.south), (rectangle.east, rectangle.south), (rectangle.east, rectangle.north), (rectangle.west, rectangle.north)]
    corner_centers = [
        (rectangle.east - corner_radius, rectangle.south + corner_radius, -90.0),
        (rectangle.east - corner_radius, rectangle.north - corner_radius, 0.0),
        (rectangle.west + corner_radius, rectangle.north - corner_radius, 90.0),
        (rectangle.west + corner_radius, rectangle.south + corner_radius, 180.0),
    ]
    outline = []
    for center_x, center_y, start_angle_degrees in corner_centers:
        for segment_index in range(segments_per_corner + 1):
            angle = math.radians(start_angle_degrees + 90.0 * segment_index / segments_per_corner)
            outline.append((center_x + corner_radius * math.cos(angle), center_y + corner_radius * math.sin(angle)))
    return outline


def outline_frames(outline):
    """One wall frame per edge of a counter-clockwise outline."""
    frames = []
    for point_index, start_point in enumerate(outline):
        end_point = outline[(point_index + 1) % len(outline)]
        edge_x = end_point[0] - start_point[0]
        edge_y = end_point[1] - start_point[1]
        edge_length = math.hypot(edge_x, edge_y)
        if edge_length < 1e-4:
            continue
        frames.append(Frame(start_point[0], start_point[1], edge_x / edge_length, edge_y / edge_length,
                            edge_y / edge_length, -edge_x / edge_length, edge_length))
    return frames


def scaled_outline(outline, scale_factor, center_x=0.0, center_y=0.0):
    return [(center_x + (point[0] - center_x) * scale_factor, center_y + (point[1] - center_y) * scale_factor) for point in outline]


def points_along_outline(outline, target_spacing_meters, inset_meters):
    """Evenly spaced points on the outline moved inward by the inset (column positions)."""
    inner_shape = shapely.geometry.Polygon(outline).buffer(-inset_meters, join_style=2)
    if inner_shape.is_empty:
        return []
    boundary = inner_shape.exterior
    point_count = max(4, int(round(boundary.length / target_spacing_meters)))
    return [boundary.interpolate(boundary.length * point_index / point_count).coords[0] for point_index in range(point_count)]


class BuildingModel:
    """Collects the faces of one building, grouped by component and material."""

    def __init__(self, template_key, display_name):
        self.template_key = template_key
        self.display_name = display_name
        self.batches = {}
        self.parameters = {}
        self.metrics = {}
        self.notes = []
        self.has_separated_faces = False

    def separate_coplanar_faces(self):
        """Swells every solid by the small distance of its material (see SWELL_STEP_METERS). Call once, when the model is complete."""
        if self.has_separated_faces:
            return
        self.has_separated_faces = True
        for (_, material_name), batch in self.batches.items():
            swell_distance = SWELL_DISTANCE_METERS_BY_MATERIAL.get(material_name, 0.0)
            if swell_distance <= 0 or not batch["points"] or not batch["face_vertex_counts"]:
                continue
            points = numpy.vstack(batch["points"])
            face_vertex_counts = numpy.asarray(batch["face_vertex_counts"], dtype="int64")
            face_vertex_indices = numpy.asarray(batch["face_vertex_indices"], dtype="int64")
            corner_count = len(face_vertex_indices)
            face_starts = numpy.concatenate(([0], numpy.cumsum(face_vertex_counts)[:-1]))
            face_index_of_corner = numpy.repeat(numpy.arange(len(face_vertex_counts)), face_vertex_counts)
            # Face normals by Newell's method: also right for faces with a concave outline.
            next_corner = numpy.arange(corner_count) + 1
            next_corner[face_starts + face_vertex_counts - 1] = face_starts
            corner_cross_products = numpy.cross(points[face_vertex_indices], points[face_vertex_indices[next_corner]])
            face_normals = numpy.zeros((len(face_vertex_counts), 3))
            numpy.add.at(face_normals, face_index_of_corner, corner_cross_products)
            face_normal_lengths = numpy.linalg.norm(face_normals, axis=1)
            is_face_usable = face_normal_lengths > 1e-9
            face_normals[is_face_usable] /= face_normal_lengths[is_face_usable][:, None]
            is_corner_usable = is_face_usable[face_index_of_corner]
            # The distinct face directions that meet at every point.
            point_and_normal_rows = numpy.column_stack([
                face_vertex_indices[is_corner_usable], numpy.round(face_normals[face_index_of_corner[is_corner_usable]], 3) + 0.0,
            ])
            point_and_normal_rows = numpy.unique(point_and_normal_rows, axis=0)
            point_indices = point_and_normal_rows[:, 0].astype("int64")
            normals = point_and_normal_rows[:, 1:]
            normals /= numpy.linalg.norm(normals, axis=1)[:, None]
            normal_sums = numpy.zeros_like(points)
            numpy.add.at(normal_sums, point_indices, normals)
            normal_counts = numpy.bincount(point_indices, minlength=len(points))
            # Faces at right angles to each other: the point moves by the sum of their directions.
            displacements = normal_sums * swell_distance
            # Other corners: the shortest move that takes every face outward by the swell distance.
            is_point_skewed = numpy.abs((normal_sums ** 2).sum(axis=1) - normal_counts) > 1e-3
            row_starts = numpy.searchsorted(point_indices, numpy.arange(len(points)))
            for normal_count in numpy.unique(normal_counts[is_point_skewed]):
                skewed_points = numpy.nonzero(is_point_skewed & (normal_counts == normal_count))[0]
                normal_stacks = normals[row_starts[skewed_points][:, None] + numpy.arange(normal_count)[None, :]]
                moves = numpy.linalg.pinv(normal_stacks, rcond=1e-3) @ numpy.full((normal_count, 1), swell_distance)
                move_lengths = numpy.linalg.norm(moves[:, :, 0], axis=1)
                # A very sharp corner would move far; keep it within a few swell distances.
                move_limits = numpy.minimum(1.0, 4 * swell_distance / numpy.maximum(move_lengths, 1e-12))
                displacements[skewed_points] = moves[:, :, 0] * move_limits[:, None]
            batch["points"] = [points + displacements]

    def add_polyhedron(self, component, material, points, faces):
        batch = self.batches.setdefault((component, material), {"points": [], "face_vertex_counts": [], "face_vertex_indices": [], "point_count": 0})
        index_offset = batch["point_count"]
        batch["points"].append(numpy.asarray(points, dtype="float64"))
        batch["point_count"] += len(points)
        for face in faces:
            batch["face_vertex_counts"].append(len(face))
            batch["face_vertex_indices"].extend(index_offset + point_index for point_index in face)

    def add_convex_polyhedron(self, component, material, points, faces):
        """Like add_polyhedron, but turns every face so that it looks away from the centre of the solid."""
        point_array = numpy.asarray(points, dtype="float64")
        solid_center = point_array.mean(axis=0)
        outward_faces = []
        for face in faces:
            face_points = point_array[list(face)]
            face_normal = numpy.cross(face_points[1] - face_points[0], face_points[2] - face_points[0])
            if numpy.dot(face_normal, face_points.mean(axis=0) - solid_center) < 0:
                face = tuple(reversed(face))
            outward_faces.append(tuple(face))
        self.add_polyhedron(component, material, point_array, outward_faces)

    def add_frame_box(self, component, material, frame, along_start, along_end, outward_start, outward_end, bottom, top):
        along_start, along_end = min(along_start, along_end), max(along_start, along_end)
        outward_start, outward_end = min(outward_start, outward_end), max(outward_start, outward_end)
        if (along_end - along_start < MINIMUM_SIZE_METERS or outward_end - outward_start < MINIMUM_SIZE_METERS
                or top - bottom < MINIMUM_SIZE_METERS):
            return
        plan_corners = [
            frame.point(along_start, outward_start), frame.point(along_end, outward_start),
            frame.point(along_end, outward_end), frame.point(along_start, outward_end),
        ]
        if not frame.is_right_handed:
            plan_corners.reverse()
        points = [(corner[0], corner[1], bottom) for corner in plan_corners] + [(corner[0], corner[1], top) for corner in plan_corners]
        self.add_polyhedron(component, material, points, BOX_FACES)

    def add_box(self, component, material, west, south, bottom, east, north, top):
        self.add_frame_box(component, material, WORLD_FRAME, west, east, south, north, bottom, top)

    def add_rectangle_box(self, component, material, rectangle, bottom, top):
        self.add_box(component, material, rectangle.west, rectangle.south, bottom, rectangle.east, rectangle.north, top)

    def add_prism(self, component, material, outline_points, bottom, top):
        """Vertical extrusion of a plan outline given counter-clockwise."""
        point_count = len(outline_points)
        if point_count < 3 or top - bottom < MINIMUM_SIZE_METERS:
            return
        points = [(point[0], point[1], bottom) for point in outline_points] + [(point[0], point[1], top) for point in outline_points]
        faces = [tuple(reversed(range(point_count))), tuple(range(point_count, 2 * point_count))]
        for point_index in range(point_count):
            next_index = (point_index + 1) % point_count
            faces.append((point_index, next_index, point_count + next_index, point_count + point_index))
        self.add_polyhedron(component, material, points, faces)

    def add_polygon_slab(self, component, material, outline, bottom, top, openings=()):
        """Horizontal slab with any outline and rectangular openings (shafts)."""
        if top - bottom < MINIMUM_SIZE_METERS:
            return
        shape = shapely.geometry.Polygon(outline)
        if component == "Structure":
            shape = shape.buffer(-SLAB_EDGE_SETBACK_METERS, join_style=2)
        for opening in openings:
            shape = shape.difference(shapely.geometry.box(opening.west, opening.south, opening.east, opening.north))
        self.add_shape_slab(component, material, shape, bottom, top)

    def add_shape_slab(self, component, material, shape, bottom, top):
        """Horizontal slab with the outline (and holes) of a shapely polygon or multi-polygon."""
        if top - bottom < MINIMUM_SIZE_METERS:
            return
        polygons = [shape] if shape.geom_type == "Polygon" else [part for part in getattr(shape, "geoms", []) if part.geom_type == "Polygon"]
        for polygon in polygons:
            if polygon.is_empty or polygon.area < 0.01:
                continue
            polygon = shapely.geometry.polygon.orient(polygon, 1.0)
            rings = [list(polygon.exterior.coords)[:-1]] + [list(interior.coords)[:-1] for interior in polygon.interiors]
            plan_points = [point for ring in rings for point in ring]
            ring_end_indices = numpy.cumsum([len(ring) for ring in rings]).astype("uint32")
            triangle_indices = mapbox_earcut.triangulate_float64(numpy.asarray(plan_points, dtype="float64"), ring_end_indices).reshape(-1, 3)
            point_count = len(plan_points)
            points = [(point[0], point[1], bottom) for point in plan_points] + [(point[0], point[1], top) for point in plan_points]
            faces = []
            for first_index, second_index, third_index in triangle_indices.tolist():
                first_point, second_point, third_point = plan_points[first_index], plan_points[second_index], plan_points[third_index]
                signed_area = ((second_point[0] - first_point[0]) * (third_point[1] - first_point[1])
                               - (second_point[1] - first_point[1]) * (third_point[0] - first_point[0]))
                if signed_area < 0:
                    second_index, third_index = third_index, second_index
                faces.append((point_count + first_index, point_count + second_index, point_count + third_index))
                faces.append((third_index, second_index, first_index))
            ring_start = 0
            for ring in rings:
                for ring_point_index in range(len(ring)):
                    current_index = ring_start + ring_point_index
                    next_index = ring_start + (ring_point_index + 1) % len(ring)
                    faces.append((current_index, next_index, point_count + next_index, point_count + current_index))
                ring_start += len(ring)
            self.add_polyhedron(component, material, points, faces)

    def add_cylinder(self, component, material, center_x, center_y, radius_meters, bottom, top, segment_count=24):
        outline_points = [
            (center_x + radius_meters * math.cos(2 * math.pi * segment_index / segment_count),
             center_y + radius_meters * math.sin(2 * math.pi * segment_index / segment_count))
            for segment_index in range(segment_count)
        ]
        self.add_prism(component, material, outline_points, bottom, top)

    def add_arc_wall(self, component, material, center_x, center_y, inner_radius_meters, outer_radius_meters,
                     start_angle_radians, end_angle_radians, bottom, top, segment_count=16):
        """Curved wall segment (part of a ring)."""
        angles = [start_angle_radians + (end_angle_radians - start_angle_radians) * segment_index / segment_count
                  for segment_index in range(segment_count + 1)]
        outer_points = [(center_x + outer_radius_meters * math.cos(angle), center_y + outer_radius_meters * math.sin(angle)) for angle in angles]
        inner_points = [(center_x + inner_radius_meters * math.cos(angle), center_y + inner_radius_meters * math.sin(angle)) for angle in reversed(angles)]
        self.add_prism(component, material, outer_points + inner_points, bottom, top)

    def add_inclined_slab(self, component, material, start_point, end_point, width_meters, thickness_meters):
        """Slab whose top surface runs from start_point to end_point (x, y, z), e.g. a stair flight."""
        run_x = end_point[0] - start_point[0]
        run_y = end_point[1] - start_point[1]
        horizontal_length = math.hypot(run_x, run_y)
        if horizontal_length < MINIMUM_SIZE_METERS or width_meters < MINIMUM_SIZE_METERS:
            return
        right_x = run_y / horizontal_length * width_meters / 2
        right_y = -run_x / horizontal_length * width_meters / 2
        top_ring = [
            (start_point[0] + right_x, start_point[1] + right_y, start_point[2]),
            (end_point[0] + right_x, end_point[1] + right_y, end_point[2]),
            (end_point[0] - right_x, end_point[1] - right_y, end_point[2]),
            (start_point[0] - right_x, start_point[1] - right_y, start_point[2]),
        ]
        bottom_ring = [(point[0], point[1], point[2] - thickness_meters) for point in top_ring]
        self.add_polyhedron(component, material, bottom_ring + top_ring, BOX_FACES)

    def triangle_count(self):
        return sum(
            sum(face_vertex_count - 2 for face_vertex_count in batch["face_vertex_counts"])
            for batch in self.batches.values()
        )

    def bounding_box(self):
        all_points = numpy.vstack([numpy.vstack(batch["points"]) for batch in self.batches.values()])
        return all_points.min(axis=0), all_points.max(axis=0)
