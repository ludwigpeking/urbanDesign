"""Download Overture Maps building footprints for a site window.

OpenStreetMap has mapped only part of the buildings around Beijing South.
Overture Maps merges OpenStreetMap with machine-detected footprints (Microsoft,
Google and others), which fills most of the gaps. The result is saved as
data/overture/<site_key>_buildings.json and merged by build_site_layers.py:
OpenStreetMap footprints win, Overture adds the buildings that are missing.

Usage:  python 00_context/download_overture_buildings.py [site_key ...]   (default: beijing_south)
"""

import json
import math
import pathlib
import sys

import shapely
import shapely.wkb

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))

from station_toolkit import project_paths  # noqa: E402

METERS_PER_DEGREE_LATITUDE = 111_320.0
OVERTURE_DIRECTORY = project_paths.DATA_DIRECTORY / "overture"


def download_site_buildings(site_key, site):
    from overturemaps import core

    half_size_meters = site["window_half_size_meters"]
    latitude_half_span = half_size_meters / METERS_PER_DEGREE_LATITUDE
    longitude_half_span = half_size_meters / (
        METERS_PER_DEGREE_LATITUDE * math.cos(math.radians(site["center_latitude"]))
    )
    bounding_box = (
        site["center_longitude"] - longitude_half_span, site["center_latitude"] - latitude_half_span,
        site["center_longitude"] + longitude_half_span, site["center_latitude"] + latitude_half_span,
    )
    print(f"[{site_key}] reading Overture buildings for {bounding_box}", flush=True)
    reader = core.record_batch_reader("building", bounding_box)
    buildings = []
    for record_batch in reader:
        for row in record_batch.to_pylist():
            geometry = shapely.wkb.loads(row["geometry"])
            source_datasets = sorted({source.get("dataset") for source in (row.get("sources") or []) if source.get("dataset")})
            buildings.append({
                "overture_id": row["id"],
                "source_datasets": source_datasets,
                "height_meters": row.get("height"),
                "floor_count": row.get("num_floors"),
                "building_class": row.get("class") or row.get("subtype"),
                "name": ((row.get("names") or {}).get("primary")),
                "geometry": shapely.geometry.mapping(geometry),
            })
    OVERTURE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    output_file = OVERTURE_DIRECTORY / f"{site_key}_buildings.json"
    output_file.write_text(json.dumps({"site_key": site_key, "buildings": buildings}), encoding="utf-8")
    dataset_counts = {}
    for building in buildings:
        dataset_name = "+".join(building["source_datasets"]) or "unknown"
        dataset_counts[dataset_name] = dataset_counts.get(dataset_name, 0) + 1
    print(f"[{site_key}] {len(buildings)} buildings saved; by source: {dataset_counts}", flush=True)


def main():
    site_config = project_paths.load_site_config()
    for site_key in sys.argv[1:] or ["beijing_south"]:
        download_site_buildings(site_key, site_config["sites"][site_key])


if __name__ == "__main__":
    main()
