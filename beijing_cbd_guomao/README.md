# Beijing CBD around Guomao (国贸 / China World Trade Center)

Project 2 of BetterBeijing. This folder holds the site information, a same-scale
comparison with seven world business districts, and models of the signature
buildings of the CBD. No design is included.

Everything is in **metres, x east / y north of the Guomao interchange**
(East 3rd Ring Road × Jianguo Road; WGS-84 39.9070 N, 116.4557 E; UTM 50N
minus the origin in `site_config.json`), **Z up, Z = 0 at street level**.

Coordinates copied from Chinese map services (Baidu, Amap) are shifted about
500 m to the east against this data and must be converted before use. All
positions in this project come from OpenStreetMap, which is not shifted.

## What is here

| Folder | What it holds | Rebuild with |
|---|---|---|
| `data/` | Map data and aerial photos (0.5 m per pixel) for Beijing (3.6 km window) and the seven other districts (3 km windows) | the scripts in `00_context/`, in this order: `download_station_osm.py`, `download_coastline.py`, `download_overture_buildings.py`, `download_gsi_buildings.py tokyo_marunouchi`, `fetch_site_aerial.py`, `build_site_layers.py`, `build_roads.py` |
| `01_survey/site_research.md` | Sourced facts: boundaries, plans, the China World Trade Center, numbers, transport, open space, criticisms. Ends with a list of what could not be confirmed | – |
| `01_survey/signature_buildings_facts.json` | Height, floors, plan, facade and sources for 30 buildings; every record lists what is estimated | – |
| `01_survey/open_3d_assets.md` | Survey of openly licensed 3D data for the CBD | – |
| `01_survey/signature_buildings/` | The code of the building models, the catalogue (`signature_buildings.md`) and preview pictures | `build_signature_buildings.py [--render]` |
| `02_scale_comparison/` | Same-scale drawings, measured table, `district_facts.json` (published figures) | `build_scale_comparison.py` |
| `usd/` | The models (see below) | `build_signature_buildings.py` |

## In the app

The project is listed in `projects.json`; start `app.bat` and choose "Beijing CBD Guomao" in the project list.

- Plan: aerial photo, city buildings, metro, the CBD outline (survey sketch `existing`), name and height of every signature building.
- 3D: the signature building models stand in place of their plain blocks (`data/landmarks/`, written by `build_signature_buildings.py`). A click selects the building, and it can be marked as demolished like any city building.
- Existing roads (layer "City roads"): every mapped road as a surface at its height, with the decks, ramps, parapets and piers of the interchanges and footbridges (`data/roads/`, written by `00_context/build_roads.py`). The same roads are in `usd/beijing_cbd_context.usdc`.
- Scale comparison: the three drawings and the measured table. "Overlay a reference station" in the tools panel lays any of the seven districts over the plan at the same scale.
- Sketches are saved in `04_sketchboard/sketches/`. Levels: B2, B1, G (street), L2. The element types are the same as in the station project.
- `01_survey/build_existing_sketch.py` rewrites the survey sketch (the CBD outline only).

## Scale comparison

Districts: City of London, Marunouchi–Otemachi (Tokyo), Lower Manhattan,
Midtown Manhattan, the Chicago Loop, Raffles Place–Marina Bay (Singapore),
Central–Admiralty (Hong Kong). Every panel is 3 km × 3 km, north up.

- `scale_comparison_figure_ground.png` — buildings coloured by height, the CBD outline dashed on every district
- `scale_overlay.png` — each district's buildings, railways, metro lines and stations laid over those of the Beijing CBD
- `scale_comparison_aerial.png` — aerial photos
- `scale_comparison.md` — measured table (coverage, streets, junctions, block size, stations) and published figures
- `beijing_cbd_boundary.json` — the CBD outline built from Dongdaqiao Road, Chaoyang Road, Xidawang Road and the Tonghui River

## Signature buildings

| File | Content |
|---|---|
| `usd/signature_buildings/<key>.usdc` | one building, origin at its centre at street level |
| `usd/signature_buildings.usda` | all buildings in place |
| `usd/beijing_cbd_context.usdc` | aerial photo on the ground, every mapped building as a block, roads, water, green |
| `usd/beijing_cbd_guomao.usda` | context + signature buildings; the plain blocks under the signature buildings are switched off |

Open the `.usda` files in Blender (File → Import → Universal Scene Description).

No openly licensed detailed model of these towers was found. The models are
therefore built in code on the open data that exists: the OpenStreetMap
outline of each building gives position, orientation and plan; published
dimensions give height and profile. The last column of
`01_survey/signature_buildings/signature_buildings.md` says, per building, what
is published and what is estimated.

## Building heights

The map data has a height for only a few dozen buildings of the CBD. `01_survey/building_heights_verified.json` holds
the heights checked against published sources (CTBUH, the Beijing CBD building directory, owners' sites, Baidu Baike);
`00_context/build_site_layers.py` puts them into the map layers, so the app, the USD files and the comparison use them.

- `01_survey/height_check/` — the research: `heights_west.json`, `heights_east.json` (one record per building, with links and the disagreements between sources), `guomao_phase_1_massing.md`.
- `01_survey/build_verified_heights.py` — joins the research with the buildings identified by hand and writes the file. Every record has a `status`: height published, or storeys published and height estimated (3.0 m per storey for housing, 3.4 hotel, 4.0 office, 5.0 retail).
- Not covered: buildings the research found no figure for, and the many slab blocks the map gives one storey (3.2 m) or nothing; these stand at the map value or at 18 m.

## Road heights

The map gives no heights for roads, only which road passes over which ("layer") and where a bridge is.
`station_toolkit/road_model.py` works the heights out: at every crossing the upper road clears the lower one by
5 m plus a 1.5 m deck (3 m plus 0.6 m over paths); a bridge keeps the height of its highest crossing and comes
down to a 2 m abutment where it meets a road on the ground; no road is steeper than 5.5 % (paths 12 %, steps 60 %),
so the ramps appear on the approach roads. At Guomao this gives the Jianguo Road flyover at 6.5 m and the
3rd Ring Road at 13 m. `data/roads/road_profiles.json` holds the height along every road.

## Known limits

- Road heights are worked out, not surveyed: real decks may be higher or lower by a few metres, and ramps start where the gradient limit puts them. Tunnels and underpasses are left out. `data/roads/roads.json` counts the crossings where the solved clear height is too small.
- Underground station halls that the map draws as buildings (Grand Central's train shed, the MTR stations of Hong Kong) are left out of the comparison drawings and measures.

- The sea of Hong Kong is not drawn: the coastline download for `hong_kong_central` failed (map server not reachable). Run `python 00_context/download_coastline.py hong_kong_central`, then `build_scale_comparison.py` again.
- Stations are counted by name inside the 1 km circle, so an interchange counts once; in Hong Kong the count includes the Peak Tram stops.
- The preview pictures were rendered on the Mac mini (`~/BetterBeijing/beijing_cbd_guomao`), because this computer ran out of memory; `previews/render_jobs_mac.json` is the job list used there.
- Building heights in the map data are incomplete everywhere, least complete in Beijing; the count of tall buildings measured from the map is a lower bound.
- The CBD outline follows road centre lines and measures less than the official 3.99 km².
- The cities define their districts differently; the published figures in the second table of `scale_comparison.md` are not like for like. `district_facts.json` gives the boundary, the year and the doubts for every figure.
- Several facts in `site_research.md` come from pages that could not be opened in full and are marked "(search summary)".
- The building models are massing models with a simplified facade pattern: no podiums, entrances or interiors.
