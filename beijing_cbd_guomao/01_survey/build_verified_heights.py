"""Collect the checked building heights into 01_survey/building_heights_verified.json.

Sources, in this order (a later one replaces an earlier one for the same building):
  01_survey/height_check/heights_west.json, heights_east.json   web research, one record per building, with source links
  MANUAL_BUILDINGS below                                        buildings identified by hand on the map and the aerial photo
  MANUAL_AREAS below                                            estates whose towers carry no name in the map

A published height in metres is taken as it is. Where only the number of storeys is published, the height is
estimated from a storey height by use, and the record says so.

Usage:  python 01_survey/build_verified_heights.py
Then:   python 00_context/build_site_layers.py beijing_cbd     (the heights enter the map layers)
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))

from station_toolkit import project_paths  # noqa: E402

SITE_KEY = "beijing_cbd"
RESEARCH_DIRECTORY = project_paths.SURVEY_DIRECTORY / "height_check"
RESEARCH_FILE_NAMES = ["heights_west.json", "heights_east.json"]
OUTPUT_FILE = project_paths.SURVEY_DIRECTORY / "building_heights_verified.json"
PHASE_1_SOURCE = "01_survey/height_check/guomao_phase_1_massing.md"
WEST_SOURCE = "01_survey/height_check/heights_west.json"
EAST_SOURCE = "01_survey/height_check/heights_east.json"
CENTRAL_PARK_NOTE = (
    "Towers of 25 to 34 storeys (SkyscraperPage records, single source), low blocks of 9; 32 taken for every ring. "
    "The rings step down at their ends, which is not modelled. No height in metres is published."
)

STOREY_HEIGHT_BY_USE_METERS = {"residential": 3.0, "hotel": 3.4, "retail": 5.0, "office": 4.0}
USE_KEYWORDS = [
    ("residential", ["公寓", "社区", "花园", "梵悦", "家园", "小区", "号楼", "apartment", "residence", "lodge"]),
    ("hotel", ["酒店", "饭店", "宾馆", "hotel"]),
    ("retail", ["购物", "商场", "百货", "mall", "space3", "skp"]),
]

# osm_id, name, height in metres (None: estimate from storeys), storeys, use, note
MANUAL_BUILDINGS = [
    ("way/481646089", "Former Traders Hotel 国贸饭店, east wing (now 5L Hotel)", None, 8, "hotel",
     "The map said 128 m / 32 levels; no source lists such a building. Identified by position on the owner's master plan.", PHASE_1_SOURCE),
    ("way/481646090", "Former Traders Hotel 国贸饭店, west wing", None, 8, "hotel", "Identified by position on the owner's master plan.", PHASE_1_SOURCE),
    ("way/371402227", "China World West Building 国贸西楼", None, 6, "office", "Identified by position.", PHASE_1_SOURCE),
    ("way/233523272", "China World East Building 国贸东楼 (2019), south part", None, 6, "retail",
     "On the site of the exhibition hall demolished in 2014; identified by position.", PHASE_1_SOURCE),
    ("way/479407952", "China World East Building 国贸东楼 (2019), north part", None, 6, "retail", "Identified by position.", PHASE_1_SOURCE),
    ("way/33459557", "China World Apartments South Lodge 国贸公寓", 100.0, 30, "residential",
     "The map said 20 levels / 64 m. 30 storeys published by the owner; no official height (SkyscraperPage: 106 m, unconfirmed), 3.3 m per storey taken.", PHASE_1_SOURCE),
    ("way/233523277", "China World Apartments North Lodge 国贸公寓", 100.0, 30, "residential", "As the South Lodge.", PHASE_1_SOURCE),
    ("way/233523270", "China World Office 1 国贸写字楼1座", 155.0, 38, "office", "CTBUH 155 m / 38; the owner says 156 m / 39. Outline confirmed on the aerial photo.", PHASE_1_SOURCE),
    ("way/33459526", "China World Office 2 国贸写字楼2座", 155.0, 38, "office", "Twin of Tower 1; outline confirmed on the aerial photo.", PHASE_1_SOURCE),
    ("way/338084354", "Fortune Heights 御金台 (Fortune Plaza phase 2)", 199.0, 60, "residential",
     "CTBUH 199 m / 55 floors; the operator counts 60. Footprint identified by position (the tower west of Fortune Financial Center).", WEST_SOURCE),
    ("way/117559456", "Central Park 新城国际, north-west ring", None, 32, "residential", CENTRAL_PARK_NOTE, WEST_SOURCE),
    ("way/117561198", "Central Park 新城国际, north-west ring, inner block", None, 32, "residential", CENTRAL_PARK_NOTE, WEST_SOURCE),
    ("way/156297766", "Central Park 新城国际, south-west ring", None, 32, "residential", CENTRAL_PARK_NOTE, WEST_SOURCE),
    ("way/117559458", "Central Park 新城国际, north-east ring", None, 32, "residential", CENTRAL_PARK_NOTE, WEST_SOURCE),
    ("way/117561222", "Central Park 新城国际, north-east ring, inner block", None, 32, "residential", CENTRAL_PARK_NOTE, WEST_SOURCE),
    ("way/117559459", "Central Park 新城国际, east block", None, 32, "residential", CENTRAL_PARK_NOTE, WEST_SOURCE),
    ("way/117559455", "Central Park 新城国际, south-east block", None, 32, "residential", CENTRAL_PARK_NOTE, WEST_SOURCE),
    ("way/156061543", "Chaowai SOHO 朝外SOHO", None, 12, "office",
     "One outline for the whole complex: blocks B, C and D have 12 storeys, only block A has 29. 12 taken.", WEST_SOURCE),
] + [
    (osm_id, "Gemdale International Garden 金地国际花园, apartment slab", None, 30, "residential",
     "Five slabs of 24, 30 and 34 storeys; which slab has which is not published, 30 taken for all.", EAST_SOURCE)
    for osm_id in ("way/128504874", "way/297809756", "way/297809758", "way/297809760", "way/455557605")
] + [
    (osm_id, "Wanda Plaza CBD 万达广场, north zone", None, 27, "residential",
     "Weak source: one listing gives floor labels up to 30 (about 27 real storeys); no official figure found.", EAST_SOURCE)
    for osm_id in (
        "way/297809771", "way/297809773", "way/297809775", "way/297809777", "way/764431900", "way/764431901", "way/764431902",
        "supplement/aada193a-b88d-42dd-a46a-", "supplement/68dcc92d-845f-45cb-bdb1-", "supplement/44a21670-833f-4223-baa4-",
    )
]

# name, outline in metres east / north of the Guomao interchange, smallest and largest footprint in square metres,
# height in metres (None: estimate from storeys), storeys, use, note, source
MANUAL_AREAS = []


def use_of(name):
    lowered_name = (name or "").lower()
    for use, keywords in USE_KEYWORDS:
        if any(keyword in lowered_name for keyword in keywords):
            return use
    return "office"


def height_and_status(published_height_meters, storeys, use):
    if published_height_meters:
        return float(published_height_meters), "height published"
    storey_height = STOREY_HEIGHT_BY_USE_METERS[use]
    return round(storeys * storey_height, 1), f"storeys published, height estimated ({storey_height} m per storey, {use})"


def main():
    entries_by_id = {}
    for file_name in RESEARCH_FILE_NAMES:
        research_file = RESEARCH_DIRECTORY / file_name
        if not research_file.exists():
            print(f"{file_name} not there yet, skipped")
            continue
        for building in project_paths.load_json(research_file)["buildings"]:
            storeys = building.get("storeys_above_ground")
            if not building.get("osm_id") or not (building.get("height_meters") or isinstance(storeys, (int, float))):
                continue
            name = " ".join(part for part in (building.get("name_english"), building.get("name_chinese")) if part)
            height_meters, status = height_and_status(building.get("height_meters"), storeys, use_of(name))
            entries_by_id[building["osm_id"]] = {
                "osm_id": building["osm_id"], "name": name, "height_meters": height_meters,
                "level_count": int(storeys) if isinstance(storeys, (int, float)) else None,
                "status": status, "note": building.get("note", ""), "sources": building.get("sources", []),
            }
    for osm_id, name, published_height_meters, storeys, use, note, source in MANUAL_BUILDINGS:
        height_meters, status = height_and_status(published_height_meters, storeys, use)
        if published_height_meters and "no official height" in note:
            status = "storeys published, height estimated"
        entries_by_id[osm_id] = {
            "osm_id": osm_id, "name": name, "height_meters": height_meters, "level_count": storeys,
            "status": status, "note": note, "sources": [source],
        }
    areas = []
    for name, outline, smallest_footprint, largest_footprint, published_height_meters, storeys, use, note, source in MANUAL_AREAS:
        height_meters, status = height_and_status(published_height_meters, storeys, use)
        areas.append({
            "name": name, "outline": outline, "minimum_footprint_square_meters": smallest_footprint,
            "maximum_footprint_square_meters": largest_footprint, "height_meters": height_meters, "level_count": storeys,
            "status": status, "note": note, "sources": [source],
        })
    project_paths.save_json(OUTPUT_FILE, {
        "site_key": SITE_KEY,
        "note": "Building heights checked against published sources. They replace the heights of the map data when "
                "00_context/build_site_layers.py runs. 'status' says what is published and what is estimated. An area gives one "
                "height to every footprint of a size range inside an outline. Written by 01_survey/build_verified_heights.py.",
        "buildings": sorted(entries_by_id.values(), key=lambda entry: -entry["height_meters"]),
        "areas": areas,
    }, indent=1)
    published_count = sum(1 for entry in entries_by_id.values() if entry["status"] == "height published")
    print(f"{len(entries_by_id)} buildings ({published_count} with a published height), {len(areas)} areas -> {OUTPUT_FILE.name}")


if __name__ == "__main__":
    main()
