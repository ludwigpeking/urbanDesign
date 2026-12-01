"""Write the first-pass program plan: 03_program/program_plan.xlsx and program_plan.md.

The workbook is the editable source of truth. The specification sheet and the
sketch board read the 'Program' sheet (columns 'Action', 'Program key',
'Target GFA m²') and compare what is drawn against it.

The numbers written here are STARTING ASSUMPTIONS for discussion, derived from
the survey (01_survey) and the reference stations (02_scale_comparison). Edit
the workbook freely; this script never overwrites an existing workbook unless
it is called with --force.

Usage:  python 03_program/build_program_plan.py [--force]
"""

import pathlib
import sys

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))

from station_toolkit import project_paths, sketch_model  # noqa: E402

PUBLISHED_SITE_AREA_SQUARE_METERS = 499_200
ACTIONS = ["remove", "change", "keep", "build"]
ACTION_FILL_COLORS = {"remove": "F8D7DA", "change": "FFF3CD", "keep": "E2E3E5", "build": "D4EDDA"}

PROGRAM_COLUMNS = [
    ("Item", 44), ("Action", 10), ("Program key", 18), ("Location / level", 30),
    ("Existing GFA m²", 16), ("Target GFA m²", 16), ("Floors (assumed)", 10),
    ("Reasoning / benchmark", 70), ("Open question", 50),
]


def program_rows(surveyed_quantities):
    """(item, action, program key, location, existing GFA, target GFA, floors, reasoning, open question)"""
    station_floor_area = round(surveyed_quantities["gross_floor_area_by_program"].get("station", 0), -2)
    parking_floor_area = round(surveyed_quantities["gross_floor_area_by_program"].get("parking", 0), -2)
    return [
        # ---- remove -----------------------------------------------------------------
        ("Outer spiral loops of the elevated ring viaduct (north-west and north)", "remove", "service",
         "L2, north forecourt", None, None, None,
         "The 2.8 km one-way ring concentrates every car on two kerbs and walls the station off from 幸福路. "
         "Since 2025–26 the plazas already take 20 % of drop-off traffic.",
         "Which ramps can go without losing the east / west kerbs? Needs a traffic count."),
        ("North plaza surface bus terminal (vacated July 2025)", "remove", "service",
         "G, north plaza", None, None, None,
         "All bus routes moved to 南站幸福路 in 2025; bus share is under 5 % against 30 % planned.",
         "Keep 2–3 on-street bus bays on 幸福路?"),
        ("South plaza surface vehicle holding lot", "remove", "parking",
         "G, south plaza", None, None, None,
         "Fengtai District names this lot, with the triangular plot on 马家堡东路, for mixed multi-level redevelopment.",
         "Taxi holding (315 cars) must be rehoused below ground first."),
        ("Shops between ticket-gate pairs in the waiting hall", "remove", "retail",
         "L2 waiting hall", None, None, None,
         "Seats fell from 5,000 to about 1,600; the station ranked 9th of 10 in a 2017 post-occupancy study because of this.",
         "Retail area inside the hall is not published — measure on site."),
        # ---- change -----------------------------------------------------------------
        ("Elevated waiting hall: give the floor back to waiting", "change", "station",
         "L2", station_floor_area and round(station_floor_area * 0.41, -2), round(station_floor_area * 0.41, -2), 1,
         "Same area, different use: seating in the middle, retail moves to the new edge concourses.",
         "Target seat count? (5,000 at opening.)"),
        ("B1 transfer hall: join the four fast-entry halls, 24-hour arrival concourse", "change", "station",
         "B1", station_floor_area and round(station_floor_area * 0.59, -2), round(station_floor_area * 0.59, -2), 1,
         "Arrivals after 23:00 have no metro and too few taxis; a concourse with late services and a covered pick-up hall answers the '北京难站' problem.",
         "Operator's security-check boundary decides what can be open at night."),
        ("East / west underground car parks P1–P4", "keep", "parking",
         "B1 + mezzanine", parking_floor_area, parking_floor_area, 1,
         "Rebuilt 2025–26 as the ride-hailing / private-car pick-up zone (876 bays). Leave alone.", ""),
        ("Platforms, tracks, oval roof", "keep", "service",
         "G", None, None, None,
         "13 platforms / 24 tracks stay in operation throughout. All new building is beside or above them.",
         "Is decking over the throat tracks allowed by the railway? (Decides half the program.)"),
        # ---- build ------------------------------------------------------------------
        ("Edge concourses over the platform ends (over-track deck)", "build", "station",
         "L2, both ends of the oval", None, 30_000, 1,
         "Links the waiting hall to new buildings and to both forecourts at +9 m, like Kyoto's 470 m station building or Osaka's bridge concourse.",
         "Structure over live platforms: column grid must follow platform centre lines."),
        ("Station mall", "build", "retail",
         "B1 / G / L2 around the concourses", None, 70_000, 3,
         "Replaces the shops removed from the hall. Reference: Tokyo Station city (GranSta / Yaesu underground malls).", ""),
        ("Department store", "build", "department_store",
         "north forecourt podium, G–L3+", None, 60_000, 6,
         "Kyoto: JR Kyoto Isetan inside the station building; Nagoya: JR Nagoya Takashimaya in JR Central Towers; Osaka: Daimaru + Lucua.",
         "Is a department store still the right anchor in Beijing in 2026? Alternative: market hall + outlet."),
        ("Food and beverage", "build", "catering",
         "podium roofs, concourse edges", None, 25_000, 2,
         "Late-night food is part of the arrival problem. Kyoto 'Cube' and Nagoya tower restaurant floors as reference.", ""),
        ("Office towers", "build", "office",
         "north-west forecourt and 幸福路 / 开阳路 corner", None, 180_000, 30,
         "GranTokyo North + South = 352,000 m²; JR Gate Tower 265,576 m². Lize financial district is 10 minutes away, so a smaller amount.",
         "Height limit near the central axis / Yongdingmen view corridor?"),
        ("Hotels", "build", "hotel",
         "above the edge concourses / podium", None, 60_000, 18,
         "Kyoto Hotel Granvia, Nagoya Marriott Associa, Tokyo Station Hotel. About 700 rooms in two hotels.", ""),
        ("Housing", "build", "residential",
         "south plaza plot and 马家堡东路 triangle", None, 90_000, 20,
         "Stitches the station to the Majiapu / Yangqiao neighbourhoods instead of leaving a gap.",
         "Share of affordable / rental housing?"),
        ("Culture and public rooms", "build", "culture",
         "on the walking corridor Taoranting – forecourt – Liangshui River", None, 20_000, 3,
         "Kyoto Station's public stair and roof garden are its real civic value. Railway museum for the 1897 Majiapu station?", ""),
        ("Development parking + taxi holding below ground", "build", "parking",
         "B1–B2 under the forecourts", None, 60_000, 2,
         "About 1,700 spaces at 35 m² each, including the 570-taxi holding now on the surface.", ""),
        ("Plant, logistics, back of house", "build", "service",
         "B1–B2", None, 15_000, 1, "Roughly 3 % of new floor area.", ""),
    ]


def write_workbook(rows, surveyed_summary):
    workbook = openpyxl.Workbook()
    program_sheet = workbook.active
    program_sheet.title = "Program"
    program_sheet["A1"] = "Beijing South Station — program plan (first pass, edit freely)"
    program_sheet["A1"].font = Font(bold=True, size=14)
    program_sheet["A2"] = (
        "Rows with action keep / change / build count towards the target for their program key. "
        "'Program key' must be one of the keys on the Keys sheet — the sketch board uses the same keys."
    )
    header_row_number = 4
    for column_index, (column_title, column_width) in enumerate(PROGRAM_COLUMNS, start=1):
        header_cell = program_sheet.cell(header_row_number, column_index, column_title)
        header_cell.font = Font(bold=True, color="FFFFFF")
        header_cell.fill = PatternFill("solid", fgColor="22252A")
        header_cell.alignment = Alignment(wrap_text=True, vertical="center")
        program_sheet.column_dimensions[get_column_letter(column_index)].width = column_width
    for row_offset, row_values in enumerate(rows, start=1):
        row_number = header_row_number + row_offset
        for column_index, cell_value in enumerate(row_values, start=1):
            cell = program_sheet.cell(row_number, column_index, cell_value)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if column_index in (5, 6) and cell_value is not None:
                cell.number_format = "#,##0"
        program_sheet.cell(row_number, 2).fill = PatternFill("solid", fgColor=ACTION_FILL_COLORS[row_values[1]])
    first_data_row = header_row_number + 1
    last_data_row = header_row_number + len(rows)
    spare_last_row = last_data_row + 40
    program_sheet.freeze_panes = program_sheet.cell(first_data_row, 2)

    protocol = project_paths.load_sketch_protocol()
    program_keys = [program["key"] for program in protocol["programs"]]
    action_validation = DataValidation(type="list", formula1='"' + ",".join(ACTIONS) + '"', allow_blank=True)
    program_validation = DataValidation(type="list", formula1='"' + ",".join(program_keys) + '"', allow_blank=True)
    program_sheet.add_data_validation(action_validation)
    program_sheet.add_data_validation(program_validation)
    action_validation.add(f"B{first_data_row}:B{spare_last_row}")
    program_validation.add(f"C{first_data_row}:C{spare_last_row}")

    summary_sheet = workbook.create_sheet("Summary")
    summary_sheet["A1"] = "Totals by program (formulas — follow the Program sheet)"
    summary_sheet["A1"].font = Font(bold=True, size=14)
    summary_titles = ["Program key", "Label", "Existing GFA m²", "Kept + changed m²", "New build m²", "Target total m²", "Share of target"]
    for column_index, column_title in enumerate(summary_titles, start=1):
        cell = summary_sheet.cell(3, column_index, column_title)
        cell.font = Font(bold=True)
        summary_sheet.column_dimensions[get_column_letter(column_index)].width = 22 if column_index > 2 else 30
    action_range = f"Program!$B${first_data_row}:$B${spare_last_row}"
    key_range = f"Program!$C${first_data_row}:$C${spare_last_row}"
    existing_range = f"Program!$E${first_data_row}:$E${spare_last_row}"
    target_range = f"Program!$F${first_data_row}:$F${spare_last_row}"
    first_summary_row = 4
    for program_offset, program in enumerate(protocol["programs"]):
        row_number = first_summary_row + program_offset
        summary_sheet.cell(row_number, 1, program["key"])
        summary_sheet.cell(row_number, 2, f"{program['label']} {program['label_chinese']}")
        summary_sheet.cell(row_number, 3, f"=SUMIFS({existing_range},{key_range},A{row_number})")
        summary_sheet.cell(
            row_number, 4,
            f'=SUMIFS({target_range},{key_range},A{row_number},{action_range},"keep")'
            f'+SUMIFS({target_range},{key_range},A{row_number},{action_range},"change")',
        )
        summary_sheet.cell(row_number, 5, f'=SUMIFS({target_range},{key_range},A{row_number},{action_range},"build")')
        summary_sheet.cell(row_number, 6, f"=D{row_number}+E{row_number}")
        for column_index in (3, 4, 5, 6):
            summary_sheet.cell(row_number, column_index).number_format = "#,##0"
    last_summary_row = first_summary_row + len(protocol["programs"]) - 1
    total_row = last_summary_row + 1
    summary_sheet.cell(total_row, 1, "TOTAL").font = Font(bold=True)
    for column_index in (3, 4, 5, 6):
        column_letter = get_column_letter(column_index)
        total_cell = summary_sheet.cell(
            total_row, column_index, f"=SUM({column_letter}{first_summary_row}:{column_letter}{last_summary_row})"
        )
        total_cell.font = Font(bold=True)
        total_cell.number_format = "#,##0"
    for row_number in range(first_summary_row, last_summary_row + 1):
        share_cell = summary_sheet.cell(row_number, 7, f"=IF($F${total_row}=0,0,F{row_number}/$F${total_row})")
        share_cell.number_format = "0.0%"

    ratio_row = total_row + 2
    summary_sheet.cell(ratio_row, 1, "Site area m² (published, zh.wikipedia)")
    summary_sheet.cell(ratio_row, 3, PUBLISHED_SITE_AREA_SQUARE_METERS).number_format = "#,##0"
    summary_sheet.cell(ratio_row + 1, 1, "Site area m² (survey sketch precinct, approximate)")
    summary_sheet.cell(ratio_row + 1, 3, surveyed_summary["site_area_square_meters"]).number_format = "#,##0"
    summary_sheet.cell(ratio_row + 2, 1, "Parking + service target m² (mostly below ground)")
    summary_sheet.cell(
        ratio_row + 2, 3,
        f'=SUMIFS(F{first_summary_row}:F{last_summary_row},A{first_summary_row}:A{last_summary_row},"parking")'
        f'+SUMIFS(F{first_summary_row}:F{last_summary_row},A{first_summary_row}:A{last_summary_row},"service")',
    ).number_format = "#,##0"
    summary_sheet.cell(ratio_row + 3, 1, "Gross FAR on published site (all floor area)")
    summary_sheet.cell(ratio_row + 3, 3, f"=F{total_row}/C{ratio_row}").number_format = "0.00"
    summary_sheet.cell(ratio_row + 4, 1, "FAR without parking + service")
    summary_sheet.cell(ratio_row + 4, 3, f"=(F{total_row}-C{ratio_row + 2})/C{ratio_row}").number_format = "0.00"

    benchmark_sheet = workbook.create_sheet("Benchmarks")
    benchmark_titles = ["Station", "Development", "Use mix", "GFA m²", "Height m", "Completed"]
    for column_index, column_title in enumerate(benchmark_titles, start=1):
        benchmark_sheet.cell(1, column_index, column_title).font = Font(bold=True)
        benchmark_sheet.column_dimensions[get_column_letter(column_index)].width = [26, 40, 48, 14, 12, 12][column_index - 1]
    facts_file = project_paths.COMPARISON_DIRECTORY / "station_facts.json"
    benchmark_row_number = 2
    if facts_file.exists():
        for station in project_paths.load_json(facts_file)["stations"]:
            for development in station.get("integrated_development") or []:
                benchmark_values = [
                    station.get("name_english"), development.get("name"), development.get("use_mix"),
                    development.get("gross_floor_area_square_meters"), development.get("height_meters"),
                    development.get("completed_year"),
                ]
                for column_index, cell_value in enumerate(benchmark_values, start=1):
                    cell = benchmark_sheet.cell(benchmark_row_number, column_index, cell_value)
                    if column_index == 4 and isinstance(cell_value, (int, float)):
                        cell.number_format = "#,##0"
                benchmark_row_number += 1

    keys_sheet = workbook.create_sheet("Keys")
    keys_sheet["A1"] = "Program keys (shared with the sketch board)"
    keys_sheet["A1"].font = Font(bold=True)
    for program_offset, program in enumerate(protocol["programs"], start=3):
        keys_sheet.cell(program_offset, 1, program["key"])
        keys_sheet.cell(program_offset, 2, f"{program['label']} {program['label_chinese']}")
        keys_sheet.cell(program_offset, 3, f"default floor height {program['default_floor_height_meters']} m")
    keys_sheet["E1"] = "Actions"
    keys_sheet["E1"].font = Font(bold=True)
    action_meanings = {
        "remove": "taken away; does not count towards targets",
        "change": "existing floor area with a new use or layout",
        "keep": "existing floor area left as it is",
        "build": "new floor area",
    }
    for action_offset, action in enumerate(ACTIONS, start=3):
        keys_sheet.cell(action_offset, 5, action)
        keys_sheet.cell(action_offset, 6, action_meanings[action])
    keys_sheet.column_dimensions["A"].width = 20
    keys_sheet.column_dimensions["B"].width = 44
    keys_sheet.column_dimensions["C"].width = 28
    keys_sheet.column_dimensions["F"].width = 48

    workbook.save(project_paths.PROGRAM_WORKBOOK_FILE)
    print(f"wrote {project_paths.PROGRAM_WORKBOOK_FILE}")


def write_markdown(rows):
    protocol = project_paths.load_sketch_protocol()
    program_labels = {program["key"]: program["label"] for program in protocol["programs"]}
    lines = [
        "# Program plan — first pass",
        "",
        "Editable source: `program_plan.xlsx` (this text is a snapshot written by `build_program_plan.py`).",
        "All target areas are **starting assumptions** to argue about, not findings. Existing areas come from the",
        "survey sketch (OpenStreetMap outlines + labelled approximations), not from the published 309,400 m² total.",
        "",
    ]
    action_titles = {
        "remove": "What to remove", "change": "What to change", "keep": "What to keep", "build": "What to build",
    }
    for action in ACTIONS:
        lines += [f"## {action_titles[action]}", ""]
        if action == "build":
            lines += ["| Item | Program | Where | Target GFA m² | Floors | Reasoning / benchmark | Open question |", "|---|---|---|---:|---:|---|---|"]
        else:
            lines += ["| Item | Where | Area m² | Reasoning | Open question |", "|---|---|---:|---|---|"]
        for item, row_action, program_key, location, existing_area, target_area, floors, reasoning, question in rows:
            if row_action != action:
                continue
            if action == "build":
                lines.append(
                    f"| {item} | {program_labels.get(program_key, program_key)} | {location} | {target_area:,.0f} | "
                    f"{floors or '–'} | {reasoning} | {question} |"
                )
            else:
                area_text = f"{existing_area:,.0f}" if existing_area else "–"
                lines.append(f"| {item} | {location} | {area_text} | {reasoning} | {question} |")
        lines.append("")
    totals_by_program = {}
    for _, row_action, program_key, _, _, target_area, _, _, _ in rows:
        if row_action != "remove" and target_area:
            totals_by_program[program_key] = totals_by_program.get(program_key, 0) + target_area
    grand_total = sum(totals_by_program.values())
    lines += ["## Target floor area by program (keep + change + build)", "", "| Program | Target GFA m² | Share |", "|---|---:|---:|"]
    for program in protocol["programs"]:
        program_total = totals_by_program.get(program["key"], 0)
        if program_total:
            lines.append(f"| {program['label']} | {program_total:,.0f} | {program_total / grand_total:.0%} |")
    below_ground_total = totals_by_program.get("parking", 0) + totals_by_program.get("service", 0)
    lines += [
        f"| **Total** | **{grand_total:,.0f}** | |",
        "",
        f"On the published site of {PUBLISHED_SITE_AREA_SQUARE_METERS:,} m² this is a gross floor-area ratio of "
        f"{grand_total / PUBLISHED_SITE_AREA_SQUARE_METERS:.2f} "
        f"({(grand_total - below_ground_total) / PUBLISHED_SITE_AREA_SQUARE_METERS:.2f} without parking and service). "
        "For comparison, the Kyoto Station building holds 238,000 m² on a 38,000 m² plot.",
        "",
    ]
    output_file = project_paths.PROGRAM_DIRECTORY / "program_plan.md"
    output_file.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {output_file}")


def main():
    protocol = project_paths.load_sketch_protocol()
    existing_sketch = sketch_model.load_sketch(sketch_model.EXISTING_SKETCH_NAME)
    existing_elements, surveyed_elements = sketch_model.resolve_scheme(existing_sketch, protocol)
    specifications = sketch_model.compute_specifications(existing_elements, surveyed_elements)
    rows = program_rows(specifications["existing_as_surveyed"])
    project_paths.PROGRAM_DIRECTORY.mkdir(parents=True, exist_ok=True)
    if project_paths.PROGRAM_WORKBOOK_FILE.exists() and "--force" not in sys.argv:
        print(f"{project_paths.PROGRAM_WORKBOOK_FILE} already exists — kept as it is (use --force to overwrite)")
    else:
        write_workbook(rows, specifications["summary"])
    write_markdown(rows)


if __name__ == "__main__":
    main()
