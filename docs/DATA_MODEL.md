# Geographic Data Model

## Purpose

Define the engine-independent map data products. This file records the **actual produced layers** from the 2026-12-31 run (Ticket 001); deviations from the target model are stated explicitly.

## Canonical products produced

Vector container: `data/derived/canonical.gpkg` (gitignored derived store; regenerate with `scripts/extract_osm_canonical.py`). Metric CRS: custom TM centred on AOI (see `docs/GEOGRAPHIC_SCOPE.md`). Every OSM-derived feature carries `canon_source_id` (`osm:<layer>`) and `src_snapshot` (`geofabrik-zimbabwe-261230`).

| Layer | Features | Geometry | Content / notes |
|---|---|---|---|
| `aoi_project_v1` | 1 | Polygon | Project AOI v1 (2780.49 km²) |
| `admin_boundaries` | 14 | MultiPolygon | OSM `boundary=administrative` clipped to AOI (Harare Province, Norton, Epworth, wards, parts of Goromonzi/Seke districts…) |
| `settlements_places` | 124 | Point | OSM `place=*` points (city/town/village/suburb/farm…) |
| `transport_roads` | 40,858 | MultiLineString | `highway=*` ways; OSM-promoted tags + `other_tags` payload preserved (1,954 features carry `oneway` in `other_tags` — direction semantics retained, not normalised away) |
| `transport_railways` | 386 | MultiLineString | `railway=*` ways/relations |
| `buildings` | 428,120 | MultiPolygon | `building=*`/`building:part` polygons; `osm_id` back-filled from OGR `osm_way_id` where the OSM driver leaves it null for way polygons (relations keep relation `osm_id`; distinguish via `osm_way_id`). **Unchanged by Ticket 007** |
| `buildings_external_google_v3` | 908,761 | MultiPolygon | **Ticket 007:** Google Open Buildings V3 tile-193 footprints intersecting the AOI that meet the confidence policy (≥0.755, cell-193 90%-precision threshold), AOI-clipped, metric CRS; publisher-native fields (`plus_code`, `confidence`, `publisher_area_m2`, centroid lat/lon, `s2_token`) plus stable `feature_id` (`google-ob-v3-193-<row_index>`), `dup_osm_id`/`dup_iou` when deduplicated against OSM |
| `buildings_enriched` | 1,113,120 | MultiPolygon | **Ticket 007 deduplicated union:** every OSM building exactly once (`origin=osm`, OSM geometry preferred) plus policy-meeting Google footprints with no OSM duplicate (`origin=google_open_buildings_v3`); per-row provenance/licence fields (schema below). Query OSM-only / Google-only / combined via `origin` |
| `building_exclusions` | 409,151 | Point | **Ticket 007:** Google tile rows intersecting the AOI rejected by policy, geometry = publisher centroid (not a footprint): `reason=confidence_below_cell90_precision_threshold` (409,151) plus any invalid-geometry rows; stable `feature_id` by tile row index |
| `hydro_waterways` | 868 | MultiLineString | `waterway=*` lines |
| `hydro_water_bodies` | 629 | MultiPolygon | `natural=water`, `waterway=riverbank` polygons |
| `landuse_natural` | 2,049 | MultiPolygon | `landuse=*`/`natural=*` polygons (incl. water-tagged features also present in `hydro_water_bodies` by source-tag derivation; layers are separate thematic views, not deduplicated) |
| `pois` | 1,722 | Point | Point POIs only (`amenity/shop/tourism/leisure/office/public_transport/healthcare` nodes). Area POIs (polygon features with those tags) are in `landuse_natural`/source extract but not promoted to point POIs — documented deviation. |

Rasters in `data/derived/` (`scripts/build_rasters.py`, metric CRS):

| Product | Size | Pixel | Notes |
|---|---|---|---|
| `elevation_srtm_aoi.tif` | 3208×2197 | 30 m | SRTMGL1 via BGS; bilinear warp from EPSG:32735 (resampling documented; native ~30 m, no resolution gain implied); NoData −32768; AOI valid fraction 1.000 (500 m samples); elevations 1149–1650 m |
| `hillshade_srtm_aoi.tif` | 3208×2197 | 30 m | `gdaldem hillshade` az315/alt45, edges computed |
| `imagery_sentinel2_harare10m_aoi.tif` | 9625×6591 | 10 m | Bands Red(B4)/Green(B3)/Blue(B2)/NIR(B8) UInt16, nearest-neighbour warp from EPSG:32735; **77.1 % of AOI samples valid** (Harare tile footprint; fringes documented) |
| `imagery_sentinel2_harare10m_rgb8.tif` | 2406×1648 | 40 m | 8-bit RGB display overview (DN 100–2500 → 0–255) for projects/exports; not an analytical product |
| `imagery_sentinel2_zimbabwe50m_rgb8.tif` | 1925×1318 | 50 m | National 50 m RGB gap-fill context under the 10 m layer (full BGS archive downloaded + MD5-verified, entry extracted locally); AOI valid fraction 1.000; coarse context only, never presented as 10 m detail |
| `landcover_esa_worldcover_2021_v200_aoi.tif` | 9625×6591 | 10 m | **Ticket 003 canonical land cover:** ESA WorldCover 10 m 2021 v200 (CC BY 4.0), uint8 categorical codes preserved, NoData 0, nearest-neighbour warp from EPSG:4326 1/12000° tiles S18E030+S21E030, COG (DEFLATE, nearest overviews); AOI footprint 1.0000 and valid-data 1.0000 (rasterized AOI mask); 8 classes observed in AOI (10,20,30,40,50,60,80,90). Metadata in `data/derived/landcover_info.json` (+ merged `landcover` entry in `raster_info.json`); per-class areas are raster-derived estimates, not ground truth. Source bundle: `data/landcover-source-manifest.json` (`rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a`) |

Land-cover raster was not produced in Ticket 001 (no licence-verified source then); Ticket 003 adds the row above from Source 004 (`docs/SOURCES.md`). The OSM `landuse_natural` vector layer above is a separate thematic view and is not merged with, or replaced by, the raster. No simplified presentation classification is published — the canonical raster retains publisher codes; QGIS styling colours (not recodes) them.

## Data integrity

- Preserve source feature IDs and source tags/attributes (`osm_id`/`osm_way_id`, promoted fields, verbatim `other_tags`).
- Raw snapshot retained unchanged in `data/raw/` (gitignored); canonical layers are clipped/reprojected derivatives only. Buffered extract (0.15° beyond AOI, complete ways) precedes AOI clipping, so boundary-crossing ways are cut at the AOI by intersection, not lost.
- Geometry repair policy: `ogr2ogr --makevalid` on clipped intermediates; validated post-repair invalid count = 0 in all layers. Pre-repair intermediates retained in `data/derived/intermediate/`.
- No deduplication across sources: BGS OSM GeoPackage was compared, not merged. Within-layer duplicate OSM references after `osm_way_id` back-fill: 0.
- Observed vs inferred: all canonical attributes are source-observed OSM tags. No inferred building height/type/material or vegetation class is stored.

## Enriched buildings (Ticket 007)

Produced by `scripts/build_buildings_enriched.py` from the unchanged OSM `buildings` layer plus Google Open Buildings V3 tile 193 (Source 005, `docs/SOURCES.md`). Layers are appended to `canonical.gpkg` (the OSM layers are recreated by `extract_osm_canonical.py` first in a full pipeline run; the enriched script deletes/recreates only its own three layers).

**`buildings_enriched` schema** (all rows metric-CRS MultiPolygon, AOI-clipped):

| Field | Meaning |
|---|---|
| `feature_id` | stable output id: `osm:<osm_id>` or `google-ob-v3-193-<tile_row_index>` (0-based data-row index in the preserved publisher CSV) |
| `origin` | `osm` or `google_open_buildings_v3` — the OSM-only / external-only / combined query discriminator |
| `source_dataset` / `source_release` | pinned source identity (`geofabrik-zimbabwe-261230` / `google-open-buildings-v3-tile-193`, release `v3`) |
| `source_feature_id` | OSM `osm_id` for OSM rows; the Google stable id for Google rows |
| `source_refs` | all contributing source ids (`;`-joined); OSM rows that absorbed Google duplicates list them here and in `duplicate_source_refs` |
| `confidence` / `confidence_policy` | Google publisher confidence (null for OSM rows); policy code (`google_ge_cell90_precision_threshold` / `osm_source_layer_unchanged`) |
| `source_licence` | per-row licence: `ODbL-1.0` (OSM rows) or `CC BY 4.0` elected (Google rows) — the enriched layer as a whole has **no single licence** |
| `source_date` | `2026-12-30` (OSM snapshot) or `2023-05` (Google V3 inference month; per-feature imagery dates are not provided) |
| `dedup_status` | `osm_only`, `osm_preferred_duplicate_of_google`, or `google_only` |
| `area_m2` | derived geometry area after AOI clipping in metric CRS (computed, not publisher/OSM observed) |
| `plus_code`, `google_area_m2` | Google-native fields (null on OSM rows; `google_area_m2` is the publisher's unclipped `area_in_meters`) |
| `osm_building`, `osm_name` | promoted OSM tags (null on Google rows) |
| `source_payload` | source-native remainder preserved per row: OSM `other_tags` verbatim for OSM rows; JSON of the Google CSV fields (lat/lon/area/confidence/plus code/token/threshold) for Google rows. Full OSM tags remain in the unchanged `buildings` layer referenced by `source_feature_id` |

**Confidence policy:** Google footprints are kept for the external/enriched layers only at confidence ≥ the publisher per-cell 90%-precision threshold (AOI cell 193: **0.755**; 80%/85% thresholds 0.657/0.697 recorded in the bundle manifest). Below-threshold AOI rows (409,151) are retained row-by-row in `building_exclusions` with their confidence and threshold; the publisher tile is preserved unchanged in the building source bundle, so any other threshold can be applied reproducibly.

**Conflation/dedup (deterministic):** on AOI-clipped metric geometries, compute `overlap_small = intersection area / min(google, osm area)` and centroid distance. A pair is the same building when `overlap_small ≥ 0.75`, or `≥ 0.50` with centroid distance ≤ `max(3 m, 0.10·√min_area)`. Best match per Google row: overlap desc, then distance asc, then OSM reference asc. OSM geometry wins (newer pinned snapshot); Google row ids are retained (`duplicate_source_refs`, external `dup_osm_id`/`dup_iou`). Calibration: measured same-building AOI pairs had IoU 0.42–0.70 with 59–96% overlap of the smaller polygon and 1–3 m centroid offsets, so IoU ≥ 0.5 alone misses rotated/rough-digitisation pairs; distinct neighbouring buildings have near-zero overlap and are never merged. No heights, floors, materials, uses or dates are inferred — Google neither provides them nor does the enriched schema invent them (Microsoft/Overture height fields were not used; see Sources).

**Coverage statistics** (`data/derived/building_integration_info.json`, summarised in `docs/reports/BUILDING_FOOTPRINT_INTEGRATION_REPORT.md`): 3 km centroid-within-anchor circles for all eight settlement anchors (overlapping, Ticket-005-comparable), plus a complete subregion partition — a feature's centroid belongs to its nearest anchor's subregion when within 10 km, otherwise `rural_remainder` (labels: `central_harare`, `chitungwiza`, `epworth`, `norton_western_corridor`, `ruwa`, `goromonzi`, `arcturus`, `domboshava_northern_corridor`, `rural_remainder`) with 100 m-grid-estimated subregion AOI areas for densities.

## Runtime export (Ticket 008)

`artifacts/runtime_world/` (gitignored; workflow artifact
`red-dust-runtime-world`) is a **derived, engine-facing** product built by
`scripts/export_runtime_world.py` from the canonical layers above; it never
writes back to `canonical.gpkg`. The contract (projected→Godot axes, 1800 m
chunk grid, deterministic `export_id`, per-chunk GLB + `chunk.json` +
`lineage.json` sidecars, source-separated building policy) is defined in
`docs/RUNTIME_EXPORT_FORMAT.md` and `scripts/runtime_world.py`, and verified
fail-closed by `scripts/verify_runtime_export.py`. Note for consumers of
`buildings_external_google_v3`: `dup_osm_id` is stored prefixed
(`osm:<bare osm_id>`), while the OSM layers carry the bare numeric id —
normalise before joining (the exporter does). Canonical schemas above are
unchanged by Ticket 008.

## Naming

Stable lower_snake_case layers as above in one GeoPackage per collection (canonical vectors) plus separate rasters. Raw/filtered intermediates live under `data/derived/scratch|intermediate/` (gitignored).

## Coordinate conventions

Every vector layer and raster declares its CRS: the named custom metric TM **`RD_GreaterHarare_TM_v1`** (`scripts/metric_crs.py`; identical parameters to the PROJ string — the name was added in Ticket 002 because bare-PROJ GeoPackages stored the SRS name as `unknown`). GeoPackage CRS metadata is validated directly in the SQLite tables (`gpkg_spatial_ref_sys`/`gpkg_contents`/`gpkg_geometry_columns`) by `scripts/gpkg_crs.py` via `scripts/validate.py`; missing or mismatched layer CRS is a hard validation error. Rasters also record pixel size/NoData in `data/derived/raster_info.json`. Areas in km², lengths in km/m in reports.

## Output packaging

- Manifest: `data/manifest.json` (+ `data/bgs_file_manifest.json` entry inventory), `data/source-bundle-manifest.json` (Ticket 002 preserved-bundle manifest; restore via GitHub artifact `red-dust-source-bundle`, see `docs/SOURCE_BUNDLE.md`), `data/landcover-source-manifest.json` (Ticket 003, separate artifact `red-dust-landcover-source-bundle`, see `docs/LANDCOVER_SOURCE_BUNDLE.md`) and `data/building-source-manifest.json` (Ticket 007, separate artifact `red-dust-building-source-bundle`, see `docs/BUILDING_SOURCE_BUNDLE.md`).
- Attribution/licence on layers (`canon_source_id`, `src_snapshot`; land-cover raster metadata tags) and exported maps (OSM ODbL; SRTM public domain; Copernicus notice; BGS/Zenodo CC BY record with component terms; ESA WorldCover 2021 CC BY 4.0 attribution on layout 05).
- Validation: `docs/reports/VALIDATION_REPORT.md` (+ `data/derived/validation.json`), including the Ticket 003 land-cover section (bundle, CRS/type/nodata, observed classes, footprint vs valid coverage, per-class AOI estimates); land-cover detail in `docs/reports/LANDCOVER_REPORT.md`.
- QGIS project: `qgis/greater_harare.qgs` (relative `../data/derived/...` datasources) with 12 layouts (01–10 from Tickets 001–006, 11 Goromonzi detail and 12 Arcturus detail added in Ticket 007); exports in `qgis/exports/`. Land-cover style: paletted publisher legend, saved at `qgis/styles/landcover_esa_worldcover_2021_v200.qml`. Building layouts 02/06/07/08/09/11/12 draw `buildings_enriched` (OSM warm / Google-only teal categories) instead of the OSM-only `buildings` layer, which remains in the project tree unchanged.
- Reproduction: `scripts/run_all.sh` (see README).
