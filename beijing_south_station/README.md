# Beijing South Station — a better urban design

Sub-project of BetterBeijing. Goal: understand the station as it is, compare it
with stations that work as pieces of city, set a program, sketch, and turn the
sketch into a 3D model with measured areas — using OpenUSD as the model format.

Everything is in **metres, x east / y north of the station centre**
(UTM 50N minus origin E 446358.4 N 4412809.8 — see `site_config.json`),
**Z up, Z = 0 at platform / street level**. Tracks run at azimuth 48.4°.

## Start here

Double-click `app.bat` in the root folder (or `python app/serve.py`) and the app
opens at http://127.0.0.1:8765/. The app is shared by all projects listed in
`projects.json` in the root folder; this station is one project, chosen in the
**Project** box. The app code is in `app/`, the shared Python toolkit in
`station_toolkit/` (both in the root folder). The **Scale comparison** button
shows the drawings and the table of part 2.

Layers (right-hand panel): the sketch, the existing station, and the existing
platforms + tracks are three separate layers; each can be hidden and locked.
A locked layer cannot be selected, edited, drawn into or copied from.

## The six parts

| # | Folder | What it holds | Rebuild with |
|---|---|---|---|
| 0 | `00_context/`, `data/` | OSM buildings / roads / rail / metro / water + 0.5 m aerial for a 3 km window; footprints missing in OSM are filled from Overture Maps (all sites) and GSI Japan (Japanese stations); `usd/context.usdc` | `download_station_osm.py`, `download_overture_buildings.py`, `download_gsi_buildings.py`, `fetch_site_aerial.py`, `build_site_layers.py` |
| 1 | `01_survey/` | `existing_station_research.md` (sourced facts, problems, plans) and the current scheme as a sketch: `04_sketchboard/sketches/existing.json` | `build_existing_sketch.py` |
| 2 | `02_scale_comparison/` | Same-scale drawings, measured table, `station_facts.json`; `usd/scale_comparison.usda` | `build_scale_comparison.py` |
| 3 | `03_program/` | `program_plan.xlsx` (edit this) and `program_plan.md`: remove / change / keep / build | `build_program_plan.py` (never overwrites the workbook without `--force`) |
| 4 | `04_sketchboard/` | The sketch protocol and the saved sketches (the drawing tool itself is `app/` in the root folder) | `app.bat` |
| 5 | `05_model/`, `usd/` | USD model, technical specification sheet, plan drawings, text reading of the sketch | `build_scheme.py <sketch>` or the **Build USD + specs** button |

## Sketch protocol (part 4)

Defined once in `04_sketchboard/sketch_protocol.json`; the board, the 3D view,
the USD builder and the specification sheet all read that file. The tool
palette on the left of the board is the legend: colour, Chinese name, key.

| Key | Element | Drawn as | Counts as floor area |
|---|---|---|---|
| 0 | Site boundary 用地红线 | dashed outline, all levels | base of FAR |
| X | Remove / demolish 拆除 | red hatched outline | cuts existing elements on that level |
| T | Track 轨道 | centre line + width | |
| P | Platform 站台 | polygon | |
| C | Concourse / hall 候车厅 | polygon | yes |
| G | Passage 通道 | centre line + width | yes |
| V | Stairs / escalator / lift | point, with "connects levels" | |
| E | Entrance 出入口 | point | |
| D | Driveway 车行道 | centre line + width | |
| F | Drop-off / pick-up 落客 | polygon | |
| K | Parking 停车 | polygon × floors | yes |
| B | Building 建筑 | polygon × floors, coloured by program | yes |
| Z | Floor-plan zone 楼层功能分区 | polygon on one level, coloured by program | yes |
| Y | Roof / canopy 屋盖 | polygon at a clear height | |
| A | Plaza 广场 · N Green 绿地 | polygon | |
| M | Note 备注 | point with text — design intent or an instruction | |

Programs: station, office, hotel, department_store, retail, catering,
residential, culture, parking, service (same keys as the workbook).

Levels: B3 Metro 14 (−25), B2 Metro 4 (−18), B1 transfer hall (−11.5),
M mezzanine (−7.8), G platforms (0), L2 elevated hall (+9), L3 (+18).
B1 / M / L2 elevations are published; B2 / B3 are estimates.

Other keys: **S** select, **H** pan, **U** measure, **R** polygon ↔ rectangle
(3 clicks), **Shift** snaps to the track axis in 45° steps, **Enter** /
double-click finishes, **Backspace** removes the last point, **PageUp /
PageDown** changes level, **Ctrl+Z / Y**, **Ctrl+D** duplicate, **Ctrl+C / X / V** copy, cut, paste (a paste on another level keeps the plan position; **Ctrl+Shift+V** pastes at the pointer), **Ctrl+S**
save, **Alt+click** on a grey existing element copies it into the sketch.

A proposal sketch only contains what is new plus demolish outlines. The
resulting scheme is *existing − demolished + new*; the right-hand panel shows
it against the program targets after every edit.

## How Claude reads a sketch

Sketches are plain JSON in `04_sketchboard/sketches/<name>.json` — typed
elements, levels, attributes, notes. After **Build**, `05_model/output/` holds
`<name>_reading.txt` (level-by-level description), `<name>_plan_<level>.png`,
`<name>_tech_specs.md` and `<name>_elements.csv`. Say "look at sketch X" and
those are what get read. No design scheme is included: `proposal_01` is an
empty sketch to start from.

## USD (part 5)

| File | Content |
|---|---|
| `usd/context.usdc` | aerial ground, one prim per city building (with OSM id, height), roads, rail, water, green |
| `usd/existing.usda` | the surveyed station: `/Existing/Level_<key>/<element type>/<id>`; each level is an Xform translated to its elevation |
| `usd/proposal_<sketch>.usda` | the proposal, same structure, plus `retained_parts` of partly demolished elements |
| `usd/beijing_south_station.usda` | root stage. `/World` has a **variant set `scheme`** (`existing` / `proposal`). The proposal variant references both layers and sets `active = false` on demolished prims — the survey layer is never edited |
| `usd/scale_comparison.usda` | Beijing South and the reference stations side by side |

Every element prim carries `station:*` attributes (element type, program,
level, floors, footprint and gross floor area, source, note), so areas can be
queried from the USD file itself.

Open the `.usda` files in Blender (File → Import → Universal Scene
Description) or any USD viewer. Libraries used: `usd-core` (pxr), `shapely`,
`mapbox_earcut`, `pyproj`, `rasterio`, `openpyxl`, `matplotlib`; three.js for
the browser 3D view (vendored in `app/web/vendor/` in the root folder).

## Known limits

- Interior outlines of the existing station are approximations, labelled as
  such in `existing.json` (`source`, `note`): the L2 hall is the area inside the
  ring viaduct, the B1 hall / car parks are the oval split by a band. Redraw
  them in the board (open the sketch `existing`) when a measured plan is found.
- The site boundary is a 35.8 ha hull around the oval and the viaduct, not the
  planning red line (published site area: 49.92 ha).
- Published floor areas for the station disagree (144,000 – 320,000 m²); the
  survey sketch measures 177,600 m² from its own outlines.
- Building footprints: OpenStreetMap covers only about a third of the buildings around Beijing South; the rest
  are machine-detected outlines from Overture Maps (rougher shapes, no heights — drawn 18 m high).
- Solids are straight extrusions: no ramps, sloped roofs or curved sections.
