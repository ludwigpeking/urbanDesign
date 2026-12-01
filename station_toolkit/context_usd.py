"""Write one site's OpenStreetMap layers as a USD layer (ground photo, buildings, roads, rail, water, green)."""

import os

from shapely.geometry import LineString
from shapely.ops import unary_union

from station_toolkit import project_paths, road_model, solid_geometry, usd_helpers

DEFAULT_BUILDING_HEIGHT_METERS = 18.0
STATION_BUILDING_DEFAULT_HEIGHT_METERS = 20.0
ELEVATED_DECK_HEIGHT_PER_LAYER_METERS = 7.0
ELEVATED_DECK_THICKNESS_METERS = 1.2
PLATFORM_HEIGHT_METERS = 1.1
PLATFORM_LINE_WIDTH_METERS = 8.0

COLOR_ROAD_SURFACE = "#5A5F66"
COLOR_PATH_SURFACE = "#B9AE98"
COLOR_ROAD_STRUCTURE = "#A9A69E"

COLOR_CONTEXT_BUILDING = "#D9D5CC"
COLOR_CONTEXT_BUILDING_ESTIMATED = "#C4C0B8"
COLOR_STATION_BUILDING = "#C96A3D"
COLOR_PLATFORM = "#E3B505"
COLOR_RAIL = "#3B2F5C"
COLOR_METRO = "#B5179E"
COLOR_WATER = "#5B9BD5"
COLOR_GREEN = "#7FB069"


def _iterate_lines(geometry):
    if geometry is None or geometry.is_empty:
        return
    if geometry.geom_type == "LineString":
        yield geometry
    elif hasattr(geometry, "geoms"):
        for member_geometry in geometry.geoms:
            yield from _iterate_lines(member_geometry)


def _line_outside(point_list, excluded_area):
    line = LineString(point_list)
    if excluded_area is None:
        return [line]
    return [part for part in _iterate_lines(line.difference(excluded_area)) if part.length > 1.0]


def write_site_context_layer(
    site_key, usd_file, root_prim_name="Context", excluded_area=None,
    include_station_elements=True, include_ground_photo=True,
):
    """Write usd_file for one site. Returns {building prim name: shapely footprint}.

    excluded_area: roads, tracks, platforms and station buildings inside this
    shape are left out (they are described by the survey sketch instead).
    """
    from pxr import UsdGeom

    site_layers = project_paths.load_site_layers(site_key)
    layers = site_layers["layers"]
    half_size_meters = site_layers["window_half_size_meters"]
    stage = usd_helpers.create_stage(
        usd_file, root_prim_name,
        documentation=f"{site_layers['display_name']} — urban context from OpenStreetMap. Local metres, Z up.",
        custom_layer_data={
            "siteKey": site_key,
            "utmEpsgCode": site_layers["utm_epsg_code"],
            "originEasting": site_layers["origin_easting"],
            "originNorthing": site_layers["origin_northing"],
            "centerLatitude": site_layers["center_latitude"],
            "centerLongitude": site_layers["center_longitude"],
            "dataCredit": "© OpenStreetMap contributors (ODbL); imagery Esri World Imagery",
        },
    )
    root_path = f"/{root_prim_name}"
    materials = usd_helpers.MaterialLibrary(stage, f"{root_path}/Looks")

    aerial_file = project_paths.AERIAL_DIRECTORY / f"{site_key}.jpg"
    if include_ground_photo and aerial_file.exists():
        relative_texture_path = os.path.relpath(aerial_file, usd_file.parent).replace("\\", "/")
        ground_material = materials.textured_material("aerial_photo", relative_texture_path)
        usd_helpers.define_textured_ground(
            stage, f"{root_path}/Ground", -half_size_meters, -half_size_meters,
            half_size_meters, half_size_meters, 0.0, ground_material,
        )

    # buildings: one prim each, so a design layer can switch single buildings off
    UsdGeom.Scope.Define(stage, f"{root_path}/Buildings")
    footprints_by_prim_name = {}
    has_building_parts = any(building["is_building_part"] for building in layers["buildings"])
    part_union = None
    if has_building_parts:
        part_union = unary_union([
            solid_geometry.polygon_from_record(building)
            for building in layers["buildings"] if building["is_building_part"]
        ])
    for building in layers["buildings"]:
        footprint = solid_geometry.polygon_from_record(building)
        if building["is_station_building"]:
            if not include_station_elements:
                continue
            if excluded_area is not None and footprint.centroid.within(excluded_area):
                continue
        if (
            part_union is not None and not building["is_building_part"]
            and footprint.intersection(part_union).area > 0.6 * footprint.area
        ):
            continue        # the detailed building:part pieces describe this volume
        height_meters = building["height_meters"]
        if height_meters is None or height_meters <= 0:
            height_meters = (
                STATION_BUILDING_DEFAULT_HEIGHT_METERS if building["is_station_building"]
                else DEFAULT_BUILDING_HEIGHT_METERS
            )
        bottom_meters = building["minimum_height_meters"] or 0.0
        if bottom_meters >= height_meters:
            continue
        mesh_builder = solid_geometry.MeshBuilder()
        mesh_builder.add_prism(footprint, bottom_meters, height_meters)
        prim_name = usd_helpers.valid_prim_name("building_" + building["osm_id"].replace("/", "_"))
        if prim_name in footprints_by_prim_name:
            prim_name = f"{prim_name}_{len(footprints_by_prim_name)}"
        color = (
            COLOR_STATION_BUILDING if building["is_station_building"]
            else COLOR_CONTEXT_BUILDING if building["height_is_measured"] else COLOR_CONTEXT_BUILDING_ESTIMATED
        )
        mesh = usd_helpers.define_mesh(stage, f"{root_path}/Buildings/{prim_name}", mesh_builder, color, 1.0, materials)
        if mesh is None:
            continue
        usd_helpers.set_custom_attributes(mesh.GetPrim(), {
            "osmId": building["osm_id"],
            "name": building["name_local"] or building["name"],
            "buildingClass": building["building_class"],
            "heightMeters": float(height_meters),
            "heightIsMeasured": bool(building["height_is_measured"]),
            "footprintAreaSquareMeters": float(footprint.area),
            "isStationBuilding": bool(building["is_station_building"]),
        })
        footprints_by_prim_name[prim_name] = footprint

    # roads: surfaces that follow the solved heights; decks, parapets, ramp walls and piers of the raised roads
    UsdGeom.Scope.Define(stage, f"{root_path}/Roads")
    road_ways, _ = road_model.solve_road_heights(site_layers)
    road_triangles = road_model.build_road_triangles(road_ways, excluded_area)
    for prim_name, material_name, hex_color in (
        ("roads", road_model.SURFACE_MATERIAL_VEHICLES, COLOR_ROAD_SURFACE),
        ("paths", road_model.SURFACE_MATERIAL_PATHS, COLOR_PATH_SURFACE),
        ("road_structures", road_model.STRUCTURE_MATERIAL, COLOR_ROAD_STRUCTURE),
    ):
        mesh_builder = solid_geometry.MeshBuilder()
        mesh_builder.add_triangles(road_triangles.get(material_name, []))
        usd_helpers.define_mesh(stage, f"{root_path}/Roads/{prim_name}", mesh_builder, hex_color, 1.0, materials)

    # rail
    UsdGeom.Scope.Define(stage, f"{root_path}/Rail")
    surface_rail_builder = solid_geometry.MeshBuilder()
    metro_point_lists = []
    for track in layers["rail_tracks"]:
        for line in _line_outside(track["points"], excluded_area):
            if track["is_tunnel"] or track["kind"] == "subway":
                metro_point_lists.append(list(line.coords))
                continue
            ribbon = solid_geometry.ribbon_from_center_line(list(line.coords), 2.6)
            if ribbon is not None:
                track_elevation_meters = max(track["layer"], 0) * ELEVATED_DECK_HEIGHT_PER_LAYER_METERS + 0.45
                surface_rail_builder.add_sheet(ribbon, track_elevation_meters)
    usd_helpers.define_mesh(stage, f"{root_path}/Rail/surface_tracks", surface_rail_builder, COLOR_RAIL, 1.0, materials)
    usd_helpers.define_curves(
        stage, f"{root_path}/Rail/underground_lines", metro_point_lists, -0.5, 3.0, COLOR_METRO
    )
    if include_station_elements:
        platform_builder = solid_geometry.MeshBuilder()
        for platform in layers["platforms"]:
            if platform["layer"] < 0 or platform["is_tunnel"] or platform["is_bus"]:
                continue
            if platform["geometry_kind"] == "polygon":
                footprint = solid_geometry.polygon_from_record(platform)
            else:
                footprint = solid_geometry.ribbon_from_center_line(platform["points"], PLATFORM_LINE_WIDTH_METERS)
            if footprint is None:
                continue
            if excluded_area is not None and footprint.centroid.within(excluded_area):
                continue
            base_meters = max(platform["layer"], 0) * ELEVATED_DECK_HEIGHT_PER_LAYER_METERS
            platform_builder.add_prism(footprint, base_meters, base_meters + PLATFORM_HEIGHT_METERS)
        usd_helpers.define_mesh(stage, f"{root_path}/Rail/platforms", platform_builder, COLOR_PLATFORM, 1.0, materials)

    # water and green
    UsdGeom.Scope.Define(stage, f"{root_path}/Landscape")
    water_builder = solid_geometry.MeshBuilder()
    for water in layers["water"]:
        if water["geometry_kind"] == "polygon":
            water_builder.add_sheet(solid_geometry.polygon_from_record(water), 0.20)
        elif not water.get("is_tunnel"):
            water_builder.add_sheet(
                solid_geometry.ribbon_from_center_line(water["points"], water["width_meters"]), 0.18
            )
    usd_helpers.define_mesh(stage, f"{root_path}/Landscape/water", water_builder, COLOR_WATER, 1.0, materials)
    green_builder = solid_geometry.MeshBuilder()
    for green in layers["green"]:
        green_builder.add_sheet(solid_geometry.polygon_from_record(green), 0.12)
    usd_helpers.define_mesh(stage, f"{root_path}/Landscape/green", green_builder, COLOR_GREEN, 1.0, materials)

    stage.GetRootLayer().Save()
    return footprints_by_prim_name
