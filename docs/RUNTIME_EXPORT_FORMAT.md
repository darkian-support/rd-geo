# Runtime Export Format — chunked Greater Harare world (Ticket 008)

Versioned contract shared by the exporter (`scripts/export_runtime_world.py`),
the verifier (`scripts/verify_runtime_export.py`) and the Godot runtime
(`godot/scripts/main.gd`). Implementation constants live in
`scripts/runtime_world.py`; this document is the human-readable definition.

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
| `buildings.glb` | glTF binary. Merged extruded footprints (top + side primitives per source), no per-building nodes. Heights are the **synthetic placeholder** values in `settings.building_height_synthetic_m` (OSM 4.0 m, Google 3.5 m by default) — configurable, labelled provisional, never written back to the GeoPackage. Polygon parts with holes get side walls for the hole; the top face covers holes (counted per chunk as `parts_with_holes_top_filled`, ≈1 % of sampled OSM parts). |
| `chunk.json` | Runtime sidecar: 31×31 terrain heights (south→north rows, west→east columns, metres, 2 dp), chunk bounds, counts. The Godot runtime loads this first and builds `HeightMapShape3D` collision scaled ×60 in X/Z, so the player cannot fall through a chunk whose visuals are still loading. |
| `lineage.json` | Queryable provenance (`rd-lineage-v1`): roads `[layer, osm_ref, class, name, parts_in_chunk]`; buildings rendered `[feature_id, origin, source_feature_id, matched_ref]`; plus `google_matched_not_rendered` / `osm_matched_not_rendered` records (see Building policy). |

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

## LOD and streaming budgets

- Terrain near mesh: 60 m sampling (from 30 m SRTM). No separate distant
  terrain LOD is exported in v1: chunk terrain is only 1800 triangles, and
  the streaming radius (below) bounds concurrently loaded terrain. If
  measurements on the 4 GB-class target show otherwise, a 180 m distant
  ring can be added per chunk without changing the contract (the height
  grid sidecar already carries the samples to derive it).
- Runtime streaming (`godot/scripts/main.gd`): Chebyshev radius 1 chunk
  (3×3) visual loads, heightfield collision radius +1 hysteresis, at most
  2 new chunk visual loads started per frame, threaded `ResourceLoader`
  loads, deterministic unload beyond radius+2. Startup loads only the
  spawn chunk neighbourhood — never the whole AOI.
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

Verify any export (fail-closed: schema, export_id recomputation, every
asset size/hash, grid/neighbour recomputation, sidecar dimensions):

```bash
python3 scripts/verify_runtime_export.py --root . --manifest artifacts/runtime_world/runtime-manifest.json
```

## Godot test region

The Godot project loads `res://runtime_world/` (a bounded subset produced
by `scripts/prepare_godot_world.py`, Chebyshev radius around a spawn
chunk). The full-AOI export remains authoritative in
`artifacts/runtime_world/` and is published as the workflow artifact
`red-dust-runtime-world`. See `godot/README.md`.
