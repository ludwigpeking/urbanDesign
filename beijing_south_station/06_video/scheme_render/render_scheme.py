"""Blender (Cycles) rendering of an exported sketch scene: a slow arc around the scheme.

Run with Blender, in the folder that holds scene_<sketch>.npz, scene_<sketch>.json and the ground photo:

  Blender --background --python render_scheme.py -- --sketch 03 --stills 1,300,600
  Blender --background --python render_scheme.py -- --sketch 03 --first-frame 1 --last-frame 600

Frames go to frames_<sketch>/frame_0001.png ...; frames that exist already are skipped.
"""

import argparse
import json
import math
import pathlib
import sys

import bpy
import mathutils
import numpy

FOLDER = pathlib.Path(__file__).resolve().parent

FRAME_RATE = 30
FRAME_COUNT = 600
IMAGE_WIDTH_PIXELS = 1920
IMAGE_HEIGHT_PIXELS = 1080
SAMPLE_COUNT = 80

# Camera: an arc around the middle of the scheme, seen from the south-west towards the south-east, with a long lens.
CAMERA_FOCAL_LENGTH_MILLIMETERS = 50.0
CAMERA_START_BEARING_DEGREES = -142.0   # mathematical angle of the camera seen from the target (0 = east, -90 = south)
CAMERA_END_BEARING_DEGREES = -62.0
CAMERA_START_DISTANCE_METERS = 1600.0
CAMERA_END_DISTANCE_METERS = 1400.0
CAMERA_START_HEIGHT_METERS = 720.0
CAMERA_END_HEIGHT_METERS = 620.0
CAMERA_TARGET_HEIGHT_METERS = 45.0

# Sun: the same direction as in the app's 3D view (from the south-east, about 38 degrees above the horizon).
SUN_DIRECTION = mathutils.Vector((900.0, -700.0, 900.0)).normalized()
SUN_STRENGTH_WATTS_PER_SQUARE_METER = 5.0
SUN_ANGULAR_DIAMETER_DEGREES = 1.2
SKY_STRENGTH = 0.22
SURROUNDING_GROUND_HALF_SIDE_METERS = 30000.0
# Distance haze: beyond the surveyed city everything dissolves into the colour of the horizon, so the edge of the
# model never shows. Distances are measured on the ground from the site centre.
HAZE_COLOR = (0.66, 0.76, 0.90)
HAZE_START_DISTANCE_METERS = 780.0
HAZE_FULL_DISTANCE_METERS = 1120.0
GLASS_MINIMUM_REFLECTION_FRACTION = 0.12
EMISSION_STRENGTH_PER_EMISSIVE_STRENGTH = 1.5


def linear_color(color_text):
    components = [int(color_text[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    return [component / 12.92 if component <= 0.04045 else ((component + 0.055) / 1.055) ** 2.4 for component in components]


def create_glass_material(name, color, opacity, roughness):
    """Window glass as a sheet: lets light through tinted, and reflects the sky more strongly at flat angles."""
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    nodes.clear()
    output_node = nodes.new("ShaderNodeOutputMaterial")
    mix_node = nodes.new("ShaderNodeMixShader")
    transparent_node = nodes.new("ShaderNodeBsdfTransparent")
    glossy_node = nodes.new("ShaderNodeBsdfGlossy")
    fresnel_node = nodes.new("ShaderNodeFresnel")
    range_node = nodes.new("ShaderNodeMapRange")
    # The more opaque the glass is meant to be, the darker what is seen through it.
    see_through_fraction = 1.0 - opacity
    transparent_node.inputs["Color"].default_value = [see_through_fraction + (1.0 - see_through_fraction) * component * 0.6 for component in color] + [1.0]
    glossy_node.inputs["Color"].default_value = [0.75 + 0.25 * component for component in color] + [1.0]
    glossy_node.inputs["Roughness"].default_value = max(roughness, 0.02)
    fresnel_node.inputs["IOR"].default_value = 1.5
    range_node.inputs["From Min"].default_value = 0.0
    range_node.inputs["From Max"].default_value = 1.0
    range_node.inputs["To Min"].default_value = GLASS_MINIMUM_REFLECTION_FRACTION + 0.25 * opacity
    range_node.inputs["To Max"].default_value = 1.0
    links.new(fresnel_node.outputs["Fac"], range_node.inputs["Value"])
    links.new(range_node.outputs["Result"], mix_node.inputs["Fac"])
    links.new(transparent_node.outputs["BSDF"], mix_node.inputs[1])
    links.new(glossy_node.outputs["BSDF"], mix_node.inputs[2])
    links.new(mix_node.outputs["Shader"], output_node.inputs["Surface"])
    return material


def add_distance_haze(material):
    """Mixes the surface towards the horizon colour with the distance from the site centre."""
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    output_node = next(node for node in nodes if node.bl_idname == "ShaderNodeOutputMaterial")
    surface_socket = output_node.inputs["Surface"].links[0].from_socket
    geometry_node = nodes.new("ShaderNodeNewGeometry")
    flatten_node = nodes.new("ShaderNodeVectorMath")
    flatten_node.operation = "MULTIPLY"
    flatten_node.inputs[1].default_value = (1.0, 1.0, 0.0)
    length_node = nodes.new("ShaderNodeVectorMath")
    length_node.operation = "LENGTH"
    range_node = nodes.new("ShaderNodeMapRange")
    range_node.interpolation_type = "SMOOTHSTEP"
    range_node.inputs["From Min"].default_value = HAZE_START_DISTANCE_METERS
    range_node.inputs["From Max"].default_value = HAZE_FULL_DISTANCE_METERS
    haze_node = nodes.new("ShaderNodeEmission")
    haze_node.inputs["Color"].default_value = list(HAZE_COLOR) + [1.0]
    haze_node.inputs["Strength"].default_value = 1.0
    mix_node = nodes.new("ShaderNodeMixShader")
    links.new(geometry_node.outputs["Position"], flatten_node.inputs[0])
    links.new(flatten_node.outputs["Vector"], length_node.inputs[0])
    links.new(length_node.outputs["Value"], range_node.inputs["Value"])
    links.new(range_node.outputs["Result"], mix_node.inputs["Fac"])
    links.new(surface_socket, mix_node.inputs[1])
    links.new(haze_node.outputs["Emission"], mix_node.inputs[2])
    links.new(mix_node.outputs["Shader"], output_node.inputs["Surface"])
    return material


def create_surface_material(name, description):
    return add_distance_haze(create_plain_surface_material(name, description))


def create_plain_surface_material(name, description):
    color = linear_color(description["color"])
    if description["kind"] == "model" and description["opacity"] < 1.0:
        return create_glass_material(name, color, description["opacity"], description["roughness"])
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    principled_node = material.node_tree.nodes["Principled BSDF"]
    principled_node.inputs["Base Color"].default_value = color + [1.0]
    principled_node.inputs["Roughness"].default_value = description["roughness"]
    principled_node.inputs["Metallic"].default_value = description["metallic"]
    if description["opacity"] < 1.0:
        principled_node.inputs["Alpha"].default_value = description["opacity"]
    if description["emissive_strength"] > 0.0:
        principled_node.inputs["Emission Color"].default_value = color + [1.0]
        principled_node.inputs["Emission Strength"].default_value = description["emissive_strength"] * EMISSION_STRENGTH_PER_EMISSIVE_STRENGTH
    return material


def create_triangle_object(name, triangles, material):
    corner_count = triangles.shape[0] * 3
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(corner_count)
    mesh.vertices.foreach_set("co", triangles.reshape(-1).astype("float32"))
    mesh.loops.add(corner_count)
    mesh.loops.foreach_set("vertex_index", numpy.arange(corner_count, dtype="int32"))
    mesh.polygons.add(triangles.shape[0])
    mesh.polygons.foreach_set("loop_start", numpy.arange(0, corner_count, 3, dtype="int32"))
    mesh.polygons.foreach_set("loop_total", numpy.full(triangles.shape[0], 3, dtype="int32"))
    mesh.update(calc_edges=True)
    mesh.materials.append(material)
    mesh_object = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(mesh_object)
    return mesh_object


def create_ground(description):
    extent = description["ground_extent_meters"]
    mesh = bpy.data.meshes.new("ground_photo")
    corners = [(extent["west"], extent["south"], -0.05), (extent["east"], extent["south"], -0.05),
               (extent["east"], extent["north"], -0.05), (extent["west"], extent["north"], -0.05)]
    mesh.from_pydata(corners, [], [(0, 1, 2, 3)])
    texture_layer = mesh.uv_layers.new(name="photo")
    for loop_index, texture_coordinates in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        texture_layer.data[loop_index].uv = texture_coordinates
    material = bpy.data.materials.new("ground_photo")
    material.use_nodes = True
    principled_node = material.node_tree.nodes["Principled BSDF"]
    image_node = material.node_tree.nodes.new("ShaderNodeTexImage")
    image_node.image = bpy.data.images.load(str(FOLDER / description["ground_photo_file_name"]))
    image_node.extension = "EXTEND"
    material.node_tree.links.new(image_node.outputs["Color"], principled_node.inputs["Base Color"])
    principled_node.inputs["Roughness"].default_value = 1.0
    principled_node.inputs["Specular IOR Level"].default_value = 0.0
    add_distance_haze(material)
    mesh.materials.append(material)
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("ground_photo", mesh))

    half_side = SURROUNDING_GROUND_HALF_SIDE_METERS
    surrounding_mesh = bpy.data.meshes.new("surrounding_ground")
    surrounding_mesh.from_pydata(
        [(-half_side, -half_side, -0.6), (half_side, -half_side, -0.6), (half_side, half_side, -0.6), (-half_side, half_side, -0.6)],
        [], [(0, 1, 2, 3)]
    )
    surrounding_material = bpy.data.materials.new("surrounding_ground")
    surrounding_material.use_nodes = True
    surrounding_node = surrounding_material.node_tree.nodes["Principled BSDF"]
    surrounding_node.inputs["Base Color"].default_value = list(HAZE_COLOR) + [1.0]
    surrounding_node.inputs["Roughness"].default_value = 1.0
    add_distance_haze(surrounding_material)
    surrounding_mesh.materials.append(surrounding_material)
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("surrounding_ground", surrounding_mesh))


def create_sky_and_sun():
    scene = bpy.context.scene
    world = bpy.data.worlds.new("sky")
    world.use_nodes = True
    scene.world = world
    nodes = world.node_tree.nodes
    background_node = nodes["Background"]
    sky_node = nodes.new("ShaderNodeTexSky")
    sky_type_names = [item.identifier for item in sky_node.bl_rna.properties["sky_type"].enum_items]
    print("sky types:", sky_type_names)
    for preferred_name in ("MULTIPLE_SCATTERING", "NISHITA", "SINGLE_SCATTERING", "HOSEK_WILKIE"):
        if preferred_name in sky_type_names:
            sky_node.sky_type = preferred_name
            break
    sun_elevation_radians = math.asin(SUN_DIRECTION.z)
    if hasattr(sky_node, "sun_disc"):
        sky_node.sun_disc = False
    if hasattr(sky_node, "sun_elevation"):
        sky_node.sun_elevation = sun_elevation_radians
    if hasattr(sky_node, "sun_direction"):
        sky_node.sun_direction = SUN_DIRECTION
    world.node_tree.links.new(sky_node.outputs["Color"], background_node.inputs["Color"])
    background_node.inputs["Strength"].default_value = SKY_STRENGTH
    # The sky lights the scene; the camera itself sees the plain horizon colour, the same as the distance haze.
    haze_background_node = nodes.new("ShaderNodeBackground")
    haze_background_node.inputs["Color"].default_value = list(HAZE_COLOR) + [1.0]
    haze_background_node.inputs["Strength"].default_value = 1.0
    light_path_node = nodes.new("ShaderNodeLightPath")
    mix_node = nodes.new("ShaderNodeMixShader")
    world_output_node = next(node for node in nodes if node.bl_idname == "ShaderNodeOutputWorld")
    world.node_tree.links.new(light_path_node.outputs["Is Camera Ray"], mix_node.inputs["Fac"])
    world.node_tree.links.new(background_node.outputs["Background"], mix_node.inputs[1])
    world.node_tree.links.new(haze_background_node.outputs["Background"], mix_node.inputs[2])
    world.node_tree.links.new(mix_node.outputs["Shader"], world_output_node.inputs["Surface"])

    sun_data = bpy.data.lights.new("sun", "SUN")
    sun_data.energy = SUN_STRENGTH_WATTS_PER_SQUARE_METER
    sun_data.angle = math.radians(SUN_ANGULAR_DIAMETER_DEGREES)
    sun_data.color = (1.0, 0.96, 0.9)
    sun_object = bpy.data.objects.new("sun", sun_data)
    # A sun lamp shines along its own -Z axis.
    sun_object.rotation_euler = (-SUN_DIRECTION).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(sun_object)


def eased_fraction(fraction):
    # Mostly even speed, with a soft start and end.
    smooth_fraction = fraction * fraction * (3.0 - 2.0 * fraction)
    return 0.6 * fraction + 0.4 * smooth_fraction


def create_camera(description):
    scene = bpy.context.scene
    bounds = description["proposal_bounds_meters"]
    target = mathutils.Vector((
        (bounds["minimum"][0] + bounds["maximum"][0]) / 2, (bounds["minimum"][1] + bounds["maximum"][1]) / 2, CAMERA_TARGET_HEIGHT_METERS
    ))
    camera_data = bpy.data.cameras.new("camera")
    camera_data.lens = CAMERA_FOCAL_LENGTH_MILLIMETERS
    camera_data.sensor_width = 36.0
    camera_data.clip_start = 5.0
    camera_data.clip_end = 60000.0
    camera_object = bpy.data.objects.new("camera", camera_data)
    camera_object.rotation_mode = "QUATERNION"
    scene.collection.objects.link(camera_object)
    scene.camera = camera_object
    previous_rotation = None
    for frame_number in range(1, FRAME_COUNT + 1):
        fraction = eased_fraction((frame_number - 1) / (FRAME_COUNT - 1))
        bearing = math.radians(CAMERA_START_BEARING_DEGREES + (CAMERA_END_BEARING_DEGREES - CAMERA_START_BEARING_DEGREES) * fraction)
        distance = CAMERA_START_DISTANCE_METERS + (CAMERA_END_DISTANCE_METERS - CAMERA_START_DISTANCE_METERS) * fraction
        height = CAMERA_START_HEIGHT_METERS + (CAMERA_END_HEIGHT_METERS - CAMERA_START_HEIGHT_METERS) * fraction
        position = mathutils.Vector((target.x + distance * math.cos(bearing), target.y + distance * math.sin(bearing), height))
        rotation = (target - position).to_track_quat("-Z", "Y")
        if previous_rotation is not None:
            rotation.make_compatible(previous_rotation)
        previous_rotation = rotation
        camera_object.location = position
        camera_object.rotation_quaternion = rotation
        camera_object.keyframe_insert("location", frame=frame_number)
        camera_object.keyframe_insert("rotation_quaternion", frame=frame_number)


def configure_render(sample_count):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    cycles_preferences = bpy.context.preferences.addons["cycles"].preferences
    try:
        cycles_preferences.compute_device_type = "METAL"
        cycles_preferences.get_devices()
        for device in cycles_preferences.devices:
            device.use = True
        scene.cycles.device = "GPU"
        print("render devices:", [(device.name, device.type) for device in cycles_preferences.devices])
    except Exception as device_error:
        print("no graphics card rendering:", device_error)
    scene.cycles.samples = sample_count
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.cycles.transparent_max_bounces = 24
    scene.cycles.sample_clamp_indirect = 8.0
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.render.use_persistent_data = True
    scene.render.resolution_x = IMAGE_WIDTH_PIXELS
    scene.render.resolution_y = IMAGE_HEIGHT_PIXELS
    scene.render.resolution_percentage = 100
    scene.render.fps = FRAME_RATE
    scene.frame_start = 1
    scene.frame_end = FRAME_COUNT
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.use_overwrite = False
    view_transform_names = [item.identifier for item in scene.view_settings.bl_rna.properties["view_transform"].enum_items]
    scene.view_settings.view_transform = "AgX" if "AgX" in view_transform_names else "Filmic"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        print("looks:", [item.identifier for item in scene.view_settings.bl_rna.properties["look"].enum_items][:20])
    scene.view_settings.exposure = 0.0


def main():
    global HAZE_START_DISTANCE_METERS, HAZE_FULL_DISTANCE_METERS, SUN_DIRECTION
    global CAMERA_START_BEARING_DEGREES, CAMERA_END_BEARING_DEGREES, CAMERA_START_DISTANCE_METERS
    global CAMERA_END_DISTANCE_METERS, CAMERA_START_HEIGHT_METERS, CAMERA_END_HEIGHT_METERS
    parser = argparse.ArgumentParser()
    parser.add_argument("--sketch", required=True)
    parser.add_argument("--stills", default="")
    parser.add_argument("--first-frame", type=int, default=1)
    parser.add_argument("--last-frame", type=int, default=FRAME_COUNT)
    parser.add_argument("--samples", type=int, default=SAMPLE_COUNT)
    parser.add_argument("--width", type=int, default=IMAGE_WIDTH_PIXELS)
    parser.add_argument("--height", type=int, default=IMAGE_HEIGHT_PIXELS)
    parser.add_argument("--focal-length", type=float, default=CAMERA_FOCAL_LENGTH_MILLIMETERS)
    parser.add_argument("--stills-name", default="stills")
    # A fixed camera for single pictures (all three are needed): replaces the arc of the animation.
    parser.add_argument("--camera-bearing-degrees", type=float, default=None)
    parser.add_argument("--camera-distance-meters", type=float, default=None)
    parser.add_argument("--camera-height-meters", type=float, default=None)
    parser.add_argument("--sun-direction", default=None, help="direction from the site to the sun as x,y,z (east, north, up)")
    parser.add_argument("--haze-start-distance-meters", type=float, default=HAZE_START_DISTANCE_METERS)
    parser.add_argument("--haze-full-distance-meters", type=float, default=HAZE_FULL_DISTANCE_METERS)
    parser.add_argument("--exposure", type=float, default=-0.55)
    arguments = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])

    if arguments.sun_direction:
        SUN_DIRECTION = mathutils.Vector([float(component) for component in arguments.sun_direction.split(",")]).normalized()
    HAZE_START_DISTANCE_METERS = arguments.haze_start_distance_meters
    HAZE_FULL_DISTANCE_METERS = arguments.haze_full_distance_meters
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with open(FOLDER / f"scene_{arguments.sketch}.json", encoding="utf-8") as description_file:
        description = json.load(description_file)
    triangle_arrays = numpy.load(FOLDER / f"scene_{arguments.sketch}.npz")
    for material_index, material_description in enumerate(description["materials"]):
        material = create_surface_material(material_description["name"], material_description)
        create_triangle_object(material_description["name"], triangle_arrays[f"triangles_{material_index:03d}"], material)
    create_ground(description)
    create_sky_and_sun()
    if arguments.camera_bearing_degrees is not None:
        CAMERA_START_BEARING_DEGREES = CAMERA_END_BEARING_DEGREES = arguments.camera_bearing_degrees
        CAMERA_START_DISTANCE_METERS = CAMERA_END_DISTANCE_METERS = arguments.camera_distance_meters
        CAMERA_START_HEIGHT_METERS = CAMERA_END_HEIGHT_METERS = arguments.camera_height_meters
    create_camera(description)
    configure_render(arguments.samples)
    scene = bpy.context.scene
    scene.view_settings.exposure = arguments.exposure
    scene.render.resolution_x = arguments.width
    scene.render.resolution_y = arguments.height
    scene.camera.data.lens = arguments.focal_length

    if arguments.stills:
        for frame_text in arguments.stills.split(","):
            scene.frame_set(int(frame_text))
            scene.render.filepath = str(FOLDER / f"{arguments.stills_name}_{arguments.sketch}" / f"still_{int(frame_text):04d}.png")
            scene.render.use_overwrite = True
            bpy.ops.render.render(write_still=True)
        return
    scene.frame_start = arguments.first_frame
    scene.frame_end = arguments.last_frame
    scene.render.filepath = str(FOLDER / f"frames_{arguments.sketch}" / "frame_")
    bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
