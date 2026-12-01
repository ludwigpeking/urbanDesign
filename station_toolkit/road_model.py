"""Existing roads of a site as a 3D model, with the ramps of the interchanges.

The map data gives every road a centre line, a class, a bridge mark and a
"layer" number that only says which road passes over which. Heights are worked
out from that:

1. Where two roads cross without a shared point, the one with the higher layer
   passes over the other with a clear height plus the depth of its deck.
2. A bridge keeps the height of its highest crossing along its whole length and
   comes down to an abutment where it meets a road on the ground.
3. No road is steeper than the gradient limit of its class. Whatever joins a
   raised road is lifted as far as this limit demands, so the ramps appear on
   the approach roads.

Tunnels and roads below ground are left out.
"""

import heapq
import json
import math
import struct

import numpy
from shapely import STRtree
from shapely.geometry import LineString, Point

from station_toolkit.building_templates.materials import MATERIALS

PATH_CLASSES = {"pedestrian", "footway", "path", "cycleway", "steps"}
LEFT_OUT_CLASSES = {"construction", "proposed", "platform", "corridor", "elevator"}

VEHICLE_GRADIENT_LIMIT = 0.055
PATH_GRADIENT_LIMIT = 0.12
STEPS_GRADIENT_LIMIT = 0.6

CLEAR_HEIGHT_OVER_VEHICLES_METERS = 5.0
CLEAR_HEIGHT_OVER_PATHS_METERS = 3.0
CLEAR_HEIGHT_OVER_RAIL_METERS = 6.5
VEHICLE_DECK_DEPTH_METERS = 1.5
PATH_DECK_DEPTH_METERS = 0.6
ABUTMENT_HEIGHT_METERS = 2.0
HIGHEST_ALLOWED_ROAD_METERS = 45.0

LONGEST_SEGMENT_METERS = 10.0
SHARED_POINT_TOLERANCE_METERS = 0.6

RAISED_HEIGHT_THRESHOLD_METERS = 0.4
PARAPET_HEIGHT_METERS = 0.9
VEHICLE_SURFACE_LIFT_METERS = 0.12
PATH_SURFACE_LIFT_METERS = 0.08
PIER_SPACING_METERS = 30.0
PIER_LEAST_HEIGHT_METERS = 2.5

SURFACE_MATERIAL_VEHICLES = "asphalt"
SURFACE_MATERIAL_PATHS = "paving"
STRUCTURE_MATERIAL = "concrete"


class RoadWay:
    """One road centre line with the node of the road network at each of its points."""

    def __init__(self, record):
        self.osm_id = record["osm_id"]
        self.name = record.get("name_local") or record.get("name")
        self.highway_class = record["highway_class"]
        self.width_meters = float(record["width_meters"])
        self.layer = record["layer"]
        self.is_bridge = bool(record["is_bridge"])
        self.is_path = self.highway_class in PATH_CLASSES
        self.is_raised = self.is_bridge or self.layer >= 1
        # Which road passes over which: a bridge without a layer number still passes over the ground.
        self.crossing_rank = self.layer + (0.5 if self.is_bridge and self.layer == 0 else 0.0)
        if self.highway_class == "steps":
            self.gradient_limit = STEPS_GRADIENT_LIMIT
        elif self.is_path:
            self.gradient_limit = PATH_GRADIENT_LIMIT
        else:
            self.gradient_limit = VEHICLE_GRADIENT_LIMIT
        self.deck_depth_meters = PATH_DECK_DEPTH_METERS if self.is_path else VEHICLE_DECK_DEPTH_METERS
        self.points = [tuple(point) for point in record["points"]]
        self.node_keys = [(round(point[0], 2), round(point[1], 2)) for point in self.points]
        self.node_indices = []
        self.heights_meters = []

    def insert_point(self, point, node_key):
        """Put a point on the centre line where it lies, with its own node."""
        best_segment_index = None
        best_distance = None
        for segment_index in range(len(self.points) - 1):
            distance = LineString([self.points[segment_index], self.points[segment_index + 1]]).distance(Point(point))
            if best_distance is None or distance < best_distance:
                best_distance = distance
                best_segment_index = segment_index
        self.points.insert(best_segment_index + 1, tuple(point))
        self.node_keys.insert(best_segment_index + 1, node_key)

    def subdivide(self, way_index):
        new_points = [self.points[0]]
        new_node_keys = [self.node_keys[0]]
        for segment_index in range(len(self.points) - 1):
            start_point = self.points[segment_index]
            end_point = self.points[segment_index + 1]
            segment_length = math.dist(start_point, end_point)
            part_count = max(1, math.ceil(segment_length / LONGEST_SEGMENT_METERS))
            for part_index in range(1, part_count):
                fraction = part_index / part_count
                new_points.append((
                    start_point[0] + fraction * (end_point[0] - start_point[0]),
                    start_point[1] + fraction * (end_point[1] - start_point[1]),
                ))
                new_node_keys.append(("subdivision", way_index, segment_index, part_index))
            new_points.append(end_point)
            new_node_keys.append(self.node_keys[segment_index + 1])
        self.points = new_points
        self.node_keys = new_node_keys


def _iterate_points(geometry):
    if geometry.is_empty:
        return
    if geometry.geom_type == "Point":
        yield (geometry.x, geometry.y)
    elif hasattr(geometry, "geoms"):
        for member_geometry in geometry.geoms:
            yield from _iterate_points(member_geometry)


def _is_near_shared_point(point, first_way, shared_keys):
    for node_key, way_point in zip(first_way.node_keys, first_way.points):
        if node_key in shared_keys and math.dist(point, way_point) < SHARED_POINT_TOLERANCE_METERS:
            return True
    return False


def _clear_height_over(lower_way):
    return CLEAR_HEIGHT_OVER_PATHS_METERS if lower_way.is_path else CLEAR_HEIGHT_OVER_VEHICLES_METERS


def _find_crossings(ways, rail_tracks):
    """Insert a point into both roads wherever one passes over the other.

    Returns [(upper node key, lower node key or None, height of the upper road above the lower one)].
    """
    lines = [LineString(way.points) for way in ways]
    tree = STRtree(lines)
    crossings = []
    for first_index, second_index in zip(*tree.query(lines, predicate="intersects")):
        if first_index >= second_index:
            continue
        first_way = ways[first_index]
        second_way = ways[second_index]
        if first_way.crossing_rank == second_way.crossing_rank:
            continue
        shared_keys = set(first_way.node_keys) & set(second_way.node_keys)
        upper_way, lower_way = (first_way, second_way) if first_way.crossing_rank > second_way.crossing_rank else (second_way, first_way)
        for point in _iterate_points(lines[first_index].intersection(lines[second_index])):
            if _is_near_shared_point(point, first_way, shared_keys):
                continue
            crossing_index = len(crossings)
            upper_key = ("crossing", crossing_index, "upper")
            lower_key = ("crossing", crossing_index, "lower")
            upper_way.insert_point(point, upper_key)
            lower_way.insert_point(point, lower_key)
            crossings.append((upper_key, lower_key, _clear_height_over(lower_way) + upper_way.deck_depth_meters))

    rail_lines = [
        LineString(track["points"]) for track in rail_tracks
        if not track["is_tunnel"] and track["kind"] != "subway" and track["layer"] == 0
    ]
    if rail_lines:
        rail_tree = STRtree(rail_lines)
        for way_index, rail_index in zip(*rail_tree.query(lines, predicate="intersects")):
            way = ways[way_index]
            if way.crossing_rank <= 0:
                continue
            for point in _iterate_points(lines[way_index].intersection(rail_lines[rail_index])):
                upper_key = ("crossing", len(crossings), "upper")
                way.insert_point(point, upper_key)
                crossings.append((upper_key, None, CLEAR_HEIGHT_OVER_RAIL_METERS + way.deck_depth_meters))
    return crossings


def _spread_heights(least_heights, neighbours):
    """Lowest heights that respect every least height and the gradient limits (neighbours: node -> [(node, height change allowed)])."""
    heights = list(least_heights)
    queue = [(-height, node_index) for node_index, height in enumerate(heights) if height > 0]
    heapq.heapify(queue)
    while queue:
        negative_height, node_index = heapq.heappop(queue)
        if -negative_height < heights[node_index]:
            continue
        for neighbour_index, allowed_height_change in neighbours[node_index]:
            neighbour_height = heights[node_index] - allowed_height_change
            if neighbour_height > heights[neighbour_index]:
                heights[neighbour_index] = neighbour_height
                heapq.heappush(queue, (-neighbour_height, neighbour_index))
    return heights


def _fill_dips(heights, raised_neighbours, raised_node_indices, landing_node_indices):
    """A raised road does not dip between two high points: fill every dip up to its lowest way out to the ground."""
    filled_heights = {}
    queue = [(heights[node_index], node_index) for node_index in landing_node_indices]
    heapq.heapify(queue)
    for _, node_index in queue:
        filled_heights[node_index] = heights[node_index]
    while queue:
        filled_height, node_index = heapq.heappop(queue)
        for neighbour_index, _ in raised_neighbours[node_index]:
            if neighbour_index not in filled_heights:
                filled_heights[neighbour_index] = max(heights[neighbour_index], filled_height)
                heapq.heappush(queue, (filled_heights[neighbour_index], neighbour_index))
    # Raised roads that never reach the ground inside the window keep the height of their highest point.
    unreached = [node_index for node_index in raised_node_indices if node_index not in filled_heights]
    seen = set()
    for start_index in unreached:
        if start_index in seen:
            continue
        group = [start_index]
        seen.add(start_index)
        for node_index in group:
            for neighbour_index, _ in raised_neighbours[node_index]:
                if neighbour_index not in seen and neighbour_index not in filled_heights:
                    seen.add(neighbour_index)
                    group.append(neighbour_index)
        group_height = max(heights[node_index] for node_index in group)
        for node_index in group:
            filled_heights[node_index] = group_height
    return filled_heights


def _height_above_landings(raised_neighbours, landing_start_heights):
    """For every raised node: the height it can reach when climbing from the nearest landing at the gradient limit."""
    reachable_heights = dict(landing_start_heights)
    queue = [(height, node_index) for node_index, height in landing_start_heights.items()]
    heapq.heapify(queue)
    while queue:
        height, node_index = heapq.heappop(queue)
        if height > reachable_heights[node_index]:
            continue
        for neighbour_index, allowed_height_change in raised_neighbours[node_index]:
            neighbour_height = height + allowed_height_change
            if neighbour_height < reachable_heights.get(neighbour_index, math.inf):
                reachable_heights[neighbour_index] = neighbour_height
                heapq.heappush(queue, (neighbour_height, neighbour_index))
    return reachable_heights


def _same_layer_groups(ways):
    """Raised roads that join each other and carry the same layer number form one structure."""
    way_indices_by_node_and_layer = {}
    for way_index, way in enumerate(ways):
        if way.is_raised:
            for node_index in set(way.node_indices):
                way_indices_by_node_and_layer.setdefault((node_index, way.crossing_rank), []).append(way_index)
    group_of_way = {}
    for way_index, way in enumerate(ways):
        if not way.is_raised or way_index in group_of_way:
            continue
        group_index = way_index
        members = [way_index]
        group_of_way[way_index] = group_index
        for member_index in members:
            member = ways[member_index]
            for node_index in set(member.node_indices):
                for neighbour_way_index in way_indices_by_node_and_layer[(node_index, member.crossing_rank)]:
                    if neighbour_way_index not in group_of_way:
                        group_of_way[neighbour_way_index] = group_index
                        members.append(neighbour_way_index)
    return group_of_way


def solve_road_heights(site_layers):
    """Return (ways with heights along them, summary of the result)."""
    ways = [
        RoadWay(record) for record in site_layers["layers"]["roads"]
        if record["highway_class"] not in LEFT_OUT_CLASSES and not record["is_tunnel"] and record["layer"] >= 0
        and len(record["points"]) >= 2
    ]
    crossings = _find_crossings(ways, site_layers["layers"].get("rail_tracks", []))

    node_index_by_key = {}
    for way_index, way in enumerate(ways):
        way.subdivide(way_index)
        way.node_indices = [node_index_by_key.setdefault(node_key, len(node_index_by_key)) for node_key in way.node_keys]
    node_count = len(node_index_by_key)

    neighbours = [[] for _ in range(node_count)]
    raised_neighbours = [[] for _ in range(node_count)]
    is_on_raised_way = [False] * node_count
    is_on_ground_way = [False] * node_count
    is_on_vehicle_bridge = [False] * node_count
    for way in ways:
        for point_index, node_index in enumerate(way.node_indices):
            if way.is_raised:
                is_on_raised_way[node_index] = True
            else:
                is_on_ground_way[node_index] = True
            if way.is_bridge and not way.is_path:
                is_on_vehicle_bridge[node_index] = True
            if point_index == 0:
                continue
            previous_node_index = way.node_indices[point_index - 1]
            allowed_height_change = way.gradient_limit * math.dist(way.points[point_index - 1], way.points[point_index])
            neighbours[node_index].append((previous_node_index, allowed_height_change))
            neighbours[previous_node_index].append((node_index, allowed_height_change))
            if way.is_raised:
                raised_neighbours[node_index].append((previous_node_index, allowed_height_change))
                raised_neighbours[previous_node_index].append((node_index, allowed_height_change))

    raised_node_indices = [node_index for node_index in range(node_count) if is_on_raised_way[node_index]]
    landing_node_indices = [node_index for node_index in raised_node_indices if is_on_ground_way[node_index]]
    landing_start_heights = {
        node_index: ABUTMENT_HEIGHT_METERS if is_on_vehicle_bridge[node_index] else 0.0 for node_index in landing_node_indices
    }
    reachable_heights = _height_above_landings(raised_neighbours, landing_start_heights)
    group_of_way = _same_layer_groups(ways)
    crossing_nodes = [
        (node_index_by_key[upper_key], None if lower_key is None else node_index_by_key[lower_key], height_above_lower)
        for upper_key, lower_key, height_above_lower in crossings
    ]
    group_of_crossing_node = {}
    for way_index, way in enumerate(ways):
        if way.is_raised:
            for node_index in way.node_indices:
                group_of_crossing_node.setdefault(node_index, group_of_way[way_index])

    rank_of_group = {group_index: ways[group_index].crossing_rank for group_index in set(group_of_way.values())}
    highest_crossing_of_group = {}

    def raise_structures(heights, ranks_to_raise, only_groups_without_crossing):
        """Lift the raised roads of the given ranks to the height of their structure, and whatever joins them."""
        filled_heights = _fill_dips(heights, raised_neighbours, raised_node_indices, landing_node_indices)
        least_heights = list(heights)
        for way_index, way in enumerate(ways):
            group_index = group_of_way.get(way_index)
            if group_index is None or rank_of_group[group_index] not in ranks_to_raise:
                continue
            if only_groups_without_crossing and group_index in highest_crossing_of_group:
                continue
            for node_index in way.node_indices:
                # A structure without a crossing of its own (a link between two levels) follows its neighbours.
                structure_height = highest_crossing_of_group.get(group_index, filled_heights[node_index])
                wanted_height = min(structure_height, reachable_heights.get(node_index, math.inf))
                least_heights[node_index] = max(least_heights[node_index], wanted_height)
        return _spread_heights(least_heights, neighbours)

    # From the lowest level upwards, so that every crossing is measured from a road whose height is already known.
    # A road that is lifted later, because it joins a higher one, does not lift the roads above it again.
    rank_of_node = {}
    for way in ways:
        for node_index in way.node_indices:
            rank_of_node[node_index] = max(rank_of_node.get(node_index, 0.0), way.crossing_rank)
    heights = [0.0] * node_count
    raised_ranks = sorted({way.crossing_rank for way in ways if way.crossing_rank > 0})
    for rank in raised_ranks:
        least_heights = list(heights)
        for upper_node_index, lower_node_index, height_above_lower in crossing_nodes:
            if rank_of_node[upper_node_index] != rank:
                continue
            lower_height = 0.0 if lower_node_index is None else heights[lower_node_index]
            crossing_height = min(lower_height + height_above_lower, HIGHEST_ALLOWED_ROAD_METERS)
            least_heights[upper_node_index] = max(least_heights[upper_node_index], crossing_height)
            group_index = group_of_crossing_node.get(upper_node_index)
            if group_index is not None:
                highest_crossing_of_group[group_index] = max(highest_crossing_of_group.get(group_index, 0.0), crossing_height)
        heights = _spread_heights(least_heights, neighbours)
        heights = raise_structures(heights, {rank}, False)
    heights = raise_structures(heights, set(raised_ranks), True)

    for way in ways:
        way.heights_meters = [heights[node_index] for node_index in way.node_indices]

    too_low_crossing_count = sum(
        1 for upper_node_index, lower_node_index, height_above_lower in crossing_nodes
        if heights[upper_node_index] + 0.05 < min((0.0 if lower_node_index is None else heights[lower_node_index]) + height_above_lower, HIGHEST_ALLOWED_ROAD_METERS)
    )
    summary = {
        "road_count": len(ways),
        "crossing_count": len(crossings),
        "crossings_with_too_little_clear_height": too_low_crossing_count,
        "highest_road_meters": round(max(heights), 1) if heights else 0.0,
        "raised_length_meters": round(sum(_length_above(way, RAISED_HEIGHT_THRESHOLD_METERS) for way in ways)),
        "bridge_length_meters": round(sum(_length_above(way, RAISED_HEIGHT_THRESHOLD_METERS) for way in ways if way.is_bridge)),
        "lifted_ground_road_length_meters": round(sum(_length_above(way, 1.0) for way in ways if not way.is_raised)),
    }
    return ways, summary


def _length_above(way, height_threshold_meters):
    length = 0.0
    for point_index in range(len(way.points) - 1):
        if 0.5 * (way.heights_meters[point_index] + way.heights_meters[point_index + 1]) > height_threshold_meters:
            length += math.dist(way.points[point_index], way.points[point_index + 1])
    return length


# ---------------------------------------------------------------- mesh

def _edge_points(ways):
    """Left and right edge of every road at each of its points; ends that continue into exactly one other road are mitred."""
    end_directions_by_node = {}
    for way_index, way in enumerate(ways):
        centre = numpy.asarray(way.points)
        for is_start, node_index in ((True, way.node_indices[0]), (False, way.node_indices[-1])):
            # Direction pointing away from the end into the road.
            direction = centre[1] - centre[0] if is_start else centre[-2] - centre[-1]
            end_directions_by_node.setdefault(node_index, []).append((way_index, _unit(direction)))
    edges = []
    for way_index, way in enumerate(ways):
        centre = numpy.asarray(way.points)
        segment_directions = numpy.asarray([_unit(centre[index + 1] - centre[index]) for index in range(len(centre) - 1)])
        incoming = numpy.vstack([segment_directions[:1], segment_directions])
        outgoing = numpy.vstack([segment_directions, segment_directions[-1:]])
        for is_start, node_index in ((True, way.node_indices[0]), (False, way.node_indices[-1])):
            ends_here = end_directions_by_node[node_index]
            if len(ends_here) == 2 and ends_here[0][0] != ends_here[1][0]:
                other_direction = next(direction for other_way_index, direction in ends_here if other_way_index != way_index)
                if is_start:
                    incoming[0] = -other_direction
                else:
                    outgoing[-1] = other_direction
        bisectors = incoming + outgoing
        bisector_lengths = numpy.linalg.norm(bisectors, axis=1, keepdims=True)
        bisectors = numpy.where(bisector_lengths > 1e-6, bisectors / numpy.maximum(bisector_lengths, 1e-6), outgoing)
        left_normals = numpy.column_stack([-bisectors[:, 1], bisectors[:, 0]])
        cosines = numpy.clip(numpy.sum(bisectors * outgoing, axis=1), 0.5, 1.0)
        offsets = left_normals * (0.5 * way.width_meters / cosines)[:, None]
        edges.append((centre + offsets, centre - offsets))
    return edges


def _unit(vector):
    length = float(numpy.hypot(vector[0], vector[1]))
    return numpy.asarray(vector) / length if length > 1e-9 else numpy.asarray([1.0, 0.0])


def _quad(first, second, third, fourth):
    """Two triangles for the four corners given in order around the face."""
    return [(*first, *second, *third), (*first, *third, *fourth)]


def _is_pier_place_free(point, pier_top_meters, own_way_index, ways, lines, tree):
    for other_way_index in tree.query(Point(point).buffer(20.0)):
        if other_way_index == own_way_index:
            continue
        other_way = ways[other_way_index]
        if lines[other_way_index].distance(Point(point)) < 0.5 * other_way.width_meters + 1.5 and min(other_way.heights_meters) < pier_top_meters - 2.0:
            return False
    return True


def build_road_triangles(ways, excluded_area=None):
    """Triangles (N x 9 float array) per material name for the road surfaces, decks, parapets, walls and piers."""
    triangles_by_material = {SURFACE_MATERIAL_VEHICLES: [], SURFACE_MATERIAL_PATHS: [], STRUCTURE_MATERIAL: []}
    structure = triangles_by_material[STRUCTURE_MATERIAL]
    lines = [LineString(way.points) for way in ways]
    tree = STRtree(lines)
    for way_index, (way, (left_edge, right_edge)) in enumerate(zip(ways, _edge_points(ways))):
        surface = triangles_by_material[SURFACE_MATERIAL_PATHS if way.is_path else SURFACE_MATERIAL_VEHICLES]
        surface_lift = PATH_SURFACE_LIFT_METERS if way.is_path else VEHICLE_SURFACE_LIFT_METERS
        distance_since_pier = 0.5 * PIER_SPACING_METERS
        for point_index in range(len(way.points) - 1):
            start_point = way.points[point_index]
            end_point = way.points[point_index + 1]
            middle_point = (0.5 * (start_point[0] + end_point[0]), 0.5 * (start_point[1] + end_point[1]))
            if excluded_area is not None and excluded_area.contains(Point(middle_point)):
                continue
            start_height = way.heights_meters[point_index]
            end_height = way.heights_meters[point_index + 1]
            left_start = (*left_edge[point_index], start_height + surface_lift)
            right_start = (*right_edge[point_index], start_height + surface_lift)
            left_end = (*left_edge[point_index + 1], end_height + surface_lift)
            right_end = (*right_edge[point_index + 1], end_height + surface_lift)
            surface.extend(_quad(right_start, right_end, left_end, left_start))
            if max(start_height, end_height) < RAISED_HEIGHT_THRESHOLD_METERS:
                continue
            # Under a bridge deck there is air; an embankment or a ramp on fill is closed down to the ground.
            if way.is_bridge:
                start_bottom = max(start_height - way.deck_depth_meters, 0.0)
                end_bottom = max(end_height - way.deck_depth_meters, 0.0)
                structure.extend(_quad(
                    (*left_edge[point_index], start_bottom), (*left_edge[point_index + 1], end_bottom),
                    (*right_edge[point_index + 1], end_bottom), (*right_edge[point_index], start_bottom),
                ))
            else:
                start_bottom = 0.0
                end_bottom = 0.0
            start_top = start_height + PARAPET_HEIGHT_METERS
            end_top = end_height + PARAPET_HEIGHT_METERS
            for edge in (left_edge, right_edge):
                structure.extend(_quad(
                    (*edge[point_index], start_bottom), (*edge[point_index + 1], end_bottom),
                    (*edge[point_index + 1], end_top), (*edge[point_index], start_top),
                ))
            if not way.is_bridge:
                continue
            distance_since_pier += math.dist(start_point, end_point)
            pier_top = 0.5 * (start_bottom + end_bottom)
            if distance_since_pier >= PIER_SPACING_METERS and pier_top > PIER_LEAST_HEIGHT_METERS:
                if _is_pier_place_free(middle_point, pier_top, way_index, ways, lines, tree):
                    distance_since_pier = 0.0
                    along = _unit((end_point[0] - start_point[0], end_point[1] - start_point[1]))
                    across = numpy.asarray([-along[1], along[0]])
                    half_length = 0.3 if way.is_path else 0.75
                    half_width = 0.3 if way.is_path else min(0.3 * way.width_meters, 2.5)
                    centre = numpy.asarray(middle_point)
                    corners = [
                        centre - along * half_length - across * half_width, centre + along * half_length - across * half_width,
                        centre + along * half_length + across * half_width, centre - along * half_length + across * half_width,
                    ]
                    for corner_index in range(4):
                        first_corner = corners[corner_index]
                        second_corner = corners[(corner_index + 1) % 4]
                        structure.extend(_quad(
                            (*first_corner, 0.0), (*second_corner, 0.0), (*second_corner, pier_top), (*first_corner, pier_top)
                        ))
    return {
        material_name: numpy.asarray(triangles, dtype="float32").reshape(-1, 9)
        for material_name, triangles in triangles_by_material.items() if triangles
    }


def encode_road_mesh(triangles_by_material, summary):
    """The same binary layout as the building models of the app (see building_templates/placement.py)."""
    batches = []
    float_blocks = []
    float_offset = 0
    for material_name, triangles in sorted(triangles_by_material.items()):
        material_properties = MATERIALS[material_name]
        batches.append({
            "material": material_name,
            "color": material_properties["color"],
            "opacity": 1.0,
            "emissive_strength": 0.0,
            "roughness": float(material_properties.get("roughness", 0.85)),
            "metallic": 0.0,
            "float_offset": float_offset,
            "float_count": int(triangles.size),
        })
        float_blocks.append(triangles.astype("float32").tobytes())
        float_offset += int(triangles.size)
    header = json.dumps({"batches": batches, "metrics": summary, "notes": [], "parameters": {}}, ensure_ascii=True).encode("ascii")
    header += b" " * (-len(header) % 4)
    return struct.pack("<I", len(header)) + header + b"".join(float_blocks)


def road_profiles(ways):
    """Every road with its height at each point, for other tools."""
    return [
        {
            "osm_id": way.osm_id, "name": way.name, "highway_class": way.highway_class, "width_meters": way.width_meters,
            "layer": way.layer, "is_bridge": way.is_bridge,
            "points": [
                [round(point[0], 2), round(point[1], 2), round(height, 2)] for point, height in zip(way.points, way.heights_meters)
            ],
        }
        for way in ways
    ]
