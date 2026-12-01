# BetterBeijing

Urban design study material for Beijing: survey data, same-scale comparisons, models and a sketch-board app.
The design schemes are drawn by the author in the app; the code prepares the site information and the models.

| Folder | Content |
|---|---|
| `beijing_south_station/` | Project 1: Beijing South Station (see its README) |
| `beijing_cbd_guomao/` | Project 2: Beijing CBD around Guomao (see its README) |
| `app/` | The sketch-board app (plan, 3D view, scale comparison); start with `app.bat` |
| `station_toolkit/` | Shared code: map layers, road heights, USD export, sketch model |
| `building_templates/` | Library of building models (USD) with previews |
| `scripts/`, `maps/` | City-wide base map inside the 5th Ring Road (UTM 50N) |

## Not in the repository

- Aerial photos (`data/aerial/`, `maps/*aerial*`): fetched from a map service; run the `fetch_*aerial*.py` scripts.
- Raw map downloads (`data/osm_raw/`): run the download scripts in each project's `00_context/`.
- The large city-wide map files in `maps/` (DXF, GLB, Blender file): rebuild with `scripts/`.
- Video recordings, voice tracks and reference images of `beijing_south_station/06_video/`.

Map data © OpenStreetMap contributors (ODbL) and Overture Maps Foundation; Tokyo buildings from the Geospatial Information Authority of Japan.
