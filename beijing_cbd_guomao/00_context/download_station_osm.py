"""Download OpenStreetMap data around the Beijing CBD and the comparison districts.

One Overpass request per site listed in site_config.json. Each request covers a
square window centred on the station (half size taken from the config) and
returns buildings, railway geometry, platforms, roads, land use and water with
full geometry. Raw answers are kept in data/osm_raw/<site_key>.json so that the
later steps can be re-run without touching the network.

Usage:  python 00_context/download_station_osm.py [site_key ...]
"""

import json
import math
import pathlib
import sys
import time

import requests

PROJECT_DIRECTORY = pathlib.Path(__file__).resolve().parent.parent
SITE_CONFIG_FILE = PROJECT_DIRECTORY / "site_config.json"
RAW_OUTPUT_DIRECTORY = PROJECT_DIRECTORY / "data" / "osm_raw"

# The main server answers fastest; the mirrors can hang for minutes, so they come last.
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# Overpass answers HTTP 406 without a custom User-Agent.
REQUEST_HEADERS = {"User-Agent": "DistrictScaleStudy/1.0 (urban design coursework)"}

METERS_PER_DEGREE_LATITUDE = 111_320.0


def bounding_box_around(center_latitude, center_longitude, half_size_meters):
    latitude_half_span = half_size_meters / METERS_PER_DEGREE_LATITUDE
    longitude_half_span = half_size_meters / (
        METERS_PER_DEGREE_LATITUDE * math.cos(math.radians(center_latitude))
    )
    return (
        center_latitude - latitude_half_span,
        center_longitude - longitude_half_span,
        center_latitude + latitude_half_span,
        center_longitude + longitude_half_span,
    )


def build_site_query(south, west, north, east):
    bounding_box = f"{south:.6f},{west:.6f},{north:.6f},{east:.6f}"
    return f"""
[out:json][timeout:240][maxsize:268435456];
(
  way["building"]({bounding_box});
  relation["building"]({bounding_box});
  way["building:part"]({bounding_box});
  way["railway"]({bounding_box});
  relation["railway"]({bounding_box});
  way["public_transport"="platform"]({bounding_box});
  relation["public_transport"="platform"]({bounding_box});
  way["highway"]({bounding_box});
  way["landuse"]({bounding_box});
  way["leisure"]({bounding_box});
  way["natural"="water"]({bounding_box});
  relation["natural"="water"]({bounding_box});
  way["waterway"]({bounding_box});
  way["amenity"~"^(parking|bus_station|taxi)$"]({bounding_box});
  node["railway"~"^(station|subway_entrance|halt)$"]({bounding_box});
  node["amenity"~"^(bus_station|taxi)$"]({bounding_box});
  node["highway"="bus_stop"]({bounding_box});
);
out geom;
"""


def fetch_with_retries(request_name, query):
    for attempt_number in range(1, 10):
        endpoint = OVERPASS_ENDPOINTS[(attempt_number - 1) % len(OVERPASS_ENDPOINTS)]
        try:
            print(f"[{request_name}] attempt {attempt_number} via {endpoint}", flush=True)
            response = requests.post(
                endpoint, data={"data": query}, headers=REQUEST_HEADERS, timeout=300
            )
            if response.status_code == 200:
                payload = response.json()
                print(f"[{request_name}] OK: {len(payload.get('elements', []))} elements", flush=True)
                return payload
            print(f"[{request_name}] HTTP {response.status_code}, retrying", flush=True)
        except Exception as fetch_error:
            print(f"[{request_name}] error: {fetch_error}", flush=True)
        time.sleep(10 * attempt_number)
    raise RuntimeError(f"request {request_name} failed after all retries")


def main():
    site_config = json.loads(SITE_CONFIG_FILE.read_text(encoding="utf-8"))
    requested_site_keys = sys.argv[1:] or list(site_config["sites"].keys())
    RAW_OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)

    for site_key in requested_site_keys:
        site = site_config["sites"][site_key]
        output_file = RAW_OUTPUT_DIRECTORY / f"{site_key}.json"
        if output_file.exists() and output_file.stat().st_size > 1000:
            print(f"[{site_key}] already downloaded, skipping", flush=True)
            continue
        south, west, north, east = bounding_box_around(
            site["center_latitude"], site["center_longitude"], site["window_half_size_meters"]
        )
        payload = fetch_with_retries(site_key, build_site_query(south, west, north, east))
        output_file.write_text(json.dumps(payload), encoding="utf-8")
        print(f"[{site_key}] saved {output_file.stat().st_size / 1e6:.2f} MB", flush=True)
        time.sleep(5)

    print("ALL SITES DONE", flush=True)


if __name__ == "__main__":
    main()
