"""Scale comparison of Beijing South with seven reference stations.

Everything is drawn in metres at one common scale, north up, each station
centred in its own 1.4 km window, with the Beijing South oval dashed on top of
every reference station.

Outputs (in 02_scale_comparison/):
  scale_comparison_aerial.png         aerial photo + station geometry
  scale_comparison_figure_ground.png  black buildings on white, station in colour
  scale_comparison.md / .csv          measured quantities (OpenStreetMap) + researched facts
and in usd/:
  comparison/<site_key>.usdc          one USD layer per reference station
  scale_comparison.usda               all stations referenced side by side, same scale

Usage:  python 02_scale_comparison/build_scale_comparison.py
"""

import csv
import pathlib
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.path import Path  # noqa: E402
from PIL import Image  # noqa: E402
from shapely.geometry import LineString, Point  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))

from station_toolkit import context_usd, project_paths, solid_geometry, usd_helpers  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "Yu Gothic", "SimHei", "DejaVu Sans"]

STUDY_SITE_KEY = "beijing_south"
PANEL_HALF_SIZE_METERS = 700.0
MEASUREMENT_RADIUS_METERS = 500.0
PANEL_COLUMN_COUNT = 4
USD_ROW_SPACING_METERS = 1500.0
USD_ROW_OFFSET_NORTH_METERS = 2400.0

COLOR_STATION_BUILDING = "#D1495B"
COLOR_PLATFORM = "#F2A541"
COLOR_TRACK = "#2E294E"
COLOR_BUILDING = "#111111"
# Figure-ground: buildings lie on top of station, platforms and tracks, slightly see-through,
# so that what is underneath a building (underground halls, covered tracks) still reads.
BUILDING_OVERLAY_OPACITY = 0.72
COLOR_METRO = "#B5179E"
MARK_SUBWAY_STATIONS = False   # the sketch board marks the metro; the comparison stays about station size
COLOR_REFERENCE_OUTLINE = "#00A6D6"


def polygon_patch(polygon, **patch_style):
    path_vertices = []
    path_codes = []
    for ring in [polygon.exterior] + list(polygon.interiors):
        ring_points = list(ring.coords)
        path_vertices.extend(ring_points)
        path_codes.extend([Path.MOVETO] + [Path.LINETO] * (len(ring_points) - 2) + [Path.CLOSEPOLY])
    return PathPatch(Path(path_vertices, path_codes), **patch_style)


def load_available_sites():
    site_config = project_paths.load_site_config()
    available_sites = {}
    for site_key in site_config["sites"]:
        layers_file = project_paths.SITE_LAYERS_DIRECTORY / f"{site_key}.json"
        if layers_file.exists():
            available_sites[site_key] = project_paths.load_json(layers_file)
        else:
            print(f"[{site_key}] no site layers yet — skipped")
    return available_sites


def station_reference_outline(site_layers):
    station_buildings = [
        solid_geometry.polygon_from_record(building)
        for building in site_layers["layers"]["buildings"] if building["is_station_building"]
    ]
    return max(station_buildings, key=lambda polygon: polygon.area) if station_buildings else None


def measure_site(site_layers):
    """Quantities measured from OpenStreetMap inside a 500 m radius of the station centre."""
    layers = site_layers["layers"]
    measurement_disc = Point(0, 0).buffer(MEASUREMENT_RADIUS_METERS, quad_segs=32)
    station_polygons = []
    building_polygons = []
    for building in layers["buildings"]:
        polygon = solid_geometry.polygon_from_record(building)
        if building["is_station_building"]:
            station_polygons.append(polygon)
        if not building["is_building_part"] and polygon.intersects(measurement_disc):
            building_polygons.append(polygon.intersection(measurement_disc))
    platform_shapes = []
    for platform in layers["platforms"]:
        if platform["is_bus"]:
            continue
        if platform["geometry_kind"] == "polygon":
            platform_shapes.append(solid_geometry.polygon_from_record(platform))
        else:
            platform_shapes.append(LineString(platform["points"]).buffer(4.0, cap_style="flat"))
    platform_area = unary_union(platform_shapes).intersection(measurement_disc).area if platform_shapes else 0.0
    surface_track_length = 0.0
    underground_track_length = 0.0
    for track in layers["rail_tracks"]:
        clipped_length = LineString(track["points"]).intersection(measurement_disc).length
        if track["is_tunnel"] or track["kind"] == "subway":
            underground_track_length += clipped_length
        else:
            surface_track_length += clipped_length
    station_union = unary_union(station_polygons) if station_polygons else None
    largest_station = max(station_polygons, key=lambda polygon: polygon.area) if station_polygons else None
    station_length = station_width = None
    if largest_station is not None:
        rectangle_corners = list(largest_station.minimum_rotated_rectangle.exterior.coords)
        side_lengths = sorted(
            Point(rectangle_corners[index]).distance(Point(rectangle_corners[index + 1])) for index in range(2)
        )
        station_width, station_length = side_lengths
    built_area = unary_union(building_polygons).area if building_polygons else 0.0
    return {
        "station_building_footprint_square_meters": round(station_union.area) if station_union is not None else None,
        "largest_station_building_length_meters": round(station_length) if station_length else None,
        "largest_station_building_width_meters": round(station_width) if station_width else None,
        "platform_area_square_meters": round(platform_area),
        "surface_track_length_meters": round(surface_track_length),
        "underground_track_length_meters": round(underground_track_length),
        "built_coverage_ratio_within_500_m": round(built_area / measurement_disc.area, 3),
    }


def draw_comparison_figure(available_sites, output_file, with_aerial):
    site_keys = list(available_sites.keys())
    row_count = -(-len(site_keys) // PANEL_COLUMN_COUNT)
    figure, axes_grid = plt.subplots(
        row_count, PANEL_COLUMN_COUNT, figsize=(6.2 * PANEL_COLUMN_COUNT, 6.5 * row_count), squeeze=False
    )
    reference_outline = station_reference_outline(available_sites[STUDY_SITE_KEY])
    half_size = PANEL_HALF_SIZE_METERS

    for panel_index, axes in enumerate(axes_grid.flat):
        if panel_index >= len(site_keys):
            axes.axis("off")
            continue
        site_key = site_keys[panel_index]
        site_layers = available_sites[site_key]
        layers = site_layers["layers"]
        aerial_file = project_paths.AERIAL_DIRECTORY / f"{site_key}.jpg"
        if with_aerial and aerial_file.exists():
            aerial_half_size = site_layers["window_half_size_meters"]
            aerial_image = Image.open(aerial_file)
            aerial_image.draft("RGB", (2800, 2800))
            axes.imshow(
                aerial_image, extent=(-aerial_half_size, aerial_half_size, -aerial_half_size, aerial_half_size),
                alpha=0.8, zorder=0,
            )
        else:
            axes.set_facecolor("white")

        for building in layers["buildings"]:
            if building["is_building_part"]:
                continue
            polygon = solid_geometry.polygon_from_record(building)
            for part in solid_geometry.iterate_polygons(polygon):
                if building["is_station_building"]:
                    axes.add_patch(polygon_patch(
                        part, facecolor=COLOR_STATION_BUILDING, edgecolor="white", linewidth=0.8,
                        alpha=0.55 if with_aerial else 0.9, zorder=4 if with_aerial else 1,
                    ))
                elif not with_aerial:
                    axes.add_patch(polygon_patch(
                        part, facecolor=COLOR_BUILDING, edgecolor="none", alpha=BUILDING_OVERLAY_OPACITY, zorder=8,
                    ))
        for track in layers["rail_tracks"]:
            x_values = [point[0] for point in track["points"]]
            y_values = [point[1] for point in track["points"]]
            is_underground = track["is_tunnel"] or track["kind"] == "subway"
            if is_underground:
                axes.plot(x_values, y_values, color=COLOR_METRO, linewidth=0.6, linestyle=":", alpha=0.7, zorder=5)
            else:
                axes.plot(
                    x_values, y_values, color="#FFE45E" if with_aerial else COLOR_TRACK, linewidth=0.9, zorder=5,
                )
        for platform in layers["platforms"]:
            if platform["is_bus"]:
                continue
            is_underground = False
            platform_color = COLOR_METRO if is_underground else COLOR_PLATFORM
            if platform["geometry_kind"] == "polygon":
                for part in solid_geometry.iterate_polygons(solid_geometry.polygon_from_record(platform)):
                    axes.add_patch(polygon_patch(
                        part, facecolor=platform_color, edgecolor="none", alpha=0.85, zorder=7.2 if is_underground else 6,
                    ))
            else:
                axes.plot(
                    [point[0] for point in platform["points"]], [point[1] for point in platform["points"]],
                    color=platform_color, linewidth=3.0 if is_underground else 2.2, zorder=7.2 if is_underground else 6,
                )
        labelled_station_positions = []
        for point in layers["points"]:
            if not MARK_SUBWAY_STATIONS or not point.get("is_subway"):
                continue
            x_position, y_position = point["position"]
            if abs(x_position) > half_size - 15 or abs(y_position) > half_size - 15:
                continue
            if point["kind"] == "subway_entrance":
                axes.plot(x_position, y_position, "s", color=COLOR_METRO, markersize=3.5, markeredgecolor="white", markeredgewidth=0.5, zorder=8.5)
                continue
            if point["kind"] != "station":
                continue
            axes.plot(x_position, y_position, "o", color=COLOR_METRO, markersize=11, markeredgecolor="white", markeredgewidth=1.6, zorder=9)
            axes.text(x_position, y_position, "M", color="white", fontsize=6.5, fontweight="bold", ha="center", va="center", zorder=9.1)
            station_name = point.get("name") or point.get("name_local")
            is_repeated_label = any(
                previous_name == station_name and abs(previous_x - x_position) + abs(previous_y - y_position) < 250
                for previous_name, previous_x, previous_y in labelled_station_positions
            )
            if station_name and not is_repeated_label:
                labelled_station_positions.append((station_name, x_position, y_position))
                axes.text(
                    x_position + 18, y_position + 14, station_name, fontsize=7.5, color=COLOR_METRO, zorder=9.2,
                    bbox={"boxstyle": "round,pad=0.15", "facecolor": "white", "alpha": 0.85, "linewidth": 0},
                )
        if reference_outline is not None and site_key != STUDY_SITE_KEY:
            outline_x, outline_y = reference_outline.exterior.xy
            axes.plot(outline_x, outline_y, color=COLOR_REFERENCE_OUTLINE, linewidth=2.0, linestyle="--", zorder=8.8)

        axes.plot([-half_size + 40, -half_size + 240], [-half_size + 45, -half_size + 45], color="white" if with_aerial else "black", linewidth=4, zorder=9)
        axes.text(
            -half_size + 140, -half_size + 80, "200 m", ha="center", va="bottom", fontsize=10,
            color="white" if with_aerial else "black", zorder=9,
        )
        axes.set_xlim(-half_size, half_size)
        axes.set_ylim(-half_size, half_size)
        axes.set_aspect("equal")
        axes.set_xticks([])
        axes.set_yticks([])
        axes.set_title(site_layers["display_name"], fontsize=14, fontweight="bold")
    figure.suptitle(
        "Station scale comparison — every panel is 1.4 km × 1.4 km, north up.  "
        "Red = station building, orange = platforms, lines = tracks (dotted = underground), dashed cyan = Beijing South oval at the same scale.",
        fontsize=13, y=0.998,
    )
    figure.tight_layout(rect=(0, 0, 1, 0.97), h_pad=3.0)
    figure.savefig(output_file, dpi=100)
    plt.close(figure)
    print(f"wrote {output_file}")


def write_comparison_table(available_sites):
    facts_file = project_paths.COMPARISON_DIRECTORY / "station_facts.json"
    facts_by_key = {}
    if facts_file.exists():
        facts_by_key = {
            station["station_key"]: station for station in project_paths.load_json(facts_file)["stations"]
        }
    rows = []
    for site_key, site_layers in available_sites.items():
        facts = facts_by_key.get(site_key, {})
        row = {"station_key": site_key, "station": site_layers["display_name"]}
        row.update(measure_site(site_layers))
        for fact_name in (
            "opened_year", "last_major_rebuild_year", "platform_count", "track_count", "daily_passengers",
            "daily_passengers_year", "daily_passengers_definition", "station_building_floor_area_square_meters",
            "site_area_square_meters", "floors_above_ground", "floors_below_ground",
        ):
            row[fact_name] = facts.get(fact_name)
        developments = facts.get("integrated_development") or []
        development_areas = [
            development.get("gross_floor_area_square_meters") for development in developments
            if isinstance(development.get("gross_floor_area_square_meters"), (int, float))
        ]
        row["integrated_development_listed_floor_area_square_meters"] = round(sum(development_areas)) if development_areas else None
        row["integrated_development"] = "; ".join(
            f"{development.get('name')} ({development.get('use_mix')})" for development in developments
        )
        rows.append(row)

    with open(project_paths.COMPARISON_DIRECTORY / "scale_comparison.csv", "w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    def cell(value):
        if value is None or value == "":
            return "–"
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f"{value:,.0f}" if abs(value) >= 10 else f"{value}"
        return str(value)

    lines = [
        "# Scale comparison",
        "",
        "Drawings: `scale_comparison_aerial.png`, `scale_comparison_figure_ground.png` (all panels at one scale).",
        "",
        "## Measured from OpenStreetMap (same method for every station)",
        "",
        "Station building = polygons tagged as station buildings; other quantities are inside a 500 m radius of the station centre. "
        "Underground stations (Penn, most of Grand Central) show little at the surface — that is the point of the comparison.",
        "",
        "| Station | Station building footprint m² | Longest station building m | Platform area m² | Surface track m | Underground track m | Built coverage (500 m) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['station']} | {cell(row['station_building_footprint_square_meters'])} | "
            f"{cell(row['largest_station_building_length_meters'])} × {cell(row['largest_station_building_width_meters'])} | "
            f"{cell(row['platform_area_square_meters'])} | {cell(row['surface_track_length_meters'])} | "
            f"{cell(row['underground_track_length_meters'])} | {row['built_coverage_ratio_within_500_m'] * 100:.0f} % |"
        )
    lines += [
        "", "## Researched facts (sources and caveats in `station_facts.json`)", "",
        "Daily passenger figures use different definitions per operator — read the definition column before comparing.",
        "",
        "| Station | Opened / rebuilt | Platforms / tracks | Daily passengers | Definition | Station floor area m² | Site m² | Floors up / down | Attached development (listed GFA m²) |",
        "|---|---|---|---:|---|---:|---:|---|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['station']} | {cell(row['opened_year'])} / {cell(row['last_major_rebuild_year'])} | "
            f"{cell(row['platform_count'])} / {cell(row['track_count'])} | {cell(row['daily_passengers'])} "
            f"({cell(row['daily_passengers_year'])}) | {cell(row['daily_passengers_definition'])} | "
            f"{cell(row['station_building_floor_area_square_meters'])} | {cell(row['site_area_square_meters'])} | "
            f"{cell(row['floors_above_ground'])} / {cell(row['floors_below_ground'])} | "
            f"{cell(row['integrated_development_listed_floor_area_square_meters'])} |"
        )
    lines += ["", "## Attached development", ""]
    for row in rows:
        lines.append(f"- **{row['station']}**: {row['integrated_development'] or 'none'}")
    lines += ["", "## How each station meets the city", ""]
    for row in rows:
        notes = facts_by_key.get(row["station_key"], {}).get("urban_integration_notes")
        if notes:
            lines.append(f"- **{row['station']}**: {notes}")
    output_file = project_paths.COMPARISON_DIRECTORY / "scale_comparison.md"
    output_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {output_file}")


def write_comparison_usd(available_sites):
    from pxr import Gf, UsdGeom

    comparison_directory = project_paths.USD_DIRECTORY / "comparison"
    comparison_directory.mkdir(parents=True, exist_ok=True)
    reference_site_keys = [site_key for site_key in available_sites if site_key != STUDY_SITE_KEY]
    for site_key in reference_site_keys:
        layer_file = comparison_directory / f"{site_key}.usdc"
        if layer_file.exists():
            layer_file.unlink()
        context_usd.write_site_context_layer(site_key, layer_file, "Site")

    stage_file = project_paths.USD_DIRECTORY / "scale_comparison.usda"
    if stage_file.exists():
        stage_file.unlink()
    stage = usd_helpers.create_stage(
        stage_file, "Comparison",
        documentation="Beijing South and the reference stations side by side at the same scale (metres, Z up).",
    )
    study_prim = stage.DefinePrim("/Comparison/beijing_south", "Xform")
    stage.DefinePrim("/Comparison/beijing_south/Context", "Xform").GetReferences().AddReference("./context.usdc")
    stage.DefinePrim("/Comparison/beijing_south/Existing", "Xform").GetReferences().AddReference("./existing.usda")
    usd_helpers.set_custom_attributes(study_prim, {"displayName": available_sites[STUDY_SITE_KEY]["display_name"]})
    for column_index, site_key in enumerate(reference_site_keys):
        site_xform = UsdGeom.Xform.Define(stage, f"/Comparison/{site_key}")
        site_xform.AddTranslateOp().Set(Gf.Vec3d(
            (column_index - (len(reference_site_keys) - 1) / 2) * USD_ROW_SPACING_METERS,
            USD_ROW_OFFSET_NORTH_METERS, 0.0,
        ))
        site_xform.GetPrim().GetReferences().AddReference(f"./comparison/{site_key}.usdc")
        usd_helpers.set_custom_attributes(site_xform.GetPrim(), {"displayName": available_sites[site_key]["display_name"]})
    stage.GetRootLayer().Save()
    print(f"wrote {stage_file}")


def main():
    available_sites = load_available_sites()
    draw_comparison_figure(
        available_sites, project_paths.COMPARISON_DIRECTORY / "scale_comparison_aerial.png", with_aerial=True
    )
    draw_comparison_figure(
        available_sites, project_paths.COMPARISON_DIRECTORY / "scale_comparison_figure_ground.png", with_aerial=False
    )
    write_comparison_table(available_sites)
    write_comparison_usd(available_sites)


if __name__ == "__main__":
    main()
