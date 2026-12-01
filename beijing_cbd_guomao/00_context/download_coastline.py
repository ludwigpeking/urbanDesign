"""Download the sea coastline (OpenStreetMap natural=coastline) around every site.

Sea is not a polygon in OpenStreetMap: it is whatever lies to the right of the
coastline ways. The scale comparison builds the sea surface from these lines.

Usage:  python 00_context/download_coastline.py [site_key ...]
Output: data/osm_raw/<site_key>_coastline.json (written also when a site has no coast)
"""
import json
import sys
import time

import download_station_osm

COASTLINE_WINDOW_MARGIN_METERS = 600.0


def build_coastline_query(south, west, north, east):
    return f'[out:json][timeout:120];way["natural"="coastline"]({south:.6f},{west:.6f},{north:.6f},{east:.6f});out geom;'


def main():
    site_config = json.loads(download_station_osm.SITE_CONFIG_FILE.read_text(encoding="utf-8"))
    for site_key in sys.argv[1:] or list(site_config["sites"].keys()):
        site = site_config["sites"][site_key]
        output_file = download_station_osm.RAW_OUTPUT_DIRECTORY / f"{site_key}_coastline.json"
        if output_file.exists():
            print(f"[{site_key}] already downloaded, skipping", flush=True)
            continue
        south, west, north, east = download_station_osm.bounding_box_around(
            site["center_latitude"], site["center_longitude"], site["window_half_size_meters"] + COASTLINE_WINDOW_MARGIN_METERS
        )
        payload = download_station_osm.fetch_with_retries(f"{site_key} coastline", build_coastline_query(south, west, north, east))
        output_file.write_text(json.dumps(payload), encoding="utf-8")
        time.sleep(3)


if __name__ == "__main__":
    main()
