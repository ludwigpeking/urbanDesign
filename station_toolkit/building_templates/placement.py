"""Fits a building template to a building drawn in a sketch, and packs template meshes for the browser.

A sketch element of type "building" may carry
    building_template                 key of a template type (see catalogue.py)
    building_template_quarter_turns   0-3, turns the front of the template to another side of the outline
    building_template_seed            variation of the random details
The template is built as the largest rectangle that fits inside the drawn outline, with the floor count of the element;
the rest of the outline is filled with infill modules (see infill.py). Some types take the outline itself as their
floor plate instead (catalogue.OUTLINE_FOLLOWING_TEMPLATE_KEYS, see office_polygon.py).
"""

import hashlib
import json
import math
import struct

import mapbox_earcut
import numpy
import shapely
import shapely.affinity
import shapely.geometry

from station_toolkit.building_templates import catalogue, infill
from station_toolkit.building_templates.geometry import centered_rectangle, largest_axis_aligned_rectangle
from station_toolkit.building_templates.materials import MATERIALS

TEMPLATE_FIELD = "building_template"
QUARTER_TURNS_FIELD = "building_template_quarter_turns"
SEED_FIELD = "building_template_seed"
ROTATION_FIELD = "building_template_rotation_degrees"
TEMPLATED_ELEMENT_TYPE_KEYS = ("building",)
MAXIMUM_CANDIDATE_ANGLE_COUNT = 6
FIT_CACHE_SIZE = 400
fit_cache = {}


def candidate_angles_degrees(polygon):
    """Directions worth trying for the template rectangle: the directions of the longest edges of the outline."""
    simplified_outline = list(polygon.simplify(0.5).exterior.coords)
    edge_length_by_angle = {}
    for start_point, end_point in zip(simplified_outline[:-1], simplified_outline[1:]):
        edge_length = math.hypot(end_point[0] - start_point[0], end_point[1] - start_point[1])
        if edge_length < 1.0:
            continue
        angle = round(math.degrees(math.atan2(end_point[1] - start_point[1], end_point[0] - start_point[0])) % 90.0 * 2) / 2 % 90.0
        edge_length_by_angle[angle] = edge_length_by_angle.get(angle, 0.0) + edge_length
    angles = sorted(edge_length_by_angle, key=lambda angle: -edge_length_by_angle[angle])[:MAXIMUM_CANDIDATE_ANGLE_COUNT]
    return angles or [0.0]


def fit_rectangle(footprint, quarter_turns):
    """Largest rectangle inside the footprint, along one of its edges.

    Returns the centre, width, depth, the angle of the width axis and the footprint outline in the frame of the rectangle."""
    largest_polygon = max(getattr(footprint, "geoms", [footprint]), key=lambda polygon: polygon.area)
    largest_polygon = shapely.geometry.polygon.orient(shapely.geometry.Polygon(largest_polygon.exterior), 1.0)
    cache_key = (largest_polygon.wkb, quarter_turns)
    if cache_key in fit_cache:
        return fit_cache[cache_key]
    best_fit = None
    for angle_degrees in candidate_angles_degrees(largest_polygon):
        turned_polygon = shapely.affinity.rotate(largest_polygon, -angle_degrees, origin=(0, 0))
        west, south, east, north = largest_axis_aligned_rectangle(turned_polygon)
        rectangle_area = (east - west) * (north - south)
        if best_fit is None or rectangle_area > best_fit[0] * 1.01:
            best_fit = (rectangle_area, angle_degrees, west, south, east, north)
    _, angle_degrees, west, south, east, north = best_fit
    angle = math.radians(angle_degrees)
    turned_center_x, turned_center_y = (west + east) / 2, (south + north) / 2
    center_x = turned_center_x * math.cos(angle) - turned_center_y * math.sin(angle)
    center_y = turned_center_x * math.sin(angle) + turned_center_y * math.cos(angle)
    width_meters, depth_meters, rotation_degrees = east - west, north - south, angle_degrees
    if depth_meters > width_meters:
        width_meters, depth_meters, rotation_degrees = depth_meters, width_meters, rotation_degrees + 90.0
    rotation_degrees += 90.0 * quarter_turns
    if quarter_turns % 2 == 1:
        width_meters, depth_meters = depth_meters, width_meters
    rotation_degrees %= 360.0
    local_polygon = shapely.affinity.rotate(shapely.affinity.translate(largest_polygon, -center_x, -center_y), -rotation_degrees, origin=(0, 0))
    local_outline = [[round(point_x, 2), round(point_y, 2)] for point_x, point_y in list(local_polygon.exterior.coords)[:-1]]
    if len(fit_cache) >= FIT_CACHE_SIZE:
        fit_cache.clear()
    fit_cache[cache_key] = (center_x, center_y, width_meters, depth_meters, rotation_degrees, local_outline)
    return fit_cache[cache_key]


def placement_for(resolved_element):
    """Template placement of a resolved sketch element, or None when it has no (known) template."""
    element = resolved_element.element
    template_key = element.get(TEMPLATE_FIELD)
    if (not template_key or template_key not in catalogue.TEMPLATES_BY_KEY or resolved_element.footprint is None
            or resolved_element.type_key not in TEMPLATED_ELEMENT_TYPE_KEYS):
        return None
    quarter_turns = int(element.get(QUARTER_TURNS_FIELD) or 0) % 4
    is_free_standing = template_key in catalogue.FREE_STANDING_TEMPLATE_KEYS
    if is_free_standing:
        # A type with its own shape: as wide as a circle of the drawn area, at the centre of the outline, turned freely.
        largest_polygon = max(getattr(resolved_element.footprint, "geoms", [resolved_element.footprint]), key=lambda polygon: polygon.area)
        center_x, center_y = largest_polygon.centroid.x, largest_polygon.centroid.y
        fitted_width = fitted_depth = 2 * math.sqrt(largest_polygon.area / math.pi)
        rotation_degrees = (float(element.get(ROTATION_FIELD) or 0.0) + 90.0 * quarter_turns) % 360.0
        local_outline = []
    else:
        center_x, center_y, fitted_width, fitted_depth, rotation_degrees, local_outline = fit_rectangle(resolved_element.footprint, quarter_turns)
    (used_width, used_depth, used_floor_count), notes = catalogue.resolve_size(
        template_key, math.floor(fitted_width * 10) / 10, math.floor(fitted_depth * 10) / 10, int(resolved_element.floor_count)
    )
    definition = catalogue.TEMPLATES_BY_KEY[template_key]
    is_outline_following = template_key in catalogue.OUTLINE_FOLLOWING_TEMPLATE_KEYS
    has_infill = not is_free_standing and not is_outline_following
    infill_modules = infill.plan_infill_modules(local_outline, centered_rectangle(used_width, used_depth)) if has_infill else []
    return {
        "template_key": template_key,
        "display_name": definition.display_name,
        "width_meters": used_width,
        "depth_meters": used_depth,
        "floor_count": used_floor_count,
        "random_seed": int(element.get(SEED_FIELD) or 1),
        "center_x": round(center_x, 2),
        "center_y": round(center_y, 2),
        "rotation_degrees": round(rotation_degrees, 3),
        "fitted_width_meters": round(fitted_width, 1),
        "fitted_depth_meters": round(fitted_depth, 1),
        # The outline in the frame of the template: when parts of it lie outside the template rectangle (infill
        # modules), or when the template takes the outline as its floor plate.
        "local_outline": local_outline if (infill_modules or is_outline_following) else None,
        "infill_module_count": len(infill_modules),
        "infill_footprint_area_square_meters": round(sum(module.shape.area for module in infill_modules), 1),
        "is_free_standing": is_free_standing,
        "is_outline_following": is_outline_following,
        "notes": notes,
    }


def outline_text(local_outline):
    return ";".join(f"{point_x:.2f},{point_y:.2f}" for point_x, point_y in local_outline)


def outline_from_text(text):
    return [[float(coordinate) for coordinate in point_text.split(",")] for point_text in text.split(";") if point_text]


def template_file_name(placement):
    size_text = f"{placement['width_meters']:.1f}x{placement['depth_meters']:.1f}x{placement['floor_count']}".replace(".", "p")
    shape_text = ""
    if placement.get("local_outline"):
        shape_text = "__shape" + hashlib.sha1(outline_text(placement["local_outline"]).encode("ascii")).hexdigest()[:10]
    return f"{placement['template_key']}__{size_text}__seed{placement['random_seed']}{shape_text}.usdc"


def build_placed_model(placement):
    size = (placement["template_key"], placement["width_meters"], placement["depth_meters"], placement["floor_count"], placement["random_seed"])
    if placement["template_key"] in catalogue.OUTLINE_FOLLOWING_TEMPLATE_KEYS:
        return catalogue.build_template(*size, local_outline=placement.get("local_outline"))
    if placement.get("local_outline"):
        return infill.build_with_infill(*size, placement["local_outline"])
    return catalogue.build_template(*size)


def triangles_by_material(model):
    """Triangle corner coordinates (N x 9 float32) per material, all components merged."""
    triangle_arrays_by_material = {}
    for (_, material_name), batch in model.batches.items():
        points = numpy.vstack(batch["points"])
        face_vertex_counts = numpy.asarray(batch["face_vertex_counts"])
        face_vertex_indices = numpy.asarray(batch["face_vertex_indices"])
        face_starts = numpy.concatenate(([0], numpy.cumsum(face_vertex_counts)[:-1]))
        corner_index_triples = []
        triangle_starts = face_starts[face_vertex_counts == 3]
        if len(triangle_starts):
            corner_index_triples.append(numpy.stack([face_vertex_indices[triangle_starts + offset] for offset in (0, 1, 2)], axis=1))
        quad_starts = face_starts[face_vertex_counts == 4]
        if len(quad_starts):
            for offsets in ((0, 1, 2), (0, 2, 3)):
                corner_index_triples.append(numpy.stack([face_vertex_indices[quad_starts + offset] for offset in offsets], axis=1))
        for face_start, face_vertex_count in zip(face_starts[face_vertex_counts > 4], face_vertex_counts[face_vertex_counts > 4]):
            face_indices = face_vertex_indices[face_start:face_start + face_vertex_count]
            face_points = points[face_indices]
            face_normal = numpy.zeros(3)
            for corner_index in range(face_vertex_count):
                current_point = face_points[corner_index]
                next_point = face_points[(corner_index + 1) % face_vertex_count]
                face_normal += numpy.cross(current_point, next_point)
            dropped_axis = int(numpy.argmax(numpy.abs(face_normal)))
            kept_axes = [axis for axis in (0, 1, 2) if axis != dropped_axis]
            local_triangles = mapbox_earcut.triangulate_float64(
                numpy.ascontiguousarray(face_points[:, kept_axes]), numpy.asarray([face_vertex_count], dtype="uint32")
            ).reshape(-1, 3)
            corner_index_triples.append(face_indices[local_triangles])
        if corner_index_triples:
            corner_indices = numpy.vstack(corner_index_triples)
            triangle_arrays_by_material.setdefault(material_name, []).append(points[corner_indices].reshape(-1, 9).astype("float32"))
    return {material_name: numpy.vstack(arrays) for material_name, arrays in triangle_arrays_by_material.items()}


def encode_mesh_payload(model):
    """Binary mesh for the browser: uint32 header length, JSON header (padded to 4 bytes), float32 triangle corners."""
    batches = []
    float_blocks = []
    float_offset = 0
    for material_name, triangles in sorted(triangles_by_material(model).items()):
        material_properties = MATERIALS[material_name]
        batches.append({
            "material": material_name,
            "color": material_properties["color"],
            "opacity": float(material_properties.get("opacity", 1.0)),
            "emissive_strength": float(material_properties.get("emissive_strength", 0.0)),
            "roughness": float(material_properties.get("roughness", 0.85)),
            "metallic": float(material_properties.get("metallic", 0.0)),
            "float_offset": float_offset,
            "float_count": int(triangles.size),
        })
        float_blocks.append(triangles.tobytes())
        float_offset += int(triangles.size)
    header = json.dumps({"batches": batches, "metrics": model.metrics, "notes": model.notes, "parameters": model.parameters},
                        ensure_ascii=True).encode("ascii")
    header += b" " * (-len(header) % 4)
    return struct.pack("<I", len(header)) + header + b"".join(float_blocks)


def catalogue_listing():
    """The template types for the choice list in the app."""
    return [
        {
            "template_key": definition.template_key,
            "category": definition.category,
            "display_name": definition.display_name,
            "japanese_name": definition.japanese_name,
            "prototype": definition.prototype,
            "default_size": list(definition.default_size),
            "size_limits": {size_name: list(limits) for size_name, limits in zip(catalogue.SIZE_NAMES, definition.size_limits)},
            "is_free_standing": definition.template_key in catalogue.FREE_STANDING_TEMPLATE_KEYS,
            "is_outline_following": definition.template_key in catalogue.OUTLINE_FOLLOWING_TEMPLATE_KEYS,
        }
        for definition in catalogue.TEMPLATE_DEFINITIONS
    ]
