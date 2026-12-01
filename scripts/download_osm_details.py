"""Download detailed OpenStreetMap data for Beijing within the 5th Ring Road.

Second-pass download complementing download_osm_data.py: building footprints,
minor roads and paths, land-use polygons, campuses, rail/subway stations and
administrative boundaries. Buildings are heavy, so the area is fetched as a
4 x 4 grid of tiles.
"""

import json
import pathlib
import sys
import time

import requests

OUTPUT_DIRECTORY = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path("osm_raw_details")

BOUNDING_BOX_WEST = 116.185
BOUNDING_BOX_SOUTH = 39.745
BOUNDING_BOX_EAST = 116.560
BOUNDING_BOX_NORTH = 40.035

GRID_TILE_COUNT_PER_AXIS = 4

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

REQUEST_HEADERS = {
    "User-Agent": "BeijingStudioBasemap/1.0 (urban design coursework; ql2811@nyu.edu)"
}

LANDUSE_CLASSES = (
    "residential|commercial|retail|industrial|railway|grass|forest|meadow"
    "|cemetery|farmland|recreation_ground|village_green|construction|brownfield"
)
LEISURE_CLASSES = "garden|pitch|playground|sports_centre|stadium|golf_course"
NATURAL_CLASSES = "wood|scrub|grassland|wetland"
CAMPUS_CLASSES = "school|university|college|kindergarten|hospital"
PATH_CLASSES = "service|footway|path|cycleway|steps|track"


def build_tile_query(south, west, north, east):
    bounding_box = f"{south},{west},{north},{east}"
    return f"""
[out:json][timeout:300][maxsize:536870912];
(
  way["building"]({bounding_box});
  relation["building"]({bounding_box});
  way["highway"~"^({PATH_CLASSES})$"]({bounding_box});
  way["landuse"~"^({LANDUSE_CLASSES})$"]({bounding_box});
  way["leisure"~"^({LEISURE_CLASSES})$"]({bounding_box});
  way["natural"~"^({NATURAL_CLASSES})$"]({bounding_box});
  way["amenity"~"^({CAMPUS_CLASSES})$"]({bounding_box});
  node["railway"="station"]({bounding_box});
  node["station"="subway"]({bounding_box});
);
out geom;
"""


def build_boundary_query():
    bounding_box = (
        f"{BOUNDING_BOX_SOUTH},{BOUNDING_BOX_WEST},{BOUNDING_BOX_NORTH},{BOUNDING_BOX_EAST}"
    )
    return f"""
[out:json][timeout:300][maxsize:536870912];
(
  relation["boundary"="administrative"]["admin_level"~"^(5|6)$"]({bounding_box});
);
out geom;
"""


def fetch_with_retries(request_name, query):
    for attempt_number in range(1, 9):
        endpoint = OVERPASS_ENDPOINTS[(attempt_number - 1) % len(OVERPASS_ENDPOINTS)]
        try:
            print(f"[{request_name}] attempt {attempt_number} via {endpoint}", flush=True)
            response = requests.post(
                endpoint, data={"data": query}, headers=REQUEST_HEADERS, timeout=420
            )
            if response.status_code == 200:
                payload = response.json()
                element_count = len(payload.get("elements", []))
                print(f"[{request_name}] OK: {element_count} elements", flush=True)
                return payload
            print(f"[{request_name}] HTTP {response.status_code}, retrying", flush=True)
        except Exception as fetch_error:
            print(f"[{request_name}] error: {fetch_error}", flush=True)
        time.sleep(15 * attempt_number)
    raise RuntimeError(f"request {request_name} failed after all retries")


def main():
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    longitude_step = (BOUNDING_BOX_EAST - BOUNDING_BOX_WEST) / GRID_TILE_COUNT_PER_AXIS
    latitude_step = (BOUNDING_BOX_NORTH - BOUNDING_BOX_SOUTH) / GRID_TILE_COUNT_PER_AXIS

    for row_index in range(GRID_TILE_COUNT_PER_AXIS):
        for column_index in range(GRID_TILE_COUNT_PER_AXIS):
            tile_name = f"tile_r{row_index}_c{column_index}"
            output_file = OUTPUT_DIRECTORY / f"osm_details_{tile_name}.json"
            if output_file.exists() and output_file.stat().st_size > 1000:
                print(f"[{tile_name}] already downloaded, skipping", flush=True)
                continue
            tile_south = BOUNDING_BOX_SOUTH + row_index * latitude_step
            tile_north = tile_south + latitude_step
            tile_west = BOUNDING_BOX_WEST + column_index * longitude_step
            tile_east = tile_west + longitude_step
            payload = fetch_with_retries(
                tile_name, build_tile_query(tile_south, tile_west, tile_north, tile_east)
            )
            output_file.write_text(json.dumps(payload), encoding="utf-8")
            print(f"[{tile_name}] saved {output_file.stat().st_size / 1e6:.1f} MB", flush=True)
            time.sleep(8)

    boundary_file = OUTPUT_DIRECTORY / "osm_details_boundaries.json"
    if not (boundary_file.exists() and boundary_file.stat().st_size > 1000):
        payload = fetch_with_retries("boundaries", build_boundary_query())
        boundary_file.write_text(json.dumps(payload), encoding="utf-8")
        print(f"[boundaries] saved {boundary_file.stat().st_size / 1e6:.1f} MB", flush=True)

    print("ALL DETAIL TILES DONE", flush=True)


if __name__ == "__main__":
    main()
