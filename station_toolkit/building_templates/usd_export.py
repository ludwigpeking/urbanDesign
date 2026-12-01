"""Writes a BuildingModel as an OpenUSD file: one mesh per component and material."""

import pathlib

import numpy
from pxr import Gf, Kind, Sdf, Usd, UsdGeom, UsdShade, Vt

from station_toolkit.usd_helpers import hex_color_to_rgb, valid_prim_name
from station_toolkit.building_templates.materials import MATERIALS

ATTRIBUTE_NAMESPACE = "building"


def srgb_to_linear(color_component):
    if color_component <= 0.04045:
        return color_component / 12.92
    return ((color_component + 0.055) / 1.055) ** 2.4


def linear_color(hex_color):
    return Gf.Vec3f(*[srgb_to_linear(color_component) for color_component in hex_color_to_rgb(hex_color)])


def define_material(stage, looks_scope_path, material_name):
    material_properties = MATERIALS[material_name]
    material_path = f"{looks_scope_path}/{material_name}"
    material = UsdShade.Material.Define(stage, material_path)
    shader = UsdShade.Shader.Define(stage, f"{material_path}/PreviewSurface")
    shader.CreateIdAttr("UsdPreviewSurface")
    base_color = linear_color(material_properties["color"])
    shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(base_color)
    shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(float(material_properties.get("roughness", 0.7)))
    shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(float(material_properties.get("metallic", 0.0)))
    opacity = float(material_properties.get("opacity", 1.0))
    shader.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(opacity)
    if "ior" in material_properties:
        shader.CreateInput("ior", Sdf.ValueTypeNames.Float).Set(float(material_properties["ior"]))
    emissive_strength = float(material_properties.get("emissive_strength", 0.0))
    if emissive_strength > 0:
        shader.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).Set(base_color * emissive_strength)
    material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    return material


def set_building_attributes(prim, values):
    for attribute_name, attribute_value in values.items():
        if attribute_value is None:
            continue
        if isinstance(attribute_value, bool):
            value_type = Sdf.ValueTypeNames.Bool
        elif isinstance(attribute_value, int):
            value_type = Sdf.ValueTypeNames.Int
        elif isinstance(attribute_value, float):
            value_type = Sdf.ValueTypeNames.Double
        else:
            value_type = Sdf.ValueTypeNames.String
            attribute_value = str(attribute_value)
        prim.CreateAttribute(f"{ATTRIBUTE_NAMESPACE}:{attribute_name}", value_type, custom=True).Set(attribute_value)


def face_varying_normals(mesh_points, batch):
    """One flat normal per face corner, so that every program shades the solids faceted."""
    face_vertex_counts = numpy.asarray(batch["face_vertex_counts"])
    face_vertex_indices = numpy.asarray(batch["face_vertex_indices"])
    face_start_positions = numpy.concatenate(([0], numpy.cumsum(face_vertex_counts)[:-1]))
    first_points = mesh_points[face_vertex_indices[face_start_positions]]
    second_points = mesh_points[face_vertex_indices[face_start_positions + 1]]
    third_points = mesh_points[face_vertex_indices[face_start_positions + 2]]
    face_normals = numpy.cross(second_points - first_points, third_points - first_points)
    normal_lengths = numpy.linalg.norm(face_normals, axis=1, keepdims=True)
    face_normals = face_normals / numpy.where(normal_lengths > 0, normal_lengths, 1.0)
    return numpy.repeat(face_normals, face_vertex_counts, axis=0).astype("float32")


def write_building_usd(model, usd_file):
    """Writes the model; the default prim is named after the template key. Returns the file path."""
    usd_file = pathlib.Path(usd_file)
    usd_file.parent.mkdir(parents=True, exist_ok=True)
    if usd_file.exists():
        usd_file.unlink()
    stage = Usd.Stage.CreateNew(str(usd_file))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    root_path = f"/{valid_prim_name(model.template_key)}"
    root_prim = UsdGeom.Xform.Define(stage, root_path).GetPrim()
    stage.SetDefaultPrim(root_prim)
    Usd.ModelAPI(root_prim).SetKind(Kind.Tokens.component)
    stage.GetRootLayer().documentation = (
        f"{model.display_name}. Procedural building template. Metres, Z up, origin at the centre of the "
        "footprint at ground level, front of the building facing -Y."
    )
    set_building_attributes(root_prim, {"template_key": model.template_key, "display_name": model.display_name})
    set_building_attributes(root_prim, model.parameters)
    set_building_attributes(root_prim, model.metrics)
    if model.notes:
        set_building_attributes(root_prim, {"notes": " | ".join(model.notes)})

    looks_scope_path = f"{root_path}/Looks"
    UsdGeom.Scope.Define(stage, looks_scope_path)
    materials_by_name = {}
    for (component, material_name), batch in sorted(model.batches.items()):
        component_path = f"{root_path}/{valid_prim_name(component)}"
        if not stage.GetPrimAtPath(component_path):
            UsdGeom.Xform.Define(stage, component_path)
        if material_name not in materials_by_name:
            materials_by_name[material_name] = define_material(stage, looks_scope_path, material_name)
        mesh_points = numpy.vstack(batch["points"]).astype("float32")
        mesh = UsdGeom.Mesh.Define(stage, f"{component_path}/{valid_prim_name(material_name)}")
        mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(mesh_points))
        mesh.CreateFaceVertexCountsAttr(Vt.IntArray(batch["face_vertex_counts"]))
        mesh.CreateFaceVertexIndicesAttr(Vt.IntArray(batch["face_vertex_indices"]))
        mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
        mesh.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(face_varying_normals(mesh_points, batch)))
        mesh.SetNormalsInterpolation(UsdGeom.Tokens.faceVarying)
        mesh.CreateDoubleSidedAttr(True)
        mesh.CreateExtentAttr([Gf.Vec3f(*mesh_points.min(axis=0).tolist()), Gf.Vec3f(*mesh_points.max(axis=0).tolist())])
        material_properties = MATERIALS[material_name]
        mesh.CreateDisplayColorAttr([linear_color(material_properties["color"])])
        if material_properties.get("opacity", 1.0) < 1.0:
            mesh.CreateDisplayOpacityAttr([float(material_properties["opacity"])])
        UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(materials_by_name[material_name])
    stage.GetRootLayer().Save()
    return usd_file
