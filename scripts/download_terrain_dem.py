"""Download terrain elevation for the Beijing 5th Ring map as a UTM heightfield.

Fetches Terrarium-encoded elevation tiles (AWS Open Data, Mapzen/SRTM based,
~30 m ground resolution at this latitude), samples them bilinearly onto a
regular UTM Zone 50N grid covering the aerial imagery extent, and writes:

  - <output_prefix>.npy   float32 heightfield, row 0 = southern grid row
  - <output_prefix>.json  grid metadata in the map's local coordinate frame
                          (origin E 446351 N 4415737, same as the GLB)

Usage: download_terrain_dem.py <output_prefix>
"""

import io
import json
import pathlib
import sys
import time

import numpy
import requests
from PIL import Image
from pyproj import Transformer

OUTPUT_PREFIX = pathlib.Path(sys.argv[1])

WGS84_TO_UTM50N = Transformer.from_crs("EPSG:4326", "EPSG:32650", always_xy=True)
UTM50N_TO_WGS84 = Transformer.from_crs("EPSG:32650", "EPSG:4326", always_xy=True)

LOCAL_ORIGIN_EASTING, LOCAL_ORIGIN_NORTHING = (
    round(coordinate)
    for coordinate in WGS84_TO_UTM50N.transform(
        (116.185 + 116.560) / 2.0, (39.745 + 40.035) / 2.0
    )
)

# Outer pixel edges of the full-res aerial (from its .jgw world file),
# expressed in the local frame.
AERIAL_WEST_LOCAL = 430014.311 - LOCAL_ORIGIN_EASTING
AERIAL_EAST_LOCAL = 462648.794 - LOCAL_ORIGIN_EASTING
AERIAL_SOUTH_LOCAL = 4399335.618 - LOCAL_ORIGIN_NORTHING
AERIAL_NORTH_LOCAL = 4432075.382 - LOCAL_ORIGIN_NORTHING

GRID_SPACING_METERS = 30.0
TILE_ZOOM_LEVEL = 12
TILE_SIZE_PIXELS = 256
TERRARIUM_URL_TEMPLATE = (
    "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{zoom}/{x}/{y}.png"
)


def mercator_pixel_coordinates(longitudes, latitudes, zoom):
    world_size_pixels = TILE_SIZE_PIXELS * (2 ** zoom)
    pixel_x = (longitudes + 180.0) / 360.0 * world_size_pixels
    latitude_radians = numpy.radians(latitudes)
    pixel_y = (
        (1.0 - numpy.log(numpy.tan(latitude_radians) + 1.0 / numpy.cos(latitude_radians)) / numpy.pi)
        / 2.0
        * world_size_pixels
    )
    return pixel_x, pixel_y


def download_terrarium_mosaic(tile_x_range, tile_y_range):
    mosaic_width = (tile_x_range[1] - tile_x_range[0] + 1) * TILE_SIZE_PIXELS
    mosaic_height = (tile_y_range[1] - tile_y_range[0] + 1) * TILE_SIZE_PIXELS
    mosaic_elevation = numpy.zeros((mosaic_height, mosaic_width), dtype=numpy.float32)
    for tile_y in range(tile_y_range[0], tile_y_range[1] + 1):
        for tile_x in range(tile_x_range[0], tile_x_range[1] + 1):
            tile_url = TERRARIUM_URL_TEMPLATE.format(zoom=TILE_ZOOM_LEVEL, x=tile_x, y=tile_y)
            for attempt_number in range(1, 6):
                try:
                    response = requests.get(tile_url, timeout=60)
                    response.raise_for_status()
                    break
                except Exception as fetch_error:
                    print(f"tile {tile_x}/{tile_y} attempt {attempt_number}: {fetch_error}", flush=True)
                    time.sleep(3 * attempt_number)
            else:
                raise RuntimeError(f"could not download {tile_url}")
            tile_rgb = numpy.asarray(
                Image.open(io.BytesIO(response.content)).convert("RGB"), dtype=numpy.float32
            )
            tile_elevation = (
                tile_rgb[:, :, 0] * 256.0 + tile_rgb[:, :, 1] + tile_rgb[:, :, 2] / 256.0
            ) - 32768.0
            row_offset = (tile_y - tile_y_range[0]) * TILE_SIZE_PIXELS
            column_offset = (tile_x - tile_x_range[0]) * TILE_SIZE_PIXELS
            mosaic_elevation[
                row_offset:row_offset + TILE_SIZE_PIXELS,
                column_offset:column_offset + TILE_SIZE_PIXELS,
            ] = tile_elevation
            print(f"tile {tile_x}/{tile_y} ok", flush=True)
    return mosaic_elevation


def bilinear_sample(grid, sample_x, sample_y):
    """Bilinear sampling of grid[row, column] at fractional (x=column, y=row)."""
    column_low = numpy.clip(numpy.floor(sample_x).astype(int), 0, grid.shape[1] - 2)
    row_low = numpy.clip(numpy.floor(sample_y).astype(int), 0, grid.shape[0] - 2)
    fraction_x = numpy.clip(sample_x - column_low, 0.0, 1.0)
    fraction_y = numpy.clip(sample_y - row_low, 0.0, 1.0)
    top_left = grid[row_low, column_low]
    top_right = grid[row_low, column_low + 1]
    bottom_left = grid[row_low + 1, column_low]
    bottom_right = grid[row_low + 1, column_low + 1]
    return (
        top_left * (1 - fraction_x) * (1 - fraction_y)
        + top_right * fraction_x * (1 - fraction_y)
        + bottom_left * (1 - fraction_x) * fraction_y
        + bottom_right * fraction_x * fraction_y
    )


def main():
    print(f"local origin: E {LOCAL_ORIGIN_EASTING} N {LOCAL_ORIGIN_NORTHING}", flush=True)
    column_count = int((AERIAL_EAST_LOCAL - AERIAL_WEST_LOCAL) / GRID_SPACING_METERS) + 2
    row_count = int((AERIAL_NORTH_LOCAL - AERIAL_SOUTH_LOCAL) / GRID_SPACING_METERS) + 2
    print(f"grid: {column_count} x {row_count} at {GRID_SPACING_METERS} m", flush=True)

    grid_east_local = AERIAL_WEST_LOCAL + numpy.arange(column_count) * GRID_SPACING_METERS
    grid_north_local = AERIAL_SOUTH_LOCAL + numpy.arange(row_count) * GRID_SPACING_METERS
    mesh_east_local, mesh_north_local = numpy.meshgrid(grid_east_local, grid_north_local)

    longitudes, latitudes = UTM50N_TO_WGS84.transform(
        (mesh_east_local + LOCAL_ORIGIN_EASTING).ravel(),
        (mesh_north_local + LOCAL_ORIGIN_NORTHING).ravel(),
    )
    longitudes = numpy.asarray(longitudes)
    latitudes = numpy.asarray(latitudes)

    pixel_x, pixel_y = mercator_pixel_coordinates(longitudes, latitudes, TILE_ZOOM_LEVEL)
    tile_x_range = (
        int(pixel_x.min() // TILE_SIZE_PIXELS),
        int(pixel_x.max() // TILE_SIZE_PIXELS),
    )
    tile_y_range = (
        int(pixel_y.min() // TILE_SIZE_PIXELS),
        int(pixel_y.max() // TILE_SIZE_PIXELS),
    )
    print(f"tiles x {tile_x_range} y {tile_y_range} at zoom {TILE_ZOOM_LEVEL}", flush=True)

    mosaic_elevation = download_terrarium_mosaic(tile_x_range, tile_y_range)
    mosaic_x = pixel_x - tile_x_range[0] * TILE_SIZE_PIXELS
    mosaic_y = pixel_y - tile_y_range[0] * TILE_SIZE_PIXELS
    heightfield = (
        bilinear_sample(mosaic_elevation, mosaic_x, mosaic_y)
        .reshape(row_count, column_count)
        .astype(numpy.float32)
    )
    print(
        f"elevation: min {heightfield.min():.1f} m, median {numpy.median(heightfield):.1f} m, "
        f"max {heightfield.max():.1f} m",
        flush=True,
    )

    numpy.save(OUTPUT_PREFIX.with_suffix(".npy"), heightfield)
    metadata = {
        "coordinate_note": (
            "local frame = UTM 50N meters minus origin; row 0 of the "
            "heightfield is the southern grid row"
        ),
        "local_origin_easting": LOCAL_ORIGIN_EASTING,
        "local_origin_northing": LOCAL_ORIGIN_NORTHING,
        "grid_west_local": AERIAL_WEST_LOCAL,
        "grid_south_local": AERIAL_SOUTH_LOCAL,
        "grid_spacing_meters": GRID_SPACING_METERS,
        "column_count": column_count,
        "row_count": row_count,
        "aerial_extent_local": {
            "west": AERIAL_WEST_LOCAL,
            "east": AERIAL_EAST_LOCAL,
            "south": AERIAL_SOUTH_LOCAL,
            "north": AERIAL_NORTH_LOCAL,
        },
        "elevation_source": "AWS elevation-tiles-prod terrarium z12 (Mapzen/SRTM)",
    }
    OUTPUT_PREFIX.with_suffix(".json").write_text(json.dumps(metadata, indent=2))
    print(f"DEM DONE: {OUTPUT_PREFIX}.npy / .json", flush=True)


if __name__ == "__main__":
    main()
