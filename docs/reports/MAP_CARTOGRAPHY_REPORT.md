# Map Cartography Report — Ticket 006 (2027-01-01)

**Outcome.** The Greater Harare map has been materially corrected and
regenerated from the exact pinned inputs: legends no longer cover any
required settlement, every road class present in the data (including all
`*_link` classes and `steps`) is rendered with a coherent hierarchy,
settlement labels are hierarchical and haloed, the coverage layout now
shows real raster footprints, and ten canonical layouts (3307×2338 px
each) cover the region, centre, corridors, eastern settlements, northern
corridor, southern towns and lakes/terrain. The eastern building-data gap
(MAP-006) is **not** hidden and **not** fabricated over: both pinned
OSM-derived sources contain zero building footprints within 3 km of the
Goromonzi and Arcturus anchors, so the map shows honestly-labelled ESA
WorldCover 2021 built-up *context* (10 m pixels) there instead, with the
canonical OSM buildings layer unchanged. The MAP-013 pipeline-ordering
defect is fixed with explicit offline bundle mode and regression tests.

Before/after (regional overview): `docs/reports/before_after_regional.png`
(Ticket 005 canonical 01 vs Ticket 006 canonical 01, downscaled side by
side). Ticket 005 audit panels in `qgis/audit/` are preserved unchanged.

## 1. Pinned inputs (restored and verified before any processing)

| Bundle | Artifact | Run ID | bundle_id |
|---|---|---|---|
| BGS/OSM source | `red-dust-source-bundle` | `53010516666` | `rd-source-16b6e7d235af4ac68ad0ad6eb1131d41` |
| Land cover | `red-dust-landcover-source-bundle` | `53096199807` | `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a` |

Both were restored to `data/raw/` by the workflow and verified
(`verify_source_bundle.py` 6 files OK; `verify_landcover_bundle.py` 4 files
OK) before the agent started; this run re-verified before processing and
again inside `run_all.sh --bundle`. No source was re-downloaded and no new
OSM snapshot was taken. Source snapshots: Geofabrik `zimbabwe-261230.osm.pbf`
(replication 2026-12-30T21:21:26Z seq 3741, ODbL); BGS Zenodo 17425387 v2
(SRTM public domain; Sentinel-2 acquired 2025-08-21–2025-08-30); ESA
WorldCover 10 m 2021 v200 (CC BY 4.0, reference year 2021).

Tools: Python 3.14.4, GDAL/OGR 3.12.2, osmium 1.19.0, QGIS 3.40.15,
SQLite 3.46.1. Disk before extraction: 145 GB total / 72 GB free; BGS
selected entries extracted locally from the restored ZIP.

Reproduce (offline, from restored bundles):

```bash
python3 scripts/verify_source_bundle.py --root . --manifest data/source-bundle-manifest.json
python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json
bash scripts/run_all.sh --bundle     # verifies FIRST, then builds; never fetches
python3 -m unittest discover -s tests -v
```

## 2. MAP-013 fix — bundle mode is verification-first and offline

`scripts/run_all.sh` now has explicit modes:

- `--bundle` (offline): verifies the source bundle and (when present) the
  land-cover bundle **first**, before any command that can rewrite
  manifests, pins, acquisition metadata or source files. It never runs
  `env_check.py` (rewrites the bundle-pinned `tool-versions.json`) or
  `fetch_sources.py` (rewrites `data/manifest.json`, probes mutable URLs,
  may download). Absent/failed inputs stop the run fail-closed.
- `--acquire` / `--full-bgs`: the preserved first-acquisition path
  (`env_check.py` + `fetch_sources.py`, land-cover fetch only when no
  manifest exists). Acquisition is explicit opt-in only.
- No mode: bundle mode only when `data/source-bundle-manifest.json` is
  present; otherwise the script refuses and explains the two explicit
  modes. A partially restored `data/raw/` is never treated as permission
  to fetch different data. Unknown arguments are rejected.

`scripts/env_check.py` gained a `--stdout-only` form that prints versions
without writing `tool-versions.json`.

Regression tests (`tests/test_run_all_bundle.py`, 6 tests): static ordering
(bundle verifications precede every mutating/fetching execution; the bundle
branch executes no env/fetch commands) and functional sandbox runs of the
real script with corrupt source / corrupt land-cover fixtures proving a
failed verification leaves tracked pins byte-identical and creates no
extraction/derived output.

## 3. Cartography changes (scripts/cartography.py + make_qgis_maps.py)

### Legends (MAP-001 — resolved)
Every layout now reserves a legend column **outside** the map frame
(map frame left ~68% of the A3 page, legend at x≥287.6 mm; geometry in
`scripts/cartography.py: PAGE_GEOMETRY`, asserted by tests). Goromonzi
(anchor at 91% of the AOI width) and Arcturus are fully visible in layouts
01/03/04/05 and in the dedicated eastern layout 06. Footers (scale bar,
attribution, CRS) were re-spaced so scale-bar labels no longer overlap the
attribution text.

### Roads (MAP-003, MAP-004 — resolved)
The renderer now contains a category for **every** highway class present
in the pinned data (measured from canonical.gpkg for this ticket):
trunk, primary, secondary, tertiary, unclassified, residential,
living_street, service, track, path, footway, cycleway, pedestrian,
steps, and trunk_link (152 feats / 13.43 km), primary_link (70 / 5.12 km),
secondary_link (69 / 4.51 km), tertiary_link (28 / 1.62 km) — 24.68 km of
link roads that previously had no category and did not render. Links use
their parent class hue at reduced width. Every paved class has a dark
casing under a coloured centre line, so tertiary/unclassified/residential
roads stay legible on pale hillshade and bright imagery (MAP-004); tracks
and paths are dashed brown; railways are dark-on-pale-cased and now have a
legend entry. Width hierarchy: trunk 0.85 > primary 0.65 > secondary 0.45
> tertiary 0.32 > unclassified 0.26 > residential 0.20 > service 0.16 mm.
No motorway/motorway_link occurs in the AOI (trunk is the highest class);
those style definitions exist in `cartography.py` for completeness but are
deliberately not rendered or listed, removing the phantom legend entry
flagged in MAP-003. Link roads were verified visible at street scale in
layout 02 interchange crops.

### Settlements and buildings (MAP-005 — resolved; MAP-006 — see §4)
Settlement labels are now: shown only for city/town/village/suburb/
neighbourhood places; sized by place class via a data-defined expression
(city 15 pt, town 12.5, village 10.5, suburb 7, neighbourhood 6.5);
priority-ordered the same way (so Harare/Epworth labels win collisions);
and haloed (white buffer 1.6 mm, 220 alpha) **in the saved project** —
verified by reloading `qgis/greater_harare.qgs` headlessly in tests.
Settlement points are grouped rule symbols (City/Town/Village/
Suburb-neighbourhood/Other). Buildings render as light warm fill
(224,206,184) with a thin mid-brown outline instead of the previous darker
mass, and are excluded from regional layouts (scale-appropriate) while
readable as urban texture in layouts 02/06/07/08/09.

### Land cover (Ticket 003 preserved)
Layout 05 remains categorical ESA WorldCover 10 m 2021 v200 with nearest-
neighbour values (not interpolated) and full CC BY 4.0 attribution
("reference year 2021 — not current land cover") on the layout. The
paletted renderer keeps the full publisher legend (11 classes with
publisher names/RGBs — the Ticket 003 contract asserted in
`tests/test_landcover.py`); of these, 8 occur in the AOI (10 Tree cover,
20 Shrubland, 30 Grassland, 40 Cropland, 50 Built-up, 60 Bare/sparse
vegetation, 80 Permanent water bodies, 90 Herbaceous wetland) and
70/95/100 do not occur anywhere in the raster (verified in
landcover_info.json) — harmless phantom legend entries in inland
Zimbabwe, as the Ticket 005 audit recorded, and now labelled as such on
the layout. The source raster is not recoded.

### Coverage layout (MAP-002 — resolved)
Layout 04 now draws `coverage_footprints.gpkg`
(`scripts/build_coverage_footprints.py`): the actual valid-data footprint
of the Harare 10 m tile (generalised valid mask — the tile quad, so Norton,
Goromonzi and the northern lobe visibly fall outside it) plus the 50 m /
SRTM / WorldCover raster extents (which coincide with the AOI-bbox canvas),
with quantified AOI valid fractions in the attribution (10 m 0.772,
elevation 1.000, WorldCover 1.000, 50 m ~1.000; 500 m-grid samples per
`validate.py`, agreeing with the Ticket 005 audit's 0.7722 at a different
sample offset).

## 4. Eastern settlements (MAP-006 — retained limitation, honestly shown)

Investigation performed for this ticket (all from pinned inputs;
`scripts/build_eastern_builtup_context.py` →
`data/derived/eastern_builtup_context.json`):

| Evidence (3 km radius on OSM anchor, centroid/pixel method as Ticket 005) | Goromonzi | Arcturus | Ruwa (contrast) |
|---|---|---|---|
| Canonical buildings (Geofabrik 2026-12-30) | **0** | **0** | 9,902 |
| BGS OSM gpkg buildings (Zenodo archive copy) | **0** | **0** | 8,566 |
| WorldCover 2021 Built-up (50) pixels | 10,508 px = 1.0508 km² | 1,035 px = 0.1035 km² | 82,713 px |

Imagery: Goromonzi (lon 31.3761) lies **east of the Harare 10 m tile**
(nodata at the anchor in the derived 10 m raster) and is shown only at
50 m; Arcturus (lon 31.3162) **is inside** the 10 m tile (valid pixels at
the anchor) but 50 m context is kept as the eastern layout's base for
uniformity, with the 40 m overview stacked. At 10 m, individual buildings
cannot be defended as footprints, and ticket rules forbid inferring them
from pixels.

Decision: **no building geometry was fabricated or digitised**, and the
canonical OSM `buildings` layer is unchanged. Layout 06 instead adds a
separately identified derived layer,
`worldcover2021_builtup_context_east` (WorldCover 2021 Built-up pixels
polygonized at their native 10 m grid within 3 km of each anchor; 662
polygons at Goromonzi, 113 at Arcturus), styled as translucent rust and
labelled everywhere as settlement-extent **context — NOT building
footprints**, with an explicit MAP-006 note on the layout. Together with
the haloed town labels, the trunk/primary corridors and the track/plot
network, Goromonzi and Arcturus are recognisable settlements on the map
without pretending to building-level data the pinned sources do not have.

## 5. Canonical outputs

`qgis/greater_harare.qgs` (18 layers, all datasources relative to
`../data/derived/…`; CRS `RD_GreaterHarare_TM_v1`) with 10 layouts, each
exported A3 landscape @200 dpi = **3307×2338 px** and inspected at full
resolution (incl. centre/east crops) for this ticket:

| Export | Content |
|---|---|
| 01_regional_overview.png | Full AOI: imagery stack, roads/rail/water, settlements, AOI |
| 02_central_greater_harare.png | CBD at **native 10 m**: streets, buildings, POIs |
| 03_corridor_map.png | Hillshade + full road hierarchy (links incl.), rail, admin, AOI |
| 04_coverage_data_quality.png | Explicit raster footprints + quantified coverage |
| 05_landcover_overview.png | WorldCover 2021 v200 categorical (full publisher legend; 8 classes in AOI) + orientation vectors |
| 06_eastern_corridor.png | Ruwa–Goromonzi–Arcturus, 50 m context, built-up context layer + MAP-006 note |
| 07_norton_western_corridor.png | Norton/west (50 m only, labelled as such), trunk corridor, lakes |
| 08_chitungwiza_epworth.png | Southern towns, dense building fabric, airport vicinity |
| 09_domboshava_northern_corridor.png | Domboshava (Domboshawa) + northern corridor |
| 10_lakes_rural_terrain.png | Lake Manyame/Chivero, rural west, SRTM hillshade |

Layouts 01–05 keep their established filenames (regenerated); 06–10 are
new canonical layouts. Ticket 005 audit panels remain under `qgis/audit/`
untouched. Visual verification against Ticket 005 evidence: Goromonzi and
Arcturus visible and uncovered in 01/03/05/06; link roads present in the
renderer and legend and visible at junction/street scale (layout 02 crop);
major corridors (orange trunk/amber primary) clearly distinguishable from
local streets and dashed tracks; labels/legends do not obscure each other
or required content (footer overlap from the first Ticket 006 draft was
found in inspection and fixed before final export); the full AOI including
both eastern lobes is shown, not cropped away.

Known cosmetic residue: QGIS lists RGB raster bands ("Band 1/2/3") in the
auto legend for the imagery/hillshade layers (QGIS 3.40 layout legend has
no per-node pruning API exposed to Python here); layer titles and
attribution make the base imagery unambiguous, so this is documented
rather than worked around with a hand-drawn legend. The 10 m/40 m vs 50 m
tint seam at the tile edge remains visible (documented since Ticket 001;
a stretch difference, not misgeolocation).

## 6. Workflow run-ID persistence (verified, unchanged mechanism)

`.github/workflows/opencode.yml` already contained the required defaults
(`source_bundle_run_id=53010516666`, `landcover_bundle_run_id=53096199807`)
and the pre-agent step **"Persist selected bundle run IDs as next dispatch
defaults"** (before the agent step) that rewrites those defaults from the
selected dispatch inputs. This ticket did not modify it, move it after the
agent, or add any post-agent upload step. `tests/test_workflow_run_ids.py`
(7 tests) proves: defaults are populated; executing the workflow's own
embedded persistence script with override IDs makes those IDs the next
defaults in the YAML copy; non-numeric IDs are refused; the predeclared
`red-dust-geographic-map-products` upload step (paths `data/derived/**`,
`qgis/**`, `artifacts/**`, `docs/reports/**`) is present exactly once and
the set of upload steps is unchanged (landcover bundle, map audit,
map-products, logs). The existing post-agent step will publish this
ticket's project, exports and report in `red-dust-geographic-map-products`
with no second dispatch required; as with prior tickets the upload itself
executes after the agent session and is therefore UNVERIFIED from inside
the run.

## 7. Validation and tests

- `scripts/validate.py`: **0 errors, 2 warnings** (the two pre-existing
  Sentinel-2 10 m/40 m AOI-coverage warnings, 77.1%/77.2% — tile footprint,
  documented since Ticket 001). No new unexplained errors.
- Full pipeline reproduced offline: `bash scripts/run_all.sh --bundle`
  (both bundle verifications first, then AOI/OSM/rasters/footprints/
  landcover/eastern-context/compare/validate/QGIS). Bundle-pinned files
  (`data/manifest.json`, `data/bgs_file_manifest.json`,
  `tool-versions.json`, both bundle manifests) verified SHA-256-identical
  before/after.
- Test suite: **91 tests pass** (62 pre-existing + 6 run-all bundle-ordering
  + 16 cartography incl. headless QGIS project probe + 7 workflow run-ID).
- Headless QGIS probe (in `tests/test_cartography.py`, skipped without
  QGIS/derived data): project reads OK, **18/18 layers valid** with every
  datasource resolving, road categories include Trunk/Primary/Secondary/
  Tertiary links + Steps, settlement label buffer enabled in the saved
  project, all 10 layouts present. `scripts/audit_qgis_project.py`
  re-export of all layouts reproduces 3307×2338 dimensions (exports are
  dimension-reproducible, not claimed pixel-identical across environments).

## 8. Finding-by-finding disposition (Ticket 005 register preserved)

`docs/reports/MAP_AUDIT_FINDINGS.json` is unchanged historical evidence.
Disposition by the new outputs/tests above:

| Finding | Disposition |
|---|---|
| MAP-001 legend over Goromonzi/Arcturus | **Resolved** — legends outside map frame on all layouts; visually verified |
| MAP-002 coverage layout empty claim | **Resolved** — explicit footprint polygons + quantified fractions (layout 04) |
| MAP-003 *_link/steps invisible | **Resolved** — categories for all present classes incl. links/steps; phantom motorway dropped from legend |
| MAP-004 minor roads wash out | **Resolved** — dark casings + darker minor colours; visible on hillshade (layout 03) |
| MAP-005 halo-free labels, drift | **Resolved** — hierarchical haloed labels persisted in project (reload probe) |
| MAP-006 zero buildings ≤3 km at Goromonzi/Arcturus | **Retained source limitation** — confirmed in both pinned OSM sources; no footprints fabricated; honest WorldCover context + note (layout 06). Resolution requires a newer pinned snapshot / higher-resolution imagery in a future ticket |
| MAP-013 run_all bundle-mode pin corruption | **Resolved** — explicit --bundle/--acquire modes, verification-first, regression tests |
| MAP-007/008/009/010/011/012/014/015/016/017/018/019/020 | Out of this ticket's scope (map presentation/pipeline): unchanged data limitations (10 m tile 77.2%, 2021/2025/2026 date stack, unnamed minor roads/rail, POI categories in other_tags, no authoritative Geoportal boundaries). MAP-016 recognisability in the east is materially improved by MAP-001/005/006 handling above; MAP-017 layer-tree defaults set sensibly |

## 9. Remaining limitations (unchanged by this ticket)

- No defensible building footprints exist in the pinned inputs for
  Goromonzi/Arcturus within 3 km (see §4); WorldCover built-up context is
  2021, 10 m pixels — not current and not buildings.
- Sentinel-2 10 m coverage is 77.2% of the AOI; Norton, Goromonzi and the
  far north are 50 m context only (labelled as such on layouts 01/06/07/09).
- Land cover is ESA WorldCover **2021** v200; OSM vectors are the
  2026-12-30 snapshot; imagery is 2025-08. Dates are stated on every layout.
- Exports are dimension-reproducible (3307×2338), not guaranteed
  pixel-identical across QGIS/font environments.
- Map-products artifact upload executes after the agent (predeclared
  workflow step) — UNVERIFIED from inside this session.
- Raw inputs, AOI geometry and pinned manifests are unchanged; derived
  rasters/GeoPackages remain gitignored and are published only via the
  artifacts workflow.
