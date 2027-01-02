# Mobile Rendering Report — Ticket 009

Multi-resolution (LOD) Godot renderer, separated collision, diagnostic
benchmark harness and a verified diagnostic Android APK, built on the
Ticket 008 chunked runtime world. Historical Ticket 008 measurements
in `RUNTIME_WORLD_BUILD_REPORT.md` are **not** rewritten; the v1
baseline below was re-measured in this run with the same harness.

**Headline honesty note:** no Android device was attached to this
runner (`adb devices` empty). Every frame-time number below is a
CI/desktop (llvmpipe software-GL or headless CPU) measurement.
**Physical-device validation is PENDING USER TEST** — exact
instructions in §8. Nothing below claims phone FPS.

## 1. Pinned inputs (workflow-restored bundles, verified fail-closed)

| Bundle | Run ID | Artifact | Bundle ID |
|---|---|---|---|
| Source (BGS/OSM) | 53010516666 | `red-dust-source-bundle` | `rd-source-16b6e7d235af4ac68ad0ad6eb1131d41` |
| Land cover | 53104845426 | `red-dust-landcover-source-bundle` | `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a` |
| Buildings | 53132730721 | `red-dust-building-source-bundle` | `rd-buildings-1cd686dbd35f6ca5281ac87da8384361` |

All three bundle verifiers passed in this run before any derived data
was built. Canonical GIS was rebuilt from them
(`validate.py`: **0 errors, 2 warnings** — the pre-existing
Sentinel-2 coverage warnings). No source was re-downloaded; Godot
4.7.stable (`5b4e0cb0f`) and its export templates were fetched from
the official GitHub release (the only network acquisition; templates
SHA-256 `9714459d…e99eec`, 1,279,207,690 B).

## 2. Baseline (Ticket 008 v1, reproduced before optimisation)

The v1 exporter (schema 1.0.0) was rerun unchanged from the rebuilt
canonical data and reproduced the Ticket 008 export **exactly**:

- `export_id` `rd-runtime-bc0be19d0fd9041e8c3d911accfed180`, 961 chunks,
  **526,054,379 asset bytes**, verifier OK, no-loss check exact
  (roads 40,858; railways 386; OSM buildings 428,120; Google 908,761).
- Export wall 96.9 s, peak RSS 532,516 KB.
- Godot test subset for benchmarks (identical for baseline and
  optimised): 52 chunks — central Harare radius 2 (25) + Goromonzi,
  Norton, Chitungwiza radius 1 (9 each) — **66,323,858 B**;
  `godot --import` 6.21 s, `godot/.godot` 65,289,736 B.
- Headless autotest **PASS** (wall 223.8 s, RSS 312,204 KB):
  2 boundary crossings (frames 2419/13331), raycast max error
  0.172 m, max ground deviation 2.87 m, 0 load failures;
  maxima: heightmap build 1 ms, visual instantiate **+ building
  trimesh collision combined 88 ms/chunk** (the v1 code timed both
  in the same window — that combined cost is the collision hitch
  Ticket 009 removes).
- Baseline debug APK (same 52-chunk subset): 95,388,777 B,
  SHA-256 `5ef6f7e9cbbe1bd399a8c2a8fdecd79c0acf50d3bb1d2502eb80f62a67b91933`,
  package `org.reddust.harare`, arm64-v8a, apksigner v2/v3 verified
  (built here only as a comparison point; not the published APK).

Full-AOI asset totals (exact GLB accessor counts, not GPU counters):

| Asset | Bytes | Vertices | Triangles | Surfaces |
|---|---:|---:|---:|---:|
| buildings | 348,149,416 | 15,543,384 | 13,289,160 | 3,160 |
| terrain (60 m) | 44,672,768 | 944,285 | 1,729,800 | 1,367 |
| roads | 30,209,964 | 784,082 | 681,306 | 3,927 |
| lineage.json | 94,973,954 | — | — | — |
| chunk.json | 8,048,277 | — | — | — |

## 3. Multi-resolution assets (schema 2.0.0, deterministic)

`scripts/export_runtime_world.py` now exports, per chunk, in addition
to the unchanged v1 assets (`terrain`, `roads`, `buildings` = lod0):

| LOD asset | Representation | Full-AOI bytes | Triangles (total / per chunk) |
|---|---|---:|---:|
| `terrain_lod1` | 120 m (every 2nd global-grid sample) | 12,522,932 | 432,450 / 450 |
| `terrain_lod2` | 300 m (every 5th sample) | 3,179,448 | 69,192 / 72 |
| `buildings_lod1` | Douglas–Peucker ≤1.5 m on rings | 334,298,116 | 12,712,042 / 13,227 |
| `buildings_lod2` | axis-aligned bbox prism per part | 299,714,728 | 11,271,120 / 11,728 |
| `roads_lod1` (far) | major classes only, DP ≤4 m | 1,174,844 | 10,388 / 11 |
| `collision.json` | greedy-rectangle footprint boxes, 3 m grid | 161,760,674 | — (boxes) |

Terrain lod0 is 1,800 tris/chunk: lod1 −75 %, lod2 −96 %.
Roads far keeps motorway/trunk/primary/secondary (+links) and
railway only: −98.5 % triangles vs full roads; endpoints are kept
by simplification, so cross-chunk continuity is preserved.
Building savings are deliberately modest (most footprints are
already near-rectangles; lod1 −4 % tris, lod2 −15 % tris / −14 %
bytes) — measured, not inflated. All LODs render the **same
source-separated record set** (OSM geometry + Google-only; matched
records preserved in lineage, synthetic heights flagged as
placeholders in settings), share chunk-local origins/bounds, and
terrain edges coincide at every stride because LOD vertices are a
subset of the global 60 m grid (verifier checks subsample equality
plus east/north edge equality at lod1/lod2 for every chunk pair).

Full v2 export: `rd-runtime-9ecc35d17f5655614a250a02f73f4731`,
961 chunks, 1,341,169,275 B for **all tiers stored on disk**
(only one tier per chunk is resident at runtime — §4). Verifier OK
(schema-aware: v1 exports still verify with recomputed v1
export_ids; v2 checks LOD GLB counts vs accessors, rendered-count
parity across building LODs, collision sanity, LOD heights/seams).

## 4. Runtime LOD selection

- Visual neighbourhood: Chebyshev radius **2 chunks** (5×5) around
  the player (radius 1 in v1). Tier by camera distance to chunk
  centre: lod0 ≤1800 m, lod1 ≤3600 m, else lod2 (roads: lod0 until
  tier 2, then far roads), with 250 m hysteresis against thrash.
- Only the selected tier's scenes are instantiated per chunk.
  A tier switch loads the new tier threaded first and frees the old
  node only at swap (measure: max swap 0 ms in autotest; momentary
  overlap within the swap frame only, no persistent double
  residency, no blank hole).
- New loads budgeted ≤2/frame, prioritised by tier then distance
  from the **predicted** camera position (player pos + velocity×2 s).
- At the Harare spawn settle: 25 chunks resident = lod0×4, lod1×9,
  lod2×12 (autotest). Instantiate maxima ~1 ms/chunk for the cheap
  tiers (v1 combined instantiate+trimesh was 88 ms).

## 5. Collision separated from visuals

- **No `create_trimesh_collision` anywhere** (locked by test).
  Building collision is precomputed offline in `collision.json`:
  each clipped footprint is rasterised on the 3 m grid and greedily
  decomposed into maximal rectangles (a rectangular footprint = 1
  box), heights from run-corner terrain + the synthetic heights.
- Runtime shapes exist **only within 300 m of the player**
  (deactivate beyond 375 m), from chunks within Chebyshev radius 1
  whose data is parsed ahead. Insertion is pumped ≤1000
  shapes/frame, nearest first; scans run on >25 m movement / 2 s.
  Measured: peak **2,350 active shapes** during traversal, pump
  ≤7 ms/frame-batch; first-touch scan+parse worst 67 ms once per
  dense area (then cached). Terrain heightfield collision is
  unchanged and independent (radius 1, seam-safe global grid).
- Design measurements that drove this shape: single-bbox-per-
  footprint boxes measurably sealed alleys/concavities (harness
  trapped in a dead-end pocket between boxes); per-row grid-run
  boxes produced 21k shapes/chunk → 139,977 nodes and 436 MB
  static memory in the dense view — rejected. Greedy rectangles +
  metre-radius activation keeps the walkability fidelity (probe:
  nearest active box raycast hit **exactly** its top,
  1479.25 = 1479.25) at bounded node/memory cost.
- Autotest (headless, v2): **PASS** — spawn grounded (raycast max
  error 0.172 m), 1,260 active box shapes at spawn settle, no
  active shape beyond deactivation distance, 1 central + 1 eastern
  boundary crossing (total 2), max ground deviation 1.14 m, never
  fell below terrain, central chunks **and** building-collision
  bodies unload after teleporting east, 0 load failures,
  peak 25 loaded chunks, RSS 218,912 KB. (Blind cross-country
  steering loops in one CBD dead-end alley — a human steers
  visually; the harness therefore proves the second crossing on
  the eastern leg. Recorded in code, not hidden.)

## 6. Benchmarks: baseline vs optimised (llvmpipe, NOT a phone)

Method identical both sides: Godot 4.7, Xvfb llvmpipe software GL,
1280×720, `--benchmark=<route>` (added before optimisation with the
renderer unchanged), 299 sampled process frames (stationary routes).
llvmpipe rasterises on CPU: absolute values are **not** GPU/phone
performance; they compare host-side rendering+physics cost only.

| Route | v1 avg/p95/max ms | v2 avg/p95/max ms | v1 loaded/tris/static | v2 loaded/tris/static |
|---|---|---|---|---|
| dense (central) | 99.1 / 116.7 / 122.0 | 111.2 / 114.1 / 142.2 | 9 / 411,444 / 163.9 MB | 25 / 889,564 / 77.6 MB |
| open (Norton) | 68.7 / 70.0 / 146.5 | 69.8 / 71.2 / 74.9 | 9 / 163,932 / 87.0 MB | 9 / 150,000 / 54.0 MB |
| longview (80 m up) | 109.6 / 110.0 / 148.1 | 126.9 / 129.2 / 148.4 | 9 / 411,444 / 163.9 MB | 25 / 889,564 / 77.6 MB |
| traversal | 96.6 / 106.7 / 146.9 | 119.5 / 130.0 / 142.0 | 12 / 543,769 / 204.9 MB | 25 / 889,564 / 90.3 MB |

Honest reading: under llvmpipe the v2 frame times are **not
better** — v2 deliberately renders a 5×5-chunk world (to ~5.4 km)
where v1 rendered only 3×3 (~2.7 km), and software rasterisation
pays for the extra distant geometry even at lod2. What improves
measurably on this host: static memory (−53 % dense, −38 % open),
peak RSS (536 MB vs 621 MB dense), per-chunk instantiate cost for
distant tiers (~0–6 ms vs 88 ms combined instantiate+trimesh),
and the *cost gradient with distance* (a lod2 chunk is
72 terrain tris + 11 road tris vs 1,800 + ~700 at lod0). Node
count rises (1,475 vs 112 dense) because collision boxes are
nodes — bounded by the 300 m policy (1,260 shapes dense settle).
Draw calls are Godot last-frame estimates (254 vs 189 dense —
more chunks resident), not exact GPU counters. Whether a real
4 GB phone GPU/CPU prefers this trade-off is exactly what the
device test (§8) must measure; it is **not** claimed here.

Visual inspection: `baseline_dense_central_harare.png` (v1) and
`optimized_dense_central_harare.png` (v2) are the identical
street-level viewpoint; `optimized_longview_central_harare.png`
shows the elevated 5×5 neighbourhood with lod transitions, roads
and terrain continuous (no cracks/holes/duplicates visible).

## 7. Android APK artifact

Built and verified on this runner with the workflow's own checks
(aapt badging, apksigner, SHA-256):

- File `godot/build/red-dust-debug.apk` (gitignored), published by
  the pre-declared workflow step as artifact
  **`red-dust-android-debug-apk`** (90-day retention) with
  `build-metadata.json` (run ID, commit SHA, package, ABI, size,
  SHA-256, Godot version, signature result).
- This run: **204,121,719 bytes**, SHA-256
  `e72db1d7929f9fde04330912614d4c3f2fbb2a8a8b3aead93316c64447a38258`,
  package `org.reddust.harare` v0.1.0 (code 1), minSdk 24,
  targetSdk 36, `arm64-v8a` only, apksigner v2/v3 **Verifies**.
- Contents: the deterministic 52-chunk test-region subset
  (central radius 2 + Goromonzi/Norton/Chitungwiza radius 1) —
  **not** the complete 961-chunk AOI. The HUD shows the export_id
  (`rd-runtime-9ecc35d1…`) and "52 of 961" on screen so device
  feedback can be tied to this exact build.
- Verification: `python3 -m unittest discover -s tests` passes
  (including new v1/v2 verifier tests and workflow APK-ordering
  tests); canonical `validate.py` 0 errors / 2 warnings;
  `verify_runtime_export.py` OK on the full 961-chunk v2 export.

## 8. Physical-device validation — PENDING USER TEST

No device was attached (`adb devices`: none). Do not treat any
number above as phone performance. Procedure for the tester:

1. Open this workflow run in GitHub Actions → artifact
   `red-dust-android-debug-apk` → download and unzip
   (`red-dust-debug.apk` + `build-metadata.json`).
2. Verify SHA-256: desktop `sha256sum red-dust-debug.apk`
   (Linux/macOS) or `Get-FileHash` (PowerShell); on-device use any
   SHA-256 file-hash app, or compare against `build-metadata.json`.
   Expected for the locally built file above:
   `e72db1d7929f9fde04330912614d4c3f2fbb2a8a8b3aead93316c64447a38258`
   (the workflow metadata is authoritative for its own build).
3. Install: enable "install via USB / unknown apps" for your file
   manager, or `adb install red-dust-debug.apk`. Package
   `org.reddust.harare` ("Red Dust Harare"), arm64 devices only.
4. Launch. The HUD must show export
   `rd-runtime-9ecc35d17f5655614a250a02f73f4731`, schema 2.0.0,
   "52 of 961". Screenshot that HUD with your feedback.
5. Run each route ≥2 minutes, phone at room temperature, battery
   >50 % or on charge (note which), power-saving off, other apps
   closed, screen brightness fixed: (a) stand in central Harare
   (spawn) — note FPS/frame p95/static MB/node count after loads
   settle; (b) teleport keys are desktop-only — on touch, walk to
   a chunk boundary and cross it several times (watch LOD counts,
   queued/loading, any hitch on the "latest load/collision" line);
   (c) walk into dense buildings — confirm you cannot walk through
   nearby buildings and that backing away frees you; (d) long
   walk/sprint east across ≥2 chunk boundaries.
6. Report back: device model, Android version, RAM, renderer
   (GL Compatibility by construction), resolution, battery/power
   mode, test duration per route, HUD frame p95/static MB/peaks,
   worst hitch and where, any holes/popping/missing buildings,
   and thermal throttling observations. Logcat
   (`adb logcat | grep -i red`) or a screen recording is ideal;
   the in-game benchmark JSON writes to the app's user-data dir
   and prints `[benchmark]` lines to logcat when run via desktop,
   on device use the HUD readings + recording.

## 9. Acceptance criteria mapping

- [x] v1 baseline reproduced and recorded (§2) before optimisation.
- [x] Complete 961-chunk export remains supported + verified (v2,
  and v1 exports still verify).
- [x] Deterministic terrain/building multi-resolution assets;
  explicit road distance policy (§3).
- [x] Coordinates/lineage/synthetic-height status preserved in
  every LOD (same rendered set; verifier parity checks).
- [x] Runtime distance-based tier selection, one tier resident
  per chunk (swap-after-load), hysteresis (§4).
- [x] Batching: merged per-chunk meshes retained (≤4 surfaces per
  building mesh); distant tiers reduce resident triangles (§6).
- [x] Collision independent of visual tier, metre-radius limited,
  precomputed boxes, staged activation (§5).
- [x] Player grounded; cannot walk through nearby buildings
  (box probe + drive legs); no collision holes at boundaries
  (autotest crossings with collision active).
- [x] Diagnostic HUD + benchmark harness with honest counter
  labelling (§6, godot/README).
- [x] Baseline vs optimised compared like-for-like (§6), with
  llvmpipe caveats stated, not hidden.
- [x] APK built, package/ABI/signature verified, hashed (§7);
  workflow uploads `red-dust-android-debug-apk` (90 days) with
  metadata (run ID, commit, package, ABI, size, digest, Godot).
- [x] APK scope documented: 52 of 961 chunks, in HUD + docs.
- [ ] **Physical-device validation: PENDING USER TEST** (§8) —
  no device on this runner; nothing fabricated.
- [x] Full test suite, canonical validation, export verification,
  Godot autotest, benchmarks and APK build run in this run.

## 10. Known limitations

1. llvmpipe frame times do not predict phone GPU behaviour (§6);
   the 204 MB APK and radius-2 residency need device evidence.
2. Building lod2 bbox prisms deviate from footprints by design
   (documented); lod1 tolerance 1.5 m; building heights remain
   synthetic placeholders, holes top-filled as in v1.
3. First-touch collision scan+parse in a dense area costs up to
   ~67 ms once (cached thereafter); pump batches ≤~7 ms.
4. Tier swaps can pop at thresholds despite hysteresis and
   load-before-swap (no fade — transparency was judged worse
   than popping for this renderer/population).
5. The APK contains only the 52-chunk test region; streaming the
   full AOI to a device remains future work (as in Ticket 008).
