"""Blender script: renders preview images of building-template USD files.

Run by build_building_templates.py as
    blender --background --factory-startup --python render_previews.py -- <jobs.json>

jobs.json: {"jobs": [{"files": [{"path": "...usdc", "offset": [x, y]}], "output": "...png",
                      "view": "overview" | "street", "samples": 96}]}
"""

import json
import math
import sys

import bpy
import mathutils

GLASS_NAME_PREFIXES = ("glass_", "arcade_roof_translucent")
SUN_DIRECTION_TOWARD_LIGHT = mathutils.Vector((-0.55, -0.62, 0.56)).normalized()
OVERVIEW_VIEW_DIRECTION = mathutils.Vector((0.72, -1.0, 0.0)).normalized()


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    preferences = bpy.context.preferences.addons["cycles"].preferences
    for device_type in ("OPTIX", "CUDA"):
        try:
            preferences.compute_device_type = device_type
            preferences.get_devices()
            for device in preferences.devices:
                device.use = True
            break
        except Exception:
            continue
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.transparent_max_bounces = 24
    scene.render.image_settings.file_format = "PNG"
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    return scene


def make_glass_material(material):
    """See-through glazing: tinted transparency with Fresnel reflection, so daylight reaches the interiors."""
    base_color = (0.7, 0.8, 0.82, 1.0)
    opacity = 0.3
    if material.use_nodes:
        for node in material.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                base_color = tuple(node.inputs["Base Color"].default_value)
                opacity = node.inputs["Alpha"].default_value
    node_tree = material.node_tree
    node_tree.nodes.clear()
    output_node = node_tree.nodes.new("ShaderNodeOutputMaterial")
    mix_node = node_tree.nodes.new("ShaderNodeMixShader")
    transparent_node = node_tree.nodes.new("ShaderNodeBsdfTransparent")
    glossy_node = node_tree.nodes.new("ShaderNodeBsdfGlossy")
    fresnel_node = node_tree.nodes.new("ShaderNodeFresnel")
    add_node = node_tree.nodes.new("ShaderNodeMath")
    tint_strength = min(1.0, opacity * 1.6)
    transparent_node.inputs["Color"].default_value = tuple(1.0 + (color_component - 1.0) * tint_strength for color_component in base_color[:3]) + (1.0,)
    glossy_node.inputs["Roughness"].default_value = 0.03 if opacity < 0.6 else 0.35
    glossy_node.inputs["Color"].default_value = (0.9, 0.95, 1.0, 1.0)
    fresnel_node.inputs["IOR"].default_value = 1.5
    add_node.operation = "ADD"
    add_node.use_clamp = True
    add_node.inputs[1].default_value = 0.06 + opacity * 0.25
    node_tree.links.new(fresnel_node.outputs["Fac"], add_node.inputs[0])
    node_tree.links.new(add_node.outputs["Value"], mix_node.inputs["Fac"])
    node_tree.links.new(transparent_node.outputs["BSDF"], mix_node.inputs[1])
    node_tree.links.new(glossy_node.outputs["BSDF"], mix_node.inputs[2])
    node_tree.links.new(mix_node.outputs["Shader"], output_node.inputs["Surface"])


def import_buildings(files):
    for file_entry in files:
        objects_before = set(bpy.data.objects)
        bpy.ops.wm.usd_import(filepath=file_entry["path"])
        offset = file_entry.get("offset", [0, 0])
        for imported_object in set(bpy.data.objects) - objects_before:
            if imported_object.parent is None:
                imported_object.location.x += offset[0]
                imported_object.location.y += offset[1]
    for mesh in bpy.data.meshes:
        # Every part is a faceted solid: no smoothing across box edges.
        mesh.polygons.foreach_set("use_smooth", [False] * len(mesh.polygons))
        mesh.update()
    for material in bpy.data.materials:
        if material.name.startswith(GLASS_NAME_PREFIXES):
            make_glass_material(material)
    bpy.context.view_layer.update()


def scene_bounds():
    minimum_corner = mathutils.Vector((math.inf, math.inf, math.inf))
    maximum_corner = mathutils.Vector((-math.inf, -math.inf, -math.inf))
    for scene_object in bpy.data.objects:
        if scene_object.type != "MESH":
            continue
        for corner in scene_object.bound_box:
            world_corner = scene_object.matrix_world @ mathutils.Vector(corner)
            for axis_index in range(3):
                minimum_corner[axis_index] = min(minimum_corner[axis_index], world_corner[axis_index])
                maximum_corner[axis_index] = max(maximum_corner[axis_index], world_corner[axis_index])
    return minimum_corner, maximum_corner


def add_environment(scene, minimum_corner, maximum_corner, job):
    world = bpy.data.worlds.new("Sky")
    scene.world = world
    world.use_nodes = True
    node_tree = world.node_tree
    background_node = node_tree.nodes["Background"]
    sky_node = node_tree.nodes.new("ShaderNodeTexSky")
    available_sky_types = [item.identifier for item in sky_node.bl_rna.properties["sky_type"].enum_items]
    for preferred_sky_type in ("MULTIPLE_SCATTERING", "NISHITA", "HOSEK_WILKIE"):
        if preferred_sky_type in available_sky_types:
            sky_node.sky_type = preferred_sky_type
            break
    sun_elevation = math.asin(SUN_DIRECTION_TOWARD_LIGHT.z)
    for property_name, property_value in (("sun_disc", False), ("sun_elevation", sun_elevation),
                                          ("sun_rotation", math.atan2(SUN_DIRECTION_TOWARD_LIGHT.x, SUN_DIRECTION_TOWARD_LIGHT.y))):
        if hasattr(sky_node, property_name):
            setattr(sky_node, property_name, property_value)
    background_node.inputs["Strength"].default_value = float(job.get("sky_strength", 0.06))
    node_tree.links.new(sky_node.outputs["Color"], background_node.inputs["Color"])

    sun_data = bpy.data.lights.new("Sun", "SUN")
    sun_data.energy = float(job.get("sun_strength", 4.0))
    sun_data.angle = math.radians(1.5)
    sun_object = bpy.data.objects.new("Sun", sun_data)
    scene.collection.objects.link(sun_object)
    sun_object.rotation_euler = (-SUN_DIRECTION_TOWARD_LIGHT).to_track_quat("-Z", "Y").to_euler()

    ground_size = max(maximum_corner.x - minimum_corner.x, maximum_corner.y - minimum_corner.y, maximum_corner.z) * 12 + 30000
    bpy.ops.mesh.primitive_plane_add(size=ground_size, location=((minimum_corner.x + maximum_corner.x) / 2, (minimum_corner.y + maximum_corner.y) / 2, -0.02))
    ground_material = bpy.data.materials.new("ground_paving")
    ground_material.use_nodes = True
    principled_node = ground_material.node_tree.nodes["Principled BSDF"]
    principled_node.inputs["Base Color"].default_value = (0.33, 0.33, 0.32, 1.0)
    principled_node.inputs["Roughness"].default_value = 0.85
    bpy.context.object.data.materials.append(ground_material)


def add_camera(scene, minimum_corner, maximum_corner, view, camera_override=None):
    camera_data = bpy.data.cameras.new("Camera")
    camera_object = bpy.data.objects.new("Camera", camera_data)
    scene.collection.objects.link(camera_object)
    scene.camera = camera_object
    size = maximum_corner - minimum_corner
    center = (minimum_corner + maximum_corner) / 2
    height = maximum_corner.z
    plan_extent = max(size.x, size.y)
    if camera_override:
        scene.render.resolution_x, scene.render.resolution_y = 1500, 1000
        camera_data.lens = float(camera_override.get("lens", 24))
        camera_position = mathutils.Vector(camera_override["position"])
        target = mathutils.Vector(camera_override["target"])
    elif view == "street":
        # Eye-level view of the front, from the street corner on the right.
        scene.render.resolution_x, scene.render.resolution_y = 1500, 1000
        camera_data.lens = 24
        shown_width = min(size.x, 46.0)
        viewing_distance = max(13.0, 0.75 * shown_width + 6.0)
        camera_position = mathutils.Vector((maximum_corner.x - 0.12 * shown_width + 5.0, minimum_corner.y - viewing_distance, 2.2))
        target = mathutils.Vector((maximum_corner.x - 0.62 * shown_width, minimum_corner.y + 2.0, min(height * 0.42, 9.5)))
    else:
        is_tall = height > 1.3 * plan_extent
        scene.render.resolution_x, scene.render.resolution_y = (1000, 1400) if is_tall else (1500, 1050)
        camera_data.lens = 50
        elevation_angle = math.radians(14 if is_tall else 24)
        view_direction = (OVERVIEW_VIEW_DIRECTION * math.cos(elevation_angle) + mathutils.Vector((0, 0, math.sin(elevation_angle)))).normalized()
        target = mathutils.Vector((center.x, center.y, height * 0.47))
        bounding_radius = 0.5 * math.sqrt(size.x ** 2 + size.y ** 2 + height ** 2)
        aspect_ratio = scene.render.resolution_x / scene.render.resolution_y
        horizontal_field_of_view = 2 * math.atan(18.0 / camera_data.lens)
        narrow_field_of_view = horizontal_field_of_view if aspect_ratio <= 1 else 2 * math.atan(math.tan(horizontal_field_of_view / 2) / aspect_ratio)
        camera_position = target + view_direction * (bounding_radius / math.sin(narrow_field_of_view / 2) * 1.02)
    camera_object.location = camera_position
    camera_object.rotation_euler = (target - camera_position).to_track_quat("-Z", "Y").to_euler()
    camera_data.clip_end = 5000


def render_job(job):
    scene = reset_scene()
    import_buildings(job["files"])
    minimum_corner, maximum_corner = scene_bounds()
    add_environment(scene, minimum_corner, maximum_corner, job)
    scene.view_settings.exposure = float(job.get("exposure", 0.0))
    if job.get("resolution_percentage"):
        scene.render.resolution_percentage = int(job["resolution_percentage"])
    add_camera(scene, minimum_corner, maximum_corner, job.get("view", "overview"), job.get("camera"))
    scene.cycles.samples = int(job.get("samples", 96))
    scene.render.filepath = job["output"]
    bpy.ops.render.render(write_still=True)
    print("RENDERED", job["output"], flush=True)


def main():
    jobs_file = sys.argv[sys.argv.index("--") + 1]
    with open(jobs_file, encoding="utf-8") as jobs_stream:
        jobs = json.load(jobs_stream)["jobs"]
    for job in jobs:
        render_job(job)


main()
