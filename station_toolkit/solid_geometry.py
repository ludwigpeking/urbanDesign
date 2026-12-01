"""Plan geometry -> mesh arrays (prisms and flat sheets), using shapely + earcut."""

import mapbox_earcut
import numpy
import shapely
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.geometry.polygon import orient


def iterate_polygons(geometry):
    if geometry is None or geometry.is_empty:
        return
    if isinstance(geometry, Polygon):
        yield geometry
    elif hasattr(geometry, "geoms"):
        for member_geometry in geometry.geoms:
            yield from iterate_polygons(member_geometry)


def polygon_from_points(point_list):
    """Outline points (not repeated at the end) -> valid polygon geometry, or None."""
    if point_list is None or len(point_list) < 3:
        return None
    polygon = Polygon(point_list)
    if not polygon.is_valid:
        polygon = shapely.make_valid(polygon)
    polygon_parts = [part for part in iterate_polygons(polygon) if part.area > 0.01]
    if not polygon_parts:
        return None
    return polygon_parts[0] if len(polygon_parts) == 1 else MultiPolygon(polygon_parts)


def polygon_from_record(record):
    """A site-layer record with 'exterior' / 'interiors' -> shapely polygon."""
    polygon = Polygon(record["exterior"], record.get("interiors") or [])
    if not polygon.is_valid:
        polygon = shapely.make_valid(polygon)
    return polygon


def ribbon_from_center_line(point_list, width_meters):
    """Centre line + width -> polygon with square ends and mitred corners."""
    if point_list is None or len(point_list) < 2 or width_meters <= 0:
        return None
    ribbon = LineString(point_list).buffer(
        width_meters / 2.0, cap_style="flat", join_style="mitre", mitre_limit=2.0
    )
    return None if ribbon.is_empty else ribbon


def marker_disc(position, radius_meters):
    return Point(position).buffer(radius_meters, quad_segs=6)


def _ring_vertices(ring):
    return numpy.asarray(ring.coords[:-1], dtype=numpy.float64)[:, :2]


def triangulate_polygon(polygon):
    """Return (vertices [n,2], triangles [m,3]) with counter-clockwise triangles."""
    oriented_polygon = orient(polygon, sign=1.0)
    ring_vertex_arrays = [_ring_vertices(oriented_polygon.exterior)]
    ring_vertex_arrays.extend(_ring_vertices(interior) for interior in oriented_polygon.interiors)
    ring_vertex_arrays = [ring for ring in ring_vertex_arrays if len(ring) >= 3]
    if not ring_vertex_arrays:
        return numpy.zeros((0, 2)), numpy.zeros((0, 3), dtype=numpy.int32), []
    vertices = numpy.vstack(ring_vertex_arrays)
    ring_end_indices = numpy.cumsum([len(ring) for ring in ring_vertex_arrays]).astype(numpy.uint32)
    triangles = mapbox_earcut.triangulate_float64(vertices, ring_end_indices).reshape(-1, 3).astype(numpy.int64)
    if len(triangles):
        first_corners = vertices[triangles[:, 0]]
        second_corners = vertices[triangles[:, 1]]
        third_corners = vertices[triangles[:, 2]]
        doubled_signed_areas = (
            (second_corners[:, 0] - first_corners[:, 0]) * (third_corners[:, 1] - first_corners[:, 1])
            - (second_corners[:, 1] - first_corners[:, 1]) * (third_corners[:, 0] - first_corners[:, 0])
        )
        clockwise_rows = doubled_signed_areas < 0
        triangles[clockwise_rows] = triangles[clockwise_rows][:, ::-1]
        triangles = triangles[numpy.abs(doubled_signed_areas) > 1e-9]
    ring_sizes = [len(ring) for ring in ring_vertex_arrays]
    return vertices, triangles, ring_sizes


class MeshBuilder:
    """Accumulates faces of several prisms / sheets into one mesh."""

    def __init__(self):
        self.point_blocks = []
        self.face_vertex_counts = []
        self.face_vertex_indices = []
        self.point_count = 0

    @property
    def is_empty(self):
        return self.point_count == 0

    def add_prism(self, geometry, bottom_elevation_meters, top_elevation_meters):
        for polygon in iterate_polygons(geometry):
            self._add_single_prism(polygon, bottom_elevation_meters, top_elevation_meters)

    def add_sheet(self, geometry, elevation_meters):
        for polygon in iterate_polygons(geometry):
            vertices, triangles, _ = triangulate_polygon(polygon)
            if not len(triangles):
                continue
            sheet_points = numpy.column_stack([vertices, numpy.full(len(vertices), elevation_meters)])
            self.point_blocks.append(sheet_points)
            for triangle in triangles:
                self.face_vertex_counts.append(3)
                self.face_vertex_indices.extend((triangle + self.point_count).tolist())
            self.point_count += len(vertices)

    def add_triangles(self, triangle_corners):
        """Triangles given as an N x 9 array (three corners with x, y, z each)."""
        corner_points = numpy.asarray(triangle_corners, dtype=numpy.float64).reshape(-1, 3)
        if not len(corner_points):
            return
        self.point_blocks.append(corner_points)
        self.face_vertex_counts.extend([3] * (len(corner_points) // 3))
        self.face_vertex_indices.extend(range(self.point_count, self.point_count + len(corner_points)))
        self.point_count += len(corner_points)

    def _add_single_prism(self, polygon, bottom_elevation_meters, top_elevation_meters):
        vertices, triangles, ring_sizes = triangulate_polygon(polygon)
        if not len(triangles):
            return
        ring_vertex_count = len(vertices)
        bottom_points = numpy.column_stack([vertices, numpy.full(ring_vertex_count, bottom_elevation_meters)])
        top_points = numpy.column_stack([vertices, numpy.full(ring_vertex_count, top_elevation_meters)])
        self.point_blocks.append(bottom_points)
        self.point_blocks.append(top_points)
        bottom_offset = self.point_count
        top_offset = self.point_count + ring_vertex_count

        for triangle in triangles:
            self.face_vertex_counts.append(3)
            self.face_vertex_indices.extend((triangle + top_offset).tolist())
            self.face_vertex_counts.append(3)
            self.face_vertex_indices.extend((triangle[::-1] + bottom_offset).tolist())

        ring_start = 0
        for ring_size in ring_sizes:
            for index_in_ring in range(ring_size):
                current_vertex = ring_start + index_in_ring
                next_vertex = ring_start + (index_in_ring + 1) % ring_size
                self.face_vertex_counts.append(4)
                self.face_vertex_indices.extend([
                    bottom_offset + current_vertex, bottom_offset + next_vertex,
                    top_offset + next_vertex, top_offset + current_vertex,
                ])
            ring_start += ring_size
        self.point_count += 2 * ring_vertex_count

    def points(self):
        if not self.point_blocks:
            return numpy.zeros((0, 3))
        return numpy.vstack(self.point_blocks)
