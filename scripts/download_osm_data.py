"""Download OpenStreetMap vector data for Beijing within the 5th Ring Road.

Fetches roads, railways, waterways, water bodies and parks from the Overpass
API in four quadrants (to stay within server limits) and saves raw JSON files
for the DXF builder script.
"""

import json
import pathlib
import sys
import time

import requests

OUTPUT_DIRECTORY = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path("osm_raw")

BOUNDING_BOX_WEST = 116.185
BOUNDING_BOX_SOUTH = 39.745
BOUNDING_BOX_EAST = 116.560
BOUNDING_BOX_NORTH = 40.035

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

HIGHWAY_CLASSES = (
    "motorway|trunk|primary|secondary|tertiary|unclassified|residential"
    "|living_street|pedestrian|motorway_link|trunk_link|primary_link"
    "|secondary_link|tertiary_link"
)


def build_query(south, west, north, east):
    bounding_box = f"{south},{west},{north},{east}"
    return f"""
[out:json][timeout:300][maxsize:536870912];
(
  way["highway"~"^({HIGHWAY_CLASSES})$"]({bounding_box});
  way["railway"~"^(rail|subway|light_rail|tram)$"]({bounding_box});
  way["waterway"~"^(river|canal|stream)$"]({bounding_box});
  way["natural"="water"]({bounding_box});
  way["landuse"="reservoir"]({bounding_box});
  way["leisure"="park"]({bounding_box});
  relation["natural"="water"]({bounding_box});
);
out geom;
"""


def fetch_quadrant(quadrant_name, south, west, north, east):
    query = build_query(south, west, north, east)
    for attempt_number in range(1, 7):
        endpoint = OVERPASS_ENDPOINTS[(attempt_number - 1) % len(OVERPASS_ENDPOINTS)]
        try:
            print(f"[{quadrant_name}] attempt {attempt_number} via {endpoint}", flush=True)
            request_headers = {
                "User-Agent": "BeijingStudioBasemap/1.0 (urban design coursework; ql2811@nyu.edu)"
            }
            response = requests.post(
                endpoint, data={"data": query}, headers=request_headers, timeout=420
            )
            if response.status_code == 200:
                payload = response.json()
                element_count = len(payload.get("elements", []))
                print(f"[{quadrant_name}] OK: {element_count} elements", flush=True)
                return payload
            print(f"[{quadrant_name}] HTTP {response.status_code}, retrying", flush=True)
        except Exception as fetch_error:
            print(f"[{quadrant_name}] error: {fetch_error}", flush=True)
        time.sleep(20 * attempt_number)
    raise RuntimeError(f"quadrant {quadrant_name} failed after all retries")


def main():
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    middle_longitude = (BOUNDING_BOX_WEST + BOUNDING_BOX_EAST) / 2
    middle_latitude = (BOUNDING_BOX_SOUTH + BOUNDING_BOX_NORTH) / 2

    quadrants = {
        "southwest": (BOUNDING_BOX_SOUTH, BOUNDING_BOX_WEST, middle_latitude, middle_longitude),
        "southeast": (BOUNDING_BOX_SOUTH, middle_longitude, middle_latitude, BOUNDING_BOX_EAST),
        "northwest": (middle_latitude, BOUNDING_BOX_WEST, BOUNDING_BOX_NORTH, middle_longitude),
        "northeast": (middle_latitude, middle_longitude, BOUNDING_BOX_NORTH, BOUNDING_BOX_EAST),
    }

    for quadrant_name, (south, west, north, east) in quadrants.items():
        output_file = OUTPUT_DIRECTORY / f"osm_{quadrant_name}.json"
        if output_file.exists() and output_file.stat().st_size > 1000:
            print(f"[{quadrant_name}] already downloaded, skipping", flush=True)
            continue
        payload = fetch_quadrant(quadrant_name, south, west, north, east)
        output_file.write_text(json.dumps(payload), encoding="utf-8")
        print(f"[{quadrant_name}] saved {output_file.stat().st_size / 1e6:.1f} MB", flush=True)
        time.sleep(10)

    print("ALL QUADRANTS DONE", flush=True)


if __name__ == "__main__":
    main()
