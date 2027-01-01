# Red Dust Geographic Data

Authoritative, engine-independent geographic data project for **Red Dust**.

This repository starts independently of the previous Red Dust game baseline. It owns the geographic source acquisition, provenance, processing pipeline, validation, and inspectable map products. It does not contain a Godot game, player controller, vehicle simulation, or game-specific runtime.

## Immediate objective

Acquire and validate a complete geographic map of **Greater Harare and its surrounding region**, then produce an inspectable 2D GIS project and map exports.

The intended wide coverage includes:

- Harare metropolitan urban area;
- Chitungwiza and Epworth;
- Norton and Ruwa;
- Domboshava and the northern expansion corridor;
- Goromonzi and eastern settlements;
- Arcturus and associated eastern corridor;
- western and southern countryside, road connections, rivers, dams, and natural terrain.

The final area of interest (AOI) must be a documented polygon assembled from defensible administrative, settlement, and connectivity evidence. The place list above is an initial coverage requirement, not a substitute for a surveyed boundary.

## First deliverable

A reproducible, inspectable GIS map containing, where source data supports them:

- AOI boundary and settlement/administrative boundaries;
- roads, paths, railways and transport features;
- building footprints and selected points of interest;
- waterways, water bodies and wetlands;
- land use and land cover;
- elevation raster and hillshade;
- satellite imagery suitable for regional context;
- source attribution, licence records, timestamps and checksums.

**No 3D game implementation is part of the first deliverable.** The map must be inspectable independently of Godot or any other game engine.

## Source-first policy

Prefer authoritative or well-documented open datasets. Candidate starting sources:

1. British Geological Survey / Zimbabwe Geological Survey, *Zimbabwe Open GIS Data*, Zenodo record [10.5281/zenodo.17425387](https://doi.org/10.5281/zenodo.17425387). The record describes SRTM elevation, Sentinel-2 imagery, OSM vectors/vector tiles and an example QGIS project. Inspect the record metadata and file manifest before downloading the 6.6 GB archive.
2. Geofabrik Zimbabwe OSM extract: [download page](https://download.geofabrik.de/africa/zimbabwe.html). Acquire a dated snapshot and record its checksum.
3. Zimbabwe Geoportal: [zimgeoportal.org.zw](https://www.zimgeoportal.org.zw/). Investigate relevant administrative boundaries and other authoritative datasets; record access and licence conditions for each dataset.
4. Additional elevation, imagery, hydrography, land-cover and settlement sources may be added only after their coverage, resolution, date, licence and suitability are documented.

Do not assume that a dataset is commercially reusable merely because it is publicly downloadable. Record each source's exact licence and attribution requirements. Keep datasets with incompatible licences separate where necessary.

## Repository principles

- Raw source files are not committed to Git.
- Large source archives and derived rasters belong in documented external storage/artifact locations, not ordinary Git history.
- Every acquired source gets a manifest entry with source URL, publisher, dataset/version, retrieval timestamp, checksum, licence, attribution and known limitations.
- Processing must be reproducible from pinned inputs and documented tool versions.
- Preserve raw data unchanged; all clipping, reprojection, cleaning and enrichment happen in derived outputs.
- Never silently merge conflicting sources or overwrite source attributes.
- Every output layer declares its CRS, units, provenance and processing history.
- Use open GIS formats. GeoPackage is the preferred vector container; GeoTIFF/COG is preferred for rasters where practical.
- Keep this repository engine-independent.

## Initial structure

- `docs/GEOGRAPHIC_SCOPE.md` — geographic coverage definition.
- `docs/SOURCES.md` — source catalogue and licensing register.
- `docs/DATA_MODEL.md` — target layer model and coordinate conventions.
- `tickets/001-acquire-and-validate-regional-map.md` — first acquisition ticket.
- `data/raw/` — local-only source downloads (gitignored).
- `data/derived/` — local-only processed data (gitignored).
- `artifacts/` — local-only large outputs (gitignored).
- `scripts/` — reproducible acquisition and processing tools.
- `qgis/` — QGIS project and styles.
- `reports/` — validation and coverage reports.

## Status

Ticket 001 executed 2026-12-31: project AOI v1 (2780.49 km²) built from OSM admin polygons + settlement/corridor buffers; canonical vectors from the pinned Geofabrik snapshot `zimbabwe-261230.osm.pbf` (MD5-verified, ODbL); SRTM elevation/hillshade (100 % AOI) and Sentinel-2 Harare 10 m imagery (77.1 % AOI — tile-footprint gaps documented) from BGS Zenodo 17425387 (range-extracted, CRC-verified); QGIS project `qgis/greater_harare.qgs` with 4 map exports; automated validation 0 errors / 2 coverage warnings. Zimbabwe Geoportal remained UNVERIFIED (Cloudflare challenge headless). Full evidence: `docs/reports/ACQUISITION_REPORT.md` and `docs/reports/VALIDATION_REPORT.md`.

Reproduce (needs GDAL 3.12, osmium-tool, QGIS 3.40; ~15 GB free disk):

```bash
bash scripts/run_all.sh --bundle   # OFFLINE: verifies both restored bundles FIRST, then builds (Ticket 006; never fetches)
bash scripts/run_all.sh --acquire  # first acquisition only: downloads pinned inputs and (re)writes acquisition pins
bash scripts/run_all.sh --full-bgs # --acquire plus the whole 6.6 GB BGS archive download + MD5 verify
# With the bundles restored into data/raw/ (Tickets 002/003), --bundle is the reproduce path:
python3 scripts/verify_source_bundle.py --root . --manifest data/source-bundle-manifest.json
python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json
```

Raw inputs live in `data/raw/`, derived products in `data/derived/` (both gitignored); tracked lightweight artefacts are the AOI GeoJSON, manifests, docs, scripts, QGIS project and PNG exports.

Ticket 002 (2026-12-31): the pinned BGS archive and dated Geofabrik PBF were reacquired, MD5/SHA-256-verified and preserved in a source bundle (`data/source-bundle-manifest.json`, deterministic bundle ID `rd-source-16b6e7d235af4ac68ad0ad6eb1131d41`; GitHub artifact `red-dust-source-bundle`, 90-day retention — see `docs/SOURCE_BUNDLE.md`). The ordinary ticket runner (`.github/workflows/opencode.yml`) now requires a `source_bundle_run_id` input, restores that exact artifact to `data/raw/` and verifies it before the agent starts (no re-download fallback). The reported GeoPackage CRS `unknown` defect was diagnosed as a nameless-but-valid SRS definition plus a validator that only printed `GetName()`; the pipeline now writes the named CRS `RD_GreaterHarare_TM_v1` (same parameters) and validation inspects the GeoPackage SQLite metadata tables directly. Evidence: `docs/reports/SOURCE_BUNDLE_REPORT.md`.

Ticket 003 (2026-12-31): regional land cover added from **ESA WorldCover 10 m 2021 v200** (CC BY 4.0; publisher tiles S18E030+S21E030 acquired unchanged into `data/raw/landcover/`, SHA-256-verified, bundle `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a` in `data/landcover-source-manifest.json` — separate artifact `red-dust-landcover-source-bundle`, see `docs/LANDCOVER_SOURCE_BUNDLE.md`). Canonical raster `data/derived/landcover_esa_worldcover_2021_v200_aoi.tif` (10 m, uint8 publisher codes, NoData 0, nearest-neighbour, metric CRS) covers the complete AOI (footprint 1.0000, valid-data 1.0000); Dynamic World (authenticated Earth Engine access), Copernicus CGLS (no verified headless access) and the Zimbabwe Geoportal (403 headless) were evaluated and rejected/unverified with evidence. QGIS layout 05 (`05_landcover_overview.png`) added, layouts 01–04 preserved. Validation: 0 errors (2 pre-existing imagery warnings), 37/37 tests pass. The processing workflow accepts an optional `landcover_bundle_run_id` to restore+verify that exact artifact fail-closed, and uploads it after a successful run. Evidence: `docs/reports/LANDCOVER_REPORT.md`.

Ticket 004 (2027-01-01): dedicated producer workflow `.github/workflows/landcover-source-acquisition.yml` added to publish `red-dust-landcover-source-bundle` independently (fetch/build/verify with the existing scripts, independent checksum + recomputed-bundle-ID confirmation before upload, 90-day retention, compression level 0, full step summary). Correction to the Ticket 003 status above: that producing run has **no** such artifact (GitHub loaded its workflow definition before the in-run upload-step edits) — do not use its run ID as `landcover_bundle_run_id`. The fetch script now also verifies pre-existing files against the tracked manifest's SHA-256 pins (same-size corrupt files are re-downloaded, changed publisher bytes fail closed). Local rerun reproduced bundle `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a` and the full test suite passes (53 tests, 1 QGIS skip); **actual artifact publication is UNVERIFIED until the dedicated workflow is dispatched in a separate run** after this commit — see `docs/reports/LANDCOVER_BUNDLE_PUBLICATION_REPORT.md` and `docs/LANDCOVER_SOURCE_BUNDLE.md`.

Ticket 005 (2027-01-01): evidence-backed **audit** of the current Greater Harare map (no canonical data changed). The pipeline was reproduced from the exact restored bundles (source run `53010516666`, land-cover run `53096199807`; validator 0 errors / 2 known imagery warnings; tracked outputs byte-identical) and the GeoPackage, rasters, QGIS project and all five canonical exports were inspected directly, with a nine-panel audit atlas in `qgis/audit/`. Headline findings: the canonical regional exports hide Goromonzi/Arcturus behind the legend box; the buildings layer has zero footprints within 3 km of the Goromonzi and Arcturus anchors in the pinned snapshot; `*_link` roads have no renderer category and are invisible on exports; and `run_all.sh` bundle mode can overwrite its own verification pins (MAP-013). Geometry/CRS/alignment verified sound. This does **not** mark the map ground-truth-verified or game-ready. Evidence: `docs/reports/MAP_AUDIT_REPORT.md`, machine-readable register `docs/reports/MAP_AUDIT_FINDINGS.json` (MAP-001…MAP-020), panels `qgis/audit/README.md`; reproduce checks with `python3 scripts/audit_map.py` and `QT_QPA_PLATFORM=offscreen python3 scripts/make_audit_panels.py`.

Ticket 006 (2027-01-01): first corrected, recognisable Greater Harare map from the same pinned bundles (source run `53010516666` / `rd-source-16b6e7d235af4ac68ad0ad6eb1131d41`; land-cover run `53096199807` / `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a`). Regional legends moved outside the map frame (Goromonzi/Arcturus visible everywhere); road renderer now covers every class present including `*_link`/`steps` with casings and a major→minor hierarchy; hierarchical haloed settlement labels persisted in the project; coverage layout draws explicit raster footprints; layout 02 is at native 10 m; new canonical layouts 06–10 cover the eastern corridor (Ruwa/Goromonzi/Arcturus), Norton/west, Chitungwiza/Epworth, Domboshava/north and lakes/terrain — all ten exports 3307×2338 px, inspected at full resolution. The Goromonzi/Arcturus building gap (MAP-006) is retained honestly: both pinned OSM sources have zero footprints within 3 km, so layout 06 shows labelled ESA WorldCover 2021 built-up **context** (10 m pixels, NOT footprints) and no geometry was fabricated. `run_all.sh` bundle mode now verifies both bundles before any mutating command and never fetches (MAP-013 fixed, regression-tested); workflow run-ID defaults/persistence verified unchanged. Evidence: `docs/reports/MAP_CARTOGRAPHY_REPORT.md`; definitions in `scripts/cartography.py`; Ticket 005 register preserved as history.

Reproduce land cover from a restored bundle (no re-download):

```bash
python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json
python3 scripts/build_landcover.py     # canonical raster + landcover_info.json
python3 scripts/validate.py            # includes land-cover bundle/raster/coverage checks
python3 -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen python3 scripts/make_qgis_maps.py   # QGIS project + exports incl. 05
```
