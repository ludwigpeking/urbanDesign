"""Finds faces of different materials that lie in one plane, face the same way and overlap. Such faces flicker
("z-fighting") in every renderer.

    python building_templates/check_coplanar_faces.py                  report on the finished templates
    python building_templates/check_coplanar_faces.py --write-ranks    measure the templates before the swelling and
                                                                       write station_toolkit/building_templates/coplanar_ranks.py

The ranks give every material a swell step such that two materials that ever share a plane get different steps
(see BuildingModel.separate_coplanar_faces). Run --write-ranks again after adding a template or a material.
"""
import collections
import pathlib
import sys

import numpy
import shapely.geometry
import shapely.ops

PROJECT_FOLDER = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_FOLDER))
from station_toolkit.building_templates import catalogue, placement  # noqa: E402
from station_toolkit.building_templates.materials import MATERIALS  # noqa: E402

PLANE_TOLERANCE_METERS = 0.0005
# Planes are sorted into bins of the tolerance; a second pass with the bins moved by half a bin catches pairs of
# faces that fall on two sides of a bin edge.
BIN_SHIFTS = (0.0, 0.5)
MINIMUM_OVERLAP_AREA_SQUARE_METERS = 0.01
RANKS_FILE = PROJECT_FOLDER / "station_toolkit" / "building_templates" / "coplanar_ranks.py"


def overlap_areas_by_material_pair(model):
    """{(material, material): overlapping area in m2} of faces in one plane that look the same way."""
    overlap_areas = collections.Counter()
    for bin_shift in BIN_SHIFTS:
        for material_pair, overlap_area in overlap_areas_for_bin_shift(model, bin_shift).items():
            overlap_areas[material_pair] = max(overlap_areas[material_pair], overlap_area)
    return overlap_areas


def overlap_areas_for_bin_shift(model, bin_shift):
    triangles_by_plane = collections.defaultdict(lambda: collections.defaultdict(list))
    for material_name, triangle_array in placement.triangles_by_material(model).items():
        triangles = triangle_array.reshape(-1, 3, 3).astype("float64")
        normals = numpy.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        normal_lengths = numpy.linalg.norm(normals, axis=1)
        is_usable = normal_lengths > 1e-6
        triangles, normals = triangles[is_usable], normals[is_usable] / normal_lengths[is_usable][:, None]
        plane_distances = numpy.einsum("ij,ij->i", normals, triangles[:, 0])
        plane_keys = numpy.concatenate([
            numpy.round(normals * 200).astype(int), numpy.round(plane_distances / PLANE_TOLERANCE_METERS + bin_shift).astype(int)[:, None],
        ], axis=1)
        for plane_key, triangle, normal in zip(map(tuple, plane_keys.tolist()), triangles, normals):
            triangles_by_plane[plane_key][material_name].append((triangle, normal))
    overlap_areas = collections.Counter()
    for triangles_by_material in triangles_by_plane.values():
        if len(triangles_by_material) < 2:
            continue
        normal = next(iter(triangles_by_material.values()))[0][1]
        helper_direction = numpy.array([0.0, 0.0, 1.0]) if abs(normal[2]) < 0.9 else numpy.array([1.0, 0.0, 0.0])
        first_axis = numpy.cross(normal, helper_direction)
        first_axis /= numpy.linalg.norm(first_axis)
        second_axis = numpy.cross(normal, first_axis)
        shapes_by_material = {}
        for material_name, entries in triangles_by_material.items():
            polygons = [shapely.geometry.Polygon([(point @ first_axis, point @ second_axis) for point in triangle]) for triangle, _ in entries]
            shapes_by_material[material_name] = shapely.ops.unary_union([polygon for polygon in polygons if polygon.is_valid and polygon.area > 1e-6])
        material_names = sorted(shapes_by_material)
        for first_index, first_name in enumerate(material_names):
            for second_name in material_names[first_index + 1:]:
                overlap_area = shapes_by_material[first_name].intersection(shapes_by_material[second_name]).area
                if overlap_area > MINIMUM_OVERLAP_AREA_SQUARE_METERS:
                    overlap_areas[(first_name, second_name)] += overlap_area
    return overlap_areas


def template_sizes():
    """Every template at its default size and at its variant sizes."""
    for definition in catalogue.TEMPLATE_DEFINITIONS:
        yield definition.template_key, "default", definition.default_size
        for variant_name, variant_size in definition.size_variants.items():
            yield definition.template_key, variant_name, variant_size


def report():
    for template_key, size_name, size in template_sizes():
        overlap_areas = overlap_areas_by_material_pair(catalogue.build_template(template_key, *size))
        print(f"{template_key} ({size_name}): {sum(overlap_areas.values()):.1f} m2 of faces in one plane")
        for (first_name, second_name), overlap_area in overlap_areas.most_common(5):
            print(f"    {overlap_area:9.1f} m2  {first_name} / {second_name}")


def write_ranks():
    neighbours_by_material = collections.defaultdict(set)
    for template_key, size_name, size in template_sizes():
        model = catalogue.build_template(template_key, *size, is_complete=False)
        overlap_areas = overlap_areas_by_material_pair(model)
        print(f"{template_key} ({size_name}): {sum(overlap_areas.values()):.0f} m2 before the swelling")
        for first_name, second_name in overlap_areas:
            neighbours_by_material[first_name].add(second_name)
            neighbours_by_material[second_name].add(first_name)
    # Greedy colouring: the materials with the most neighbours first, each with the lowest rank none of its neighbours has.
    rank_by_material = {}
    for material_name in sorted(MATERIALS, key=lambda name: (-len(neighbours_by_material[name]), name)):
        taken_ranks = {rank_by_material[neighbour] for neighbour in neighbours_by_material[material_name] if neighbour in rank_by_material}
        rank_by_material[material_name] = next(rank for rank in range(len(MATERIALS) + 1) if rank not in taken_ranks)
    lines = [
        '"""Swell rank of every material: two materials that share a plane in any template have different ranks.',
        "",
        'Written by building_templates/check_coplanar_faces.py --write-ranks; do not edit by hand."""',
        "",
        "COPLANAR_RANK_BY_MATERIAL = {",
    ]
    for material_name in MATERIALS:
        lines.append(f'    "{material_name}": {rank_by_material[material_name]},')
    lines.append("}")
    RANKS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"highest rank {max(rank_by_material.values())}; written to {RANKS_FILE}")


if __name__ == "__main__":
    if "--write-ranks" in sys.argv:
        write_ranks()
    else:
        report()
