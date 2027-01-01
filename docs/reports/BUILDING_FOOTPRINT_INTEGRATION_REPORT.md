# Building Footprint Integration Report (Ticket 007)

Date: 2027-01-01. Producer: `scripts/build_buildings_enriched.py` over the
pinned OSM canonical layer plus Google Open Buildings V3 tile 193.
Machine-readable metrics: `data/derived/building_integration_info.json`
(gitignored derived store; numbers below are copied from it after the
final pipeline run). Visual products: `qgis/exports/01..12_*.png`.

## Consumed pinned bundles (restored and verified before the agent ran)

| Bundle | Run id | Artifact | Bundle id | Manifest |
|---|---|---|---|---|
| Source (BGS/OSM) | 53010516666 | `red-dust-source-bundle` | `rd-source-16b6e7d235af4ac68ad0ad6eb1131d41` | `data/source-bundle-manifest.json` |
| Land cover | 53104845426 | `red-dust-landcover-source-bundle` | `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a` | `data/landcover-source-manifest.json` |
| Buildings (produced this run) | (workflow producing run; see §7) | `red-dust-building-source-bundle` | `rd-buildings-1cd686dbd35f6ca5281ac87da8384361` | `data/building-source-manifest.json` |

The AOI (`data/aoi_project_v1.geojson`, 2,780.49 km², EPSG:4326 bounds
30.5868…31.4533°E, −18.1020…−17.5473°) and the pinned OSM snapshot
(`zimbabwe-261230.osm.pbf`, 2026-12-30, ODbL) were used unchanged. The
existing OSM `buildings` layer (428,120 features) is **not** modified by
this ticket: validation asserts the enriched layer's OSM-origin
`source_feature_id` set is exactly the canonical `buildings.osm_id` set.

## 1. Candidate comparison (measured 2027-01-01)

All counts below were measured in this run by direct publisher downloads
(microsoft/overture extracts were evaluation downloads in scratch space,
not bundle inputs; their hashes are recorded here and in `docs/SOURCES.md`).

| Candidate | Publisher release | AOI footprints (measured) | Confidence field | Licence (publisher text) | Decision |
|---|---|---|---|---|---|
| Pinned OSM (existing) | Geofabrik `zimbabwe-261230` (2026-12-30) | 428,120 in AOI; **0 within 3 km of Goromonzi and Arcturus** | — (mapped tags) | ODbL 1.0 | kept unchanged as canonical layer |
| **Google Open Buildings V3 tile 193** | v3, inference 2023-05; explicit `ZWE Zimbabwe` in FAQ country list | **1,317,912** valid AOI-intersecting (all confidences); **908,761** at ≥0.755 (cell-193 90%-precision threshold) | per-footprint `confidence` [0.65,1.0] + per-cell precision thresholds | dual **CC BY 4.0 / ODbL v1.0 (user's choice)** — CC BY 4.0 elected here | **SELECTED (sole external source)** |
| Microsoft Global ML (legacy Zimbabwe) | `legacy-2026-02-03` GeoParquet via Planetary Computer STAC, 6,524,553 nationwide | 775,621 AOI-intersecting | **NULL for all AOI rows** (confidence & height) in the legacy file | **discrepancy**: publisher GitHub README says CDLA Permissive 2.0; Planetary Computer STAC says ODbL-1.0 — unresolved, none inferred | rejected (fewer footprints, no usable confidence, unresolved licence) |
| Overture Maps Buildings | release **2026-12-16.0** (STAC `latest` at acquisition), schema 2.1.0 | 1,060,177 AOI-intersecting (OSM-sourced 428,100; Google 554,940; Microsoft 77,137) | retained for Google-sourced rows only in samples (Microsoft/OSM null) | theme **ODbL** (per-source lines on attribution page) | rejected as primary (conflated derivative; external-only 632,077 < direct Google kept set; OSM geometry from a different ingest; preserving partitions unchanged would bundle ~520 MB files) |

Sensitivity of the Google set to the confidence threshold (AOI-intersecting
valid footprints): ≥0.657 (80% precision estimate) 1,293,376; ≥0.697 (85%)
1,150,657; **≥0.755 (90%) 908,761** (selected). The 90% level follows the
publisher's own recommendation for adding detections to OSM-quality data
("filtering out building detections that have a confidence score below the
estimated 90% precision threshold"). These percentages are publisher
cell-level estimates (cell 193 `num_samples` 27,953), not Harare ground
truth.

## 2. Acquisition and building source bundle

One publisher file covers the AOI: S2 level-4 tile **193** selected by
intersecting the publisher `tiles.geojson` index with the AOI bounds.
Preserved unchanged under `data/raw/buildings/` (see
`docs/BUILDING_SOURCE_BUNDLE.md` for the full contents table, restoration
and verification):

- `193_buildings.csv.gz` — 1,001,652,343 B; publisher MD5
  `05132c058e10d7e1642e4fa93ba7554c` (GCS JSON metadata, matches local
  MD5); local SHA-256
  `8ad1dd5aaf84c31e2b556a7f89165fdd9fff0bdc54b8a11cc2004d6ea22e059c`.
- `score_thresholds_s2_level_4.csv`, `tiles.geojson`, documentation page.

Bundle `rd-buildings-1cd686dbd35f6ca5281ac87da8384361` (deterministic,
independently recomputed by `scripts/verify_building_bundle.py`).
Retrieval 2027-01-01 via unauthenticated HTTPS
(`scripts/fetch_buildings.py`, disk-checked, resumable). Commercial game
use of the Google portion is permitted under the elected CC BY 4.0 with
attribution; ODbL obligations on the OSM portion for downstream game
redistribution remain an unresolved legal question (§9) — no combined
single licence is claimed.

## 3. Integration method

`scripts/build_buildings_enriched.py` (full pipeline: `scripts/run_all.sh
--bundle` verifies all three bundles first, then builds):

1. Verify building bundle; load AOI + anchors (metric CRS
   `RD_GreaterHarare_TM_v1`) and the unchanged OSM `buildings` layer.
2. Stream the preserved tile CSV (10,699,257 rows) in file order;
   centroid prefilter to the AOI bbox +0.05° (exact AOI intersection
   follows), parse WKT → metric CRS, validate, clip to AOI.
   Measured: 1,560,004 bbox candidates; 242,092 outside the AOI after
   intersection; **0 invalid-before-repair, 0 repaired, 0 invalid
   geometries** among AOI candidates (all 1,317,912 valid).
3. Confidence policy: keep ≥ cell-193 90%-precision threshold **0.755**
   (908,761 kept); 409,151 below-threshold rows go to
   `building_exclusions` with confidence/threshold/reason. Nothing is
   silently discarded; the tile itself is preserved in the bundle.
4. Conflation vs OSM (deterministic): `overlap_small = intersection /
   min(google, osm area)` on AOI-clipped metric geometries. Same
   building iff `overlap_small ≥ 0.75`, or `≥ 0.50` with centroid
   distance ≤ `max(3 m, 0.10·√min_area)`. Best match per Google row by
   overlap desc, distance asc, OSM ref asc. OSM geometry wins; Google
   ids retained in `duplicate_source_refs` / external `dup_osm_id`.
   Calibration (measured pairs, same house in both sources): IoU
   0.70 / overlap 0.83 / centroid Δ1.8 m; IoU 0.67 / 0.96 / 0.8 m;
   IoU 0.42 / 0.59 / 2.9 m — IoU ≥ 0.5 alone misses the third pattern,
   while distinct neighbouring buildings have near-zero overlap.
   (Recorded honestly: an early IoU-only attempt matched 0 rows because
   the helper's union omitted the intersection subtraction — caught by
   the `iou(identical)=1` unit test, fixed, and replaced by this rule;
   the overlap rule itself was sample-validated before the final run.)
5. Write `buildings_external_google_v3` (908,761), `buildings_enriched`
   (schema in `docs/DATA_MODEL.md`), `building_exclusions` (409,151
   centroid points) into `canonical.gpkg` in per-layer transactions.
   No heights/floors/materials/uses/dates are inferred.

Dedup outcome: **223,761 Google rows matched to 213,701 OSM buildings**
(matched-pair IoU mean 0.53, min 0.0003 — strong-containment matches
where a small Google polygon lies inside a large OSM complex — max
0.999); **685,000 Google-only** footprints enter the enriched layer.

## 4. Coverage results

AOI totals: OSM 428,120 → Google raw valid 1,317,912 → Google kept
908,761 → **enriched 1,113,120** (428,120 OSM-origin + 685,000
Google-only), a 2.60× increase in footprint count. Count alone is not
accuracy (see §9); the defensible claim is measured coverage of
source-derived footprints with per-row provenance.

Centroid-within-3 km of settlement anchors (overlapping circles;
Ticket-005-comparable definition):

| Anchor | OSM (pinned) | Google raw | Google kept ≥0.755 | Enriched |
|---|---|---|---|---|
| Harare | 8,827 | 35,258 | 23,526 | 26,619 |
| Chitungwiza | 35,438 | 55,303 | 39,890 | 54,099 |
| Epworth | 25,825 | 55,191 | 35,653 | 53,722 |
| Norton | 5,666 | 12,223 | 8,464 | 13,440 |
| Ruwa | 9,902 | 18,902 | 13,515 | 16,293 |
| Domboshava | 4,447 | 11,626 | 7,871 | 8,745 |
| **Goromonzi** | **0** | 10,629 | 6,669 | **6,669** |
| **Arcturus** | **0** | 1,915 | 1,235 | **1,235** |

Goromonzi and Arcturus therefore move from zero to thousands of
footprints within 3 km in the enriched layer (MAP-006 evidence in §8).

Subregion partition (feature centroid → nearest anchor within 10 km, else
`rural_remainder`; areas from a 100 m grid inside the AOI, summing to
2,780.59 km² vs the exact AOI 2,780.49 km²):

| Subregion | Area km² | OSM | Google raw | Google kept | Enriched total (OSM / Google-only) | Enriched density /km² | Enriched footprint area km² | Kept confidence mean |
|---|---|---|---|---|---|---|---|---|
| central_harare | 279.50 | 55,983 | 314,327 | 211,835 | 237,392 (55,983 / 181,409) | 849.3 | 34.941 | 0.843 |
| chitungwiza | 285.36 | 110,475 | 209,539 | 153,047 | 209,559 (110,475 / 99,084) | 734.4 | 14.854 | 0.838 |
| epworth | 192.65 | 45,838 | 135,182 | 89,615 | 117,535 (45,838 / 71,697) | 610.1 | 9.079 | 0.828 |
| norton_western_corridor | 290.96 | 17,143 | 40,089 | 27,600 | 41,577 (17,143 / 24,434) | 142.9 | 4.641 | 0.844 |
| ruwa | 206.04 | 32,506 | 97,479 | 68,176 | 86,830 (32,506 / 54,324) | 421.4 | 8.063 | 0.839 |
| goromonzi | 208.25 | 55 | 21,274 | 12,916 | 12,951 (55 / 12,896) | 62.2 | 0.918 | 0.823 |
| arcturus | 188.97 | 1,295 | 13,567 | 8,155 | 8,873 (1,295 / 7,578) | 47.0 | 0.779 | 0.827 |
| domboshava_northern_corridor | 241.60 | 25,981 | 86,188 | 56,997 | 66,226 (25,981 / 40,245) | 274.1 | 5.121 | 0.833 |
| rural_remainder | 887.26 | 138,844 | 400,267 | 280,420 | 332,177 (138,844 / 193,333) | 374.4 | 30.899 | 0.843 |

Notes: every subregion's enriched footprint area/count exceeds its OSM
count; Goromonzi's partition cell goes 55 → 12,951 enriched (the 3 km
core goes 0 → 6,669, table above). `rural_remainder` is a geometric
remainder (>10 km from every anchor), **not** a land-cover class: it
includes metro-fringe and corridor settlement beyond the 10 km cores,
hence its density. Valid-geometry counts equal the counts in every cell
(0 invalid in the final build); per-subregion confidence histograms
(bins 0.755–0.8 / 0.8–0.85 / 0.85–0.9 / ≥0.9) are in
`building_integration_info.json`.

## 5. QGIS project and map exports

`scripts/make_qgis_maps.py` + `scripts/cartography.py` (Ticket 007):
enriched layer added to the project with origin-categorised styles (OSM
warm, Google-only teal); layouts 02/06/07/08/09 draw `buildings_enriched`
**instead of** `buildings` (never both — no duplicate double-draw);
layouts 11 (`11_goromonzi_detail`) and 12 (`12_arcturus_detail`) added at
detail scale; regional layouts 01/03/05 unchanged (building detail not
meaningful at AOI scale); layout 06 keeps the WorldCover built-up
*context* layer under the footprints with the updated Ticket-007 note.
All layouts carry the Google CC BY 4.0 attribution/date line where the
enriched layer is drawn. Exports `01..12_*.png` (3307×2338) regenerated.

Full-resolution visual inspection (2027-01-01, rendered PNGs inspected
directly at 3307×2338):

- **11_goromonzi_detail**: teal Google-only clusters are clearly visible
  along the road corridors north/east of the Goromonzi label and as
  scattered farmsteads, where the pinned OSM layers showed nothing;
  the legend correctly lists only the Google-only category in this
  extent (no OSM-origin enriched features here). The 50 m imagery is
  visibly coarse — individual roofs are **not** resolvable in it, as
  the attribution line states.
- **12_arcturus_detail**: teal clusters north of the Arcturus label
  (settlement/mine housing area) and NE toward the bright quarry
  patches visible in the imagery; coverage around the anchor label
  itself is sparse at this scale, consistent with counts concentrated
  in offset clusters rather than at the place point.
- **06_eastern_corridor**: dense warm+teal fabric at Ruwa/Epworth,
  visible teal texture at Goromonzi, rust WorldCover built-up context
  under the footprints around Ruwa (legend: "NOT buildings"), AOI
  boundary and roads/settlements retained.
- **02_central_greater_harare**: warm OSM polygons in the CBD core with
  teal Google-only infill across Avondale/Highfields/Mbare street
  blocks — individual blocks legible at native 10 m; no duplicate
  double-draw (enriched replaces `buildings` in the layout).
- **08_chitungwiza_epworth**: dense enriched fabric in both towns,
  airport runway legible centre-frame.
- Layouts 01/03/04/05/10 regenerated with unchanged content (no
  buildings drawn at regional scale, by design).
- Two defects found in the first render were fixed and re-inspected:
  the enriched layer title truncated in legends (shortened to
  "Buildings enriched (OSM + Google V3)") and layout 06's attribution
  block collided with the CRS line (duplicate Copernicus line removed;
  the notice remains via the 50 m line).

## 6. Validation and tests

- **Full pipeline** `bash scripts/run_all.sh --bundle` (offline, from the
  exact restored bundles): exit 0. All three bundle verifiers pass first
  (source `rd-source-16b6e7d2…`, landcover `rd-landcover-e40e0b59…`,
  buildings `rd-buildings-1cd686db…`); AOI/OSM/rasters/landcover rebuild
  unchanged; enriched build reproduces 908,761 / 1,113,120 / 409,151;
  `scripts/validate.py` reports **errors=0, warnings=2** — the two
  pre-existing Sentinel-2 tile-footprint coverage warnings (77.1%/77.2%
  of AOI samples), no new warnings. The validation report's new Buildings
  section records `sets_equal: True` for OSM preservation (428,120 =
  428,120) and per-layer CRS `RD_GreaterHarare_TM_v1` OK for all three
  new layers, 0 invalid geometries in every layer.
- **Test suite**: `python3 -m unittest discover -s tests -v` —
  **118 tests, OK** (Ticket 006 baseline was 53; Ticket 007 adds the
  building bundle verifier fixtures incl. missing/modified/unexpected/
  tampered-bundle-id failures, confidence/dedup/subregion pure logic,
  IoU/threshold geometry checks, enriched-layer preservation/provenance
  on the real GeoPackage, workflow upload-path checks, cartography
  layout/attribution checks, run-all fail-closed ordering incl. a
  corrupt-building-bundle sandbox case, and subprocess QGIS project
  probes). Two pre-existing workflow-test constants were updated to the
  current pinned defaults/predeclared steps (landcover default
  53104845426; building upload step added by the preparatory commit).
- **GeoPackage/QGS inspected directly**: layer counts, origins, dedup
  statuses and exclusion reasons verified by SQL (exclusions are 100%
  `confidence_below_cell90_precision_threshold`); QGIS project loads all
  layers valid with the enriched origin-categorised renderer and both
  detail layouts (tested via subprocess probe).

## 7. Building bundle artifact publication

The predeclared workflow step uploads `red-dust-building-source-bundle`
(90-day retention, compression 0) from `data/raw/buildings/**`,
`data/building-source-manifest.json`, `data/building_acquisition.json`,
`docs/BUILDING_SOURCE_BUNDLE.md`, `docs/SOURCES.md`,
`scripts/verify_building_bundle.py` after verifying the bundle. The
producing run id is recorded in that step's summary (`producing_run_id`);
from the agent seat the upload itself is **post-agent and therefore
unverified at writing time** — local preconditions (manifest verifies,
all six upload paths exist, bundle id recomputes) are met and are tested
in `tests/test_buildings.py::WorkflowPathsTest`. Do not treat this
section as evidence the artifact exists until the workflow summary for
the producing run is cited in a follow-up.

## 8. Ticket 005 finding MAP-006

The original MAP-006 finding in `docs/reports/MAP_AUDIT_FINDINGS.json`
is preserved verbatim as historical evidence. A top-level
`ticket_007_update` block records its resolution: enriched layer now has
6,669 (Goromonzi) and 1,235 (Arcturus) footprint centroids within 3 km
where both pinned OSM sources had 0, with layouts 06/11/12 showing the
coverage. The OSM-only layer still has the gap (by design — unchanged).

## 9. Limitations and unresolved questions

- **Not ground truth.** Google footprints are model-derived roofprints
  from May-2023 inference imagery (per-feature dates not provided);
  publisher-estimated precision at the kept threshold is ~90% at cell
  level, implying false positives among the kept set and false negatives
  below it (retained in exclusions). OSM completeness varies. No
  surveyed validation was performed; Sentinel-2 10 m imagery in this
  project cannot resolve individual roofs at audit confidence, and
  Satellite Pro appearances were treated as a lead only, never as data.
- **Temporal mismatch.** Google (2023-05) predates the OSM snapshot
  (2026-12-30): post-2023 construction appears only where OSM mapped it;
  pre-2026 demolitions may appear as Google-only footprints. Arcturus
  mine/quarry-area detections deserve care (industrial structures,
  stockpiles can be misdetected per publisher FAQ patterns).
- **Roofprint vs footprint.** Offsets of 1–3 m and corner differences
  vs OSM digitisations are measured (§3); enriched geometry for matched
  pairs is the OSM polygon, for Google-only rows the roofprint outline.
- **Licences.** Google rows: CC BY 4.0 elected (attribution required;
  commercial/redistribution permitted). OSM rows (including in the
  enriched layer): ODbL 1.0 — share-alike/attribution obligations for a
  redistributed game database built from the enriched layer are **not
  resolved by this ticket** and need legal review before publication.
  Microsoft's CDLA-vs-ODbL discrepancy is unresolved and that source was
  not used. Overture theme ODbL was not used for the same reason.
- **Counts ≠ accuracy.** The 2.60× enriched count increase measures
  source coverage, not verified building correctness; density/area are
  footprint sums of source-derived polygons in the metric CRS.

## Reproduce

```bash
bash scripts/run_all.sh --bundle   # verifies source+landcover+building bundles first (offline)
python3 scripts/verify_building_bundle.py --root . --manifest data/building-source-manifest.json
python3 -m unittest discover -s tests -v
```
