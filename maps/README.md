# Beijing 5th Ring Road — Base Maps

Coverage: central Beijing within (and slightly beyond) the 5th Ring Road.
Bounding box: 116.185°E – 116.560°E, 39.745°N – 40.035°N (≈ 32.3 km × 32.4 km).

**Coordinate system for all files: UTM Zone 50N (EPSG:32650), units = meters.**
The CAD drawings and the aerial imagery share the same coordinates, so the
aerial drops underneath the linework at correct position and true scale with
no manual alignment.

## CAD vector maps (DXF, 1 drawing unit = 1 meter)

| File | Contents |
|---|---|
| `beijing_5th_ring_map_detailed_utm50n.dxf` | Full map: ~175,000 entities on 21 layers (see below) |
| `beijing_5th_ring_map_basic_utm50n.dxf` | Lighter version: roads / rail / water / parks only (14.7 MB) |

Both include a 5 km scale bar, north arrow and title block on the
`ANNOTATION` layer. True scale is inherent: measure any distance in the
drawing and it is real-world meters.

Layers in the detailed map:

- `ROADS_HIGHWAY` (motorway/trunk incl. all ring roads), `ROADS_PRIMARY`,
  `ROADS_SECONDARY`, `ROADS_MINOR`, `ROADS_SERVICE`, `PATHS` (footways/cycleways)
- `RAILWAY`, `SUBWAY`, `STATIONS` (336 rail & metro stations, circle + name)
- `WATER_LINE` (rivers/canals), `WATER_BODY` (lakes/reservoirs)
- `BUILDINGS` (≈ 77,000 footprints)
- `PARKS`, `LEISURE_SPORT`, `LANDUSE_GREEN`, `LANDUSE_RESIDENTIAL`,
  `LANDUSE_COMMERCIAL`, `LANDUSE_INDUSTRIAL`, `CAMPUS` (schools/universities/hospitals)
- `BOUNDARY_ADMIN` (district boundaries, dashed, with names)
- `ANNOTATION` (scale bar, north arrow, title)

Note: building coverage reflects OpenStreetMap completeness in Beijing —
dense in central districts, thinner toward the 5th Ring.

## Aerial imagery (~0.9 m/pixel, 35,647 × 35,762 px)

| File | Use |
|---|---|
| `beijing_5th_ring_aerial_utm50n.tif` | GeoTIFF — QGIS/ArcGIS/Civil 3D; georeferencing embedded |
| `beijing_5th_ring_aerial_full_res.jpg` + `.jgw`/`.wld` | Full-res JPEG + world file — AutoCAD image attach, Photoshop |
| `beijing_5th_ring_aerial_half_res.jpg` + `.jgw` | Half-res (1.8 m/px) — lighter for layouts |
| `beijing_5th_ring_map_detailed_overlay_full_res.png` + `.pgw` | Detailed CAD map rendered as a transparent raster layer, pixel-aligned with `..._full_res.jpg` (same 35,647 × 35,762 px grid) — stack it directly on the aerial in Photoshop/Illustrator, no positioning needed. Text labels are hidden (rendered with `--hide-text`); linework, station circles and boundaries only |

To underlay in AutoCAD: `ATTACH` the JPEG; with the `.jgw` world file present
(same folder, same base name) it positions and scales itself in UTM meters
under the DXF. In QGIS just drag the GeoTIFF in.

## 3D building massing (GLB)

`beijing_5th_ring_buildings_utm50n.glb` — 76,231 extruded building volumes
(27.8 MB, 1.52M triangles) in two separately selectable groups (glTF nodes),
each with its own material:

| Group / node | Buildings | Heights |
|---|---|---|
| `buildings_tagged_height` (light gray) | 16,388 | real OSM data: `height` tag (1,081) or `building:levels` × 3 m; 1–528 m |
| `buildings_default_height_24m` (blue-gray) | 59,843 | no height data in OSM — generic 24 m |

In Blender/Rhino the two groups import as separate objects, so the assumed-
height fabric can be hidden, restyled or replaced independently. Building
bases follow the terrain (ground elevation sampled at each footprint
centroid), so Z values are meters above sea level — the city plain sits
around +45 m.

## Terrain & Blender scene

`beijing_5th_ring_terrain_utm50n.npy` + `.json` — 30 m elevation grid
(1089 × 1093, float32, meters above sea level; row 0 = south) covering the
aerial extent, in the same local frame as the GLB. Source: AWS
elevation-tiles-prod (Mapzen Terrarium, SRTM-based), zoom 12. Rebuild with
`../scripts/download_terrain_dem.py <output_prefix>`.

`beijing_5th_ring_aerial_blender_16k.jpg` — the full-res aerial resampled
to 16,384 px (~2 m/px) for the Blender terrain drape: ~1 GB decoded instead
of ~5 GB, and within the texture size GPUs can display. Regenerate with
`../scripts/make_blender_drape_texture.py`.

To assemble the full 3D city in Blender (terrain mesh with the aerial
draped on it + both building groups), open
`../scripts/blender_city_scene.py` in the Scripting workspace and press
Run Script. It only adds a "BetterBeijing" collection, extends the viewport
far-clip and frames the view; nothing else in the scene is touched. Safe to
re-run — existing pieces are skipped, not duplicated. Point
`AERIAL_IMAGE_PATH` at the full-res JPEG only for final Cycles renders.

- Units: meters. Axes: glTF convention (X = east, Y = up, Z = south).
- Coordinates are UTM 50N shifted to a local origin at
  **E 446351, N 4415737** (map center; also embedded in the node name), so
  add that offset to X / −Z to recover true UTM coordinates. The 2D maps
  align by subtracting the origin: DXF (E, N) → GLB (E − 446351, elevation,
  −(N − 4415737)).
- Rebuild with `../scripts/build_building_massing_glb.py <raw_details_dir>
  <output.glb>` (needs the raw Overpass JSON from
  `download_osm_details.py`).

## Sources & attribution

- Vector data: © OpenStreetMap contributors (ODbL), downloaded 2026-07-07
  via the Overpass API.
- Aerial imagery: Esri World Imagery — Source: Esri, Maxar, Earthstar
  Geographics, and the GIS User Community. Downloaded 2026-07-07 at zoom 17.
- For coursework/portfolio use keep the attribution lines above with any
  published map.

## Regenerating / modifying

Scripts in `../scripts/`:

1. `download_osm_data.py <raw_dir>` — roads/rail/water/parks from Overpass
2. `download_osm_details.py <details_dir>` — buildings/landuse/paths/stations
3. `build_cad_dxf.py <raw_dir> [<details_dir>] <output.dxf>` — build the DXF
4. `fetch_aerial_imagery.py <output_dir> <scratch_dir>` — tiles → GeoTIFF
5. `render_dxf_preview.py <input.dxf> <output_dir>` — PNG check renders
6. `render_dxf_overlay_png.py <input.dxf> <reference_image> <output.png>` —
   transparent PNG pixel-aligned with a world-filed image

Edit the `BOUNDING_BOX_*` constants at the top of the download scripts to
change the coverage area (all scripts use the same box), or `ZOOM_LEVEL` in
the aerial script for resolution (each +1 zoom = 4× tiles/size).
