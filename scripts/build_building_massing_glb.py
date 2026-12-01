"""Build a GLB massing model of Beijing buildings from raw OSM data.

Reads the Overpass JSON tiles produced by download_osm_details.py and
extrudes every building footprint. Buildings with real height information
("height" tag in meters, or "building:levels" x 3 m per level) use it;
buildings without any height data are extruded with a generic default
height. The two populations are exported as two separate glTF nodes with
their own materials, so they can be selected, hidden or restyled
independently in Blender / Rhino.

Coordinates are UTM Zone 50N meters, translated to a local origin so that
float32 vertex precision holds; the origin is printed and embedded in the
glTF node names. Axes follow the glTF convention: X = east, Y = up, Z = south.

With a terrain heightfield (produced by download_terrain_dem.py) as third
argument, every building is lifted so its base sits at the ground elevation
sampled at its footprint centroid; without it, all bases stay at 0.

Usage: build_building_massing_glb.py <raw_details_dir> <output.glb> [<terrain_prefix>]
"""

import json
import pathlib
import re
import sys

import numpy
import trimesh
from pyproj import Transformer
from shapely.geometry import Polygon

RAW_DETAILS_DIRECTORY = pathlib.Path(sys.argv[1])
OUTPUT_GLB_PATH = pathlib.Path(sys.argv[2])
TERRAIN_PREFIX = pathlib.Path(sys.argv[3]) if len(sys.argv) > 3 else None

WGS84_TO_UTM50N = Transformer.from_crs("EPSG:4326", "EPSG:32650", always_xy=True)

METERS_PER_BUILDING_LEVEL = 3.0
DEFAULT_BUILDING_HEIGHT_METERS = 24.0
MINIMUM_FOOTPRINT_AREA_SQUARE_METERS = 4.0

TAGGED_HEIGHT_GROUP = "buildings_tagged_height"
DEFAULT_HEIGHT_GROUP = "buildings_default_height_24m"

GROUP_BASE_COLORS = {
    TAGGED_HEIGHT_GROUP: (0.87, 0.87, 0.87, 1.0),
    DEFAULT_HEIGHT_GROUP: (0.55, 0.58, 0.62, 1.0),
}

# Center of the map bounding box (116.185-116.560 E, 39.745-40.035 N)
# projected to UTM 50N and rounded to whole meters.
LOCAL_ORIGIN_EASTING, LOCAL_ORIGIN_NORTHING = (
    round(coordinate)
    for coordinate in WGS84_TO_UTM50N.transform(
        (116.185 + 116.560) / 2.0, (39.745 + 40.035) / 2.0
    )
)

FIRST_NUMBER_PATTERN = re.compile(r"[-+]?\d+(?:\.\d+)?")


def parse_first_number(raw_value):
    match = FIRST_NUMBER_PATTERN.search(str(raw_value).replace(",", "."))
    if match is None:
        return None
    return float(match.group())


def building_height_meters(tags):
    """Real height in meters, or None if the building carries no height info."""
    for height_tag_name in ("height", "building:height"):
        if height_tag_name in tags:
            height_value = parse_first_number(tags[height_tag_name])
            if height_value is not None and height_value > 0.0:
                return height_value
    if "building:levels" in tags:
        level_count = parse_first_number(tags["building:levels"])
        if level_count is not None and level_count > 0.0:
            return level_count * METERS_PER_BUILDING_LEVEL
    return None


def ring_to_local_coordinates(geometry_points):
    longitudes = [point["lon"] for point in geometry_points]
    latitudes = [point["lat"] for point in geometry_points]
    eastings, northings = WGS84_TO_UTM50N.transform(longitudes, latitudes)
    return [
        (easting - LOCAL_ORIGIN_EASTING, northing - LOCAL_ORIGIN_NORTHING)
        for easting, northing in zip(eastings, northings)
    ]


def is_closed_ring(geometry_points):
    return (
        len(geometry_points) >= 4
        and geometry_points[0]["lon"] == geometry_points[-1]["lon"]
        and geometry_points[0]["lat"] == geometry_points[-1]["lat"]
    )


def building_polygons(element):
    """Footprint polygons (with holes) of one OSM way or relation building."""
    if element["type"] == "way":
        geometry_points = element.get("geometry")
        if not geometry_points or not is_closed_ring(geometry_points):
            return []
        return [Polygon(ring_to_local_coordinates(geometry_points))]

    if element["type"] == "relation":
        outer_rings = []
        inner_rings = []
        for relation_member in element.get("members", []):
            member_geometry = relation_member.get("geometry")
            if relation_member.get("type") != "way" or not member_geometry:
                continue
            if not is_closed_ring(member_geometry):
                continue  # multi-way rings are not stitched; counted by caller
            ring_coordinates = ring_to_local_coordinates(member_geometry)
            if relation_member.get("role") == "inner":
                inner_rings.append(Polygon(ring_coordinates))
            else:
                outer_rings.append(Polygon(ring_coordinates))
        polygons = []
        for outer_ring in outer_rings:
            holes = [
                inner_ring.exterior.coords
                for inner_ring in inner_rings
                if outer_ring.contains(inner_ring.representative_point())
            ]
            polygons.append(Polygon(outer_ring.exterior.coords, holes))
        return polygons

    return []


class TerrainSampler:
    """Bilinear ground-elevation lookup in the local coordinate frame."""

    def __init__(self, terrain_prefix):
        self.heightfield = numpy.load(terrain_prefix.with_suffix(".npy"))
        metadata = json.loads(terrain_prefix.with_suffix(".json").read_text())
        self.grid_west_local = metadata["grid_west_local"]
        self.grid_south_local = metadata["grid_south_local"]
        self.grid_spacing_meters = metadata["grid_spacing_meters"]
        if (
            metadata["local_origin_easting"] != LOCAL_ORIGIN_EASTING
            or metadata["local_origin_northing"] != LOCAL_ORIGIN_NORTHING
        ):
            raise SystemExit("terrain heightfield uses a different local origin")

    def ground_elevation(self, east_local, north_local):
        column_fraction = (east_local - self.grid_west_local) / self.grid_spacing_meters
        row_fraction = (north_local - self.grid_south_local) / self.grid_spacing_meters
        column_low = int(numpy.clip(column_fraction, 0, self.heightfield.shape[1] - 2))
        row_low = int(numpy.clip(row_fraction, 0, self.heightfield.shape[0] - 2))
        fraction_x = min(max(column_fraction - column_low, 0.0), 1.0)
        fraction_y = min(max(row_fraction - row_low, 0.0), 1.0)
        return float(
            self.heightfield[row_low, column_low] * (1 - fraction_x) * (1 - fraction_y)
            + self.heightfield[row_low, column_low + 1] * fraction_x * (1 - fraction_y)
            + self.heightfield[row_low + 1, column_low] * (1 - fraction_x) * fraction_y
            + self.heightfield[row_low + 1, column_low + 1] * fraction_x * fraction_y
        )


def main():
    terrain_sampler = TerrainSampler(TERRAIN_PREFIX) if TERRAIN_PREFIX else None
    if terrain_sampler:
        print("terrain heightfield loaded: building bases follow the ground", flush=True)
    input_files = sorted(RAW_DETAILS_DIRECTORY.glob("osm_details_*.json"))
    if not input_files:
        raise SystemExit(f"no osm_details_*.json in {RAW_DETAILS_DIRECTORY}")
    print(f"local origin: E {LOCAL_ORIGIN_EASTING} N {LOCAL_ORIGIN_NORTHING} (UTM 50N)", flush=True)

    seen_element_identifiers = set()
    skipped_geometry_count = 0
    group_accumulators = {
        group_name: {
            "vertex_blocks": [],
            "face_blocks": [],
            "total_vertex_count": 0,
            "modeled_building_count": 0,
            "modeled_height_values": [],
        }
        for group_name in (TAGGED_HEIGHT_GROUP, DEFAULT_HEIGHT_GROUP)
    }

    for input_file in input_files:
        print(f"processing {input_file.name}", flush=True)
        payload = json.loads(input_file.read_text(encoding="utf-8"))
        for element in payload.get("elements", []):
            element_identifier = (element["type"], element["id"])
            if element_identifier in seen_element_identifiers:
                continue
            seen_element_identifiers.add(element_identifier)
            tags = element.get("tags", {})
            if "building" not in tags or tags["building"] == "no":
                continue

            height_meters = building_height_meters(tags)
            if height_meters is None:
                group_name = DEFAULT_HEIGHT_GROUP
                height_meters = DEFAULT_BUILDING_HEIGHT_METERS
            else:
                group_name = TAGGED_HEIGHT_GROUP
            accumulator = group_accumulators[group_name]

            extruded_any = False
            for footprint_polygon in building_polygons(element):
                if not footprint_polygon.is_valid:
                    footprint_polygon = footprint_polygon.buffer(0.0)
                if footprint_polygon.is_empty:
                    continue
                if footprint_polygon.geom_type == "MultiPolygon":
                    polygon_parts = list(footprint_polygon.geoms)
                else:
                    polygon_parts = [footprint_polygon]
                for polygon_part in polygon_parts:
                    if polygon_part.area < MINIMUM_FOOTPRINT_AREA_SQUARE_METERS:
                        continue
                    try:
                        extruded_mesh = trimesh.creation.extrude_polygon(
                            polygon_part, height_meters
                        )
                    except Exception:
                        continue
                    if terrain_sampler:
                        footprint_centroid = polygon_part.centroid
                        extruded_mesh.vertices[:, 2] += terrain_sampler.ground_elevation(
                            footprint_centroid.x, footprint_centroid.y
                        )
                    accumulator["vertex_blocks"].append(extruded_mesh.vertices)
                    accumulator["face_blocks"].append(
                        extruded_mesh.faces + accumulator["total_vertex_count"]
                    )
                    accumulator["total_vertex_count"] += len(extruded_mesh.vertices)
                    extruded_any = True
            if extruded_any:
                accumulator["modeled_building_count"] += 1
                accumulator["modeled_height_values"].append(height_meters)
            else:
                skipped_geometry_count += 1

    scene = trimesh.Scene()
    total_triangle_count = 0
    for group_name, accumulator in group_accumulators.items():
        if not accumulator["vertex_blocks"]:
            print(f"{group_name}: nothing to extrude", flush=True)
            continue
        print(f"merging mesh for {group_name}...", flush=True)
        vertices_east_north_up = numpy.vstack(accumulator["vertex_blocks"])
        faces = numpy.vstack(accumulator["face_blocks"])

        # Rotate Z-up (east, north, up) to the glTF Y-up frame (east, up,
        # south). This is a proper rotation, so triangle winding stays correct.
        vertices_gltf = numpy.column_stack(
            (
                vertices_east_north_up[:, 0],
                vertices_east_north_up[:, 2],
                -vertices_east_north_up[:, 1],
            )
        )
        group_mesh = trimesh.Trimesh(vertices=vertices_gltf, faces=faces, process=False)
        group_mesh.visual = trimesh.visual.TextureVisuals(
            material=trimesh.visual.material.PBRMaterial(
                name=f"{group_name}_material",
                baseColorFactor=GROUP_BASE_COLORS[group_name],
                metallicFactor=0.0,
                roughnessFactor=0.9,
            )
        )
        scene.add_geometry(
            group_mesh,
            geom_name=group_name,
            node_name=(
                f"{group_name}_origin_utm50n"
                f"_E{LOCAL_ORIGIN_EASTING}_N{LOCAL_ORIGIN_NORTHING}"
            ),
        )
        total_triangle_count += len(faces)

        heights = numpy.array(accumulator["modeled_height_values"])
        print(
            f"{group_name}: {accumulator['modeled_building_count']} buildings, "
            f"{len(vertices_gltf)} vertices, {len(faces)} triangles, "
            f"heights {heights.min():.1f}-{heights.max():.1f} m "
            f"(median {numpy.median(heights):.1f} m)",
            flush=True,
        )

    if total_triangle_count == 0:
        raise SystemExit("no buildings could be extruded")
    OUTPUT_GLB_PATH.parent.mkdir(parents=True, exist_ok=True)
    scene.export(OUTPUT_GLB_PATH)

    print(f"skipped (bad geometry): {skipped_geometry_count}", flush=True)
    print(f"total triangles: {total_triangle_count}", flush=True)
    print(f"file size: {OUTPUT_GLB_PATH.stat().st_size / 2**20:.1f} MB", flush=True)
    print(f"GLB DONE: {OUTPUT_GLB_PATH}", flush=True)


if __name__ == "__main__":
    main()
