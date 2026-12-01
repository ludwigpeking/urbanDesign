"""Builds the procedural building templates (Japanese building prototypes) as OpenUSD files.

  python build_building_templates.py                 whole library: default size and a small / large variant of every type
  python build_building_templates.py --render        the same, then preview images with Blender
  python build_building_templates.py --list          the types with their size limits
  python build_building_templates.py --template office_side_core_midrise --width 30 --depth 22 --floors 8 --output my_office.usdc

Every building is in metres, Z up, origin at the centre of the footprint at ground level, front facing -Y.
"""

import argparse
import json
import os
import pathlib
import subprocess
import sys

LIBRARY_DIRECTORY = pathlib.Path(__file__).resolve().parent
ROOT_DIRECTORY = LIBRARY_DIRECTORY.parent
sys.path.insert(0, str(ROOT_DIRECTORY))

from pxr import Gf, Usd, UsdGeom  # noqa: E402

from station_toolkit.building_templates import catalogue, usd_export  # noqa: E402

USD_DIRECTORY = LIBRARY_DIRECTORY / "usd"
VARIANT_DIRECTORY = USD_DIRECTORY / "size_variants"
PREVIEW_DIRECTORY = LIBRARY_DIRECTORY / "previews"
LIBRARY_STAGE_FILE = LIBRARY_DIRECTORY / "building_template_library.usda"
CATALOGUE_JSON_FILE = LIBRARY_DIRECTORY / "catalogue.json"
CATALOGUE_TEXT_FILE = LIBRARY_DIRECTORY / "catalogue.md"
RENDER_SCRIPT_FILE = LIBRARY_DIRECTORY / "render_previews.py"
BLENDER_EXECUTABLE_CANDIDATES = [
    os.environ.get("BLENDER_EXECUTABLE", ""),
    r"D:\Blender 5.1\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 4.4\blender.exe",
]
LIBRARY_GAP_METERS = 30.0
CATEGORY_TITLES = {"office": "Office", "residential": "Residential", "department_store": "Department store", "retail": "Retail",
                   "stadium": "Stadium"}


def describe_model(definition, model, usd_file):
    return {
        "template_key": definition.template_key,
        "category": definition.category,
        "display_name": definition.display_name,
        "japanese_name": definition.japanese_name,
        "prototype": definition.prototype,
        "usd_file": usd_file.relative_to(LIBRARY_DIRECTORY).as_posix(),
        "size_limits": dict(zip(catalogue.SIZE_NAMES, [list(limit) for limit in definition.size_limits])),
        "parameters": model.parameters,
        "metrics": model.metrics,
        "notes": model.notes,
        "triangle_count": model.triangle_count(),
    }


def build_library():
    entries = []
    for definition in catalogue.TEMPLATE_DEFINITIONS:
        model = catalogue.build_template(definition.template_key)
        usd_file = usd_export.write_building_usd(model, USD_DIRECTORY / f"{definition.template_key}.usdc")
        entry = describe_model(definition, model, usd_file)
        entry["size_variants"] = {}
        for variant_name, (width_meters, depth_meters, floor_count) in definition.size_variants.items():
            variant_model = catalogue.build_template(definition.template_key, width_meters, depth_meters, floor_count)
            variant_file = usd_export.write_building_usd(variant_model, VARIANT_DIRECTORY / f"{definition.template_key}__{variant_name}.usdc")
            entry["size_variants"][variant_name] = {
                "usd_file": variant_file.relative_to(LIBRARY_DIRECTORY).as_posix(),
                "parameters": variant_model.parameters,
                "metrics": variant_model.metrics,
            }
        entries.append(entry)
        metrics = model.metrics
        print(f"{definition.template_key:38s} {metrics['floor_count']:3d} floors  {metrics['height_meters']:6.1f} m  "
              f"GFA {metrics['gross_floor_area_square_meters']:9,.0f} square metres  {entry['triangle_count']:7,d} triangles")
    write_library_stage(entries)
    with open(CATALOGUE_JSON_FILE, "w", encoding="utf-8") as catalogue_stream:
        json.dump({"templates": entries}, catalogue_stream, ensure_ascii=False, indent=1)
    write_catalogue_text(entries)
    return entries


def write_library_stage(entries):
    """One stage that references every default-size template, laid out in a row per category."""
    if LIBRARY_STAGE_FILE.exists():
        LIBRARY_STAGE_FILE.unlink()
    stage = Usd.Stage.CreateNew(str(LIBRARY_STAGE_FILE))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    root_prim = UsdGeom.Xform.Define(stage, "/BuildingTemplates").GetPrim()
    stage.SetDefaultPrim(root_prim)
    row_south = 0.0
    for category in CATEGORY_TITLES:
        category_entries = [entry for entry in entries if entry["category"] == category]
        UsdGeom.Xform.Define(stage, f"/BuildingTemplates/{category}")
        row_depth = max(entry["parameters"]["depth_meters"] for entry in category_entries)
        position_x = 0.0
        for entry in category_entries:
            width_meters = entry["parameters"]["width_meters"]
            template_xform = UsdGeom.Xform.Define(stage, f"/BuildingTemplates/{category}/{entry['template_key']}")
            template_xform.GetPrim().GetReferences().AddReference("./" + entry["usd_file"])
            template_xform.AddTranslateOp().Set(Gf.Vec3d(position_x + width_meters / 2, row_south + row_depth / 2, 0.0))
            position_x += width_meters + LIBRARY_GAP_METERS
        row_south += row_depth + LIBRARY_GAP_METERS
    stage.GetRootLayer().Save()


def write_catalogue_text(entries):
    lines = ["# Building templates — catalogue", "",
             "Generated by `build_building_templates.py`. Sizes are width x depth in metres and floors above ground.", ""]
    for category, category_title in CATEGORY_TITLES.items():
        lines += [f"## {category_title}", ""]
        for entry in entries:
            if entry["category"] != category:
                continue
            metrics = entry["metrics"]
            parameters = entry["parameters"]
            limits = entry["size_limits"]
            lines += [
                f"### {entry['display_name']} — {entry['japanese_name']}", "",
                f"`{entry['template_key']}` · `{entry['usd_file']}`", "",
                entry["prototype"], "",
                f"- Default size: {parameters['width_meters']:g} x {parameters['depth_meters']:g} m, {metrics['floor_count']} floors, "
                f"{metrics['height_meters']:g} m high",
                f"- Size limits: width {limits['width_meters'][0]:g}-{limits['width_meters'][1]:g} m, depth {limits['depth_meters'][0]:g}-"
                f"{limits['depth_meters'][1]:g} m, {limits['floor_count'][0]:g}-{limits['floor_count'][1]:g} floors",
                f"- Gross floor area {metrics['gross_floor_area_square_meters']:,.0f} m², typical floor {metrics['typical_floor_area_square_meters']:,.0f} m², "
                f"core share of a typical floor {metrics['core_area_ratio_of_typical_floor'] * 100:.0f} %",
                f"- Vertical circulation: {metrics['elevator_count']} elevators, {metrics['stair_count']} stairs, {metrics['escalator_count']} escalators",
            ]
            if metrics.get("dwelling_unit_count"):
                lines.append(f"- Dwellings: {metrics['dwelling_unit_count']}")
            if metrics.get("shop_unit_count"):
                lines.append(f"- Shop units: {metrics['shop_unit_count']}")
            for note in entry["notes"]:
                lines.append(f"- Note: {note}")
            lines += [f"- Model size: {entry['triangle_count']:,} triangles", ""]
    CATALOGUE_TEXT_FILE.write_text("\n".join(lines), encoding="utf-8")


def find_blender_executable():
    for candidate in BLENDER_EXECUTABLE_CANDIDATES:
        if candidate and pathlib.Path(candidate).exists():
            return candidate
    raise SystemExit("Blender was not found. Set the BLENDER_EXECUTABLE environment variable to blender.exe.")


def render_previews(entries, sample_count):
    """Per type: the small, default and large size side by side, and a street-level view of the default size."""
    PREVIEW_DIRECTORY.mkdir(parents=True, exist_ok=True)
    jobs = []
    for entry in entries:
        # Largest first, so that it stands farthest from the camera and hides nothing.
        size_entries = [entry["size_variants"]["large"], entry, entry["size_variants"]["small"]]
        files = []
        position = 0.0
        is_laid_out_in_depth = entry["parameters"]["width_meters"] > 2.5 * entry["parameters"]["depth_meters"]
        for size_entry in size_entries:
            extent = size_entry["parameters"]["depth_meters"] if is_laid_out_in_depth else size_entry["parameters"]["width_meters"]
            center = position + extent / 2
            files.append({"path": str(LIBRARY_DIRECTORY / size_entry["usd_file"]), "offset": [0.0, -center] if is_laid_out_in_depth else [center, 0.0]})
            position += extent + max(12.0, 0.35 * extent)
        jobs.append({"files": files, "output": str(PREVIEW_DIRECTORY / f"{entry['template_key']}_sizes.png"), "view": "overview", "samples": sample_count})
        street_job = {"files": [{"path": str(LIBRARY_DIRECTORY / entry["usd_file"])}],
                      "output": str(PREVIEW_DIRECTORY / f"{entry['template_key']}_street.png"), "view": "street", "samples": sample_count}
        if entry["template_key"] == "retail_shotengai_arcade":
            # The street front of this type is inside: look along the arcade from one gate.
            street_length = entry["parameters"]["width_meters"]
            street_job["camera"] = {"position": [-street_length / 2 - 7.0, -0.9, 1.7], "target": [-street_length / 2 + 30.0, 0.4, 3.4], "lens": 20}
        jobs.append(street_job)
    jobs_file = PREVIEW_DIRECTORY / "render_jobs.json"
    with open(jobs_file, "w", encoding="utf-8") as jobs_stream:
        json.dump({"jobs": jobs}, jobs_stream, indent=1)
    subprocess.run([find_blender_executable(), "--background", "--factory-startup", "--python", str(RENDER_SCRIPT_FILE), "--", str(jobs_file)],
                   check=True, stdout=subprocess.DEVNULL)
    write_contact_sheets(entries)


def write_contact_sheets(entries):
    from PIL import Image, ImageDraw, ImageFont

    tile_width, tile_height, label_height = 640, 448, 34
    try:
        label_font = ImageFont.truetype("msyh.ttc", 18)
    except OSError:
        label_font = ImageFont.load_default()
    for view_name in ("sizes", "street"):
        column_count = 4
        row_count = -(-len(entries) // column_count)
        sheet = Image.new("RGB", (column_count * tile_width, row_count * (tile_height + label_height)), "#1d1f22")
        drawing = ImageDraw.Draw(sheet)
        for entry_index, entry in enumerate(entries):
            preview_file = PREVIEW_DIRECTORY / f"{entry['template_key']}_{view_name}.png"
            if not preview_file.exists():
                continue
            preview = Image.open(preview_file).convert("RGB")
            preview.thumbnail((tile_width, tile_height))
            left = (entry_index % column_count) * tile_width
            top = (entry_index // column_count) * (tile_height + label_height)
            sheet.paste(preview, (left + (tile_width - preview.width) // 2, top + (tile_height - preview.height) // 2))
            drawing.text((left + 10, top + tile_height + 6), f"{entry['display_name']}  {entry['japanese_name']}", fill="#f0f0f0", font=label_font)
        sheet.save(PREVIEW_DIRECTORY / f"contact_sheet_{view_name}.jpg", quality=90)


def list_templates():
    for definition in catalogue.TEMPLATE_DEFINITIONS:
        limits = ", ".join(f"{size_name} {minimum:g}-{maximum:g}" for size_name, (minimum, maximum) in zip(catalogue.SIZE_NAMES, definition.size_limits))
        print(f"{definition.template_key}\n    {definition.display_name} / {definition.japanese_name}\n    default {definition.default_size}; {limits}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list", action="store_true", help="list the template types")
    parser.add_argument("--template", help="build one template type")
    parser.add_argument("--width", type=float, help="width along the street in metres")
    parser.add_argument("--depth", type=float, help="depth in metres")
    parser.add_argument("--floors", type=int, help="floors above ground")
    parser.add_argument("--seed", type=int, default=1, help="random seed for the varied details (signs, shophouses)")
    parser.add_argument("--output", help="USD file to write (.usdc or .usda)")
    parser.add_argument("--render", action="store_true", help="render preview images of the library with Blender")
    parser.add_argument("--samples", type=int, default=96, help="render samples per pixel")
    arguments = parser.parse_args()
    if arguments.list:
        list_templates()
        return
    if arguments.template:
        model = catalogue.build_template(arguments.template, arguments.width, arguments.depth, arguments.floors, arguments.seed)
        output_file = pathlib.Path(arguments.output) if arguments.output else pathlib.Path.cwd() / f"{arguments.template}.usdc"
        usd_export.write_building_usd(model, output_file)
        print(f"wrote {output_file}")
        print(json.dumps({"parameters": model.parameters, "metrics": model.metrics, "notes": model.notes}, ensure_ascii=False, indent=1))
        return
    entries = build_library()
    if arguments.render:
        render_previews(entries, arguments.samples)
        print(f"previews in {PREVIEW_DIRECTORY}")


if __name__ == "__main__":
    main()
