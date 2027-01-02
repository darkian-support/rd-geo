# Runtime Export Format — chunked Greater Harare world (Tickets 008/009)

Versioned contract shared by the exporter (`scripts/export_runtime_world.py`),
the verifier (`scripts/verify_runtime_export.py`) and the Godot runtime
(`godot/scripts/main.gd`). Implementation constants live in
`scripts/runtime_world.py`; this document is the human-readable definition.

**Schema 2.0.0 (Ticket 009)** adds deterministic multi-resolution assets and
precomputed building-collision boxes. Schema **1.0.0 (Ticket 008) exports
remain verifiable**: the verifier recomputes their `export_id` with
`schema_version="1.0.0"` and applies the v1 asset requirements; the runtime
treats v1 manifests as lod0-only. Evidence: `docs/reports/MOBILE_RENDERING_REPORT.md`.

## Coordinate contract (`rd-world-contract-v1`)

| Item | Definition |
|---|---|
| Source projected CRS | `RD_GreaterHarare_TM_v1` (`+proj=tmerc +lat_0=-17.85 +lon_0=31.10 +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m`), metres. Canonical layers/rasters already live in this CRS; the exporter never mixes degrees and metres. |
| Geographic metadata | Settlement place lon/lat (EPSG:4326) are preserved in the manifest `spawns[].place_lonlat`; projected spawn coordinates are derived by an explicit CRS transform in the exporter. |
| Godot axes | **X = east** (projected easting − origin easting). **Y = up** (elevation). **Z = south** (−(projected northing − origin northing)), so **north is −Z** (Godot forward). |
| Vertical | Godot Y = SRTM elevation value in metres as stored in `elevation_srtm_aoi.tif`; no vertical-datum conversion is applied (publisher values preserved unchanged). |
| World origin | Projected (0, 0) — lon 31.10 E, lat −17.85 — the metric CRS origin. Deterministic and AOI-relative, never machine-local. |
| Units | 1 game unit = 1 metre everywhere. |
| Precision strategy | Meshes are stored **chunk-local** (origin at the chunk's projected south-west corner, in Godot axes), so float32 vertex coordinates stay within ±1800 m. Chunk node positions carry the large world offsets. Godot world positions at AOI extremes are ≲55 km from the origin, well inside float32-exact integer range for centimetre jitter well below terrain sampling. |

Round-trip: `projected_to_godot_world` / `godot_world_to_projected` and the
chunk-local variants in `scripts/runtime_world.py` are exact inverses
(unit-tested, including AOI-corner and boundary points).

## Chunk grid

- Square chunks of **1800 m**, globally aligned to multiples of 1800 m from
  the projected origin: chunk `(cx, cy)` covers projected
  `[cx·1800, (cx+1)·1800) × [cy·1800, (cy+1)·1800)`.
- Chunk ID: `chunk_x<cx>_y<cy>` (e.g. `chunk_x-31_y-16`).
- The export covers the **complete AOI**: every grid chunk whose square
  intersects the AOI polygon is exported (terrain over the whole square;
  roads/buildings clipped to the square). Elevation nodata inside the
  chunk-grid extent is filled by documented nearest-neighbour dilation
  and counted in the manifest (`terrain_global_grid`); missing elevation
  is never replaced with zero.
- Neighbours (`n/ne/e/se/s/sw/w/nw`, projected north = +y) are recorded per
  chunk in the manifest; a neighbour outside the AOI chunk set is `null`.
  The verifier recomputes all neighbour references from the grid.

## Assets per chunk (`artifacts/runtime_world/chunks/<chunk_id>/`)

| File | Content |
|---|---|
| `terrain.glb` | glTF binary. 31×31 vertex grid, 60 m sampling of the canonical 30 m SRTM raster (bilinear), global-grid normals (adjacent chunks share identical edge vertices and edge normals → seam-free). Five elevation-band materials. |
| `roads.glb` | glTF binary. Class-based ribbons for `transport_roads` + `transport_railways`, clipped per chunk (Liang–Barsky), lifted 0.25 m above the terrain heightfield. Widths/lift are **rendering parameters** in `settings` (e.g. motorway 14 m … path 2 m), not source facts. One primitive per highway/railway class present. |
| `buildings.glb` | glTF binary. Merged extruded footprints (top + side primitives per source), no per-building nodes. Heights are the **synthetic placeholder** values in `settings.building_height_synthetic_m` (OSM 4.0 m, Google 3.5 m by default) — configurable, labelled provisional, never written back to the GeoPackage. Polygon parts with holes get side walls for the hole; the top face covers holes (counted per chunk as `parts_with_holes_top_filled`, ≈1 % of sampled OSM parts). This is the lod0 (near) building mesh. |
| `terrain_lod1.glb` / `terrain_lod2.glb` | v2 only. Terrain at 120 m / 300 m sampling: vertices are the subset of the lod0 global-grid samples at stride 2 / 5, so chunk edges coincide at every LOD (verifier-checked against `chunk.json` `lod_heights`). 450 / 72 triangles per chunk (lod0: 1800). |
| `buildings_lod1.glb` | v2 only. Same rendered set; rings Douglas–Peucker simplified within `settings.lod.buildings_lod1_simplify_tolerance_m` (1.5 m; dropped vertices lie within tolerance of kept segments). |
| `buildings_lod2.glb` | v2 only. Same rendered set; axis-aligned bounding-box prism per clipped footprint part (documented deviation: the bbox; holes not represented). |
| `roads_lod1.glb` | v2 only ("far roads"). Major classes only (`settings.lod.roads_far_classes`: motorway/trunk/primary/secondary + links + railway), centrelines Douglas–Peucker simplified within 4 m with endpoints kept (cross-chunk continuity preserved). Minor classes omitted at distance by explicit policy. |
| `collision.json` | v2 only. Precomputed gameplay collision (`rd-collision-v1`): axis-aligned boxes `[x_min,y_base,z_min,x_max,y_top,z_max,origin]` in chunk-local Godot metres from a greedy maximal-rectangle decomposition of each clipped footprint rasterised at `settings.lod.collision_cell_m` (3 m), heights from rectangle-corner terrain + the synthetic heights (origin 0=osm, 1=google). The runtime instantiates shapes only within `collision_activation_distance_m` (300 m) of the player; distant visual buildings never collide. |
| `chunk.json` | Runtime sidecar: 31×31 terrain heights (south→north rows, west→east columns, metres, 2 dp), chunk bounds, counts; v2 adds `lod_heights` (stride-2/5 subsamples, verifier-checked). The Godot runtime loads this first and builds `HeightMapShape3D` collision scaled ×60 in X/Z, so the player cannot fall through a chunk whose visuals are still loading. |
| `lineage.json` | Queryable provenance (`rd-lineage-v1`): roads `[layer, osm_ref, class, name, parts_in_chunk]`; buildings rendered `[feature_id, origin, source_feature_id, matched_ref]`; plus `google_matched_not_rendered` / `osm_matched_not_rendered` records (see Building policy). Identical for every building LOD (provenance is LOD-invariant by construction; verifier checks rendered-count parity). |

All GLBs are written by a stdlib-only deterministic writer
(`runtime_world.write_glb`): no timestamps, no random ids, fixed field
order — identical inputs/settings produce byte-identical assets.

## Building source policy (source-separated, reversible)

Default `osm_preferred_source_separated`:

- **Render** every OSM building (`buildings` layer, OSM geometry) and every
  Google Open Buildings V3 footprint (`buildings_external_google_v3`) that
  has **no** OSM duplicate (`dup_osm_id` empty).
- **Preserve, do not render:** matched Google records are written to the
  per-chunk `lineage.json` with their matched OSM id; matched OSM rows
  rendered under `google_preferred` likewise record the Google ids they
  displaced. No source record is deleted by the export.
- Alternative policies `--building-policy google_preferred` (render Google
  geometry for matched pairs instead) and `--building-policy both` are
  supported by the same exporter, making the selection reversible without
  touching canonical data.

Rationale: the canonical enriched layer's strong-containment conflation
(`overlap_small ≥ 0.75` alone decides a match) can pair a small Google
footprint inside a large OSM complex. The exporter therefore does **not**
trust `buildings_enriched` for rendering. `building_containment_audit.json`
(in the export root, summarised in the manifest and the build report)
directly intersects a deterministic sample of 200+ matched pairs spanning
the `dup_iou` range and classifies them
(similar-size / strong-containment-low-IoU / moderate / other) using
measured overlap, area ratio and centroid distance.

## LOD and streaming budgets (v2; v1 behaviour in parentheses)

- Terrain levels: lod0 60 m / lod1 120 m / lod2 300 m from the same global
  grid (subset vertices → seam-free edges at every stride, verified).
  Buildings: lod0 full, lod1 DP ≤1.5 m, lod2 bbox prisms. Roads: full
  until tier 2, then far-roads (major classes, DP ≤4 m).
- Runtime LOD selection (`godot/scripts/main.gd`): tier from camera
  distance to the chunk centre (lod0 ≤1800 m, lod1 ≤3600 m, else lod2;
  250 m hysteresis), only the selected tier resident per chunk; a tier
  switch loads the new tier threaded before freeing the old node.
  Loads are budgeted (≤2 new per frame) and prioritised by tier, then
  distance from the predicted camera position (position + velocity×2 s).
- Streaming radii (v2): visuals Chebyshev 2 chunks (5×5), terrain
  collision Chebyshev 1 + hysteresis, building-collision **data** for
  Chebyshev 1 chunks but physics shapes only within 300 m (375 m
  deactivation) of the player, inserted ≤1000/frame nearest-first.
  (v1: visuals radius 1, trimesh building collision at load.)
  Startup loads only the spawn neighbourhood — never the whole AOI.
- Per-chunk manifest `lods` metadata records, per level: asset name,
  step/tolerance context, exact GLB vertex/triangle/surface counts
  (verifier recomputes them from GLB accessors), road source-feature
  counts and kept classes, building rendered counts, and collision
  box counts by origin. Top-level `lod` records the tier thresholds,
  tolerances, road class policy and collision policy from `settings.lod`.
- Optional layers (imagery, land cover) are **not** in the v1 runtime mesh
  set: the 10 m Sentinel-2 imagery covers only ≈77 % of the AOI (50 m
  gap-fill elsewhere) and ESA WorldCover is a 10 m categorical raster;
  neither is upscaled or mislabelled. Their absence does not affect the
  runtime (terrain/roads/buildings are self-contained per chunk).

## Manifest (`artifacts/runtime_world/runtime-manifest.json`)

Contains: `export_id` (deterministic, see below), schema/contract versions,
full settings, the three consumed source-bundle records (artifact name,
run id when the workflow consumption record is present, bundle id),
source dataset versions/licences, AOI facts, the global terrain-grid
provenance (nodata/fill counts), spawns, the containment-audit summary,
per-chunk bounds (projected + Godot world), neighbours, counts by
class/source, asset paths/sizes/SHA-256, and totals.

**`export_id`** = `"rd-runtime-" + sha256(canonical_json({schema, contract,
settings, bundle_ids, chunk inventory (chunk_id → asset sha256)}))[:32]`.
Two exports from identical pinned inputs/settings must yield the same
`export_id` and identical chunk asset hashes. The build cache
(`.build-cache.json`, per-chunk keys over settings + source-file hashes +
bundle ids) is a local optimisation only and is **not** part of the
manifest or the export id; it enables incremental rebuilds (unchanged
chunks are reused after hash re-verification; any settings/source change
invalidates the affected keys).

Verify any export (fail-closed: schema (1.0.0 or 2.0.0), export_id
recomputation with the manifest's own schema, every asset size/hash,
grid/neighbour recomputation, sidecar dimensions; v2 additionally:
LOD asset presence, GLB count recomputation, rendered-count parity,
collision sanity, LOD height subsamples and per-LOD seams):

```bash
python3 scripts/verify_runtime_export.py --root . --manifest artifacts/runtime_world/runtime-manifest.json
```

## Godot test region

The Godot project loads `res://runtime_world/` (a bounded subset produced
by `scripts/prepare_godot_world.py`, Chebyshev radius around a spawn
chunk; the subset manifest's `subset_note` states the chunk count and
that it is not the complete AOI). The full-AOI export remains
authoritative in `artifacts/runtime_world/` and is published as the
workflow artifact `red-dust-runtime-world`. Android debug APKs built
from the subset are published as `red-dust-android-debug-apk`
(Ticket 009). See `godot/README.md`.
