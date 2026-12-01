"""Small OpenUSD (pxr) helpers: stages, meshes, curves, materials, metadata."""

import re

from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, Vt

ATTRIBUTE_NAMESPACE = "station"


def create_stage(usd_file, default_prim_name, documentation=None, custom_layer_data=None):
    """New Z-up, metre-unit stage with an Xform default prim."""
    usd_file.parent.mkdir(parents=True, exist_ok=True)
    stage = Usd.Stage.CreateNew(str(usd_file))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    default_prim = UsdGeom.Xform.Define(stage, f"/{default_prim_name}").GetPrim()
    stage.SetDefaultPrim(default_prim)
    root_layer = stage.GetRootLayer()
    if documentation:
        root_layer.documentation = documentation
    if custom_layer_data:
        root_layer.customLayerData = custom_layer_data
    return stage


def valid_prim_name(text, fallback="prim"):
    cleaned_name = re.sub(r"[^A-Za-z0-9_]", "_", str(text or ""))
    cleaned_name = re.sub(r"_+", "_", cleaned_name).strip("_")
    if not cleaned_name:
        cleaned_name = fallback
    if cleaned_name[0].isdigit():
        cleaned_name = f"_{cleaned_name}"
    return cleaned_name


def hex_color_to_rgb(hex_color):
    hex_digits = hex_color.lstrip("#")
    return tuple(int(hex_digits[index:index + 2], 16) / 255.0 for index in (0, 2, 4))


def set_custom_attributes(prim, attributes):
    """Write plain Python values as namespaced custom attributes (station:*)."""
    for attribute_name, attribute_value in attributes.items():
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


class MaterialLibrary:
    """One UsdPreviewSurface material per (colour, opacity), kept under a Looks scope."""

    def __init__(self, stage, looks_scope_path):
        self.stage = stage
        self.looks_scope_path = looks_scope_path
        self.materials_by_key = {}
        UsdGeom.Scope.Define(stage, looks_scope_path)

    def material_for(self, hex_color, opacity=1.0, roughness=0.7):
        material_key = (hex_color.lower(), round(opacity, 2))
        if material_key in self.materials_by_key:
            return self.materials_by_key[material_key]
        material_name = f"color_{hex_color.lstrip('#').lower()}_opacity_{int(round(opacity * 100)):03d}"
        material_path = f"{self.looks_scope_path}/{material_name}"
        material = UsdShade.Material.Define(self.stage, material_path)
        shader = UsdShade.Shader.Define(self.stage, f"{material_path}/PreviewSurface")
        shader.CreateIdAttr("UsdPreviewSurface")
        shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*hex_color_to_rgb(hex_color)))
        shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(roughness)
        shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(0.0)
        shader.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(float(opacity))
        material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
        self.materials_by_key[material_key] = material
        return material

    def textured_material(self, material_name, texture_asset_path):
        material_path = f"{self.looks_scope_path}/{material_name}"
        material = UsdShade.Material.Define(self.stage, material_path)
        shader = UsdShade.Shader.Define(self.stage, f"{material_path}/PreviewSurface")
        shader.CreateIdAttr("UsdPreviewSurface")
        shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.9)
        shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(0.0)
        coordinate_reader = UsdShade.Shader.Define(self.stage, f"{material_path}/TextureCoordinateReader")
        coordinate_reader.CreateIdAttr("UsdPrimvarReader_float2")
        coordinate_reader.CreateInput("varname", Sdf.ValueTypeNames.String).Set("st")
        texture = UsdShade.Shader.Define(self.stage, f"{material_path}/DiffuseTexture")
        texture.CreateIdAttr("UsdUVTexture")
        texture.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath(texture_asset_path))
        texture.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("sRGB")
        texture.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(
            coordinate_reader.CreateOutput("result", Sdf.ValueTypeNames.Float2)
        )
        shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(
            texture.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
        )
        material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
        return material


def define_mesh(stage, prim_path, mesh_builder, hex_color, opacity=1.0, material_library=None):
    """Write the faces collected in a MeshBuilder as a UsdGeom.Mesh. Returns None when empty."""
    if mesh_builder.is_empty:
        return None
    mesh_points = mesh_builder.points()
    mesh = UsdGeom.Mesh.Define(stage, prim_path)
    mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(mesh_points.astype("float32")))
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray(mesh_builder.face_vertex_counts))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray(mesh_builder.face_vertex_indices))
    mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    mesh.CreateDoubleSidedAttr(True)
    minimum_corner = mesh_points.min(axis=0)
    maximum_corner = mesh_points.max(axis=0)
    mesh.CreateExtentAttr([Gf.Vec3f(*minimum_corner.tolist()), Gf.Vec3f(*maximum_corner.tolist())])
    mesh.CreateDisplayColorAttr([Gf.Vec3f(*hex_color_to_rgb(hex_color))])
    if opacity < 1.0:
        mesh.CreateDisplayOpacityAttr([float(opacity)])
    if material_library is not None:
        UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(material_library.material_for(hex_color, opacity))
    return mesh


def define_textured_ground(stage, prim_path, west, south, east, north, elevation_meters, material):
    mesh = UsdGeom.Mesh.Define(stage, prim_path)
    mesh.CreatePointsAttr([
        Gf.Vec3f(west, south, elevation_meters), Gf.Vec3f(east, south, elevation_meters),
        Gf.Vec3f(east, north, elevation_meters), Gf.Vec3f(west, north, elevation_meters),
    ])
    mesh.CreateFaceVertexCountsAttr([4])
    mesh.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
    mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)
    mesh.CreateExtentAttr([Gf.Vec3f(west, south, elevation_meters), Gf.Vec3f(east, north, elevation_meters)])
    texture_coordinates = UsdGeom.PrimvarsAPI(mesh.GetPrim()).CreatePrimvar(
        "st", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.varying
    )
    texture_coordinates.Set([Gf.Vec2f(0, 0), Gf.Vec2f(1, 0), Gf.Vec2f(1, 1), Gf.Vec2f(0, 1)])
    mesh.CreateDisplayColorAttr([Gf.Vec3f(0.55, 0.55, 0.52)])
    UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(material)
    return mesh


def define_curves(stage, prim_path, point_lists, elevation_meters, width_meters, hex_color):
    """Several polylines as one linear BasisCurves prim."""
    curve_points = []
    curve_vertex_counts = []
    for point_list in point_lists:
        if len(point_list) < 2:
            continue
        curve_vertex_counts.append(len(point_list))
        curve_points.extend(Gf.Vec3f(point[0], point[1], elevation_meters) for point in point_list)
    if not curve_points:
        return None
    curves = UsdGeom.BasisCurves.Define(stage, prim_path)
    curves.CreateTypeAttr(UsdGeom.Tokens.linear)
    curves.CreatePointsAttr(curve_points)
    curves.CreateCurveVertexCountsAttr(curve_vertex_counts)
    curves.CreateWidthsAttr([float(width_meters)])
    curves.SetWidthsInterpolation(UsdGeom.Tokens.constant)
    curves.CreateDisplayColorAttr([Gf.Vec3f(*hex_color_to_rgb(hex_color))])
    curves.CreateExtentAttr([
        Gf.Vec3f(min(point[0] for point in curve_points), min(point[1] for point in curve_points), elevation_meters),
        Gf.Vec3f(max(point[0] for point in curve_points), max(point[1] for point in curve_points), elevation_meters),
    ])
    return curves
