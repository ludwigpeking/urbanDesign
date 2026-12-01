"""Fetch a north-up aerial photo for each site, in the site's local metre frame.

Esri World Imagery tiles (zoom 18) are stitched in Web Mercator, then warped to
the site's UTM zone so that one pixel is exactly OUTPUT_PIXEL_SIZE_METERS on the
ground. The picture is centred on the station centre from site_config.json, so
it can be used directly as sketch-board background and as USD ground texture.

Outputs per site:
  data/aerial/<site_key>.jpg
  data/aerial/<site_key>.json   (extent in local metres, pixel size)

Imagery source: Esri, Maxar, Earthstar Geographics, and the GIS User Community.

Usage:  python 00_context/fetch_site_aerial.py [site_key ...]
"""

import concurrent.futures
import io
import json
import math
import pathlib
import sys
import time

import numpy
import pyproj
import requests
from PIL import Image
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.warp import reproject

PROJECT_DIRECTORY = pathlib.Path(__file__).resolve().parent.parent
SITE_CONFIG_FILE = PROJECT_DIRECTORY / "site_config.json"
AERIAL_OUTPUT_DIRECTORY = PROJECT_DIRECTORY / "data" / "aerial"

ZOOM_LEVEL = 18
TILE_SIZE_PIXELS = 256
DOWNLOAD_THREADS = 8
EARTH_RADIUS_METERS = 6378137.0
OUTPUT_PIXEL_SIZE_METERS = 0.5
JPEG_QUALITY = 86

TILE_URL_TEMPLATE = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery"
    "/MapServer/tile/{zoom}/{row}/{column}"
)


def mercator_x_to_tile_column(mercator_x):
    world_size_meters = 2 * math.pi * EARTH_RADIUS_METERS
    return int((mercator_x + world_size_meters / 2) / world_size_meters * (2 ** ZOOM_LEVEL))


def mercator_y_to_tile_row(mercator_y):
    world_size_meters = 2 * math.pi * EARTH_RADIUS_METERS
    return int((world_size_meters / 2 - mercator_y) / world_size_meters * (2 ** ZOOM_LEVEL))


def tile_column_to_mercator_x(tile_column):
    world_size_meters = 2 * math.pi * EARTH_RADIUS_METERS
    return tile_column / (2 ** ZOOM_LEVEL) * world_size_meters - world_size_meters / 2


def tile_row_to_mercator_y(tile_row):
    world_size_meters = 2 * math.pi * EARTH_RADIUS_METERS
    return world_size_meters / 2 - tile_row / (2 ** ZOOM_LEVEL) * world_size_meters


def download_single_tile(session, tile_row, tile_column):
    tile_url = TILE_URL_TEMPLATE.format(zoom=ZOOM_LEVEL, row=tile_row, column=tile_column)
    for attempt_number in range(4):
        try:
            response = session.get(tile_url, timeout=30)
            if response.status_code == 200:
                return numpy.asarray(Image.open(io.BytesIO(response.content)).convert("RGB"))
        except Exception:
            pass
        time.sleep(1.5 * (attempt_number + 1))
    return None


def fetch_site_aerial(site_key, site):
    utm_crs = f"EPSG:{site['utm_epsg_code']}"
    geographic_to_utm = pyproj.Transformer.from_crs("EPSG:4326", utm_crs, always_xy=True)
    utm_to_mercator = pyproj.Transformer.from_crs(utm_crs, "EPSG:3857", always_xy=True)

    origin_easting, origin_northing = geographic_to_utm.transform(
        site["center_longitude"], site["center_latitude"]
    )
    half_size_meters = site["window_half_size_meters"]
    utm_west = origin_easting - half_size_meters
    utm_east = origin_easting + half_size_meters
    utm_south = origin_northing - half_size_meters
    utm_north = origin_northing + half_size_meters

    corner_mercator_x, corner_mercator_y = utm_to_mercator.transform(
        [utm_west, utm_east, utm_west, utm_east], [utm_south, utm_south, utm_north, utm_north]
    )
    first_tile_column = mercator_x_to_tile_column(min(corner_mercator_x))
    last_tile_column = mercator_x_to_tile_column(max(corner_mercator_x))
    first_tile_row = mercator_y_to_tile_row(max(corner_mercator_y))
    last_tile_row = mercator_y_to_tile_row(min(corner_mercator_y))
    tile_column_count = last_tile_column - first_tile_column + 1
    tile_row_count = last_tile_row - first_tile_row + 1
    print(f"[{site_key}] {tile_column_count} x {tile_row_count} tiles", flush=True)

    mosaic_pixels = numpy.zeros(
        (tile_row_count * TILE_SIZE_PIXELS, tile_column_count * TILE_SIZE_PIXELS, 3), dtype=numpy.uint8
    )
    session = requests.Session()
    session.headers["User-Agent"] = "station-scale-study/1.0"
    tile_addresses = [
        (tile_row, tile_column)
        for tile_row in range(first_tile_row, last_tile_row + 1)
        for tile_column in range(first_tile_column, last_tile_column + 1)
    ]

    def fetch_tile(tile_address):
        return tile_address, download_single_tile(session, tile_address[0], tile_address[1])

    missing_tile_count = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=DOWNLOAD_THREADS) as thread_pool:
        for (tile_row, tile_column), tile_pixels in thread_pool.map(fetch_tile, tile_addresses):
            if tile_pixels is None:
                missing_tile_count += 1
                continue
            pixel_top = (tile_row - first_tile_row) * TILE_SIZE_PIXELS
            pixel_left = (tile_column - first_tile_column) * TILE_SIZE_PIXELS
            mosaic_pixels[
                pixel_top:pixel_top + TILE_SIZE_PIXELS, pixel_left:pixel_left + TILE_SIZE_PIXELS, :
            ] = tile_pixels

    mosaic_transform = from_bounds(
        tile_column_to_mercator_x(first_tile_column),
        tile_row_to_mercator_y(last_tile_row + 1),
        tile_column_to_mercator_x(last_tile_column + 1),
        tile_row_to_mercator_y(first_tile_row),
        mosaic_pixels.shape[1],
        mosaic_pixels.shape[0],
    )

    output_size_pixels = int(round(2 * half_size_meters / OUTPUT_PIXEL_SIZE_METERS))
    output_transform = from_bounds(
        utm_west, utm_south, utm_east, utm_north, output_size_pixels, output_size_pixels
    )
    output_pixels = numpy.zeros((3, output_size_pixels, output_size_pixels), dtype=numpy.uint8)
    reproject(
        source=mosaic_pixels.transpose(2, 0, 1),
        destination=output_pixels,
        src_transform=mosaic_transform,
        src_crs="EPSG:3857",
        dst_transform=output_transform,
        dst_crs=utm_crs,
        resampling=Resampling.bilinear,
    )

    AERIAL_OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    jpeg_path = AERIAL_OUTPUT_DIRECTORY / f"{site_key}.jpg"
    Image.fromarray(output_pixels.transpose(1, 2, 0)).save(jpeg_path, quality=JPEG_QUALITY)
    metadata = {
        "site_key": site_key,
        "utm_epsg_code": site["utm_epsg_code"],
        "origin_easting": round(origin_easting, 3),
        "origin_northing": round(origin_northing, 3),
        "extent_local_meters": {
            "west": -half_size_meters,
            "east": half_size_meters,
            "south": -half_size_meters,
            "north": half_size_meters,
        },
        "pixel_size_meters": OUTPUT_PIXEL_SIZE_METERS,
        "image_size_pixels": output_size_pixels,
        "missing_tile_count": missing_tile_count,
        "imagery_credit": "Esri, Maxar, Earthstar Geographics, and the GIS User Community",
    }
    (AERIAL_OUTPUT_DIRECTORY / f"{site_key}.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(
        f"[{site_key}] wrote {jpeg_path.name} {output_size_pixels} px,"
        f" {jpeg_path.stat().st_size / 1e6:.1f} MB, missing tiles {missing_tile_count}",
        flush=True,
    )


def main():
    site_config = json.loads(SITE_CONFIG_FILE.read_text(encoding="utf-8"))
    requested_site_keys = sys.argv[1:] or list(site_config["sites"].keys())
    for site_key in requested_site_keys:
        if (AERIAL_OUTPUT_DIRECTORY / f"{site_key}.jpg").exists():
            print(f"[{site_key}] aerial already present, skipping", flush=True)
            continue
        fetch_site_aerial(site_key, site_config["sites"][site_key])
    print("ALL AERIALS DONE", flush=True)


if __name__ == "__main__":
    main()
