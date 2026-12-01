"""Build the Beijing 5th Ring city visualization inside Blender.

Run this from Blender's Scripting workspace (open the file, press Run
Script). It adds a "BetterBeijing" collection containing:

  - a terrain mesh built from maps/beijing_5th_ring_terrain_utm50n.npy
    with the full-res aerial JPEG draped on it via UV mapping, and
  - the extruded buildings imported from
    maps/beijing_5th_ring_buildings_utm50n.glb (two objects: tagged
    real heights and generic 24 m fabric), whose bases follow the terrain.

Everything is in meters. X = east, Y = north, Z = elevation above sea
level (the city plain sits around +45 m). Horizontal coordinates are UTM
Zone 50N minus the local origin E 446351, N 4415737.

Nothing in the existing scene is deleted or modified except the viewport
clip distance (the scene is 32 km wide, so the default 1 km far clip
would hide almost everything).
"""

import json
import math
import pathlib

import bpy
import numpy

MAPS_DIRECTORY = pathlib.Path(r"C:\Users\qli\Desktop\IT\2607_BetterBeijing\maps")
TERRAIN_PREFIX = MAPS_DIRECTORY / "beijing_5th_ring_terrain_utm50n"
BUILDINGS_GLB_PATH = MAPS_DIRECTORY / "beijing_5th_ring_buildings_utm50n.glb"
# The 16k file is resampled from the full-res aerial specifically for
# Blender: ~1 GB decoded instead of ~5 GB, and it fits the 16,384 px
# texture size GPUs can display (the full-res JPEG exceeds it and shows
# black/blurry in the viewport). For a final Cycles render you can point
# this at beijing_5th_ring_aerial_full_res.jpg instead.
AERIAL_IMAGE_PATH = MAPS_DIRECTORY / "beijing_5th_ring_aerial_blender_16k.jpg"

COLLECTION_NAME = "BetterBeijing"
VIEWPORT_FAR_CLIP_METERS = 200000.0


def get_or_create_collection(collection_name):
    collection = bpy.data.collections.get(collection_name)
    if collection is None:
        collection = bpy.data.collections.new(collection_name)
        bpy.context.scene.collection.children.link(collection)
    return collection


def activate_collection(collection_name):
    def find_layer_collection(layer_collection):
        if layer_collection.name == collection_name:
            return layer_collection
        for child in layer_collection.children:
            found = find_layer_collection(child)
            if found is not None:
                return found
        return None

    layer_collection = find_layer_collection(bpy.context.view_layer.layer_collection)
    if layer_collection is not None:
        bpy.context.view_layer.active_layer_collection = layer_collection


def build_terrain_object(collection):
    existing_terrain = bpy.data.objects.get("Terrain_Beijing5thRing")
    if existing_terrain is not None:
        print("terrain already in the scene, skipping rebuild")
        return existing_terrain
    print("building terrain mesh...")
    heightfield = numpy.load(str(TERRAIN_PREFIX.with_suffix(".npy")))
    metadata = json.loads(TERRAIN_PREFIX.with_suffix(".json").read_text())
    row_count, column_count = heightfield.shape
    grid_spacing = metadata["grid_spacing_meters"]
    grid_west = metadata["grid_west_local"]
    grid_south = metadata["grid_south_local"]

    east_coordinates = grid_west + numpy.arange(column_count) * grid_spacing
    north_coordinates = grid_south + numpy.arange(row_count) * grid_spacing
    mesh_east, mesh_north = numpy.meshgrid(east_coordinates, north_coordinates)
    vertex_positions = numpy.column_stack(
        (mesh_east.ravel(), mesh_north.ravel(), heightfield.ravel())
    ).astype(numpy.float32)
    vertex_count = len(vertex_positions)

    quad_row, quad_column = numpy.meshgrid(
        numpy.arange(row_count - 1), numpy.arange(column_count - 1), indexing="ij"
    )
    lower_left = (quad_row * column_count + quad_column).ravel()
    # Counterclockwise seen from above, so the normals point up.
    loop_vertex_indices = numpy.column_stack(
        (
            lower_left,
            lower_left + 1,
            lower_left + column_count + 1,
            lower_left + column_count,
        )
    ).ravel()
    quad_count = len(lower_left)

    mesh = bpy.data.meshes.new("terrain_5th_ring")
    mesh.vertices.add(vertex_count)
    mesh.vertices.foreach_set("co", vertex_positions.ravel())
    mesh.loops.add(quad_count * 4)
    mesh.loops.foreach_set("vertex_index", loop_vertex_indices.astype(numpy.int32))
    mesh.polygons.add(quad_count)
    mesh.polygons.foreach_set(
        "loop_start", (numpy.arange(quad_count, dtype=numpy.int32) * 4)
    )
    try:
        mesh.polygons.foreach_set(
            "loop_total", numpy.full(quad_count, 4, dtype=numpy.int32)
        )
    except AttributeError:
        pass  # Blender 4.x derives loop_total from loop_start
    mesh.update(calc_edges=True)
    mesh.validate()
    mesh.polygons.foreach_set("use_smooth", numpy.ones(quad_count, dtype=bool))

    # UVs: planar map of the aerial extent, image origin at the southwest.
    aerial_extent = metadata["aerial_extent_local"]
    u_per_vertex = (vertex_positions[:, 0] - aerial_extent["west"]) / (
        aerial_extent["east"] - aerial_extent["west"]
    )
    v_per_vertex = (vertex_positions[:, 1] - aerial_extent["south"]) / (
        aerial_extent["north"] - aerial_extent["south"]
    )
    uv_layer = mesh.uv_layers.new(name="aerial")
    uv_per_loop = numpy.column_stack(
        (u_per_vertex[loop_vertex_indices], v_per_vertex[loop_vertex_indices])
    ).astype(numpy.float32)
    uv_layer.data.foreach_set("uv", uv_per_loop.ravel())

    terrain_object = bpy.data.objects.new("Terrain_Beijing5thRing", mesh)
    collection.objects.link(terrain_object)
    print(f"terrain: {vertex_count} vertices, {quad_count} quads")
    return terrain_object


def build_aerial_material():
    print("loading aerial image (the full-res file takes a while)...")
    material = bpy.data.materials.new("AerialDrape")
    material.use_nodes = True
    principled_node = material.node_tree.nodes.get("Principled BSDF")
    image_node = material.node_tree.nodes.new("ShaderNodeTexImage")
    image_node.image = bpy.data.images.load(str(AERIAL_IMAGE_PATH))
    image_node.extension = "EXTEND"
    image_node.location = (-400, 300)
    material.node_tree.links.new(
        image_node.outputs["Color"], principled_node.inputs["Base Color"]
    )
    principled_node.inputs["Roughness"].default_value = 1.0
    for specular_input_name in ("Specular", "Specular IOR Level"):
        if specular_input_name in principled_node.inputs:
            principled_node.inputs[specular_input_name].default_value = 0.0
            break
    return material


def import_buildings():
    already_imported = any(
        object_name.startswith("buildings_tagged_height")
        for object_name in bpy.data.objects.keys()
    )
    if already_imported:
        print("buildings already in the scene, skipping import")
        return
    print("importing buildings GLB...")
    bpy.ops.import_scene.gltf(filepath=str(BUILDINGS_GLB_PATH))


def add_sun(collection):
    if "Sun_Beijing" in bpy.data.objects:
        return
    sun_light = bpy.data.lights.new("Sun_Beijing", type="SUN")
    sun_light.energy = 3.0
    sun_object = bpy.data.objects.new("Sun_Beijing", sun_light)
    sun_object.rotation_euler = (math.radians(50.0), 0.0, math.radians(-35.0))
    collection.objects.link(sun_object)


def show_the_city_in_the_viewport():
    """Extend clipping, switch to Material Preview and frame the scene."""
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type != "VIEW_3D":
                continue
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    space.clip_end = VIEWPORT_FAR_CLIP_METERS
                    space.shading.type = "MATERIAL"
            for region in area.regions:
                if region.type == "WINDOW":
                    try:
                        with bpy.context.temp_override(
                            window=window, area=area, region=region
                        ):
                            bpy.ops.view3d.view_all()
                    except Exception as framing_error:
                        print(f"could not auto-frame the view: {framing_error}")


def main():
    collection = get_or_create_collection(COLLECTION_NAME)
    activate_collection(COLLECTION_NAME)

    terrain_object = build_terrain_object(collection)
    if not terrain_object.data.materials:
        terrain_object.data.materials.append(build_aerial_material())
    import_buildings()
    add_sun(collection)
    show_the_city_in_the_viewport()

    print("DONE - the viewport is framed on the city in Material Preview.")


main()
