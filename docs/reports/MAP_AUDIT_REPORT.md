# Map Audit Report — Ticket 005 (2027-01-01)

**Executive verdict.** The Greater Harare canonical dataset is a sound
*geometric* foundation (valid AOI and geometries, consistent CRS,
complete elevation/land-cover rasters, a continuous major-road skeleton)
but it is **not yet a recognisable map of the required settlements**,
and the five canonical exports actively hide defects in the eastern
corridor. The three highest-value problems for a future Zimbabwe game
world are: (1) the canonical regional exports place a legend box over
Goromonzi/Arcturus so two required settlements cannot be seen at all
(MAP-001); (2) the buildings layer contains **zero** footprints within
3 km of the Goromonzi and Arcturus anchors in the pinned OSM snapshot
(MAP-006); and (3) link roads, most road/rail/water names, and POI
categories are missing or unqueryable in the delivered products
(MAP-003, MAP-009, MAP-010). Everything else found is medium/low or a
documented source limitation. This ticket changed **no canonical data**:
all findings are recorded for a separately scoped correction ticket.
A successful CI/validation run (0 errors) must not be read as geographic
correctness — the existing validator does not check connectivity,
settlement-window building coverage, renderer completeness, or map
legibility (see "Validator gaps").

Machine-readable register: `docs/reports/MAP_AUDIT_FINDINGS.json`
(20 findings, MAP-001…MAP-020; IDs agree between JSON and this report).
Audit panels: `qgis/audit/` (index: `qgis/audit/README.md`).

## 1. Inputs, provenance, dates, tools

Consumed bundles (restored and verified by the workflow before the
agent started; re-verified independently in this audit):

| Bundle | Artifact | Producing run ID | bundle_id | Verification in this audit |
|---|---|---|---|---|
| BGS/OSM source | `red-dust-source-bundle` | `53010516666` | `rd-source-16b6e7d235af4ac68ad0ad6eb1131d41` | `verify_source_bundle.py` OK, 6 files (after restoring `tool-versions.json` clobbered by a pre-install `env_check.py` run — see MAP-013) |
| Land cover | `red-dust-landcover-source-bundle` | `53096199807` | `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a` | `verify_landcover_bundle.py` OK, 4 files |

Source snapshots (unchanged, from the bundle manifests):

- **OSM vectors:** Geofabrik `zimbabwe-261230.osm.pbf`, replication
  2026-12-30T21:21:26Z seq 3741, ODbL.
- **BGS Zenodo 17425387 v2** (2025-10-23): SRTM elevation (NASA public
  domain), Sentinel-2 imagery acquired **2025-08-21…2025-08-30**
  (Harare 10 m tile, lon 30.739–31.356 / lat −18.077…−17.621, plus
  national 50 m context), component terms per `docs/SOURCES.md`.
- **Land cover:** ESA WorldCover 10 m 2021 v200, reference year 2021,
  CC BY 4.0 (see MAP-012 on the date stack).

Tools (this runner, installed via apt packages listed in README):
Python 3.14.4, GDAL/OGR 3.12.2, osmium 1.19.0, QGIS 3.40.15-Bratislava,
SQLite 3.46.1. Disk before extraction: 145 GB total / 71 GB free;
BGS selected entries extracted locally (11 GB) from the restored ZIP —
**no re-download of the bundle or any alternative snapshot**.

## 2. Methodology and reproducibility

The existing pipeline was re-run from the pinned inputs, then the
canonical products were inspected directly (not via prior reports):

```bash
python3 scripts/verify_source_bundle.py --root . --manifest data/source-bundle-manifest.json
python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json
# bundle-mode component steps (skipping env_check.py/fetch_sources.py - see MAP-013):
unzip -o -q data/raw/zimbabwe_open_gis_data.zip "<BGS entries listed in run_all.sh>" -d data/raw/bgs_extracted
python3 scripts/build_aoi.py && python3 scripts/extract_osm_canonical.py
python3 scripts/build_rasters.py && python3 scripts/build_landcover.py
python3 scripts/compare_bgs_osm.py && python3 scripts/validate.py   # 0 errors, 2 warnings (known)
python3 scripts/audit_map.py            # -> data/derived/audit_checks.json
QT_QPA_PLATFORM=offscreen python3 scripts/audit_qgis_project.py   # -> data/derived/audit_qgis.json
QT_QPA_PLATFORM=offscreen python3 scripts/make_audit_panels.py    # -> qgis/audit/A01..A09
python3 -m unittest discover -s tests   # 53 existing + 9 new audit tests
```

Reproduction evidence: `validate.py` regenerated
`docs/reports/VALIDATION_REPORT.md` byte-identically (SHA-256 checked
before/after for the AOI GeoJSON, validation report, QGIS project and
all five canonical exports — all unchanged). Skipping
`env_check.py`/`fetch_sources.py` was necessary and is itself finding
MAP-013: in bundle mode they overwrite bundle-pinned files
(`tool-versions.json`, `data/manifest.json`).

**Graph method (MAP-007/MAP-008):** nodes are vertices snapped to a 1 m
grid in the metric CRS; consecutive vertices in a geometry part are
unioned; multi-part features contribute one chain per part; crossings
or T-junctions *without a shared snapped vertex are not connected*;
bridges/tunnels are not special-cased; `oneway` is ignored
(undirected connectivity). Two class sets: `major`
(motorway/trunk/primary/secondary) and `routable` (major + tertiary/
unclassified/residential/living_street/service); tracks/paths excluded
from both, so isolated footways never count as disconnect defects.
Degree-1 endpoints in residential cul-de-sacs are expected and are not
reported as defects.

**Building density method (MAP-006/MAP-015):** footprint centroids;
settlement windows are 3 km-radius circles on the OSM place-node
anchors (density denominator = π·3² = 28.27 km² window area, *not*
AOI-clipped — windows lie well inside the AOI); grid cells are 5×5 km
with denominator = AOI-intersected cell area (OGR Intersection).
Centroid counts can misplace large footprints by <1 cell; sparse rural
cells are **not** interpreted as data gaps without corroboration.

**Raster coverage method (MAP-011):** 500 m sample grid offset 250 m,
n=11,120 points inside the AOI; band-1 value ≠ NoData counts as valid.
Differs from the validator's sample offset, hence 0.7722 vs 0.771.

## 3. Findings by layer and area

### 3.1 AOI and required settlements (MAP-014, MAP-016 — positive geometry, weak east)

AOI v1 is a single valid polygon of 2780.4859 km². All eight required
anchors are inside, with margins to the boundary of 6.4 km (Norton) to
14.2 km (Harare) — containment is not marginal anywhere. No canonical
layer has an invalid or empty geometry (independent recount of all
474,802 features; 0 duplicate `osm_id` values per layer).

| Settlement | place class | Boundary margin (m) | Buildings ≤3 km | Density /km² (window) | Nearest building (m) | Nearest major road (m) |
|---|---|---|---|---|---|---|
| Harare | city | 14217.6 | 8827 | 312.2 | 9.8 | 102.2 |
| Chitungwiza | city | 7923.1 | 35438 | 1253.4 | 154.4 | 1800.9 |
| Epworth | town | 12476.5 | 25825 | 913.4 | 13.1 | 2029.2 |
| Norton | town | 6361.6 | 5666 | 200.4 | 162.9 | 1847.7 |
| Ruwa | town | 9015.5 | 9902 | 350.2 | 7.3 | 151.6 |
| Domboshawa | village | 7738.9 | 4447 | 157.3 | 7.4 | 213.0 |
| Goromonzi | town | 7962.0 | **0** | **0** | 4587.9 | 31.3 |
| Arcturus | town | 7129.1 | **0** | **0** | 4646.0 | 796.9 |

Place hierarchy in `settlements_places` (124): suburb 49, neighbourhood
35, locality 16, quarter 11, town 5, village 3, city 2, state 1, islet
1, plot 1; 16 places unnamed. Harare and Chitungwiza share the equal
`place=city` class. Anchor-to-road distances for Chitungwiza/Epworth/
Norton (1.8–2.0 km) most likely reflect place-node placement rather
than settlement geography — place nodes are not surveyed centroids
(unresolved question).

### 3.2 Roads (MAP-003, MAP-004, MAP-007, MAP-008, MAP-009, MAP-018)

Lengths by `highway` class (all 40,858 features; method: sum of OGR
geometry lengths in the metric CRS):

| Class | Features | Length (km) | Unnamed features | Unnamed length (km) |
|---|---|---|---|---|
| residential | 20447 | 6095.87 | 16368 | 4541.43 |
| track | 4464 | 2428.73 | 4456 | 2421.65 |
| service | 8777 | 1445.36 | 8686 | 1423.96 |
| unclassified | 1309 | 1214.34 | 1113 | 1074.50 |
| path | 3559 | 811.57 | 3545 | 809.51 |
| tertiary | 740 | 793.38 | 325 | 366.14 |
| trunk | 372 | 290.56 | 56 | 35.75 |
| secondary | 337 | 269.64 | 30 | 49.09 |
| primary | 251 | 172.30 | 27 | 21.86 |
| cycleway/footway/pedestrian/living_street/steps | 283 | 151.05 | 272 | 148.18 |
| *_link (trunk/primary/secondary/tertiary) | 319 | 24.68 | 288 | 22.20 |

No `motorway` exists in the AOI (trunk is the highest class). Graph
results: **major** graph — 960 features, 732.5 km, 6 components, largest
96.31% (705.5 km). **Routable** graph — 32,252 features, 10,283.82 km,
101 components, largest 98.73% (10,152.8 km); 26 components ≥1 km are
detached from the largest. The second-largest routable component
(29.05 km, 99 residential features, bbox x[−10173,−7479] y[−21488,−18657]
south) is *suspected* (MAP-007): it may connect via tracks/paths
excluded from the graph. The largest detached *major* component
(11.32 km primary, fid 4398, southern Harare–Beitbridge corridor) is
most likely a graph artefact: one endpoint touches the trunk
Harare–Beitbridge Road at 0.00 m without sharing a vertex (T-junction),
and its remaining part-endpoints are AOI-clip boundaries (MAP-008).
Only 2 of 30 major-graph degree-1 nodes are interior dead-ends
(>500 m from the AOI boundary). Junction candidates for a future
correction ticket are exactly these endpoints — none is labelled a
missing interchange without independent evidence.

### 3.3 Railways, hydrography, land use, POIs (MAP-009, MAP-010, MAP-018, MAP-020)

- **Railways:** 386 features / 303.97 km (rail 368/297.25 km, disused
  14/5.61 km, platform 4/1.11 km); graph has 6 components, largest
  99.57% — structurally continuous; **386/386 unnamed**; only 2 POIs
  parse as `public_transport=station`; no legend entry in canonical
  exports despite being in the layout layers.
- **Waterways:** 868 features / 892.34 km (stream 667/648.05 km,
  river 42/212.36 km, others minor); 760 unnamed (87.6%).
- **Water bodies:** 629 features; 610 unnamed (97.0%). Largest named:
  Lake Manyame 22.904 km², Lake Chivero 22.120 km²; next-largest
  (1.958 km²) is unnamed. Panels A04/A07 show both lakes' shorelines
  agree with the 2025 imagery at lake scale.
- **Land use/natural:** 2,049 features; 625 `natural=water` features
  duplicate `hydro_water_bodies` by design (do not sum areas across
  layers); 857 features have `landuse` null (natural-led).
- **POIs:** 1,722 points, 232 unnamed (13.5%). No promoted category
  fields — categories live only in `other_tags` (parsed top values:
  amenity fuel 67/clinic 64/restaurant 55; shop supermarket 61;
  office company 65/government 33). Area POIs were not promoted
  (documented deviation); there is no aeroway layer although the
  Harare runway is plainly visible in A03/A09.

### 3.4 Buildings (MAP-006, MAP-015)

428,120 footprints, total footprint area 48.936 km², 0 null building
types, 426,925 unnamed (99.7% — expected for OSM buildings), 0 invalid.
Settlement windows are tabulated in §3.1. On the 5 km grid (144 cells
intersecting the AOI), 28 cells (19.4%) contain zero buildings; the
densest cell is 1260.96 buildings/km² (Chitungwiza) against an AOI mean
of 154.0/km² (428120 / 2780.49 km²). Zero cells include true rural/water
areas (e.g. an 8.162 km² zero cell at (−31893,−10395) west); a
4.743 km² zero cell north of Domboshawa (3107, 34605) is *suspected*
only — per-cell gap-vs-rural judgement needs 10 m imagery that does
not exist in the north/east fringes. Goromonzi/Arcturus (MAP-006) are
the only settlement-scale anomalies corroborated by two methods
(window counts + panel A05 imagery context).

### 3.5 Rasters (MAP-011, MAP-012, MAP-014)

| Raster | Size (px) | Pixel | AOI valid fraction* | Notes |
|---|---|---|---|---|
| elevation_srtm_aoi.tif | 3208×2197 | 30 m | 1.0000 | band stats 1149–1650 m, mean 1417.9 |
| hillshade_srtm_aoi.tif | 3208×2197 | 30 m | 1.0000 | shared grid with elevation |
| imagery_sentinel2_harare10m_aoi.tif | 9625×6591 | 10 m | 0.7722 | Harare tile footprint only |
| imagery_sentinel2_harare10m_rgb8.tif | 2406×1648 | 40 m | 0.7727 | display overview, not analysis-grade |
| imagery_sentinel2_zimbabwe50m_rgb8.tif | 1925×1318 | 50 m | 0.9998 | fringe context only |
| landcover_esa_worldcover_2021_v200_aoi.tif | 9625×6591 | 10 m | 1.0000 | uint8 categorical, NoData 0, nearest; classes {10,20,30,40,50,60,80,90} |

\*500 m-grid AOI samples, n=11,120 (method §2). All rasters share origin
(−56617.291, 35719.332) on nested grids (10 m divides 30/40/50 m
exactly) — alignment is correct. Land cover is interpreted
categorically (paletted QGIS renderer, publisher legend) and must be
labelled **ESA WorldCover 2021 v200 (10 m nominal, reference year
2021)** wherever shown, never as current cover. The 10 m/50 m tint seam
in the stacked imagery (01, A01) is a stretch/processing difference
between the 40 m overview (DN 100–2500→0–255) and the 50 m average
warp — visible, documented, and not a geolocation error.

### 3.6 QGIS project and canonical exports (MAP-001…MAP-005, MAP-017)

Headless load of `qgis/greater_harare.qgs`: reads OK, **15/15 layers
valid**, every datasource resolves relative to `../data/derived/…`,
project CRS = the named custom TM. All five layouts contain legend,
scale bar, north picture, title, attribution and CRS labels, and
re-export at identical dimensions (3307×2338 px) — but PNG bytes differ
from the committed files by ~1–2% of pixels (antialiasing environment),
so exports are dimension-reproducible, not pixel-identical. All 15
layers are visible in the tree at once (canvas clutter; layouts use
correct per-map layersets).

Visual defects in the canonical exports (full-resolution inspection):

- **01 regional overview:** legend box covers the eastern lobe —
  Goromonzi unreadable, Arcturus/Ruwa at the legend edge (MAP-001).
  Imagery seam visible; labels without halo crowd the centre.
- **02 central:** extent is Harare Province ×1.25 — Norton, Goromonzi
  and Arcturus are outside it entirely; Domboshawa/Ruwa sit at the
  cropped edges. Buildings render but at low contrast under a dense
  pink POI cluster that obscures the Harare label.
- **03 corridor:** same legend-over-east defect; white-on-grey minor
  roads vanish on the hillshade (MAP-004); railway has no legend entry.
- **04 coverage:** does not show what its title claims (MAP-002).
- **05 landcover:** legend covers the east again; legend lists classes
  70/95/100 that do not occur in the AOI (harmless, publisher legend);
  subtitle wraps under the map frame.
- **All:** `*_link`/`steps` roads have no renderer category and are
  absence-proven by re-render experiment (MAP-003); saved label style
  has drifted from the generator (MAP-005).

### 3.7 Audit atlas (qgis/audit/, panels A01–A09)

Nine panels were generated with legends *outside* the map frame and
haloed labels (in-memory only; project and canonical exports untouched,
SHA-256 verified). Panel→evidence mapping:

- **A01** full AOI — legend fix demonstrated; eastern lobe visible;
  10 m/50 m seam and fringe context legible.
- **A02** central Harare at **native 10 m** — street/building texture
  assessable; building outlines visible in Mbare/industrial west,
  sparse in leafy north-east suburbs (genuine plot sizes, not a gap);
  roads track imagery roads at this scale.
- **A03** Chitungwiza/Epworth at 40 m display — dense building mapping
  in both towns; airport runway visible centre (no aeroway layer,
  MAP-010); Epworth label cluster dense but readable.
- **A04** Norton/west — town texture present in 50 m imagery with
  5,666 mapped buildings ≤3 km; trunk corridor diagonal; lakes dark
  green in imagery (hydro polygons align at lake scale).
- **A05** Ruwa/Goromonzi/Arcturus — **key evidence panel for MAP-006**:
  plot/track network at Goromonzi with no building polygons; Arcturus
  mine complex bright in imagery, anchor in sparse ground; Ruwa
  buildings present. Orange trunk passes south of Goromonzi.
- **A06** Domboshawa/north — corridor road faint at 50 m; settlement
  bright patches west of the Domboshawa label; Glen Forest/Hatcliffe
  fringe sparse (consistent with 4,447 buildings ≤3 km).
- **A07** lakes/hillshade — Manyame/Chivero basins and the western
  ridge terrain read clearly; water polygons align with basins.
- **A08** hillshade + skeleton — AOI shape, narrow eastern neck, and
  trunk/primary continuity (Harare–Norton, Harare–Chitungwiza,
  Harare–Ruwa–Goromonzi) readable; minor roads wash out (MAP-004).
- **A09** WorldCover centre — 2021 built-up (red) matches established
  urban cores; tree cover (green) over NE suburbs; airport runway
  classified built-up; labelled 2021 everywhere.

No panel is presented as ground truth: imagery (2025) and OSM (2026)
are dated sources, and 50 m panels cannot prove building absence.

## 4. Prioritised finding register (summary)

Full register with evidence, confidence, impact and recommendation per
finding: `docs/reports/MAP_AUDIT_FINDINGS.json`. Summary (severity by
impact on Greater Harare recognisability/continuity, **not** ease of fix):

| ID | Severity | Status | Short title |
|---|---|---|---|
| MAP-001 | high | confirmed | Legend obscures Goromonzi/Arcturus in canonical regional exports |
| MAP-006 | high | confirmed (gap in layer; real-world extent unverified) | Zero buildings within 3 km of Goromonzi & Arcturus anchors |
| MAP-016 | high | confirmed | Settlement hierarchy/recognisability weakest in the east |
| MAP-002 | medium | confirmed | Export 04 does not show coverage footprints |
| MAP-003 | medium | confirmed | *_link/steps roads (24.68 km) invisible in exports |
| MAP-004 | medium | confirmed | Minor roads wash out on hillshade/imagery |
| MAP-005 | medium | confirmed | Labels halo-free, uniform hierarchy, style drift on save |
| MAP-007 | medium | suspected | 26 routable components ≥1 km detached (largest 29.05 km south) |
| MAP-008 | medium | suspected | 11.32 km primary 'detached' = T-junction graph artefact (likely) |
| MAP-009 | medium | confirmed | Major-road/rail/water naming gaps in source tags |
| MAP-010 | medium | confirmed | POI categories unqueryable (other_tags only); no aeroway layer |
| MAP-011 | medium | confirmed | 10 m imagery 77.2% of AOI; fringes at 50 m only + visible seam |
| MAP-012 | medium | confirmed | 2021/2025/2026 date-stack mismatch (limitation, labelled) |
| MAP-013 | medium | confirmed | run_all.sh bundle mode corrupts its own verification pins |
| MAP-015 | medium | suspected | 28/144 grid cells zero buildings (mostly plausibly rural) |
| MAP-017 | low | confirmed | All layers visible in tree; exports not pixel-identical |
| MAP-018 | low | confirmed | No motorway class; railways unnamed, stations ~absent |
| MAP-020 | low | confirmed | landuse_natural overlaps water bodies (by design) |
| MAP-014 | informational | confirmed | Positive: geometry/CRS/alignment all verified sound |
| MAP-019 | informational | unverified | Geoportal authoritative boundaries still unverified |

Classes kept separate as required: **confirmed data defects**
(MAP-001…005 rendering, MAP-006 layer gap, MAP-009/010 attributes,
MAP-013 provenance); **source-data limitations** (MAP-011 tile
footprint, MAP-012 dates, MAP-009 naming, MAP-018); **rendering/
presentation problems** (MAP-001…005, MAP-017); **possible post-snapshot
real-world change** (unresolved: Goromonzi/Arcturus structures,
fringe growth vs 2021 land cover — none asserted); **unresolvable from
current inputs** (MAP-007/008/015/019 and §5 questions).

## 5. Unresolved questions and blind spots

1. Do structures exist at Goromonzi/Arcturus that the pinned snapshot
   missed? Needs higher-resolution/newer imagery or OSM under a new pin.
2. Does the 29.05 km southern component connect via tracks/paths?
3. Is the fid4398↔trunk T-junction shared-node in the source PBF?
4. Which zero-building grid cells near settlements are genuine rural
   areas vs under-mapping?
5. Authoritative Zimbabwean boundaries (Geoportal unverified).
6. Place-node placement vs true settlement extent for anchor-based
   distances (Chitungwiza/Epworth/Norton ≈1.8–2.0 km to a major road).
7. Blind spots: no field verification; no post-2026-12-30 source checks
   (by ticket rule); junction-level visual audit was sampled at panel
   scale, not every interchange; WorldCover/OSM/imagery alignment was
   checked at panel scale, not sub-pixel.

## 6. Validator gaps (existing checks that would not catch these)

`scripts/validate.py` (0 errors / 2 warnings on rerun) does not check:
road/rail graph connectivity; renderer category completeness or legend
placement; building coverage by settlement window/grid; name
completeness by class; POI category queryability; label-style
persistence; bundle-mode hash preservation (MAP-013). Extending it is
recommended scope for the correction ticket, not done here (audit must
not be made to pass by construction).

## 7. Recommended scope for the next ticket (not implemented here)

1. **Regenerate canonical exports** with legend-outside-frame layouts,
   completed road categories (`*_link`, `steps`), haloed hierarchy
   labels persisted in the project, and a redrawn coverage layout with
   explicit footprints (MAP-001…005). No data changes.
2. **Eastern-settlement verification**: acquire/consult a newer pinned
   OSM snapshot and ≥10 m imagery east of lon 31.356 to resolve
   Goromonzi/Arcturus buildings (MAP-006) before any digitising.
3. **Junction/connectivity pass**: verify MAP-007/MAP-008 junctions in
   the PBF; only then scope connector corrections.
4. **Extraction improvements**: promote POI category fields; consider
   aeroway layer (MAP-010); keep `other_tags` verbatim.
5. **Pipeline hygiene**: fix bundle-mode `run_all.sh` pin corruption
   (MAP-013) with a regression test; extend `validate.py` with the §6
   checks.
6. Explicitly **not** in that scope: AOI changes, Geoportal acquisition
   (still blocked headlessly), WorldCover replacement, any game work.

## 8. Acceptance checklist

- [x] Both exact bundles restored/verified before audit (run IDs §1).
- [x] Existing pipeline reproducibly run on pinned inputs; commands,
      versions and the MAP-013 deviation recorded (§2).
- [x] Canonical vectors/rasters inspected directly (`audit_map.py`,
      `audit_checks.json`), not inferred from prior reports.
- [x] All five exports + QGIS project inspected at full resolution;
      project loaded headlessly, 15/15 layers valid.
- [x] Required settlements/corridors explicitly inspected (A02–A06,
      A08; §3.1 table; eastern corridor A05).
- [x] Confirmed defects / source limitations / suspected / unresolved
      separated (§4, JSON `status` per finding).
- [x] Metrics state method, denominator, units, limitations (§2, §3).
- [x] Audit atlas legible, attributed, under `qgis/audit/` with index
      README (CRS, extents, layers, dates, SHA-256 per panel).
- [x] Finding register stable-ID'd, valid JSON, agrees with this report
      (20 findings both sides).
- [x] No canonical source data, AOI geometry, feature values or raster
      values changed (SHA-256 of tracked AOI/project/exports identical
      before/after; pipeline rerun byte-identical).
- [x] Tests: 62 total pass (53 existing + 9 new in
      `tests/test_audit_map.py`); canonical validation 0 errors /
      2 known warnings.
- [x] Artifact `red-dust-map-audit` (90-day retention, compression 0) is
      uploaded by the workflow step added in
      `.github/workflows/opencode.yml`, with a step summary listing file
      SHA-256s; upload itself executes after this session and is
      therefore **UNVERIFIED from inside the agent** (same convention as
      Ticket 003). Contents are the two audit documents, `qgis/audit/**`,
      and `data/derived/audit_checks.json` + `audit_qgis.json`.
- [x] README and this report state what remains unverified and do not
      mark the map ground-truth-verified or game-ready.

**What remains unverified:** artifact upload outcome; real-world
building presence at Goromonzi/Arcturus; MAP-007/008 connectivity
ground truth; authoritative boundaries; any post-snapshot change.
