"""Shape helpers for the landmark towers: lofted skins, storey bands, fins and leaning solids.

All functions add faces to a station_toolkit BuildingModel. Outlines are lists of (x, y) points given
counter-clockwise; a "profile" is a function that returns the outline of the tower at a height.
"""

import math

import shapely
import shapely.affinity
import shapely.geometry

SKIN_COMPONENT = "Facade"
ROOF_COMPONENT = "Roof"
PODIUM_COMPONENT = "Podium"


def counter_clockwise_outline(polygon):
    oriented_polygon = shapely.geometry.polygon.orient(polygon, 1.0)
    return [(point[0], point[1]) for point in oriented_polygon.exterior.coords[:-1]]


def rounded_polygon(polygon, corner_radius_meters, segments_per_quarter=6):
    """The polygon with every convex corner rounded."""
    if corner_radius_meters <= 0:
        return polygon
    return polygon.buffer(-corner_radius_meters, join_style=2).buffer(corner_radius_meters, quad_segs=segments_per_quarter)


def evenly_spaced_outline(polygon, point_count):
    """Outline with a fixed number of points at equal distance, starting at the point farthest east."""
    boundary = shapely.geometry.polygon.orient(polygon, 1.0).exterior
    return [
        boundary.interpolate(point_index / point_count, normalized=True).coords[0] for point_index in range(point_count)
    ]


def scaled_points(points, scale_x, scale_y, center=(0.0, 0.0)):
    return [
        (center[0] + (point[0] - center[0]) * scale_x, center[1] + (point[1] - center[1]) * scale_y) for point in points
    ]


def rotated_points(points, angle_degrees, center=(0.0, 0.0)):
    cosine, sine = math.cos(math.radians(angle_degrees)), math.sin(math.radians(angle_degrees))
    return [
        (center[0] + (point[0] - center[0]) * cosine - (point[1] - center[1]) * sine,
         center[1] + (point[0] - center[0]) * sine + (point[1] - center[1]) * cosine)
        for point in points
    ]


def rounded_rectangle_points(width_meters, depth_meters, corner_radius_meters, segments_per_corner=8):
    """Rectangle with rounded corners centred on the origin, counter-clockwise from the south-east corner.

    The number of points is always the same, so outlines of different sizes can be joined into one skin.
    One segment per corner gives a chamfer.
    """
    corner_radius_meters = max(0.01, min(corner_radius_meters, width_meters / 2 - 0.01, depth_meters / 2 - 0.01))
    points = []
    corner_signs_and_start_angles = [(1, -1, -90.0), (1, 1, 0.0), (-1, 1, 90.0), (-1, -1, 180.0)]
    for sign_east, sign_north, start_angle_degrees in corner_signs_and_start_angles:
        arc_center_x = sign_east * (width_meters / 2 - corner_radius_meters)
        arc_center_y = sign_north * (depth_meters / 2 - corner_radius_meters)
        for segment_index in range(segments_per_corner + 1):
            angle = math.radians(start_angle_degrees + 90.0 * segment_index / segments_per_corner)
            points.append((arc_center_x + corner_radius_meters * math.cos(angle), arc_center_y + corner_radius_meters * math.sin(angle)))
    return points


def interpolate_profile(control_heights_and_values, height_meters):
    """Smooth curve through (height, value) pairs: piecewise cubic with flat-free monotone tangents."""
    controls = sorted(control_heights_and_values)
    if height_meters <= controls[0][0]:
        return controls[0][1]
    if height_meters >= controls[-1][0]:
        return controls[-1][1]
    tangents = []
    for control_index, (control_height, control_value) in enumerate(controls):
        if control_index == 0:
            tangents.append((controls[1][1] - control_value) / (controls[1][0] - control_height))
        elif control_index == len(controls) - 1:
            tangents.append((control_value - controls[-2][1]) / (control_height - controls[-2][0]))
        else:
            tangents.append(
                (controls[control_index + 1][1] - controls[control_index - 1][1])
                / (controls[control_index + 1][0] - controls[control_index - 1][0])
            )
    for control_index in range(len(controls) - 1):
        lower_height, lower_value = controls[control_index]
        upper_height, upper_value = controls[control_index + 1]
        if lower_height <= height_meters <= upper_height:
            span = upper_height - lower_height
            fraction = (height_meters - lower_height) / span
            return (
                (2 * fraction ** 3 - 3 * fraction ** 2 + 1) * lower_value
                + (fraction ** 3 - 2 * fraction ** 2 + fraction) * span * tangents[control_index]
                + (-2 * fraction ** 3 + 3 * fraction ** 2) * upper_value
                + (fraction ** 3 - fraction ** 2) * span * tangents[control_index + 1]
            )
    return controls[-1][1]


def add_loft(model, component, material, rings, has_bottom_cap=True, has_top_cap=True):
    """Skin through a stack of rings. Every ring: list of (x, y, z), same point count, counter-clockwise."""
    point_count = len(rings[0])
    points = [point for ring in rings for point in ring]
    faces = []
    for ring_index in range(len(rings) - 1):
        lower_start = ring_index * point_count
        upper_start = lower_start + point_count
        for point_index in range(point_count):
            next_index = (point_index + 1) % point_count
            faces.append((lower_start + point_index, lower_start + next_index, upper_start + next_index, upper_start + point_index))
    # Caps are cut into triangles, so that outlines with inward corners (an L shape) close correctly.
    if has_bottom_cap:
        for first_index, second_index, third_index in cap_triangles(rings[0]):
            faces.append((third_index, second_index, first_index))
    if has_top_cap:
        top_start = (len(rings) - 1) * point_count
        for first_index, second_index, third_index in cap_triangles(rings[-1]):
            faces.append((top_start + first_index, top_start + second_index, top_start + third_index))
    model.add_polyhedron(component, material, points, faces)


def cap_triangles(ring):
    """Triangles (point indices, counter-clockwise seen from above) that fill a ring."""
    import mapbox_earcut
    import numpy

    plan_points = numpy.asarray([(point[0], point[1]) for point in ring], dtype="float64")
    triangle_indices = mapbox_earcut.triangulate_float64(plan_points, numpy.asarray([len(ring)], dtype="uint32")).reshape(-1, 3)
    triangles = []
    for first_index, second_index, third_index in triangle_indices.tolist():
        first_point, second_point, third_point = plan_points[first_index], plan_points[second_index], plan_points[third_index]
        signed_area = ((second_point[0] - first_point[0]) * (third_point[1] - first_point[1])
                       - (second_point[1] - first_point[1]) * (third_point[0] - first_point[0]))
        triangles.append((first_index, second_index, third_index) if signed_area >= 0 else (first_index, third_index, second_index))
    return triangles


def ring_at(profile, height_meters, evaluation_shift_meters=0.0):
    """Ring at a height. The shift evaluates the profile just above or below, for profiles that jump at storey lines."""
    return [(point[0], point[1], height_meters) for point in profile(height_meters + evaluation_shift_meters)]


def add_banded_tower(model, profile, bottom_meters, top_meters, storey_height_meters, vision_material,
                     spandrel_material, spandrel_height_meters=1.1, component=SKIN_COMPONENT):
    """Tower body as one storey band after another: a spandrel band, then the vision glass above it."""
    storey_count = max(1, int(round((top_meters - bottom_meters) / storey_height_meters)))
    actual_storey_height = (top_meters - bottom_meters) / storey_count
    for storey_index in range(storey_count):
        storey_bottom = bottom_meters + storey_index * actual_storey_height
        spandrel_top = storey_bottom + min(spandrel_height_meters, actual_storey_height * 0.5)
        storey_top = storey_bottom + actual_storey_height
        add_loft(
            model, component, spandrel_material, [ring_at(profile, storey_bottom, 0.001), ring_at(profile, spandrel_top)],
            has_bottom_cap=storey_index == 0, has_top_cap=False,
        )
        add_loft(
            model, component, vision_material, [ring_at(profile, spandrel_top), ring_at(profile, storey_top, -0.001)],
            has_bottom_cap=False, has_top_cap=storey_index == storey_count - 1,
        )
    return storey_count


def add_vertical_fins(model, profile, bottom_meters, top_meters, fin_spacing_meters, fin_depth_meters,
                      fin_width_meters, material, segment_height_meters=12.0, component=SKIN_COMPONENT,
                      fin_count=None):
    """Vertical ribs standing proud of the skin, following the profile of the tower."""
    base_ring = shapely.geometry.LinearRing(profile(bottom_meters))
    if fin_count is None:
        fin_count = max(4, int(round(base_ring.length / fin_spacing_meters)))
    segment_count = max(1, int(math.ceil((top_meters - bottom_meters) / segment_height_meters)))
    heights = [bottom_meters + (top_meters - bottom_meters) * segment_index / segment_count for segment_index in range(segment_count + 1)]
    rings_by_height = [shapely.geometry.LinearRing(profile(height_meters)) for height_meters in heights]
    for fin_index in range(fin_count):
        perimeter_fraction = (fin_index + 0.5) / fin_count
        fin_rings = []
        for height_meters, ring in zip(heights, rings_by_height):
            position = ring.interpolate(perimeter_fraction, normalized=True)
            ahead = ring.interpolate((perimeter_fraction + 0.002) % 1.0, normalized=True)
            along_x, along_y = ahead.x - position.x, ahead.y - position.y
            along_length = math.hypot(along_x, along_y) or 1.0
            along_x, along_y = along_x / along_length, along_y / along_length
            # The ring runs counter-clockwise, so "outward" is to the right of the direction of travel.
            outward_x, outward_y = along_y, -along_x
            half_width = fin_width_meters / 2
            fin_rings.append([
                (position.x - along_x * half_width - outward_x * 0.05, position.y - along_y * half_width - outward_y * 0.05, height_meters),
                (position.x + along_x * half_width - outward_x * 0.05, position.y + along_y * half_width - outward_y * 0.05, height_meters),
                (position.x + along_x * half_width + outward_x * fin_depth_meters, position.y + along_y * half_width + outward_y * fin_depth_meters, height_meters),
                (position.x - along_x * half_width + outward_x * fin_depth_meters, position.y - along_y * half_width + outward_y * fin_depth_meters, height_meters),
            ])
        add_loft(model, component, material, fin_rings)


def add_horizontal_belts(model, profile, belt_heights_meters, belt_height_meters, belt_depth_meters, material,
                         component=SKIN_COMPONENT):
    """Belts around the tower (mechanical floors, sky lobbies), slightly proud of the skin."""
    for belt_bottom in belt_heights_meters:
        rings = []
        for height_meters in (belt_bottom, belt_bottom + belt_height_meters):
            outline = shapely.geometry.Polygon(profile(height_meters)).buffer(belt_depth_meters, join_style=2)
            rings.append([(point[0], point[1], height_meters) for point in counter_clockwise_outline(outline)])
        if len(rings[0]) == len(rings[1]):
            add_loft(model, component, material, rings)


def add_sheared_prism(model, component, material, base_outline, bottom_meters, top_meters, lean_east_per_meter=0.0,
                      lean_north_per_meter=0.0, top_heights=None):
    """Prism whose plan shifts sideways with height (a leaning tower). top_heights gives a sloping top: one height per point."""
    point_count = len(base_outline)
    bottom_ring = [
        (point[0] + lean_east_per_meter * bottom_meters, point[1] + lean_north_per_meter * bottom_meters, bottom_meters)
        for point in base_outline
    ]
    top_ring = []
    for point_index, point in enumerate(base_outline):
        point_top = top_heights[point_index] if top_heights else top_meters
        top_ring.append((point[0] + lean_east_per_meter * point_top, point[1] + lean_north_per_meter * point_top, point_top))
    faces = [tuple(reversed(range(point_count))), tuple(range(point_count, 2 * point_count))]
    for point_index in range(point_count):
        next_index = (point_index + 1) % point_count
        faces.append((point_index, next_index, point_count + next_index, point_count + point_index))
    model.add_polyhedron(component, material, bottom_ring + top_ring, faces)


def add_face_diagrid(model, component, material, face_corners, cell_width_meters, cell_height_meters,
                     bar_width_meters=0.9, bar_depth_meters=0.5):
    """Diagonal bracing drawn on one flat face.

    face_corners: the corners of the face as (x, y, z), counter-clockwise when seen from outside,
    the first edge being the bottom edge.
    """
    import numpy

    corners = numpy.asarray(face_corners, dtype="float64")
    along_bottom = corners[1] - corners[0]
    bottom_length = numpy.linalg.norm(along_bottom)
    if bottom_length < 1.0:
        return
    along_axis = along_bottom / bottom_length
    outward_normal = numpy.cross(along_bottom, corners[-1] - corners[0])
    normal_length = numpy.linalg.norm(outward_normal)
    if normal_length < 1e-6:
        return
    outward_normal /= normal_length
    up_axis = numpy.cross(outward_normal, along_axis)
    flat_corners = [(float(numpy.dot(corner - corners[0], along_axis)), float(numpy.dot(corner - corners[0], up_axis))) for corner in corners]
    face_shape = shapely.geometry.Polygon(flat_corners)
    if not face_shape.is_valid or face_shape.area < 20.0:
        return
    minimum_along, minimum_up, maximum_along, maximum_up = face_shape.bounds
    face_height = maximum_up - minimum_up
    slope = cell_height_meters / cell_width_meters
    bar_lines = [shapely.geometry.LineString(list(face_shape.exterior.coords))]
    line_count = int(((maximum_along - minimum_along) + face_height / slope) / cell_width_meters) + 2
    for line_index in range(-line_count, line_count + 1):
        start_along = minimum_along + line_index * cell_width_meters
        bar_lines.append(shapely.geometry.LineString([(start_along, minimum_up), (start_along + face_height / slope, maximum_up)]))
        bar_lines.append(shapely.geometry.LineString([(start_along, minimum_up), (start_along - face_height / slope, maximum_up)]))
    for bar_line in bar_lines:
        clipped = bar_line.intersection(face_shape)
        pieces = [clipped] if clipped.geom_type == "LineString" else list(getattr(clipped, "geoms", []))
        for piece in pieces:
            if piece.geom_type != "LineString" or piece.length < 1.0:
                continue
            piece_points = list(piece.coords)
            for (start_along, start_up), (end_along, end_up) in zip(piece_points[:-1], piece_points[1:]):
                run_length = math.hypot(end_along - start_along, end_up - start_up)
                if run_length < 0.5:
                    continue
                side_along = -(end_up - start_up) / run_length * bar_width_meters / 2
                side_up = (end_along - start_along) / run_length * bar_width_meters / 2
                flat_ring = [
                    (start_along - side_along, start_up - side_up), (end_along - side_along, end_up - side_up),
                    (end_along + side_along, end_up + side_up), (start_along + side_along, start_up + side_up),
                ]
                inner_points = [corners[0] + along_axis * point[0] + up_axis * point[1] - outward_normal * 0.05 for point in flat_ring]
                outer_points = [point + outward_normal * (bar_depth_meters + 0.05) for point in inner_points]
                model.add_convex_polyhedron(
                    component, material, inner_points + outer_points,
                    [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)],
                )
