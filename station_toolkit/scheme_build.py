"""Sketch -> USD layers, technical specification sheet, plan drawings, text reading.

USD files written to usd/:
  context.usdc                    city context (payload)
  existing.usda                   the surveyed station, one prim per element
  proposal_<sketch>.usda          the drawn proposal (+ trimmed remains of cut existing elements)
  <project folder>.usda           root stage: /World with a 'scheme' variant set
                                  (existing | proposal). The proposal variant
                                  switches demolished prims off with `active = false`
                                  — nothing is deleted from the survey layer.
"""

import csv
import datetime

from station_toolkit import context_usd, project_paths, sketch_model, solid_geometry, usd_helpers

CONTEXT_FILE_NAME = "context.usdc"
EXISTING_FILE_NAME = "existing.usda"
SKIPPED_SOLID_TYPES = ("demolish", "note")
CONTEXT_BUILDING_DEMOLITION_FRACTION = 0.5
PLAN_DRAWING_HALF_SIZE_METERS = 650.0
TEMPLATE_DIRECTORY_NAME = "building_templates"


def _level_prim_name(level_key):
    return usd_helpers.valid_prim_name(f"Level_{level_key}")


def element_prim_path(root_path, resolved):
    return (
        f"{root_path}/{_level_prim_name(resolved.level_key)}/{resolved.type_key}/"
        f"{usd_helpers.valid_prim_name(resolved.identifier)}"
    )


def write_elements_layer(usd_file, root_prim_name, resolved_elements, levels, documentation, group_name_override=None):
    """One prim per element under /<root>/Level_<key>/<element type>/<id>."""
    from pxr import Gf, Kind, Usd, UsdGeom

    stage = usd_helpers.create_stage(usd_file, root_prim_name, documentation=documentation)
    root_path = f"/{root_prim_name}"
    Usd.ModelAPI(stage.GetPrimAtPath(root_path)).SetKind(Kind.Tokens.assembly)
    materials = usd_helpers.MaterialLibrary(stage, f"{root_path}/Looks")
    levels_by_key = {level["key"]: level for level in levels}

    for level in levels:
        level_xform = UsdGeom.Xform.Define(stage, f"{root_path}/{_level_prim_name(level['key'])}")
        level_xform.AddTranslateOp().Set(Gf.Vec3d(0.0, 0.0, float(level["elevation_meters"])))
        Usd.ModelAPI(level_xform.GetPrim()).SetKind(Kind.Tokens.group)
        usd_helpers.set_custom_attributes(level_xform.GetPrim(), {
            "levelKey": level["key"],
            "levelLabel": level["label"],
            "elevationMeters": float(level["elevation_meters"]),
            "floorHeightMeters": float(level.get("floor_height_meters") or 0.0),
        })

    from station_toolkit.building_templates import placement as template_placement
    from station_toolkit.building_templates import usd_export as template_usd_export

    template_directory = usd_file.parent / TEMPLATE_DIRECTORY_NAME
    written_template_file_names = set()
    written_prim_paths = {}
    for resolved in resolved_elements:
        if resolved.footprint is None or resolved.type_key in SKIPPED_SOLID_TYPES:
            continue
        level_elevation_meters = levels_by_key[resolved.level_key]["elevation_meters"]
        local_bottom_meters = resolved.base_elevation_meters - level_elevation_meters
        type_scope_name = group_name_override.get(resolved.identifier) if group_name_override else None
        prim_path = element_prim_path(root_path, resolved)
        if type_scope_name:
            prim_path = (
                f"{root_path}/{_level_prim_name(resolved.level_key)}/{type_scope_name}/"
                f"{usd_helpers.valid_prim_name(resolved.identifier)}"
            )
        UsdGeom.Scope.Define(stage, prim_path.rsplit("/", 1)[0])

        placement = template_placement.placement_for(resolved)
        if placement is not None:
            # The building is shown by its template: a transform that references the fitted template file.
            template_file_name = template_placement.template_file_name(placement)
            if template_file_name not in written_template_file_names:
                template_usd_export.write_building_usd(template_placement.build_placed_model(placement), template_directory / template_file_name)
                written_template_file_names.add(template_file_name)
            geometry_prim = UsdGeom.Xform.Define(stage, prim_path)
            geometry_prim.AddTranslateOp().Set(Gf.Vec3d(placement["center_x"], placement["center_y"], local_bottom_meters))
            geometry_prim.AddRotateZOp().Set(float(placement["rotation_degrees"]))
            geometry_prim.GetPrim().GetReferences().AddReference(f"./{TEMPLATE_DIRECTORY_NAME}/{template_file_name}")
            usd_helpers.set_custom_attributes(geometry_prim.GetPrim(), {
                "buildingTemplate": placement["template_key"],
                "buildingTemplateWidthMeters": float(placement["width_meters"]),
                "buildingTemplateDepthMeters": float(placement["depth_meters"]),
                "buildingTemplateFloorCount": int(placement["floor_count"]),
            })
        elif resolved.type_key == "site_boundary":
            outline_point_lists = []
            for polygon in solid_geometry.iterate_polygons(resolved.footprint):
                outline_point_lists.append(list(polygon.exterior.coords))
            geometry_prim = usd_helpers.define_curves(stage, prim_path, outline_point_lists, 0.3, 1.5, "#111111")
        else:
            mesh_builder = solid_geometry.MeshBuilder()
            mesh_builder.add_prism(
                resolved.footprint, local_bottom_meters, local_bottom_meters + resolved.display_height_meters
            )
            geometry_prim = usd_helpers.define_mesh(
                stage, prim_path, mesh_builder, resolved.color, resolved.opacity, materials
            )
        if geometry_prim is None:
            continue
        prim = geometry_prim.GetPrim()
        Usd.ModelAPI(prim).SetKind(Kind.Tokens.component)
        usd_helpers.set_custom_attributes(prim, {
            "elementId": resolved.identifier,
            "elementType": resolved.type_key,
            "name": resolved.element.get("name"),
            "levelKey": resolved.level_key,
            "origin": resolved.origin,
            "schemeStatus": resolved.scheme_status,
            "program": resolved.program_key,
            "floorCount": int(resolved.floor_count),
            "floorHeightMeters": float(resolved.floor_height_meters or 0.0),
            "baseElevationMeters": float(resolved.base_elevation_meters),
            "topElevationMeters": float(resolved.top_elevation_meters),
            "footprintAreaSquareMeters": float(resolved.footprint_area_square_meters),
            "grossFloorAreaSquareMeters": float(resolved.gross_floor_area_square_meters),
            "centerLineLengthMeters": float(resolved.center_line_length_meters * resolved.remaining_fraction),
            "widthMeters": resolved.element.get("width_meters") and float(resolved.element["width_meters"]),
            "source": resolved.element.get("source"),
            "note": resolved.element.get("note") or resolved.element.get("text"),
        })
        written_prim_paths[resolved.identifier] = prim_path
    stage.GetRootLayer().Save()
    return written_prim_paths


def write_root_stage(proposal_file_name, deactivated_station_paths, deactivated_context_building_names, sketch_name):
    """/World with payloaded context and the existing | proposal variant set."""
    from pxr import Sdf, UsdGeom

    site_layers = project_paths.load_site_layers(project_paths.STUDY_SITE_KEY)
    root_file = project_paths.USD_DIRECTORY / project_paths.ROOT_STAGE_FILE_NAME
    if root_file.exists():
        root_file.unlink()
    stage = usd_helpers.create_stage(
        root_file, "World",
        documentation=(
            "Beijing South Station study. Select the 'scheme' variant on /World: "
            "'existing' shows the survey, 'proposal' shows the sketch with demolished prims deactivated."
        ),
        custom_layer_data={
            "siteKey": project_paths.STUDY_SITE_KEY,
            "utmEpsgCode": site_layers["utm_epsg_code"],
            "originEasting": site_layers["origin_easting"],
            "originNorthing": site_layers["origin_northing"],
            "proposalSketch": sketch_name or "",
            "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        },
    )
    world_prim = stage.GetPrimAtPath("/World")
    context_prim = stage.DefinePrim("/World/Context", "Xform")
    context_prim.GetPayloads().AddPayload(f"./{CONTEXT_FILE_NAME}")
    UsdGeom.Xform.Define(stage, "/World/Station")

    scheme_variants = world_prim.GetVariantSets().AddVariantSet("scheme")
    scheme_variants.AddVariant("existing")
    scheme_variants.SetVariantSelection("existing")
    with scheme_variants.GetVariantEditContext():
        stage.DefinePrim("/World/Station/Existing", "Xform").GetReferences().AddReference(f"./{EXISTING_FILE_NAME}")

    if proposal_file_name:
        scheme_variants.AddVariant("proposal")
        scheme_variants.SetVariantSelection("proposal")
        with scheme_variants.GetVariantEditContext():
            stage.DefinePrim("/World/Station/Existing", "Xform").GetReferences().AddReference(f"./{EXISTING_FILE_NAME}")
            stage.DefinePrim("/World/Station/Proposal", "Xform").GetReferences().AddReference(f"./{proposal_file_name}")
            for existing_layer_path in deactivated_station_paths:
                composed_path = existing_layer_path.replace("/Existing", "/World/Station/Existing", 1)
                stage.OverridePrim(Sdf.Path(composed_path)).SetActive(False)
            for building_prim_name in deactivated_context_building_names:
                stage.OverridePrim(f"/World/Context/Buildings/{building_prim_name}").SetActive(False)
    stage.GetRootLayer().Save()
    return root_file


def load_program_targets():
    """{program key: target gross floor area} from 03_program/program_plan.xlsx (rows that are not 'remove')."""
    if not project_paths.PROGRAM_WORKBOOK_FILE.exists():
        return {}
    import openpyxl

    workbook = openpyxl.load_workbook(project_paths.PROGRAM_WORKBOOK_FILE, data_only=False)
    if "Program" not in workbook.sheetnames:
        return {}
    worksheet = workbook["Program"]
    header_row_number = None
    column_by_title = {}
    for row in worksheet.iter_rows(min_row=1, max_row=12):
        titles = {str(cell.value).strip().lower(): cell.column for cell in row if cell.value}
        if "program key" in titles and "action" in titles:
            header_row_number = row[0].row
            column_by_title = titles
            break
    if header_row_number is None:
        return {}
    area_column = next(column for title, column in column_by_title.items() if title.startswith("target gfa"))
    targets = {}
    for row_number in range(header_row_number + 1, worksheet.max_row + 1):
        action = str(worksheet.cell(row_number, column_by_title["action"]).value or "").strip().lower()
        program_key = str(worksheet.cell(row_number, column_by_title["program key"]).value or "").strip()
        area_value = worksheet.cell(row_number, area_column).value
        if not program_key or action in ("", "remove") or not isinstance(area_value, (int, float)):
            continue
        targets[program_key] = targets.get(program_key, 0.0) + float(area_value)
    return targets


def evaluate_sketch(sketch, existing_sketch=None):
    """Everything the sketch board needs after an edit: quantities, 3D solids, text reading."""
    protocol = project_paths.load_sketch_protocol()
    existing_elements, proposal_elements = sketch_model.resolve_scheme(sketch, protocol, existing_sketch)
    specifications = sketch_model.compute_specifications(existing_elements, proposal_elements)
    return {
        "specifications": specifications,
        "program_targets": load_program_targets(),
        "solids": sketch_model.display_solids(existing_elements, proposal_elements),
        "description": sketch_model.describe_scheme(
            sketch, protocol, existing_elements, proposal_elements, specifications
        ),
    }


def _format_number(value):
    if value is None:
        return "–"
    if isinstance(value, float):
        return f"{value:,.0f}" if abs(value) >= 100 else f"{value:,.2f}"
    return f"{value:,}" if isinstance(value, int) else str(value)


def write_specification_sheet(sketch_name, specifications, program_targets, element_rows, protocol):
    output_directory = project_paths.MODEL_OUTPUT_DIRECTORY
    output_directory.mkdir(parents=True, exist_ok=True)
    project_paths.save_json(
        output_directory / f"{sketch_name}_tech_specs.json",
        {"specifications": specifications, "program_targets": program_targets, "elements": element_rows},
        indent=1,
    )
    with open(output_directory / f"{sketch_name}_elements.csv", "w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(element_rows[0].keys()) if element_rows else ["id"])
        writer.writeheader()
        writer.writerows(element_rows)

    summary = specifications["summary"]
    surveyed = specifications["existing_as_surveyed"]
    kept = specifications["existing_kept"]
    new = specifications["new"]
    resulting = specifications["resulting_scheme"]
    program_labels = {program["key"]: program["label"] for program in protocol["programs"]}
    type_labels = {element_type["key"]: element_type["label"] for element_type in protocol["element_types"]}

    lines = [
        f"# Technical specifications — sketch `{sketch_name}`",
        "",
        f"Generated {datetime.datetime.now():%Y-%m-%d %H:%M}. Areas in m², lengths in m. "
        "Existing quantities come from the survey sketch, including its labelled approximations.",
        "",
        "## Summary",
        "",
        "| Quantity | Value |",
        "|---|---:|",
        f"| Site area | {_format_number(summary['site_area_square_meters'])} |",
        f"| Gross floor area, resulting scheme | {_format_number(summary['gross_floor_area_square_meters'])} |",
        f"| – above ground | {_format_number(summary['above_ground_floor_area_square_meters'])} |",
        f"| – below ground | {_format_number(summary['below_ground_floor_area_square_meters'])} |",
        f"| Floor area ratio (above ground / site) | {_format_number(summary['floor_area_ratio'])} |",
        f"| Covered ground (roofs and buildings) | {_format_number(summary['ground_covered_area_square_meters'])} |",
        f"| Building coverage ratio | {_format_number(summary['building_coverage_ratio'])} |",
        f"| Floor area removed | {_format_number(summary['removed_floor_area_square_meters'])} |",
        f"| Floor area new | {_format_number(summary['new_floor_area_square_meters'])} |",
        f"| Existing elements removed / partly cut | {summary['removed_element_count']} / {summary['trimmed_element_count']} |",
        "",
        "## Gross floor area by program",
        "",
        "| Program | Existing (survey) | Existing kept | New | Resulting | Program target | Drawn − target |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    program_keys = [program["key"] for program in protocol["programs"]] + ["unassigned"]
    for program_key in program_keys:
        values = [
            record["gross_floor_area_by_program"].get(program_key, 0.0) for record in (surveyed, kept, new, resulting)
        ]
        target = program_targets.get(program_key)
        if not any(values) and not target:
            continue
        difference = values[3] - target if target else None
        lines.append(
            f"| {program_labels.get(program_key, program_key)} | "
            + " | ".join(_format_number(value) for value in values)
            + f" | {_format_number(target)} | {_format_number(difference)} |"
        )
    lines += ["", "## Floor area by level (resulting scheme)", "", "| Level | Floor area |", "|---|---:|"]
    for level_key, floor_area in resulting["floor_area_by_level"].items():
        lines.append(f"| {level_key} | {_format_number(floor_area)} |")

    lines += [
        "", "## Station and access quantities", "",
        "| Quantity | Existing (survey) | Existing kept | New | Resulting |", "|---|---:|---:|---:|---:|",
    ]
    quantity_titles = [
        ("platform_count", "Platforms (count)"),
        ("platform_total_length_meters", "Platform length, total"),
        ("track_total_length_meters", "Track length, total"),
        ("driveway_total_length_meters", "Driveway length, total"),
        ("dropoff_kerb_length_meters", "Drop-off kerb length"),
        ("passage_total_length_meters", "Passage length, total"),
        ("parking_floor_area_square_meters", "Parking floor area"),
        ("estimated_car_spaces", "Car spaces (35 m² each, estimate)"),
        ("open_space_area_square_meters", "Plaza + green area"),
        ("entrance_count", "Entrances (count)"),
        ("vertical_circulation_count", "Vertical circulation points"),
        ("tallest_top_elevation_meters", "Highest roof elevation"),
    ]
    for quantity_key, quantity_title in quantity_titles:
        lines.append(
            f"| {quantity_title} | "
            + " | ".join(_format_number(record[quantity_key]) for record in (surveyed, kept, new, resulting)) + " |"
        )
    lines += [
        "", "## Plan area by element type", "",
        "| Element type | Existing (survey) | Existing kept | New | Resulting |", "|---|---:|---:|---:|---:|",
    ]
    for type_key, type_label in type_labels.items():
        values = [record["plan_area_by_element_type"].get(type_key, 0.0) for record in (surveyed, kept, new, resulting)]
        if any(values):
            lines.append(f"| {type_label} | " + " | ".join(_format_number(value) for value in values) + " |")
    specification_file = output_directory / f"{sketch_name}_tech_specs.md"
    specification_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return specification_file


def render_plan_drawings(sketch_name, sketch, protocol, existing_elements, proposal_elements):
    """One PNG per level: existing in grey, proposal in protocol colours, labels on top."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    output_directory = project_paths.MODEL_OUTPUT_DIRECTORY
    output_directory.mkdir(parents=True, exist_ok=True)
    aerial_file = project_paths.AERIAL_DIRECTORY / f"{project_paths.STUDY_SITE_KEY}.jpg"
    aerial_metadata = project_paths.load_json(project_paths.AERIAL_DIRECTORY / f"{project_paths.STUDY_SITE_KEY}.json")
    extent = aerial_metadata["extent_local_meters"]
    aerial_image = Image.open(aerial_file)
    aerial_image.draft("RGB", (2000, 2000))
    half_size = PLAN_DRAWING_HALF_SIZE_METERS

    def draw_footprint(axes, resolved, face_color, edge_color, alpha, line_style="-", hatch=None, z_order=2):
        from matplotlib.patches import PathPatch
        from matplotlib.path import Path

        for polygon in solid_geometry.iterate_polygons(resolved.footprint):
            path_vertices = []
            path_codes = []
            for ring in [polygon.exterior] + list(polygon.interiors):
                ring_points = list(ring.coords)
                path_vertices.extend(ring_points)
                path_codes.extend([Path.MOVETO] + [Path.LINETO] * (len(ring_points) - 2) + [Path.CLOSEPOLY])
            axes.add_patch(PathPatch(
                Path(path_vertices, path_codes), facecolor=face_color, edgecolor=edge_color, alpha=alpha,
                linewidth=0.8, linestyle=line_style, hatch=hatch, zorder=z_order,
            ))

    drawing_files = []
    levels = sorted(sketch_model.levels_of_sketch(sketch, protocol), key=lambda level: level["elevation_meters"])
    for level in levels:
        level_existing = [
            element for element in existing_elements
            if element.footprint is not None and (element.level_key == level["key"] or element.applies_to_all_levels)
        ]
        level_proposal = [
            element for element in proposal_elements
            if element.footprint is not None and (element.level_key == level["key"] or element.applies_to_all_levels)
        ]
        if not level_existing and not level_proposal:
            continue
        figure, axes = plt.subplots(figsize=(13, 13))
        axes.imshow(
            aerial_image, extent=(extent["west"], extent["east"], extent["south"], extent["north"]),
            alpha=0.35 if level["elevation_meters"] >= 0 else 0.15, zorder=0,
        )
        for resolved in level_existing:
            if resolved.type_key == "site_boundary":
                draw_footprint(axes, resolved, "none", "#111111", 1.0, "--", z_order=5)
            else:
                draw_footprint(axes, resolved, "#9A9A9A" if existing_elements is not proposal_elements else resolved.color, "#555555", 0.45)
        for resolved in level_proposal:
            if resolved.type_key == "site_boundary":
                draw_footprint(axes, resolved, "none", "#111111", 1.0, "--", z_order=5)
            elif resolved.type_key == "demolish":
                draw_footprint(axes, resolved, "none", "#D62728", 0.9, "--", hatch="///", z_order=4)
            else:
                draw_footprint(axes, resolved, resolved.color, "#222222", 0.7, z_order=3)
            if resolved.type_key in ("track", "site_boundary") or (
                resolved.origin == "existing" and resolved.type_key == "driveway"
            ):
                continue
            centroid = resolved.footprint.representative_point()
            label = resolved.element.get("text") or resolved.element.get("name") or ""
            if label:
                axes.text(
                    centroid.x, centroid.y, label, fontsize=6.5, ha="center", va="center", zorder=6,
                    bbox={"boxstyle": "round,pad=0.15", "facecolor": "white", "alpha": 0.7, "linewidth": 0},
                )
        axes.set_xlim(-half_size, half_size)
        axes.set_ylim(-half_size, half_size)
        axes.set_aspect("equal")
        axes.grid(color="#000000", alpha=0.12, linewidth=0.5)
        axes.set_title(f"{sketch_name} — {level['label']} (elevation {level['elevation_meters']:+.1f} m) · grid 100 m · north up")
        axes.set_xlabel("metres east of station centre")
        axes.set_ylabel("metres north of station centre")
        drawing_file = output_directory / f"{sketch_name}_plan_{level['key']}.png"
        figure.savefig(drawing_file, dpi=110, bbox_inches="tight")
        plt.close(figure)
        drawing_files.append(drawing_file)
    return drawing_files


def build_context_layer(force=False):
    """usd/context.usdc — the station precinct itself is left to the survey sketch."""
    context_file = project_paths.USD_DIRECTORY / CONTEXT_FILE_NAME
    index_file = project_paths.USD_DIRECTORY / "context_building_index.json"
    if context_file.exists() and index_file.exists() and not force:
        return context_file
    protocol = project_paths.load_sketch_protocol()
    existing_sketch = sketch_model.load_sketch(sketch_model.EXISTING_SKETCH_NAME)
    existing_elements = sketch_model.resolve_elements(existing_sketch, protocol, "existing")
    site_boundaries = [element.footprint for element in existing_elements if element.type_key == "site_boundary"]
    excluded_area = site_boundaries[0] if site_boundaries else None
    study_site = project_paths.load_site_config()["sites"][project_paths.STUDY_SITE_KEY]
    if study_site.get("keep_context_inside_site_boundary"):
        excluded_area = None        # a district: its streets and buildings stay in the context
    if context_file.exists():
        context_file.unlink()
    footprints_by_prim_name = context_usd.write_site_context_layer(
        project_paths.STUDY_SITE_KEY, context_file, "Context", excluded_area=excluded_area
    )
    project_paths.save_json(index_file, {
        prim_name: {
            "exterior": [[round(x, 1), round(y, 1)] for x, y in footprint.exterior.coords]
            if footprint.geom_type == "Polygon" else
            [[round(x, 1), round(y, 1)] for x, y in footprint.convex_hull.exterior.coords]
        }
        for prim_name, footprint in footprints_by_prim_name.items()
    })
    return context_file


def build_scheme(sketch_name=None, rebuild_context=False, render_drawings=True):
    """Run the whole chain for one proposal sketch (or only the existing survey when None)."""
    from shapely.geometry import Polygon

    protocol = project_paths.load_sketch_protocol()
    existing_sketch = sketch_model.load_sketch(sketch_model.EXISTING_SKETCH_NAME)
    levels = sketch_model.levels_of_sketch(existing_sketch, protocol)
    outputs = {"messages": []}

    outputs["context_file"] = str(build_context_layer(force=rebuild_context))

    surveyed_elements = sketch_model.resolve_elements(existing_sketch, protocol, "existing")
    existing_file = project_paths.USD_DIRECTORY / EXISTING_FILE_NAME
    if existing_file.exists():
        existing_file.unlink()
    existing_prim_paths = write_elements_layer(
        existing_file, "Existing", surveyed_elements, levels,
        "Beijing South Station as surveyed (OpenStreetMap + labelled approximations).",
    )
    outputs["existing_file"] = str(existing_file)

    is_existing_only = sketch_name in (None, sketch_model.EXISTING_SKETCH_NAME)
    if is_existing_only:
        sketch_name = sketch_model.EXISTING_SKETCH_NAME
        sketch = existing_sketch
        existing_elements, proposal_elements = sketch_model.resolve_scheme(sketch, protocol)
        root_file = write_root_stage(None, [], [], None)
    else:
        sketch = sketch_model.load_sketch(sketch_name)
        existing_elements, proposal_elements = sketch_model.resolve_scheme(sketch, protocol, existing_sketch)
        proposal_levels = sketch_model.levels_of_sketch(sketch, protocol)
        trimmed_elements = [element for element in existing_elements if element.scheme_status == "existing_trimmed"]
        proposal_file_name = f"proposal_{usd_helpers.valid_prim_name(sketch_name)}.usda"
        proposal_file = project_paths.USD_DIRECTORY / proposal_file_name
        if proposal_file.exists():
            proposal_file.unlink()
        write_elements_layer(
            proposal_file, "Proposal", proposal_elements + trimmed_elements, proposal_levels,
            f"Proposal sketch '{sketch_name}'. Scope 'retained_parts' holds what is left of partly demolished existing elements.",
            group_name_override={element.identifier: "retained_parts" for element in trimmed_elements},
        )
        deactivated_station_paths = [
            existing_prim_paths[element.identifier] for element in existing_elements
            if element.scheme_status in ("existing_removed", "existing_trimmed")
            and element.identifier in existing_prim_paths
        ]
        deactivated_building_names = []
        demolition_area = sketch_model.demolition_area_for_context(proposal_elements)
        if demolition_area is not None:
            building_index = project_paths.load_json(project_paths.USD_DIRECTORY / "context_building_index.json")
            for prim_name, record in building_index.items():
                footprint = Polygon(record["exterior"])
                if not footprint.is_valid or footprint.area <= 0 or not footprint.intersects(demolition_area):
                    continue
                if footprint.intersection(demolition_area).area >= CONTEXT_BUILDING_DEMOLITION_FRACTION * footprint.area:
                    deactivated_building_names.append(prim_name)
        # City buildings marked as demolished one by one in the sketch (by OpenStreetMap id).
        marked_building_ids = sketch.get("demolished_context_building_ids") or []
        if marked_building_ids:
            building_index = project_paths.load_json(project_paths.USD_DIRECTORY / "context_building_index.json")
            for building_id in marked_building_ids:
                prim_name = usd_helpers.valid_prim_name("building_" + building_id.replace("/", "_"))
                if prim_name in building_index and prim_name not in deactivated_building_names:
                    deactivated_building_names.append(prim_name)
        root_file = write_root_stage(proposal_file_name, deactivated_station_paths, deactivated_building_names, sketch_name)
        outputs["proposal_file"] = str(proposal_file)
        outputs["messages"].append(
            f"{len(deactivated_station_paths)} existing station prims and "
            f"{len(deactivated_building_names)} context buildings deactivated in the proposal variant"
        )
    outputs["root_stage_file"] = str(root_file)

    specifications = sketch_model.compute_specifications(existing_elements, proposal_elements)
    program_targets = load_program_targets()
    element_rows = sketch_model.element_table(existing_elements, proposal_elements)
    outputs["specification_file"] = str(
        write_specification_sheet(sketch_name, specifications, program_targets, element_rows, protocol)
    )
    description = sketch_model.describe_scheme(sketch, protocol, existing_elements, proposal_elements, specifications)
    description_file = project_paths.MODEL_OUTPUT_DIRECTORY / f"{sketch_name}_reading.txt"
    description_file.write_text(description, encoding="utf-8")
    outputs["description_file"] = str(description_file)
    if render_drawings:
        outputs["plan_drawings"] = [
            str(drawing_file)
            for drawing_file in render_plan_drawings(sketch_name, sketch, protocol, existing_elements, proposal_elements)
        ]
    outputs["summary"] = specifications["summary"]
    return outputs
