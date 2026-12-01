"""Download and assemble high-resolution aerial imagery of Beijing (5th Ring).

Fetches Esri World Imagery tiles at zoom 17 (~0.9 m/pixel at this latitude),
stitches them into a Web Mercator GeoTIFF, reprojects to UTM Zone 50N
(EPSG:32650, meters) and exports:
  - beijing_5th_ring_aerial_utm50n.tif   (GeoTIFF, full resolution)
  - beijing_5th_ring_aerial_half_res.jpg (+ .jgw world file, half resolution)

Imagery source: Esri, Maxar, Earthstar Geographics, and the GIS User Community.
"""

import concurrent.futures
import io
import math
import pathlib
import sys
import time

import numpy
import rasterio
import requests
from PIL import Image
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window

Image.MAX_IMAGE_PIXELS = None

OUTPUT_DIRECTORY = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path("aerial")
SCRATCH_DIRECTORY = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else OUTPUT_DIRECTORY

BOUNDING_BOX_WEST = 116.185
BOUNDING_BOX_SOUTH = 39.745
BOUNDING_BOX_EAST = 116.560
BOUNDING_BOX_NORTH = 40.035

ZOOM_LEVEL = 17
TILE_SIZE_PIXELS = 256
DOWNLOAD_THREADS = 8
EARTH_RADIUS_METERS = 6378137.0

TILE_URL_TEMPLATE = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery"
    "/MapServer/tile/{zoom}/{row}/{column}"
)


def longitude_to_tile_column(longitude, zoom_level):
    return int((longitude + 180.0) / 360.0 * (2 ** zoom_level))


def latitude_to_tile_row(latitude, zoom_level):
    latitude_radians = math.radians(latitude)
    return int(
        (1.0 - math.asinh(math.tan(latitude_radians)) / math.pi) / 2.0 * (2 ** zoom_level)
    )


def tile_column_to_mercator_x(tile_column, zoom_level):
    return tile_column / (2 ** zoom_level) * 2 * math.pi * EARTH_RADIUS_METERS - math.pi * EARTH_RADIUS_METERS


def tile_row_to_mercator_y(tile_row, zoom_level):
    return math.pi * EARTH_RADIUS_METERS - tile_row / (2 ** zoom_level) * 2 * math.pi * EARTH_RADIUS_METERS


def download_single_tile(session, zoom_level, tile_row, tile_column):
    tile_url = TILE_URL_TEMPLATE.format(zoom=zoom_level, row=tile_row, column=tile_column)
    for attempt_number in range(4):
        try:
            response = session.get(tile_url, timeout=30)
            if response.status_code == 200:
                tile_image = Image.open(io.BytesIO(response.content)).convert("RGB")
                return numpy.asarray(tile_image)
        except Exception:
            pass
        time.sleep(1.5 * (attempt_number + 1))
    return None


def main():
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    SCRATCH_DIRECTORY.mkdir(parents=True, exist_ok=True)

    first_tile_column = longitude_to_tile_column(BOUNDING_BOX_WEST, ZOOM_LEVEL)
    last_tile_column = longitude_to_tile_column(BOUNDING_BOX_EAST, ZOOM_LEVEL)
    first_tile_row = latitude_to_tile_row(BOUNDING_BOX_NORTH, ZOOM_LEVEL)
    last_tile_row = latitude_to_tile_row(BOUNDING_BOX_SOUTH, ZOOM_LEVEL)

    tile_column_count = last_tile_column - first_tile_column + 1
    tile_row_count = last_tile_row - first_tile_row + 1
    mosaic_width_pixels = tile_column_count * TILE_SIZE_PIXELS
    mosaic_height_pixels = tile_row_count * TILE_SIZE_PIXELS
    total_tile_count = tile_column_count * tile_row_count
    print(
        f"zoom {ZOOM_LEVEL}: {tile_column_count} x {tile_row_count} tiles"
        f" = {total_tile_count} tiles, mosaic {mosaic_width_pixels} x {mosaic_height_pixels} px",
        flush=True,
    )

    mercator_west = tile_column_to_mercator_x(first_tile_column, ZOOM_LEVEL)
    mercator_east = tile_column_to_mercator_x(last_tile_column + 1, ZOOM_LEVEL)
    mercator_north = tile_row_to_mercator_y(first_tile_row, ZOOM_LEVEL)
    mercator_south = tile_row_to_mercator_y(last_tile_row + 1, ZOOM_LEVEL)

    mercator_mosaic_path = SCRATCH_DIRECTORY / "aerial_mosaic_web_mercator.tif"
    mercator_transform = from_bounds(
        mercator_west, mercator_south, mercator_east, mercator_north,
        mosaic_width_pixels, mosaic_height_pixels,
    )

    missing_tile_count = 0
    downloaded_tile_count = 0
    start_time = time.monotonic()

    with rasterio.open(
        mercator_mosaic_path, "w",
        driver="GTiff", width=mosaic_width_pixels, height=mosaic_height_pixels,
        count=3, dtype="uint8", crs="EPSG:3857", transform=mercator_transform,
        tiled=True, blockxsize=256, blockysize=256,
        compress="JPEG", photometric="YCBCR", BIGTIFF="IF_SAFER",
    ) as mercator_dataset:
        session = requests.Session()
        session.headers["User-Agent"] = "beijing-studio-basemap/1.0"

        for row_index in range(tile_row_count):
            tile_row = first_tile_row + row_index
            row_pixels = numpy.zeros((TILE_SIZE_PIXELS, mosaic_width_pixels, 3), dtype=numpy.uint8)

            def fetch_for_column(column_index):
                tile_column = first_tile_column + column_index
                return column_index, download_single_tile(session, ZOOM_LEVEL, tile_row, tile_column)

            with concurrent.futures.ThreadPoolExecutor(max_workers=DOWNLOAD_THREADS) as thread_pool:
                for column_index, tile_pixels in thread_pool.map(fetch_for_column, range(tile_column_count)):
                    pixel_offset = column_index * TILE_SIZE_PIXELS
                    if tile_pixels is None:
                        missing_tile_count += 1
                    else:
                        row_pixels[:, pixel_offset:pixel_offset + TILE_SIZE_PIXELS, :] = tile_pixels
                        downloaded_tile_count += 1

            mercator_dataset.write(
                row_pixels.transpose(2, 0, 1),
                window=Window(0, row_index * TILE_SIZE_PIXELS, mosaic_width_pixels, TILE_SIZE_PIXELS),
            )
            if row_index % 10 == 0 or row_index == tile_row_count - 1:
                elapsed_seconds = time.monotonic() - start_time
                print(
                    f"row {row_index + 1}/{tile_row_count}"
                    f" ({downloaded_tile_count} tiles, {missing_tile_count} missing,"
                    f" {elapsed_seconds:.0f}s elapsed)",
                    flush=True,
                )

    print(f"mosaic complete, missing tiles: {missing_tile_count}", flush=True)
    print("reprojecting to UTM Zone 50N (EPSG:32650)...", flush=True)

    utm_output_path = OUTPUT_DIRECTORY / "beijing_5th_ring_aerial_utm50n.tif"
    with rasterio.open(mercator_mosaic_path) as mercator_dataset:
        with WarpedVRT(
            mercator_dataset, crs="EPSG:32650", resampling=Resampling.bilinear,
        ) as warped_source:
            output_profile = warped_source.profile.copy()
            output_profile.update(
                driver="GTiff", tiled=True, blockxsize=256, blockysize=256,
                compress="JPEG", photometric="YCBCR", BIGTIFF="IF_SAFER",
            )
            with rasterio.open(utm_output_path, "w", **output_profile) as utm_dataset:
                block_size_pixels = 4096
                for block_top in range(0, warped_source.height, block_size_pixels):
                    block_height = min(block_size_pixels, warped_source.height - block_top)
                    for block_left in range(0, warped_source.width, block_size_pixels):
                        block_width = min(block_size_pixels, warped_source.width - block_left)
                        block_window = Window(block_left, block_top, block_width, block_height)
                        utm_dataset.write(warped_source.read(window=block_window), window=block_window)
                    print(f"warp row band at pixel {block_top}/{warped_source.height}", flush=True)
                utm_pixel_size = utm_dataset.transform.a
                utm_width = utm_dataset.width
                utm_height = utm_dataset.height
                utm_transform = utm_dataset.transform

    print(f"UTM GeoTIFF written: {utm_width} x {utm_height} px, {utm_pixel_size:.3f} m/px", flush=True)
    print("writing half-resolution JPEG preview...", flush=True)

    with rasterio.open(utm_output_path) as utm_dataset:
        half_width = utm_dataset.width // 2
        half_height = utm_dataset.height // 2
        half_resolution_pixels = utm_dataset.read(
            out_shape=(3, half_height, half_width), resampling=Resampling.average,
        )
    jpeg_path = OUTPUT_DIRECTORY / "beijing_5th_ring_aerial_half_res.jpg"
    Image.fromarray(half_resolution_pixels.transpose(1, 2, 0)).save(
        jpeg_path, quality=85, subsampling=1
    )

    half_pixel_size_x = utm_transform.a * 2
    half_pixel_size_y = utm_transform.e * 2
    world_file_path = jpeg_path.with_suffix(".jgw")
    world_file_path.write_text(
        f"{half_pixel_size_x:.6f}\n0.0\n0.0\n{half_pixel_size_y:.6f}\n"
        f"{utm_transform.c + half_pixel_size_x / 2:.6f}\n"
        f"{utm_transform.f + half_pixel_size_y / 2:.6f}\n",
        encoding="ascii",
    )

    mercator_mosaic_path.unlink(missing_ok=True)
    print("AERIAL DONE", flush=True)
    print(f"missing_tiles={missing_tile_count} of {total_tile_count}", flush=True)


if __name__ == "__main__":
    main()
