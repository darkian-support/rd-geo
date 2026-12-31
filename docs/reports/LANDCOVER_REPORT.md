# Land-Cover Report — Ticket 003 (2026-12-31)

Outcome: a defensible, complete-AOI categorical land-cover raster was
acquired from a single verified publisher source, preserved unchanged in
a separate source bundle, processed losslessly to the project metric CRS
with nearest-neighbour resampling, integrated into the QGIS project and a
new map export, and validated independently. Existing AOI, canonical OSM
vectors, elevation and imagery were rebuilt from the Ticket 002 source
bundle and are unchanged (same feature counts and raster coverage as
Ticket 002; the only validation warnings remain the two pre-existing
Sentinel-2 10 m footprint warnings). Items distinguish
verified / partial / blocked / unverified precisely; in particular the
GitHub artifact upload executes in the workflow after this agent session,
so its success is **not** claimed from inside the session (see §7).

Consumed BGS/OSM source bundle (Ticket 002): run ID `53010516666`,
artifact `red-dust-source-bundle`, bundle
`rd-source-16b6e7d235af4ac68ad0ad6eb1131d41`
(`data/source_bundle_consumption.json`), verified before processing with
`scripts/verify_source_bundle.py` — OK, 6 files. No BGS/OSM re-download.

## 1. Candidate audit (evidence from primary publisher/catalogue sources)

Probes were direct HTTP requests to documented publisher/catalogue
endpoints on 2026-12-31 (no browser, no web search). Detail is recorded
in `docs/SOURCES.md` (Source 004 and "evaluated and rejected" entries).

| Candidate | Product / version / period | Native resolution & grid | Legend / nodata | Access (headless, unauthenticated) | Licence (verified) | Verdict |
|---|---|---|---|---|---|---|
| **ESA WorldCover** | 10 m 2021 v200 (2020 v100 superseded); reference year 2021-01-01…12-31 | 1/12000° (~10 m nominal; ≈9.3×8.8 m at AOI lat), EPSG:4326 COG, 3×3° tiles 36000² | 11 classes (10 tree, 20 shrub, 30 grass, 40 crop, 50 built-up, 60 bare/sparse, 70 snow/ice, 80 water, 90 herbaceous wetland, 95 mangroves, 100 moss/lichen); NoData 0 (tile metadata) | Direct unauthenticated S3 tiles from publisher bucket (PUM §5.3 documents programmatic download); 2 tiles for AOI ≈353 MB | **CC BY 4.0** — PUM V2.0 §5.1, Zenodo 7254221 (`cc-by-4.0`), embedded tile `license=` metadata | **SELECTED** |
| Google/WRI Dynamic World | V1, per-scene 2015-06-27…present | 10 m, Sentinel-2 scene tiles (Earth Engine asset `GOOGLE/DYNAMICWORLD_V1`) | 9 classes + probabilities/labels | Canonical access requires authenticated Google Earth Engine — not available headless in the workflow, and interactive login is prohibited. No Dynamic World collection in Planetary Computer STAC (probed: 404) or Earth Search (404) | CC BY 4.0 per Earth Engine Data Catalog page (fetched directly) | Rejected for this run: licence fine, access infeasible unauthenticated; also a per-scene time series needing a compositing decision, not a single consistent reference-year map |
| Copernicus Global Land Cover (CGLS) | Dynamic Land Cover 2015–2019 family; LC100-class products referenced on CLMS site | Nominal 100 m class for LC100 (coarser than WorldCover) | Product-specific legends not verifiable in this run | CGLS catalogue host (`catalogue.cgls.copernicus.eu`) did not resolve from the runner; Copernicus Data Space STAC collection list (built/probed directly) contains no land-cover collection; no unauthenticated tile endpoint was verified | UNVERIFIED in this run (could not be read from a primary product page) | Rejected: no verified headless access; coarser nominal resolution |
| Zimbabwe Geoportal (zimgeoportal.org.zw) | — | — | — | Re-probed 2026-12-31: HTTP 403 (Cloudflare challenge), 4,911 B — same blocker as Tickets 001/002 | UNVERIFIED | Rejected/blocked: no dataset page or licence readable headlessly; no endpoint guessed, no access control bypassed |

Selection rationale: WorldCover 2021 v200 is the only candidate with
**verified** CC BY 4.0 terms, complete AOI coverage by two publisher
tiles, ~10 m native resolution and unauthenticated direct download.
v200 supersedes 2020 v100 (PUM V2.0 §2 and PVR report slightly improved
grassland/cropland/water accuracy for v200). Temporal limitation: the
product represents calendar year 2021, earlier than the 2025 imagery and
2026 OSM snapshot — recorded as a limitation, not hidden.

## 2. Acquisition and provenance (VERIFIED locally)

Disk before downloads: 145 GB total, 75 GB free (runner). Tiles are
small (353 MB total); resumable `curl -C -` used.

| File (under `data/raw/landcover/`) | Publisher URL | Bytes | SHA-256 (local) | HTTP Last-Modified / ETag (recorded, not a checksum) |
|---|---|---|---|---|
| `ESA_WorldCover_10m_2021_v200_S18E030_Map.tif` | `https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_S18E030_Map.tif` | 167,873,915 | `904b6e514589b0f71f5e568277d461180eb14f1524780fa09b70067fa7cef4bb` | Wed, 26 Oct 2022 12:48:11 GMT / `"2bee4fdd352deff151c8d7f1af5fbaab-21"` |
| `ESA_WorldCover_10m_2021_v200_S21E030_Map.tif` | `…/map/ESA_WorldCover_10m_2021_v200_S21E030_Map.tif` | 185,331,883 | `90e57700f99c3edbc87302866aa1fb6ab4c755f39fc95d8e13373352e2c9f5c9` | Wed, 26 Oct 2022 12:43:17 GMT / `"dda6276cf791202bc7924c266495aa39-23"` |
| `WorldCover_PUM_V2.0.pdf` | `…/v200/2021/docs/WorldCover_PUM_V2.0.pdf` | 4,102,952 | `4301a3d95260d88bd4315f43ccf2a12ef74ad391109b9f36e22b6e51d8490107` | Fri, 28 Oct 2022 11:14:54 GMT |
| `esa_worldcover_grid.geojson` | `…/v200/2021/esa_worldcover_grid.geojson` | 543,674 | `eeb5074bf182c411b3872b2494f6514401ecd9ba8ba0c353fe282f1e2b822f5b` | Mon, 06 Mar 2023 13:18:28 GMT |

- Tile selection: publisher grid (`ll_tile` 3×3° cells) intersected with
  AOI bounds (lon 30.5868…31.4533, lat −18.1020…−17.5473) → S18E030
  (30–33°E, −18…−15°) plus S21E030 (30–33°E, −21…−18°; AOI southern tip
  crosses −18°). Cross-checked against Planetary Computer STAC
  `esa-worldcover` item search for the AOI bbox (same two 2021 tiles,
  36000×36000, transform 1/12000°, nodata 0).
- Downloaded 2026-12-31 ~18:39Z with resumable curl; sizes verified
  against HTTP Content-Length; `scripts/fetch_landcover.py` recorded
  HEAD metadata + SHA-256 at 18:40:51Z (`data/landcover_acquisition.json`,
  "present-size-matches" — no second download). Original bytes preserved
  unchanged in gitignored `data/raw/landcover/`.
- Embedded tile metadata cross-checked by the manifest builder and
  agreeing with the PUM: `license=CC-BY 4.0 - https://creativecommons.org/licenses/by/4.0/`,
  `copyright=ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium`,
  `product_version=V2.0.0`, `product_crs=EPSG:4326`, `time_start=2021-01-01…`,
  11-class `legend=`, NoData 0, Byte palette COG.
- No publisher checksum is published for individual S3 tiles (Zenodo
  7254221 publishes MD5s only for 60° macrotiles, which were not
  downloaded); ETags are multipart and recorded as HTTP metadata only.
  Local SHA-256 is the integrity anchor (recorded in the manifest).

Bundle: `data/landcover-source-manifest.json`, deterministic
`bundle_id` **`rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a`**, schema
1.0.0, verifier `scripts/verify_landcover_bundle.py` → OK (4 files).

## 3. Canonical raster (VERIFIED)

`scripts/build_landcover.py` (verifies the bundle first, fail closed) →
`data/derived/landcover_esa_worldcover_2021_v200_aoi.tif` (gitignored):

- 9625×6591 px, 1 band, uint8 (Byte), NoData 0, CRS
  `RD_GreaterHarare_TM_v1` (named custom TM, same definition as all
  project outputs), pixel size 10.0×10.0 m, geotransform
  (−56617.291, 10, 0, 35719.332, 0, −10).
- **Nearest-neighbour resampling only** (`gdalwarp -r near` equivalent via
  API; recorded command in `landcover_info.json`). Native grid
  1/12000° EPSG:4326 (≈9.3×8.8 m at AOI latitude) → 10 m metric output;
  no finer detail is invented. COG layout, DEFLATE, BLOCKSIZE 512,
  overviews AUTO with NEAREST resampling. Embedded tags: product,
  licence, attribution, source tiles, bundle ID, resampling.
- Source class codes preserved losslessly; mapping to the publisher
  legend is in `scripts/landcover.py` and `landcover_info.json`.
- Coverage measured independently on a rasterized AOI mask at output
  resolution (27,804,863 AOI pixels): **geometric footprint 1.0000** and
  **valid-data 1.0000** — complete-AOI coverage, status ok. NoData (0)
  is explicit and distinct from every legend class; valid-data and
  footprint fractions are reported separately (here both 100%).

GDAL used: 3.12.2 (`gdal.VersionInfo` 3120200), Python 3.14.4, QGIS
3.40.15 headless for project/exports (same toolset as Tickets 001/002;
installed in this runner via apt and recorded during execution).

Per-class AOI counts (raster-derived estimates from 10 m pixel counts,
0.0001 km² per pixel — **not** surveyed ground truth):

| Code | Class | Pixels in AOI | Area km² (est.) |
|---|---|---|---|
| 10 | Tree cover | 4,870,247 | 487.02 |
| 20 | Shrubland | 2,874,408 | 287.44 |
| 30 | Grassland | 8,469,987 | 847.00 |
| 40 | Cropland | 7,481,817 | 748.18 |
| 50 | Built-up | 3,504,691 | 350.47 |
| 60 | Bare / sparse vegetation | 149,808 | 14.98 |
| 80 | Permanent water bodies | 391,098 | 39.11 |
| 90 | Herbaceous wetland | 62,776 | 6.28 |
| — | (70 snow/ice, 95 mangroves, 100 moss/lichen: not observed in AOI) | 0 | 0.00 |

AOI pixel total 27,804,832 px ≈ 2780.48 km², consistent with AOI v1
area 2780.49 km² (mask-edge pixels account for the 0.01 km² difference).

## 4. QGIS integration (VERIFIED)

`scripts/make_qgis_maps.py` now adds the land-cover layer (only when the
raster exists) as an independent, toggleable layer
"Land cover ESA WorldCover 2021" with a paletted renderer: all 11
publisher classes with PUM RGB colours and readable labels
(`10 Tree cover` … `100 Moss and lichen`), NoData transparent
(`nodataColor (0,0,0,0)`). Style also saved to
`qgis/styles/landcover_esa_worldcover_2021_v200.qml`. Relative paths
(`../data/derived/…`) resolve on reopen; headless reopen verified: see
§5. Existing layouts 01–04 are preserved unchanged in concept and
regenerated; new layout **05_landcover_overview** (A3 @200 dpi,
`qgis/exports/05_landcover_overview.png`) shows the categorical base with
settlement labels, red project-AOI boundary, legend (all 11 classes),
scale bar, north arrow, CRS line and full ESA + OSM attribution. It was
inspected visually after export (legend fits the page; classes match the
raster, e.g. built-up (50, red) over Harare/Chitungwiza/Ruwa/Norton,
water (80, blue) at Lake Chivero/Lake Manyame).

## 5. Validation and tests (VERIFIED)

- `scripts/validate.py` now includes a land-cover section:
  bundle verification (when the manifest is present), GDAL inspection of
  the raster (1 band, Byte, CRS = project TM with parameter checks,
  10 m pixels, NoData 0), observed classes ⊆ legend ∪ {0}, and AOI
  footprint/valid coverage on a rasterized mask with documented
  thresholds (footprint <100% → error; valid <99% → error; 99–100% →
  warning). Result this run: **0 errors, 2 warnings** — both warnings are
  the pre-existing Sentinel-2 10 m/rgb8 AOI-sampling warnings (77.1/77.2%);
  land cover: footprint 1.0, valid 1.0, status ok.
  See `docs/reports/VALIDATION_REPORT.md` (regenerated).
- Regression tests: `python3 -m unittest discover -s tests -v` →
  **37/37 pass** (14 pre-existing + 23 new in `tests/test_landcover.py`):
  valid/missing/checksum/size bundle cases, licence-not-CC-BY,
  wrong legend, invalid nodata, product-tile-without-file; synthetic
  GDAL rasters for missing CRS, wrong CRS, unknown class (77), missing
  NoData, invalid NoData value, wrong dtype, wrong pixel size;
  incomplete-footprint and NoData-in-AOI coverage failures; coverage
  threshold logic; and a PyQGIS load test (skipped without PyQGIS or the
  derived raster) asserting the saved project opens with 15 valid layers,
  the paletted land-cover layer with 11 classes and transparent NoData.
  Unit tests use small synthetic fixtures only — no source download.
- Regression on existing products: canonical vectors rebuilt from the
  pinned bundle reproduce Ticket 002 counts exactly (roads 40,858;
  buildings 428,120; etc.; 0 invalid geometries; CRS metadata OK), AOI
  unchanged (2780.49 km², all 8 settlements inside), elevation/hillshade/
  50 m imagery AOI fractions 1.000, 10 m imagery 0.771 (documented
  footprint). No existing geometry, CRS or attribution was changed.

## 6. Workflow / artifact lifecycle (VERIFIED in workflow definition)

`.github/workflows/opencode.yml` now has an optional
`landcover_bundle_run_id` input (default `''`):

- When supplied: numeric validation, `actions/download-artifact@v4` of
  `red-dust-landcover-source-bundle` from that exact run in the same
  repository, restore to `data/raw/landcover/` + manifest, verify with
  `scripts/verify_landcover_bundle.py` before the agent starts —
  fail closed, no fallback. Consumption recorded in
  `data/landcover_bundle_consumption.json` and the step summary.
  Permissions remain minimum (`contents: write`, `actions: read`).
- When omitted: no land-cover download is attempted (this ticket's
  first acquisition run).
- After a successful agent run, if a valid land-cover manifest exists,
  it is re-verified and the actual raw tiles + manifest + provenance
  documents are uploaded as `red-dust-landcover-source-bundle`
  (90-day retention, compression level 0; derived rasters excluded).
  The step summary reports artifact name, bundle ID and producing run
  ID, and notes that later tickets pass that run ID as
  `landcover_bundle_run_id`. Existing `red-dust-source-bundle` and
  `red-dust-geographic-map-products` behaviour is unchanged. No run ID
  is hardcoded in repository files.

## 7. Acceptance criteria status

| # | Criterion | Status |
|---|---|---|
| 1 | Candidate families evaluated with evidence | **VERIFIED** (§1) |
| 2 | One canonical source selected, verified coverage/resolution/version/licence/attribution | **VERIFIED** — ESA WorldCover 2021 v200, CC BY 4.0 |
| 3 | Actual source files acquired, checksummed, preserved unchanged | **VERIFIED** (§2) |
| 4 | Fail-closed manifest verifier + reproducible pipeline | **VERIFIED** (§2, §5) |
| 5 | Complete-AOI categorical raster (or evidence-backed blocker) | **VERIFIED** — footprint 1.0000, valid 1.0000 (§3) |
| 6 | Source codes retained, nearest-neighbour, explicit nodata | **VERIFIED** (§3) |
| 7 | Styled and integrated into QGIS + new map export | **VERIFIED** (§4) |
| 8 | Automated validation + regression tests for listed conditions | **VERIFIED** (§5) |
| 9 | Existing vector/elevation/imagery intact, validation passes | **VERIFIED** (§5; 0 errors, 2 pre-existing warnings) |
| 10 | Separate `red-dust-landcover-source-bundle` with actual raw data uploaded successfully | **PARTIAL/UNVERIFIED from inside the agent** — files validated locally at every upload path; the upload step runs in the workflow after this session. Expected payload ≈358 MB. |
| 11 | Workflow can optionally restore+verify exact artifact via `landcover_bundle_run_id`, fail closed | **VERIFIED** in workflow definition (§6; YAML parsed, inputs/conditions checked) |
| 12 | Reports state exactly acquired/produced/tested/warned/rejected/blocked | This report |

**Partial:** criterion 10 (artifact upload outcome pending the workflow
step after this session). **Blocked:** none for the selected product.
**Unverified (documented, unchanged):** Zimbabwe Geoportal (403
headless); Copernicus CGLS product pages/access routes (catalogue host
unresolvable, no STAC collection found). **Known limitation:** land
cover represents 2021, while imagery is 2025 and OSM is 2026 — class
change since 2021 is not represented; areas are raster estimates, not
ground truth; WorldCover class confusions documented in PUM V2.0 §4
(e.g. agriculture vs herbaceous wetland) may occur locally.

## 8. Reproduce

```bash
# From a restored source bundle + land-cover bundle (no re-download):
python3 scripts/verify_source_bundle.py --root . --manifest data/source-bundle-manifest.json
python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json
bash scripts/run_all.sh        # bundle mode incl. land-cover build + validation + QGIS
python3 -m unittest discover -s tests -v
# First acquisition instead of a restored land-cover bundle:
python3 scripts/fetch_landcover.py
python3 scripts/build_landcover_bundle_manifest.py
python3 scripts/build_landcover.py
```

Open `qgis/greater_harare.qgs` in QGIS 3.40 (land-cover layer
"Land cover ESA WorldCover 2021", layout `05_landcover_overview`).
