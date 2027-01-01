# Runtime World Build Report — Ticket 008

Chunked, Godot 4.7-ready Greater Harare world built from the verified
canonical GIS database. This report records **measured** outputs from
this run only; desktop/runner numbers are never presented as Android
device results. Format/contract: `docs/RUNTIME_EXPORT_FORMAT.md`.
Screenshot evidence: `docs/reports/runtime_world_central_harare.png`.

## Verdict

| Deliverable | Status |
|---|---|
| Reproducible complete-AOI chunked export pipeline | **Complete** — 961 chunks, verified, byte-identical on forced rebuild |
| Godot 4.7 project loads continuous 3D region, walks across chunks, streams/unloads | **Complete (headless + Xvfb software-GL verified)** — autotest PASS |
| Android touch controls | **Implemented, not device-verified** (no device on runner) |
| Desktop keyboard/mouse controls | Implemented; movement/physics path exercised by autotest external drive (mouse capture not exercisable headless) |
| Android debug APK | **Built and signature-verified** (64 MB, arm64); runnable-on-device **unverified** (no device attached, `adb devices` empty) |
| Phone performance (4 GB / 6 GB profiles) | **Not measured — no device.** No phone FPS/memory claim is made |
| Building conflation containment concern | **Resolved by bypass** — source-separated policy + measured audit (below) |
| Full-AOI export published as workflow artifact | Export verified locally; publication via the pre-declared `red-dust-runtime-world` upload step after this agent run (artifact name/retention in the workflow summary) |

## Pinned inputs consumed (workflow-restored, verified before agent start)

| Bundle | Run ID | Artifact | Bundle ID |
|---|---|---|---|
| Base BGS/OSM source | 53010516666 | `red-dust-source-bundle` | `rd-source-16b6e7d235af4ac68ad0ad6eb1131d41` |
| Land cover | 53104845426 | `red-dust-landcover-source-bundle` | `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a` |
| Buildings | 53132730721 | `red-dust-building-source-bundle` | `rd-buildings-1cd686dbd35f6ca5281ac87da8384361` |

All three bundle verifiers passed in this run
(`verify_source_bundle.py`, `verify_landcover_bundle.py`,
`verify_building_bundle.py`). The intended workflow wiring (required
numeric `building_bundle_run_id` defaulting to `53132730721`, exact-run
download, restore to `data/raw/buildings/`, verification before the
agent, consumption record + step summary, persistence as next default)
is present in `.github/workflows/opencode.yml` as loaded for this run
(preparatory commit `d33332e`); Ticket 008 extends
`tests/test_workflow_run_ids.py` to lock in the building input,
ordering and persistence, and the pre-declared `red-dust-runtime-world`
upload step (manifest verified before upload).

Export identity:

- `export_id`: `rd-runtime-bc0be19d0fd9041e8c3d911accfed180`
- `runtime-manifest.json` SHA-256:
  `9847d5c9f88de20790e0e6b35370e5deb23264ba6b5329ad507560e07d375946`
- Manifest: `artifacts/runtime_world/runtime-manifest.json`
  (imports/uploads per the workflow step; gitignored locally).

## Canonical baseline rebuilt this run

The derived GIS products were rebuilt from the restored bundles
(`build_aoi`, `extract_osm_canonical`, `build_rasters`,
`build_landcover`, `build_buildings_enriched`, `compare_bgs_osm`,
`validate`), then:

- `scripts/validate.py`: **0 errors, 2 warnings** (the pre-existing
  Sentinel-2 77.1 %/77.2 % AOI coverage warnings; unchanged).
- Full test suite (`python3 -m unittest discover -s tests`):
  **147 tests OK (3 skipped — QGIS-dependent)**, including the new
  `tests/test_runtime_world.py` (23 tests) and extended workflow tests.
- Canonical counts reproduced exactly (roads 40,858; railways 386;
  OSM buildings 428,120; Google external 908,761; enriched 1,113,120).

## Export design decisions

- **Format:** per-chunk glTF/GLB (terrain/roads/buildings) written by a
  stdlib-only deterministic writer, plus `chunk.json` (terrain
  heightfield sidecar) and `lineage.json` (provenance). Measured import
  into Godot 4.7 was fast and reliable (below), so glTF was retained.
- **Grid:** 1800 m chunks aligned to the projected origin (contract
  `rd-world-contract-v1`). The 52×35 envelope grid has 961 chunks
  intersecting the 2780.49 km² AOI.
- **Terrain:** canonical SRTM sampled bilinearly onto a global 60 m
  grid (source nominal 30 m; no street-level detail implied). Source
  nodata points inside the grid extent: **0** (no dilation fill was
  needed; the counter is recorded in the manifest). Edge vertices and
  normals are global-grid values, so seams are exact (verified below).
- **Roads/rail:** class ribbons clipped per chunk (no duplicated
  boundary segments); widths/lift are labelled rendering parameters.
- **Buildings:** merged chunk meshes (≤4 primitives/chunk), synthetic
  placeholder heights (OSM 4.0 m / Google 3.5 m, flagged in settings).
  **Source-separated policy:** OSM geometry rendered for OSM buildings;
  Google geometry rendered only where it has no OSM duplicate. Matched
  records of the non-rendered source are preserved in `lineage.json`
  (`google_matched_not_rendered`: 227,287 chunk assignments for 223,761
  unique matched rows — cross-boundary rows appear in each intersecting
  chunk) and are re-renderable via `--building-policy google_preferred|both`.
  Rendering from `buildings_enriched` was deliberately **not** used.
  Note: `dup_osm_id` is stored prefixed (`osm:<id>`) while OSM layers
  carry bare ids — the exporter normalises this (found by the audit;
  documented in `docs/DATA_MODEL.md`).
- **Land cover / imagery:** evaluated, **not baked into v1 runtime
  meshes**. ESA WorldCover 2021 (10 m categorical, CC BY 4.0) and the
  Sentinel-2 imagery (10 m over ≈77 % of the AOI, 50 m gap-fill) remain
  canonical GIS products; upscaling them into runtime textures would
  misrepresent their resolution/coverage and cost device memory for no
  traversal benefit. The runtime is fully functional without them
  (by construction: nothing loads them).

### Building containment audit (focused check)

Deterministic sample of 250 of the 223,761 matched Google→OSM pairs
(every (n//200)-th row sorted by `dup_iou`, union the 50 lowest-IoU),
geometries intersected directly (`building_containment_audit.json`):

| Classification | Count |
|---|---:|
| Similar-size, high-IoU (plausible same building) | 167 |
| Strong containment, low IoU (small Google inside large OSM) | **68** |
| Moderate overlap | 15 |
| Other / missing geometry | 0 |

The strong-containment class is real and unsafe to trust as
same-building matches — e.g. `google-ob-v3-193-399785` (9.0 m²,
100 % inside OSM `648461341`, a 29,054 m² polygon, IoU 0.0003,
centroid distance 79 m) and three more matched pairs into the same
OSM complex. These are most plausibly distinct small structures
inside/around a large OSM complex polygon. **Resolution:** the
runtime policy above never deletes either record and never renders
from the conflated layer, so the concern is safely bypassed rather
than trusted. (Visually, a fully-contained Google footprint inside a
rendered OSM mass contributes no separate silhouette under OSM
precedence; under `google_preferred` it would replace the complex —
neither choice is presented as ground truth.)

## Measured export output

Total asset bytes **526,054,379** (501.7 MiB) for 961 chunks;
forced rebuild ≈101 s (chunk loop), incremental reuse of all chunks
≈27 s wall including hash re-verification and the audit passes.

| Asset | Total bytes | Largest chunk |
|---|---:|---|
| `buildings.glb` | 348,149,416 | `chunk_x-6_y-9` 3,289,092 |
| `lineage.json` | 94,973,954 | `chunk_x-6_y-9` 835,512 |
| `terrain.glb` | 44,672,768 | `chunk_x-21_y-2` 51,556 |
| `roads.glb` | 30,209,964 | `chunk_x-3_y1` 163,012 |
| `chunk.json` | 8,048,277 | 8,452 |

Geometry totals (all chunks): terrain 944,285 verts / 1,729,800 tris;
roads 784,082 / 681,306; buildings 15,543,384 / 13,289,160
(1,127,103 rendered-building chunk assignments = 1,113,120 unique
rendered footprints + cross-boundary duplicates by design — no source
feature is lost: unique IDs seen = layer counts exactly for roads
40,858, railways 386, OSM buildings 428,120, Google rows 908,761).
373 polygon parts with holes have their top face filled (side walls
for holes are emitted; counted per chunk).

Verification performed on the final export:

- `scripts/verify_runtime_export.py`: **OK** (schema, export_id
  recomputation, all 4,805 asset sizes/hashes, grid/neighbour
  recomputation, sidecar dimensions).
- **Seam check:** all 1,825 adjacent chunk-edge pairs (E and N) have
  identical shared-edge heights (max diff 0.0). This check is now also
  enforced fail-closed inside `verify_runtime_export.py`.
- **Policy reversibility exercised:** a full `--building-policy
  google_preferred` export to a scratch directory verified OK
  (export `rd-runtime-14a9560f33735cd0fea50188f7a6a487`, 534,162,408
  bytes; rendered 920,544 Google + 216,786 OSM-unmatched assignments,
  217,060 matched-OSM preserved-not-rendered assignments; no-loss
  check exact), then was discarded — the default
  `osm_preferred_source_separated` export above remains authoritative.
- **Reproducibility:** a second forced rebuild produced a
  byte-identical `runtime-manifest.json` (same SHA-256 above); an
  incremental run reused 961/961 chunks and also reproduced the
  identical manifest.

Spawns (place point snapped to nearest mapped road, manifest
`spawns[]`): central Harare (3.17 m to service road), Chitungwiza
(15.65 m, tertiary), Goromonzi/eastern corridor (31.26 m, secondary),
Norton (western corridor).

## Godot runtime verification (this runner — not a phone)

Godot **4.7.stable** (`Godot_v4.7-stable_linux.x86_64`,
`5b4e0cb0f`), GL Compatibility. Test region copied by
`prepare_godot_world.py`: 34 chunks (5×5 central Harare radius 2 +
3×3 Goromonzi), 37,919,935 asset bytes; `--import` of 102 GLBs took
≈5–7 s wall on this runner; `godot/.godot` ≈37 MB.

Headless autotest (`godot --headless --path godot -- --autotest`,
**PASS**, exit 0; wall 3m44s because physics frames pace in real time
— CPU user time ≈5 s):

- Spawn chunk + 3×3 neighbourhood loaded (9 chunks) threaded; chunk
  visual totals 49–717 ms each on this runner (budget ≤2 new loads
  per frame); **peak concurrently loaded = 13 chunks** during
  traversal (9 desired + hysteresis retention).
- Player grounded at spawn: player Y 1475.610 vs sidecar terrain
  1475.596 (**0.015 m**).
- HeightMap raycast probes (7 points): max error **0.172 m**
  (exact-edge +X/+Z probes are ambiguous between adjacent bodies and
  were replaced by one-step-inside probes; documented in code).
- **Walked across 2 chunk boundaries** (frames 2419 and 13331) at the
  autotest drive pace (16 m/s external drive, bypass steering around
  buildings; human walk/sprint remain 6/13 m/s), never fell below
  terrain; max |player Y − terrain height| while grounded = 2.87 m
  (terrain-only comparison — includes any building-top contact).
- Teleport to Goromonzi spawn: eastern 3×3 loaded, all central
  chunks unloaded. Load failures: **0**.
- Maxima on this runner: heightmap build ≤1 ms/chunk; visual
  instantiate ≤115 ms/chunk; building trimesh collision ≤115 ms/chunk
  (the worst dense chunk — a real hitch risk to watch on device).
- Mesh surfaces in the 9 spawn chunks: terrain 14 + roads 98 +
  buildings 36 = **148 surfaces** (≈ draw calls).

Visual inspection: Xvfb + llvmpipe OpenGL screenshot
(`docs/reports/runtime_world_central_harare.png`, 1280×720, camera
30 m above the Harare spawn looking down): terrain, class-coloured
road ribbons with connected junctions, tan OSM and cyan
Google-only building massing all aligned and grounded; HUD shows
chunk/loaded/FPS/memory. The HUD's FPS reading under llvmpipe
software rendering (single digits) is **not** a performance result
and is not claimed as one. Godot static-memory monitor read
163.4 MB with 9 chunks loaded; `/usr/bin/time -v` around the Xvfb
screenshot run reported ≈536 MB peak RSS for the process tree
(Xvfb + Godot + software GL). Neither is an Android measurement.

Controls: keyboard/mouse and touch (left-half drag move / right-half
drag look) are implemented in `godot/scripts/player.gd`. The
movement/physics code path is exercised by the autotest's external
drive; actual mouse capture and touch input were **not** exercised
(no interactive display or touchscreen on this runner).

## Android debug APK

Built successfully with Godot 4.7 export templates, Android SDK
(command-line tools 17093898, platform/build-tools 35; Godot's
template targets SDK 36), JDK 17:

- File: `godot/build/red-dust-debug.apk` (gitignored; not committed)
- Size: 66,647,833 bytes; SHA-256
  `566d8c09b92d0d054f05fac6b44e3e5b51da769f87f11b9f43c4ab2d90ca4449`
- Package `org.reddust.harare`, versionName `0.1.0`, versionCode 1,
  minSdk 24, arm64-v8a only, signed (apksigner: v2/v3 verified,
  debug keystore generated locally on the runner — not committed).
- Contents verified by archive inspection: imported `.scn` for all
  102 subset GLBs + `chunk.json` sidecars + manifest are packaged.

**No Android device was available** (`adb devices`: none), so the APK
has not been installed or run on hardware. Touch controls, 4 GB-class
memory behaviour, sustained-traversal FPS and thermals remain
**unverified**. Target profiles for the first device run: 4 GB RAM
(primary — the streaming budgets above are sized for it: ≤13 chunks
concurrently, ≤148 surfaces in dense urban spawn neighbourhood,
worst building-collision build ≈115 ms on this runner CPU), 6 GB
secondary. Device, OS, renderer and resolution must be recorded from
that actual run before any phone performance claim.

## Limitations and remaining work

1. **Phone verification** is the main open item (install the APK or a
   rebuild on a 4 GB-class device; record FPS/memory/hitches with
   the HUD counters).
2. Terrain runtime sampling is 60 m (source SRTM nominally 30 m);
   export has no separate distant terrain LOD (streaming radius
   bounds the load instead — revisit if device measurements demand).
3. Building heights are synthetic placeholders; polygon holes are
   top-filled (373 parts); building collision is a per-chunk trimesh
   whose build cost (≤115 ms here) may hitch on a phone CPU — a
   simplified-collision policy may be needed after device profiling.
4. The APK bundles only the 34-chunk test region; the full-AOI
   export (961 chunks) is the workflow artifact. Streaming the full
   AOI on device would require shipping chunks via download/bundles,
   which is out of scope here.
5. Imagery/land-cover runtime layers are deferred (see above);
   ESA 2021/10 m identity and the 77 %-at-10 m imagery coverage are
   documented in the manifest and `docs/RUNTIME_EXPORT_FORMAT.md`.
6. The ODbL game-redistribution question for OSM-derived content
   (Ticket 007) is unchanged by runtime packaging.

Historical GIS reports/audit findings are retained unchanged; this
ticket changes no canonical GIS layer.
