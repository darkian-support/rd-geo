# Source Bundle Report — Ticket 002 (2026-12-31)

Outcome: the pinned Ticket 001 sources were reacquired byte-for-byte, verified, and preserved locally in `data/raw/` with a deterministic-verifiable bundle manifest ready for the `red-dust-source-bundle` artifact upload. The GeoPackage `unknown` CRS report was diagnosed (nameless-but-valid SRS definition + validator printing only `GetName()`), the pipeline now writes the named CRS `RD_GreaterHarare_TM_v1`, and validation inspects the GeoPackage SQLite metadata directly. Canonical layers were rebuilt from the preserved sources with **identical per-layer feature counts, geometry validity, AOI and raster coverage** to Ticket 001. Items below distinguish verified / partial / blocked / unverified precisely — in particular, the GitHub artifact upload itself is a workflow step that runs after this agent session, so its outcome is **not** claimed here.

## Part A — Reacquisition and preservation (VERIFIED locally)

Disk checked before downloading: 145 GB total, 86 GB free (recorded in `tool-versions.json` from Ticket 001; rechecked 72–86 GB free throughout).

| File | Pinned identity | Re-verification (this run) | Result |
|---|---|---|---|
| `data/raw/zimbabwe_open_gis_data.zip` | Zenodo 17425387 v2 (index 2, `is_last: true`), 6,638,135,411 B, publisher MD5 `6564430f3f60e86791c649362ef39c2a` | Live Zenodo API (`data/raw/zenodo_17425387_record.json`) still returns identical size/MD5/version; file downloaded by parallel HTTP-Range chunks (resumable per chunk, 429-backoff; single-stream equivalent is `curl -C -` in `scripts/fetch_sources.py`) and assembled; local MD5 == publisher; ZIP64 inventory: 28 entries, names match `data/bgs_file_manifest.json` exactly, 12,387,231,670 B uncompressed | **VERIFIED** — SHA-256 `3e1c154124c540eb6250c66cace2db9b393bc03fdc0c4b4e3711a005a2ba6dc4` |
| `data/raw/zimbabwe-261230.osm.pbf` | Dated Geofabrik snapshot (not `latest`), 182,821,582 B, MD5 `defa78825cf42ffc3e28c6bb6583bca5` | Dated URL HEAD: Content-Length 182,821,582, Last-Modified `Wed, 30 Dec 2026 23:53:50 GMT`; dated `.md5` sidecar == local MD5; osmium header seq 3741, `osmosis_replication_timestamp=2026-12-30T21:21:26Z` | **VERIFIED** — SHA-256 `2f08e41e90b87ad5607e21095302770e1f1e7f44ef618a14f24b040a3fadb6f5` |

Notes:
- The full BGS archive was **not** extracted wholesale for preservation; only the pipeline's selected entries were extracted locally for the canonical rebuild (SRTM, Harare 10 m + aux/ovr, national 50 m img/hdr/aux, BGS OSM GPKG, READMEs) into gitignored `data/raw/bgs_extracted/`.
- `data/manifest.json` correction: Geofabrik `http_last_modified` updated from the Ticket 001 redirect-chain header (`23:28:43 GMT`) to the dated-URL HEAD value observed this run (`23:53:50 GMT`, consistent with `docs/SOURCES.md`).
- Raw files remain gitignored (`/data/raw/`); no raw/derived GIS data is committed.

## Source bundle manifest and artifact (VERIFIED locally / upload UNVERIFIED from inside agent)

- `data/source-bundle-manifest.json` (schema 1.0.0): `bundle_id` **`rd-source-16b6e7d235af4ac68ad0ad6eb1131d41`** — deterministic: `rd-source-` + first 32 hex chars of SHA-256 over canonical JSON of pinned source identities (ids, pinned versions, sizes, MD5s, SHA-256s); not time- or run-derived. Built by `scripts/build_source_bundle_manifest.py` (refuses to write on any size/checksum mismatch).
- Contents (6.820 GB total): the two original source files above plus `zenodo_17425387_record.json`, `bgs_file_manifest.json`, `manifest.json`, `tool-versions.json` (all hashed in the manifest), and `docs/SOURCES.md` + `docs/SOURCE_BUNDLE.md` shipped unhashed in the artifact. No derived GeoPackages/rasters/caches/duplicates.
- Verifier: `python3 scripts/verify_source_bundle.py --root . --manifest data/source-bundle-manifest.json` → **OK** (run this session against the real 6.8 GB bundle). Tests: 14/14 pass (`python3 -m unittest discover -s tests -v`): valid bundle, missing file, wrong checksum, wrong size, unsupported schema, missing required source id; CRS missing/mismatched/valid cases below.
- **Artifact upload: UNVERIFIED from within this session.** `.github/workflows/source-acquisition.yml` validates the bundle and uploads it as `red-dust-source-bundle` (retention 90 days, `compression-level: 0`, `if-no-files-found: error`) only after this agent step succeeds. Local pre-upload validation passes and every upload path exists; the actual uploaded artifact size/outcome can only be confirmed in that workflow run. Retention is 90 days and is not permanent archival storage (see `docs/SOURCE_BUNDLE.md`).

## Part B — GeoPackage CRS diagnosis and repair (VERIFIED)

**Diagnosis.** Reproducing the Ticket 001 write path (`ogr2ogr -t_srs <bare PROJ string>`) shows GDAL stores a complete, correct SRS: `gpkg_spatial_ref_sys` row `srs_id=100000`, definition `PROJCS["unknown", …, PROJECTION["Transverse_Mercator"], PARAMETER["latitude_of_origin",-17.85], PARAMETER["central_meridian",31.1], PARAMETER["scale_factor",1], false_easting/northing 0, UNIT["metre",1]]`, with matching `gpkg_contents.srs_id` and `gpkg_geometry_columns.srs_id`. The defect was twofold: (1) the stored CRS **name** is literally `unknown`, and (2) `scripts/validate.py` reported only `SpatialReference.GetName()` (→ `unknown`) and never hard-failed on missing CRS despite its docstring. Coordinates were always in the intended custom TM (e.g. Harare node 282335934 stored at (−5757.55, 2016.50) m, back-transforming to exactly 31.045686, −17.831773).

**Repair (no coordinates changed).**
1. `scripts/metric_crs.py`: single named-CRS definition `RD_GreaterHarare_TM_v1` (named WKT1, parameters identical to the documented PROJ string). `build_aoi.py`, `extract_osm_canonical.py`, `build_rasters.py`, `make_qgis_maps.py` now write this named CRS (GDAL/OGR-supported `-t_srs`/WKT operations; no ad-hoc SQL).
2. `scripts/gpkg_crs.py` (stdlib SQLite): per-layer checks of `gpkg_spatial_ref_sys`/`gpkg_contents`/`gpkg_geometry_columns` — srs_id defined and consistent, definition present, Transverse Mercator parameters, metre unit, WGS 84 datum vs expected values. `scripts/validate.py` uses it, reports the descriptive label (never bare `unknown` for a valid CRS), warns on unnamed-but-correct definitions, and **hard-fails** on missing/mismatched metadata.
3. `canonical.gpkg` **rebuilt** from the preserved PBF via the existing reproducible pipeline (AOI → canonical → rasters → compare → validate; plus regenerated QGIS project/exports).

**Evidence on the rebuilt bundle** (`data/derived/canonical.gpkg`, gitignored):
- SQLite: all 10 layers `srs_id=100000` in both `gpkg_contents` and `gpkg_geometry_columns`; `srs_name=RD_GreaterHarare_TM_v1`; definition contains the exact TM parameters.
- GDAL/OGR: every layer `GetName()='RD_GreaterHarare_TM_v1'`, proj4 identical to the documented string; rasters likewise named.
- QGIS 3.40.15 headless: direct GeoPackage layers **and** the regenerated project `qgis/greater_harare.qgs` (the old saved project embedded the previous unnamed CRS per layer — regeneration was required and done) report `RD_GreaterHarare_TM_v1` for all 14 project layers, all valid.
- Counts/geometry unchanged vs Ticket 001 validation table: roads 40,858; railways 386; buildings 428,120; waterways 868; water bodies 629; landuse/natural 2,049; POIs 1,722; settlements 124; admin 14; AOI 1 (sum 474,771 — Ticket 001 prose said 474,802; per-layer iterated counts are identical, the prose total was arithmetic). Invalid geometries 0 in all layers; duplicates 0; AOI area 2780.485888895362 km², bbox and all 8 settlement checks identical; `data/aoi_project_v1.geojson` rebuilt byte-identical (no git diff). Raster fractions unchanged: elevation/hillshade/50 m 1.000, 10 m imagery 0.771 (documented tile-footprint gap; warnings retained, not hidden).
- Regression tests (`tests/test_gpkg_crs.py`): missing-CRS (srs_id 0) fails; missing SRS row fails; contents/geometry srs mismatch fails; one EPSG:4326 layer among custom-TM layers fails; valid named custom CRS passes (SQLite-built and GDAL-built fixtures); unnamed-but-valid definition passes with warning and a parameter-derived label. **14/14 tests pass** (bundle + CRS suites).

## Part C — Processing runner consumes preserved bundles (VERIFIED in workflow definition)

`.github/workflows/opencode.yml` (scaffolded pre-Ticket-002, completed/verified this run):
- `source_bundle_run_id` is a **required** input (validated numeric); before OpenCode starts it downloads artifact `red-dust-source-bundle` from that exact run ID in the same repository via `actions/download-artifact@v4` with `GITHUB_TOKEN`, restores to `data/raw/zimbabwe_open_gis_data.zip` + `data/raw/zimbabwe-261230.osm.pbf` (+ manifests), and runs `scripts/verify_source_bundle.py` — fail closed on any missing/mismatched item.
- No re-download fallback: the agent prompt now mandates using the restored bundle and forbids re-downloading the national datasets.
- Consumption is recorded in `data/source_bundle_consumption.json` (run ID, artifact name, `bundle_id`), the workflow step summary, and the agent prompt.
- Permissions are minimum: `contents: write` (checkpoint publication) + `actions: read` (artifact download). Derived map products upload as the separate `red-dust-geographic-map-products` artifact.
- Supporting reproducibility fixes: `scripts/fetch_sources.py` pins the dated Geofabrik snapshot + dated MD5 sidecar (no silent `latest` substitution); `scripts/run_all.sh` verifies the bundle and extracts BGS entries from the local ZIP when present.

## Part D — Tests, documentation, evidence

Added `scripts/verify_source_bundle.py`, `scripts/build_source_bundle_manifest.py`, `scripts/gpkg_crs.py`, `scripts/metric_crs.py`, `tests/test_verify_source_bundle.py`, `tests/test_gpkg_crs.py`, `docs/SOURCE_BUNDLE.md`; updated `README.md`, `docs/SOURCES.md`, `docs/DATA_MODEL.md`, `docs/GEOGRAPHIC_SCOPE.md`, `docs/reports/VALIDATION_REPORT.md` (regenerated by `scripts/validate.py`: 0 errors, 2 documented coverage warnings). QGIS project + 4 PNG exports regenerated with the named CRS. All tracked documentation/manifests agree; raw files and derived GIS data remain gitignored.

## Acceptance criteria status

| # | Criterion | Status |
|---|---|---|
| 1 | Exact BGS + dated PBF reacquired, verified vs publisher size/checksums | **VERIFIED** (above) |
| 2 | Both originals + metadata in `red-dust-source-bundle` artifact (not just manifest/derived) | **PARTIAL** — files validated locally and present at every upload path; upload executes in the workflow after this session (see UNVERIFIED note) |
| 3 | Manifest has SHA-256, pinned identities, licences/attributions; passes verifier | **VERIFIED** |
| 4 | Artifact uploads, 90-day retention, report size/outcome | **UNVERIFIED** from inside agent (workflow step pending; expected payload 6,820,972,010 bytes before artifact packaging) |
| 5 | Runner accepts source run ID, downloads exact artifact, verifies pre-agent, no fallback | **VERIFIED** (workflow definition; YAML parsed, inputs/permissions checked) |
| 6 | CRS diagnosis evidence-based; all 10 layers correct in SQLite/GDAL/QGIS | **VERIFIED** (plus validator + pipeline naming fix) |
| 7 | Missing/mismatched CRS tests fail; valid custom CRS passes | **VERIFIED** (tests pass as designed) |
| 8 | Counts, geometries, raster alignment, AOI correct after rebuild | **VERIFIED** (identical per-layer counts/coverage; AOI byte-identical) |
| 9 | Map products reproducible from pinned sources | **VERIFIED** (full rebuild executed this run: AOI/canonical/rasters/QGIS) |
| 10 | Scripts/tests/docs committed; no raw/large GIS in Git | **VERIFIED** at commit time (see git log; publisher workflow owns push) |
| 11 | Final report distinguishes verified/partial/blocked/unverified | This report |

**Blocked:** none for Ticket 002 scope. **Unverified (pre-existing, out of scope):** Zimbabwe Geoportal remains UNVERIFIED (Cloudflare challenge headless; unchanged from Ticket 001). **Partial (pre-existing):** Sentinel-2 10 m coverage 77.1 % of AOI (tile footprint; 50 m context fills the rest at coarse resolution).

## Reproduce

```bash
python3 scripts/verify_source_bundle.py --root . --manifest data/source-bundle-manifest.json
python3 -m unittest discover -s tests -v
bash scripts/run_all.sh   # bundle mode: verifies, extract-needed, AOI → canonical → rasters → validate → QGIS
```
