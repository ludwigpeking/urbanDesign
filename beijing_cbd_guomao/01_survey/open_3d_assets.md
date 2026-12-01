# Open 3D assets for the Beijing CBD (Guomao) — survey

Survey date: 2026-11-29. Nothing was downloaded for this survey; every entry was checked through its public web page, a public search API, or the project's existing OpenStreetMap extract (`data/osm_raw/beijing_cbd.json`).

## Short answer

- There is **no openly licensed, detailed 3D model** of any signature CBD building (CCTV, CITIC Tower, China World towers, Yintai, ...) on Sketchfab, Wikimedia Commons, GitHub or the 3D-printing sites that could be found. The only open building-specific model is a 284-face block-out of the CCTV loop on Sketchfab (CC BY).
- There is **no open CityGML or 3D Tiles city model of Beijing**.
- What is truly open is **footprints plus one height per building** (LoD1): OpenStreetMap, 3D-GloBFP, and a few national research datasets. These give context massing, not signature geometry — the signature towers have to be modelled from `signature_buildings_facts.json`.

Licence classes used below:

- **Truly open**: CC0, CC BY, CC BY-SA, ODbL (attribution and, for SA/ODbL, share-alike duties apply).
- **Restricted**: CC BY-NC (non-commercial only), "Editorial", "Royalty free" / paid store licences, personal-use-only, or no stated licence.

## 1. Building-specific models

### Sketchfab

Searched through the public Sketchfab search API (`api.sketchfab.com/v3/search`) with and without the `downloadable=true` filter, for: "cctv headquarters", "cctv beijing", "cctv tower", "cctv building", "china zun", "中国尊", "citic tower", "beijing cbd", "china world trade center beijing", "beijing skyscraper", "beijing city", and "beijing" in the architecture category.

| Model | URL | Licence | Downloadable | Login | Notes |
|---|---|---|---|---|---|
| "Wk 2 Environment Block Out" by mmxttma — rough block-out of the CCTV building | https://sketchfab.com/models/eebd0a2f4cd84bc4a7dfa9a3a70e4f2e | **CC BY (truly open)** | yes | Sketchfab account needed to download (free) | 284 faces. Student block-out, not dimensionally reliable; useful only as a shape check. Formats: Sketchfab auto-converted glTF / GLB / USDZ plus the uploaded source. |
| "CCTV Headquarters" by pippomarino (SketchUp model, 28,852 faces) | https://sketchfab.com/models/5ef91190c6ab4ca5b9bc06cb26222f24 | none (view only) | **no** | — | Not open. View-only reference. |
| "Leeza Soho - Beijing, China" by luminou | https://sketchfab.com/models/54dddd71ca064b74933a53d06dfa4208 | Editorial | no | — | Not open, and not in the CBD (Lize). |
| "CITIC Tower ..." by patrick.young (three models) | (Sketchfab search "citic tower") | CC BY | yes | account | **Wrong building**: these are CITIC Tower in Hong Kong, from HKSAR government data. |

Results: "china zun" and "中国尊" return only bronze ritual vessels; "beijing cbd", "china world trade center beijing" and "cctv headquarters" (downloadable) return nothing. Downloadable CC BY Beijing models on Sketchfab are almost all heritage photogrammetry (Forbidden City, hutong scans) — no CBD towers.

### Wikimedia Commons (STL / 3D files)

- Search `filetype:3d` combined with Beijing, CCTV, Peking, Guomao, "China World": **0 files**.
- The only Chinese skyscraper among Commons 3D files found is `File:Shanghai Tower.stl` (not Beijing).
- Commons files are always truly open (CC0 / CC BY / CC BY-SA) and need no login — there is simply nothing for the Beijing CBD.

### GitHub

- GitHub repository search for "beijing 3d buildings": no repository with models of CBD towers. The only Beijing 3D repository found is `watsonbkeel/forbidden-city-3d` (MIT, procedural Forbidden City, irrelevant here).
- `AICyberTeam/GABLE` and `zhu-xlab/GlobalBuildingAtlas` are dataset repositories — see section 3.

### Thingiverse / Printables / Cults3D

- A web search for a CCTV Headquarters STL on these three sites returned **no listing that could be confirmed**. These sites could not be searched directly from this session, so this is "not found", not "proven absent".
- If a model turns up later, check the licence on the model page before use: Thingiverse and Printables models are frequently CC BY-NC or CC BY-NC-SA (**not** open for general use), Cults3D models are often "personal use only" or paid. Only CC0 / CC BY / CC BY-SA entries count as open. All three need a login for download in most cases (Thingiverse and Printables allow some anonymous downloads).

### Commercial model stores (not open — listed so they are not mistaken for open data)

| Source | URL | Licence | Status |
|---|---|---|---|
| CGTrader "CCTV Headquarters Beijing" low-poly | https://cgtrader.com/3d-model/cctv-headquarters-beijing | CGTrader Royalty Free | **Not open** (paid store licence, no redistribution) |
| CGTrader "Jian Wai SOHO", "Beijing full region" collections | https://www.cgtrader.com/3d-models/exterior/cityscape/jian-wai-soho | Royalty Free / paid | **Not open** |
| 3DCADBrowser "China Central Television" | https://3dcadbrowser.com/3d-model/china-central-television | site licence, subscription | **Not open** |
| DesignsCAD CCTV SketchUp model | https://designscad.com/downloads/building-cctv-headquarters-oma-architects-3d-skp-model-sketchup | no clear licence, login | **Not open** |
| Fab "Beijing China 3D City Model" (OSM-based) | https://www.fab.com/listings/de25017d-5d82-4cf4-a890-9e2696827f96 | Fab standard licence, paid | **Not open** |
| Dlubal CCTV wind-load surface model | https://www.dlubal.com/en/downloads-and-information/examples-and-tutorials/models-to-download/001132 | vendor example file, licence not stated | **Not open** (engineering demo, simplified geometry) |

## 2. OpenStreetMap 3D (`building:part`) coverage

Measured on the project's own extract (Overpass, 2026-11-29, 1.8 km half-window around Guomao):

| Quantity | Count |
|---|---|
| Features tagged `building=*` | 2,308 |
| ... with `building:levels` | 1,324 |
| ... with `height` | 37 |
| Features tagged `building:part=*` | **4** |

- All four `building:part` ways belong to the **CCTV Headquarters** (relation 7820447): Tower at the north-west corner (height 234), tower at the south-east corner (234), L-shaped base (46.45 m) and L-shaped overhang (234). They have no `min_height`, so the overhang is drawn down to the ground — the loop is **not** correctly modelled in OSM and needs `min_height=162` if used.
- No other CBD tower has `building:part` geometry. CITIC Tower is a single 76.7 m x 80.4 m outline with `height=528`; the waist is not represented.
- Heights are tagged on most signature towers (CITIC 528, China World 3A 330, 3B 296, Fortune Financial Center 265, Samsung 260, Yintai 249.9 / 186, Z14 towers 238, Jing Guang 208.7, China World Towers 155, Jianwai SOHO 100). Some tags are doubtful (Wanda Plaza 150 m / 50 levels; China Life `building:levels=1`).
- Several towers are unnamed or missing as separate outlines (Beijing TV Centre tower, Sunshine Insurance, the TVCC tower inside its plot outline).

| Item | Value |
|---|---|
| URL | https://www.openstreetmap.org (Overpass API: https://overpass-api.de) |
| Licence | **ODbL 1.0 (truly open)**, attribution "© OpenStreetMap contributors", share-alike on derived databases |
| Format | OSM XML / JSON via Overpass; GeoJSON / Shapefile via Geofabrik extracts |
| Login | none |

Derived 3D viewers (F4Map, OSM Buildings, Cesium OSM Buildings) only extrude this same data. Cesium OSM Buildings is served as 3D Tiles through Cesium ion, which needs a (free) account and token; the underlying data is ODbL.

## 3. Open 3D city datasets with building heights covering Beijing

| Dataset | What it is | Resolution / unit | Licence | Format and access | Login |
|---|---|---|---|---|---|
| **3D-GloBFP** (Che et al., ESSD 2024) | Global building footprints with one estimated height each, base year 2020 | individual footprint (LoD1); validation RMSE 1.9–14.6 m by region, tall towers are typically under-estimated | **CC BY 4.0 (truly open)** | Shapefile tiles on a world grid; Zenodo v4 https://zenodo.org/records/15487006 (index files `data_links.txt`, `world_grid.zip`); Asia volume https://doi.org/10.5281/zenodo.11397014 | none |
| **East Asian buildings** (Shi et al., 2024) | 281 million building footprints for China, Japan, Koreas, Mongolia from very-high-resolution imagery | individual footprint, **no height** | **CC BY 4.0 (truly open)** | one 23.1 GB zip of vector data, https://zenodo.org/records/8174931 (too large for the Wi-Fi-only setup; would have to be fetched on the Mac and clipped) | none |
| **CNBH-10m** (Wu et al., RSE 2023) | Building height raster for China, 2020 | 10 m raster | labelled "Open" on Zenodo; **exact licence could not be read from the record — confirm before use** | GeoTIFF tiles (9–335 MB each, 10.9 GB total), https://zenodo.org/records/7827315 | none |
| **GABLE** (Sun et al., RSE 2024) | Building rooftop polygons with roof class and height from Beijing-3 satellite stereo; Beijing is one of the released regions | individual building (LoD1); reported as the most reliable national height source | repository labelled MIT, **but the data licence is not stated and distribution is via Baidu Netdisk with an extraction code — treat as "free for research, not clearly open"** | Shapefile per province / city, links in https://github.com/AICyberTeam/GABLE | Baidu Netdisk client and account needed in practice |
| **CMAB** (Zhang et al., Scientific Data 2025) | Multi-attribute building dataset of China: rooftop, height, function, age, structure, 3,667 cities | individual building | **licence could not be read (Figshare page blocked automated access) — confirm on the item page** | 15.8 GB on Figshare, https://figshare.com/articles/dataset/27992417 | none expected |
| **GlobalBuildingAtlas** (Zhu et al., ESSD 2025) | Global building polygons, 3 m height raster and LoD1 models | individual building; LoD1 GeoJSON in 5° x 5° tiles (Beijing should be tile `e115_n40_e120_n35`, to be confirmed in `lod1.geojson`) | **Split licence.** `GBA.ODbLPolygon` (polygons from OSM / Microsoft): ODbL (open). `GBA.LoD1`, heights and the other polygons: **CC BY-NC 4.0 — not open for commercial use** | Hugging Face https://huggingface.co/datasets/zhu-xlab/GBA.LoD1 , mediaTUM https://mediatum.ub.tum.de/1782307 , code https://github.com/zhu-xlab/GlobalBuildingAtlas | none (not gated) |
| **Overture Maps — buildings theme** | Conflated footprints (OSM + ML sources) with `height` / `num_floors` where a source has them | individual footprint; in Beijing the height attributes come almost entirely from OSM tags, so coverage equals section 2 | **ODbL (truly open)** | GeoParquet on AWS S3 / Azure, https://docs.overturemaps.org/guides/buildings — the project already has `00_context/download_overture_buildings.py` | none |
| **Microsoft GlobalMLBuildingFootprints** | ML footprints, some with height | — | ODbL | https://github.com/microsoft/GlobalMLBuildingFootprints | none — but **China is not covered** |
| **Google Open Buildings (v3 and 2.5D Temporal)** | ML footprints and height rasters | — | CC BY 4.0 / ODbL | https://sites.research.google/gr/open-buildings/ | none — but **China is not covered** |
| GHSL GHS-BUILT-H (JRC) and WSF 3D (DLR) | Global average built height grids | 100 m and 90 m rasters | open (CC BY 4.0) — recalled, **not re-checked in this session** | GeoTIFF from the JRC and DLR portals | none |

Practical reading:

1. For context massing around the signature towers, OSM footprints with `building:levels` (1,324 of 2,308 buildings) remain the best base; fill missing heights from **3D-GloBFP** (CC BY 4.0, footprint-level, small tiles).
2. GABLE is probably the most accurate height source for Beijing but its terms are unclear — use only for study, not for anything published, unless the authors confirm a licence.
3. None of these datasets can describe a tower profile (waist, taper, cantilever). They give one height per footprint, and satellite-derived heights for 250 m+ towers are unreliable; overwrite the signature towers with the values in `signature_buildings_facts.json`.

## 4. CityGML / 3D Tiles for Beijing

- **No open CityGML dataset for Beijing** was found. The TU Delft open city-model list (https://3d.bk.tudelft.nl/opendata/opencities/) and the "Awesome CityGML" list contain no mainland-China city; Chinese municipal 3D models (实景三维) are not published openly.
- **No open 3D Tiles tileset** for Beijing. Google Photorealistic 3D Tiles does not cover mainland China and is not open (Google Maps Platform terms, API key, no caching or export). Chinese map platforms (Baidu, AMap, Tianditu) show 3D buildings but the data is proprietary.
- The nearest substitute is the LoD1 route above: extrude OSM / 3D-GloBFP footprints yourself, or take `GBA.LoD1` if a non-commercial licence is acceptable.

## 5. Licence summary

| Asset | Truly open? |
|---|---|
| OpenStreetMap, Overture buildings | Yes — ODbL |
| 3D-GloBFP, East Asian buildings | Yes — CC BY 4.0 |
| Sketchfab CCTV block-out (mmxttma) | Yes — CC BY (login to download) |
| CNBH-10m, CMAB | Probably, but the licence text was not confirmed |
| GABLE | Unclear — free download, no explicit data licence, Baidu Netdisk |
| GlobalBuildingAtlas LoD1 and heights | No — CC BY-NC 4.0 (non-commercial) |
| Sketchfab "CCTV Headquarters" (pippomarino), Leeza SOHO (Editorial) | No — not downloadable |
| CGTrader, 3DCADBrowser, DesignsCAD, Fab, Dlubal | No — paid or store licences |
| Google Photorealistic 3D Tiles, Baidu / AMap 3D | No — proprietary, and Google has no mainland-China coverage |
