"""Download official building footprints for the Japanese stations.

Source: Geospatial Information Authority of Japan (国土地理院) vector tiles
"experimental_bvmap", layer 'building'. They are complete where OpenStreetMap
has gaps (recent redevelopment sites around Tokyo Station, for example) but
carry no heights. Saved as data/overture/<site_key>_gsi_buildings.json in the
same record format as the Overture download, and merged by
build_site_layers.py only where no other footprint exists.

Usage:  python 00_context/download_gsi_buildings.py [site_key ...]
        (default: every site whose centre lies in Japan)
"""

import json
import math
import pathlib
import sys
import time

import mapbox_vector_tile
import requests
import shapely
import shapely.geometry
from shapely.ops import unary_union

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))

from station_toolkit import project_paths  # noqa: E402

TILE_URL_TEMPLATE = "https://cyberjapandata.gsi.go.jp/xyz/experimental_bvmap/{zoom}/{column}/{row}.pbf"
ZOOM_LEVEL = 16
BUILDING_LAYER_NAME = "building"
METERS_PER_DEGREE_LATITUDE = 111_320.0
OUTPUT_DIRECTORY = project_paths.DATA_DIRECTORY / "overture"
REQUEST_HEADERS = {"User-Agent": "station-scale-study/1.0"}


def longitude_to_tile_column(longitude):
    return int((longitude + 180.0) / 360.0 * (2 ** ZOOM_LEVEL))


def latitude_to_tile_row(latitude):
    latitude_radians = math.radians(latitude)
    return int((1.0 - math.asinh(math.tan(latitude_radians)) / math.pi) / 2.0 * (2 ** ZOOM_LEVEL))


def tile_position_to_geographic(tile_column, tile_row, fraction_x, fraction_y):
    tile_count = 2 ** ZOOM_LEVEL
    longitude = (tile_column + fraction_x) / tile_count * 360.0 - 180.0
    latitude = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * (tile_row + fraction_y) / tile_count))))
    return longitude, latitude


def is_in_japan(site):
    return 24.0 <= site["center_latitude"] <= 46.0 and 123.0 <= site["center_longitude"] <= 146.0


def download_site_buildings(site_key, site):
    half_size_meters = site["window_half_size_meters"]
    latitude_half_span = half_size_meters / METERS_PER_DEGREE_LATITUDE
    longitude_half_span = half_size_meters / (
        METERS_PER_DEGREE_LATITUDE * math.cos(math.radians(site["center_latitude"]))
    )
    first_column = longitude_to_tile_column(site["center_longitude"] - longitude_half_span)
    last_column = longitude_to_tile_column(site["center_longitude"] + longitude_half_span)
    first_row = latitude_to_tile_row(site["center_latitude"] + latitude_half_span)
    last_row = latitude_to_tile_row(site["center_latitude"] - latitude_half_span)

    footprints = []
    for tile_row in range(first_row, last_row + 1):
        for tile_column in range(first_column, last_column + 1):
            tile_url = TILE_URL_TEMPLATE.format(zoom=ZOOM_LEVEL, column=tile_column, row=tile_row)
            response = requests.get(tile_url, headers=REQUEST_HEADERS, timeout=40)
            if response.status_code != 200:
                print(f"[{site_key}] tile {tile_column}/{tile_row}: HTTP {response.status_code}", flush=True)
                continue
            decoded_tile = mapbox_vector_tile.decode(response.content, default_options={"y_coord_down": True})
            building_layer = decoded_tile.get(BUILDING_LAYER_NAME)
            if not building_layer:
                continue
            tile_extent = building_layer["extent"]

            def to_geographic(tile_x, tile_y, tile_z=None, tile_column=tile_column, tile_row=tile_row, tile_extent=tile_extent):
                return tile_position_to_geographic(tile_column, tile_row, tile_x / tile_extent, tile_y / tile_extent)

            for feature in building_layer["features"]:
                if feature["geometry"]["type"] not in ("Polygon", "MultiPolygon"):
                    continue
                tile_shape = shapely.geometry.shape(feature["geometry"])
                geographic_shape = shapely.ops.transform(to_geographic, tile_shape)
                if not geographic_shape.is_valid:
                    geographic_shape = shapely.make_valid(geographic_shape)
                footprints.append(geographic_shape)
            time.sleep(0.15)

    # Tiles overlap by a buffer, so the same building arrives from two tiles: dissolve, then split again.
    polygon_parts = [
        part for footprint in footprints for part in getattr(footprint, "geoms", [footprint])
        if part.geom_type == "Polygon" and not part.is_empty
    ]
    dissolved = unary_union(polygon_parts) if polygon_parts else None
    buildings = []
    if dissolved is not None:
        for part_index, part in enumerate(getattr(dissolved, "geoms", [dissolved])):
            if part.geom_type != "Polygon":
                continue
            buildings.append({
                "overture_id": f"gsi_{site_key}_{part_index:05d}",
                "source_datasets": ["GSI vector tile"],
                "height_meters": None,
                "floor_count": None,
                "building_class": "yes",
                "name": None,
                "geometry": shapely.geometry.mapping(part),
            })
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    output_file = OUTPUT_DIRECTORY / f"{site_key}_gsi_buildings.json"
    output_file.write_text(json.dumps({"site_key": site_key, "buildings": buildings}), encoding="utf-8")
    print(f"[{site_key}] {len(polygon_parts)} tile polygons -> {len(buildings)} footprints saved", flush=True)


def main():
    site_config = project_paths.load_site_config()
    requested_site_keys = sys.argv[1:] or [
        site_key for site_key, site in site_config["sites"].items() if is_in_japan(site)
    ]
    for site_key in requested_site_keys:
        download_site_buildings(site_key, site_config["sites"][site_key])


if __name__ == "__main__":
    main()
