"""Exports one sketch as the app's 3D view shows it in Literal mode, for rendering in Blender.

Writes scene_<sketch>.npz (triangle corners in metres, world frame, one array per material) and
scene_<sketch>.json (the materials, the ground photo extent, the bounds of the proposal).

Usage:  python beijing_south_station/06_video/scheme_render/export_scene.py 03
"""

import json
import math
import pathlib
import sys

import mapbox_earcut
import numpy

ROOT_DIRECTORY = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT_DIRECTORY))

from station_toolkit import project_paths, scheme_build, site_details  # noqa: E402
from station_toolkit.building_templates import placement as template_placement  # noqa: E402
from station_toolkit.building_templates.materials import MATERIALS  # noqa: E402

PROJECT_KEY = "beijing_south_station"
OUTPUT_DIRECTORY = pathlib.Path(__file__).resolve().parent
# The same values as app/web/view3d.js and app/web/state.js.
CONTEXT_BUILDING_DEFAULT_HEIGHT_METERS = 18.0
CONTEXT_BUILDING_COLOR = "#d9d5cc"
EXISTING_TINT_COLOR = (0x9A / 255, 0x9D / 255, 0xA3 / 255)
EXISTING_TINT_STRENGTH = 0.55
BLOCK_ROUGHNESS = 0.9
COPLANAR_LIFT_STEP_COUNT = 9
COPLANAR_LIFT_STEP_METERS = 0.03
DETAILED_ELEMENT_TYPES = ("platform", "dropoff", "passage", "green")
EXISTING_RAIL_ELEMENT_TYPES = ("platform", "track")


def color_components(color_text):
    return tuple(int(color_text[index:index + 2], 16) / 255 for index in (1, 3, 5))


def color_text_of(components):
    return "#" + "".join(f"{round(component * 255):02x}" for component in components)


def prism_triangles(exterior, interiors, bottom_elevation_meters, top_elevation_meters):
    """Triangle corners (N x 9) of a polygon with holes extruded between two elevations."""
    rings = [numpy.asarray(exterior, dtype="float64")] + [numpy.asarray(interior, dtype="float64") for interior in interiors or []]
    rings = [ring for ring in rings if len(ring) >= 3]
    if not rings:
        return numpy.zeros((0, 9), dtype="float32")
    plan_points = numpy.vstack(rings)
    ring_end_indices = numpy.cumsum([len(ring) for ring in rings]).astype("uint32")
    cap_corner_indices = mapbox_earcut.triangulate_float64(plan_points, ring_end_indices).reshape(-1, 3)
    triangles = []
    for elevation_meters in (bottom_elevation_meters, top_elevation_meters):
        cap_points = numpy.column_stack([plan_points, numpy.full(len(plan_points), elevation_meters)])
        triangles.append(cap_points[cap_corner_indices].reshape(-1, 9))
    for ring in rings:
        next_ring = numpy.roll(ring, -1, axis=0)
        bottom_start = numpy.column_stack([ring, numpy.full(len(ring), bottom_elevation_meters)])
        bottom_end = numpy.column_stack([next_ring, numpy.full(len(ring), bottom_elevation_meters)])
        top_start = numpy.column_stack([ring, numpy.full(len(ring), top_elevation_meters)])
        top_end = numpy.column_stack([next_ring, numpy.full(len(ring), top_elevation_meters)])
        triangles.append(numpy.hstack([bottom_start, bottom_end, top_end]))
        triangles.append(numpy.hstack([bottom_start, top_end, top_start]))
    return numpy.vstack(triangles).astype("float32")


def placed_triangles(local_triangles, center_x, center_y, rotation_degrees, base_elevation_meters):
    """Local model triangles (N x 9) turned about the vertical axis and moved to their place."""
    corners = local_triangles.reshape(-1, 3).astype("float64")
    angle = math.radians(rotation_degrees)
    world_x = corners[:, 0] * math.cos(angle) - corners[:, 1] * math.sin(angle) + center_x
    world_y = corners[:, 0] * math.sin(angle) + corners[:, 1] * math.cos(angle) + center_y
    world_z = corners[:, 2] + base_elevation_meters
    return numpy.column_stack([world_x, world_y, world_z]).reshape(-1, 9).astype("float32")


def is_point_inside_ring(point, ring):
    is_inside = False
    previous = ring[-1]
    for current in ring:
        if (current[1] > point[1]) != (previous[1] > point[1]):
            if point[0] < (previous[0] - current[0]) * (point[1] - current[1]) / (previous[1] - current[1]) + current[0]:
                is_inside = not is_inside
        previous = current
    return is_inside


def is_under_station_shell(solid, shell_solids):
    exterior = solid["polygons"][0]["exterior"] if solid["polygons"] else []
    if not exterior:
        return False
    middle = (sum(point[0] for point in exterior) / len(exterior), sum(point[1] for point in exterior) / len(exterior))
    return any(is_point_inside_ring(middle, polygon["exterior"]) for shell_solid in shell_solids for polygon in shell_solid["polygons"])


def hall_polygons_under_shell(shell_solid, solids):
    """The station house under an oval station roof: the concourse elements above the ground whose middle lies under it."""
    hall_polygons = []
    for solid in solids:
        if solid["element_type"] == "concourse" and solid["bottom_elevation_meters"] > 0 and is_under_station_shell(solid, [shell_solid]):
            hall_polygons.extend(solid["polygons"])
    return hall_polygons


def track_direction_under_shell(shell_solid, solids):
    """Direction of the platforms under an oval station roof in degrees (the longest platform edge), or None."""
    longest_edge_length = 0.0
    direction_degrees = None
    for solid in solids:
        if solid["element_type"] != "platform" or not is_under_station_shell(solid, [shell_solid]):
            continue
        exterior = solid["polygons"][0]["exterior"]
        for start, end in zip(exterior, exterior[1:] + exterior[:1]):
            edge_length = math.hypot(end[0] - start[0], end[1] - start[1])
            if edge_length > longest_edge_length:
                longest_edge_length = edge_length
                direction_degrees = round(math.degrees(math.atan2(end[1] - start[1], end[0] - start[0])), 2)
    return direction_degrees


class SceneCollector:
    def __init__(self):
        self.materials_by_name = {}
        self.triangle_arrays_by_name = {}

    def add(self, material_name, material, triangles):
        if not len(triangles):
            return
        self.materials_by_name.setdefault(material_name, material)
        self.triangle_arrays_by_name.setdefault(material_name, []).append(triangles)

    def add_model(self, model, center_x, center_y, rotation_degrees, base_elevation_meters):
        for material_name, local_triangles in template_placement.triangles_by_material(model).items():
            properties = MATERIALS[material_name]
            material = {
                "kind": "model",
                "color": properties["color"],
                "opacity": float(properties.get("opacity", 1.0)),
                "roughness": float(properties.get("roughness", 0.85)),
                "metallic": float(properties.get("metallic", 0.0)),
                "emissive_strength": float(properties.get("emissive_strength", 0.0)),
            }
            self.add(material_name, material, placed_triangles(local_triangles, center_x, center_y, rotation_degrees, base_elevation_meters))


def main():
    sketch_name = sys.argv[1]
    project_paths.use_project(project_paths.project_directory_for(PROJECT_KEY))
    sketch = project_paths.load_json(project_paths.SKETCHES_DIRECTORY / f"{sketch_name}.json")
    is_survey = sketch.get("sketch_role") == "existing_survey"
    existing_sketch = None if is_survey else project_paths.load_json(project_paths.SKETCHES_DIRECTORY / "existing.json")
    solids = scheme_build.evaluate_sketch(sketch, existing_sketch)["solids"]
    # The survey itself is shown whole; a proposal is shown with the layers that are switched on in the sketch.
    visibility = {} if is_survey else (sketch.get("layer_settings") or {}).get("visibility") or {}
    hidden_element_types = (sketch.get("layer_settings") or {}).get("hidden_element_types") or {}
    shell_solids = [solid for solid in solids if solid.get("literal_model")]

    collector = SceneCollector()
    proposal_corner_blocks = []
    block_count = 0
    shown_solid_count = 0
    for solid in solids:
        is_existing = solid["origin"] == "existing"
        if is_existing:
            layer_key = "existingRail" if solid["element_type"] in EXISTING_RAIL_ELEMENT_TYPES else "existingStation"
        else:
            layer_key = "sketch"
        if visibility.get(layer_key) is False or (not is_existing and hidden_element_types.get(solid["element_type"])):
            continue
        shown_solid_count += 1
        base_elevation_meters = solid["bottom_elevation_meters"]
        if not is_existing:
            for polygon in solid["polygons"]:
                for point in polygon["exterior"]:
                    proposal_corner_blocks.append((point[0], point[1], solid["top_elevation_meters"]))
        if solid["template"]:
            template = solid["template"]
            model = template_placement.build_placed_model(template)
            collector.add_model(model, template["center_x"], template["center_y"], template["rotation_degrees"], base_elevation_meters)
            continue
        if solid.get("literal_model") or solid["element_type"] in DETAILED_ELEMENT_TYPES:
            request = {
                "literal_model": solid.get("literal_model"),
                "base_elevation_meters": base_elevation_meters,
                "is_under_roof": solid["element_type"] == "platform" and is_under_station_shell(solid, shell_solids),
                "hall_polygons": hall_polygons_under_shell(solid, solids) if solid.get("literal_model") else None,
                "track_direction_degrees": track_direction_under_shell(solid, solids) if solid.get("literal_model") else None,
                "element_type": solid["element_type"],
                "id": solid["id"],
                "polygons": solid["polygons"],
                "center_line": solid.get("center_line"),
                "width_meters": solid.get("width_meters"),
                "height_meters": round(solid["top_elevation_meters"] - base_elevation_meters, 2),
            }
            try:
                model, model_placement = site_details.build_detail_model(request)
            except ValueError as build_error:
                print("no detail model for", solid["id"], build_error)
            else:
                collector.add_model(
                    model, model_placement["center_x"], model_placement["center_y"], model_placement["rotation_degrees"], base_elevation_meters
                )
                continue
        components = color_components(solid["color"])
        if is_existing and not is_survey:
            components = tuple(
                component + (tint_component - component) * EXISTING_TINT_STRENGTH
                for component, tint_component in zip(components, EXISTING_TINT_COLOR)
            )
        block_count += 1
        lift_meters = (block_count % COPLANAR_LIFT_STEP_COUNT) * COPLANAR_LIFT_STEP_METERS
        block_color = color_text_of(components)
        material_name = f"block_{block_color[1:]}_{round(solid['opacity'] * 100):03d}"
        material = {
            "kind": "block", "color": block_color, "opacity": float(solid["opacity"]), "roughness": BLOCK_ROUGHNESS,
            "metallic": 0.0, "emissive_strength": 0.0,
        }
        for polygon in solid["polygons"]:
            top_elevation_meters = max(solid["top_elevation_meters"], base_elevation_meters + 0.05) + lift_meters
            collector.add(material_name, material, prism_triangles(polygon["exterior"], polygon["interiors"], base_elevation_meters, top_elevation_meters))

    site_layers = project_paths.load_json(project_paths.PROJECT_DIRECTORY / "data" / "sites" / f"{project_paths.STUDY_SITE_KEY}.json")
    demolished_building_ids = set() if is_survey else set(sketch.get("demolished_context_building_ids") or [])
    context_material = {
        "kind": "context", "color": CONTEXT_BUILDING_COLOR, "opacity": 1.0, "roughness": BLOCK_ROUGHNESS, "metallic": 0.0,
        "emissive_strength": 0.0,
    }
    context_building_count = 0
    if visibility.get("contextBuildings") is not False:
        for building in site_layers["layers"]["buildings"]:
            if building["is_station_building"] or building["is_building_part"] or building["osm_id"] in demolished_building_ids:
                continue
            height_meters = building["height_meters"] or CONTEXT_BUILDING_DEFAULT_HEIGHT_METERS
            interiors = [interior[:-1] for interior in building.get("interiors") or []]
            collector.add("context_buildings", context_material, prism_triangles(building["exterior"][:-1], interiors, 0.0, height_meters))
            context_building_count += 1

    material_names = sorted(collector.triangle_arrays_by_name)
    arrays = {}
    materials = []
    triangle_count = 0
    for material_index, material_name in enumerate(material_names):
        triangles = numpy.vstack(collector.triangle_arrays_by_name[material_name])
        arrays[f"triangles_{material_index:03d}"] = triangles
        triangle_count += len(triangles)
        materials.append(dict(collector.materials_by_name[material_name], name=material_name, triangle_count=len(triangles)))
    numpy.savez_compressed(OUTPUT_DIRECTORY / f"scene_{sketch_name}.npz", **arrays)

    aerial = project_paths.load_json(project_paths.PROJECT_DIRECTORY / "data" / "aerial" / f"{project_paths.STUDY_SITE_KEY}.json")
    if is_survey or not proposal_corner_blocks:
        # The survey is framed like the proposal it is compared with (bounds given on the command line).
        proposal_corner_blocks = [json.loads(sys.argv[2]), json.loads(sys.argv[3])]
    proposal_corners = numpy.asarray(proposal_corner_blocks)
    description = {
        "sketch_name": sketch_name,
        "materials": materials,
        "ground_extent_meters": aerial["extent_local_meters"],
        "ground_photo_file_name": f"{project_paths.STUDY_SITE_KEY}.jpg",
        "proposal_bounds_meters": {
            "minimum": proposal_corners.min(axis=0).round(1).tolist(),
            "maximum": proposal_corners.max(axis=0).round(1).tolist(),
        },
    }
    with open(OUTPUT_DIRECTORY / f"scene_{sketch_name}.json", "w", encoding="utf-8") as description_file:
        json.dump(description, description_file, indent=1)
    print("solids shown", shown_solid_count, "context buildings", context_building_count, "materials", len(materials), "triangles", triangle_count)
    print("proposal bounds", description["proposal_bounds_meters"])


if __name__ == "__main__":
    main()
