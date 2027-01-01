# Ticket 008 — Build a chunked, Godot-ready Greater Harare world package

## Objective

Turn the verified Greater Harare geographic database into a reproducible, spatially chunked world package that a Godot 4.7 runtime can load efficiently on Android-class hardware.

This is the transition from GIS production to game-world construction. Do not spend the ticket producing another general map audit, comparing more global datasets, or expanding the geographic AOI. Use the existing source-backed data and make it consumable by a real-time 3D engine.

The terminal deliverable is:
1. a reproducible export pipeline that converts the canonical GIS products into spatially chunked runtime assets;
2. a Godot 4.7 project/test harness that loads the exported world, supports on-foot traversal, and proves that chunks load and unload without loading the entire AOI into memory;
3. a runnable Android debug APK (or a precise, evidenced build blocker if the runner cannot produce one);
4. a measured performance and correctness report using the actual exported data and target device profiles;
5. an updated reusable source-bundle workflow that restores the exact building source artifact before processing.

The initial playable area must be a meaningful, continuous Greater Harare region, not a tiny arbitrary showcase disconnected from the full AOI. The export system must support the complete 2,780.49 km² AOI even if the first runtime validation uses a bounded set of adjacent chunks.

## Pinned inputs and workflow requirements

Current known source artifacts:
- Base BGS/OSM source: run `53010516666`, artifact `red-dust-source-bundle`, bundle ID `rd-source-16b6e7d235af4ac68ad0ad6eb1131d41`.
- Land cover: run `53104845426`, artifact `red-dust-landcover-source-bundle`, bundle ID `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a`.
- Buildings: run `53132730721`, artifact `red-dust-building-source-bundle`, bundle ID `rd-buildings-1cd686dbd35f6ca5281ac87da8384361`.

Update `.github/workflows/opencode.yml` to add a required numeric `building_bundle_run_id` dispatch input defaulting to `53132730721`. Before OpenCode starts:
- download `red-dust-building-source-bundle` from that exact run ID;
- restore the exact files to their expected repository paths;
- run `scripts/verify_building_bundle.py --root . --manifest data/building-source-manifest.json`;
- write `data/building_bundle_consumption.json` with run ID, artifact name, bundle ID, verification timestamp, manifest path and restored paths;
- include the consumed run ID and bundle ID in the step summary;
- fail closed on missing artifact, missing files, unexpected files, checksum mismatch or bundle-ID mismatch. No fallback download and no silent skip.

Extend the existing pre-agent persistence step so the selected building run ID becomes the next dispatch default, just as the source and land-cover IDs do. Extend workflow tests to cover the required input, exact artifact name/run ID, restore paths, verification-before-agent ordering and default persistence.

Update the agent prompt's source-bundle instructions to explain the mandatory building bundle restore. Preserve all existing source and land-cover restore behaviour. Do not remove or weaken existing fail-closed checks.

The existing post-agent building source upload step is already declared. Preserve it unchanged unless a concrete path mismatch requires a compatible correction. Do not add workflow steps during an active run; GitHub Actions loads the workflow before the agent starts.

## Repository and engine baseline

First inspect the current repository structure, dependency/tool versions, canonical QGIS project, data model, scripts, and any existing Godot project or engine-facing code. Do not assume an engine project exists in this repository. If the existing project has a documented Godot 4.7 baseline, reuse it; otherwise create a clean, minimal Godot 4.7 project under a clearly named engine/test directory without copying an unrelated old prototype wholesale.

Use Godot 4.7 as the target runtime for this ticket. Keep the GIS source-of-truth and export-generation pipeline engine-independent where practical; isolate Godot-specific runtime code and import settings from canonical geographic data.

Do not use web search, browser research or MCP tools. Work from repository evidence and documented direct download endpoints only. Do not invent asset licences, source attributes, performance results or device test results.

## World-coordinate contract

Define one explicit, versioned coordinate contract shared by exporter and runtime:
- source CRS: `RD_GreaterHarare_TM_v1` for metric processing;
- geographic source metadata: preserve WGS84 longitude/latitude where relevant;
- world axes: document exactly which projected axis maps to Godot X and Z, and which direction is north;
- vertical axis: Godot Y, with documented vertical datum and elevation units;
- world origin: deterministic, documented AOI-relative or projected origin, not a machine-local arbitrary origin;
- unit scale: one game world unit equals one metre unless a measured engine constraint requires otherwise;
- chunk grid: deterministic, globally aligned, versioned grid with explicit chunk size, IDs, bounds and neighbour relationships;
- coordinate precision and float-origin strategy: prevent visible precision degradation across the wide AOI.

Do not silently mix degrees and metres. Add round-trip tests for known coordinates, chunk-boundary tests, and checks that exported geometry aligns with terrain and roads.

## Runtime data selection

Use the existing verified canonical layers. Inspect actual schemas before coding. At minimum evaluate and, where supported, export:

### Terrain
- Use the existing SRTM elevation source and its verified raster metadata.
- Produce terrain meshes or another Godot-supported representation in deterministic chunks.
- Preserve elevation values; do not invent terrain elevations.
- Define mesh resolution and simplification from source resolution and target device constraints. SRTM is nominally 30 m; do not imply it contains street-level terrain detail.
- Ensure adjacent chunks share identical edge samples/vertices and normals do not expose seams.
- Include a lower-cost distant representation or another explicit LOD strategy if measurements show it is necessary.
- Keep nodata and raster-edge handling explicit. Do not fill missing elevation with arbitrary zero-height cliffs.

### Roads and paths
- Export routable and visible transport geometry from the canonical road/rail layers.
- Preserve source IDs, highway/railway classes, names, surface/bridge/tunnel/access attributes where available, and source provenance.
- Split features across chunks deterministically while preserving original feature identity and continuity.
- Create a documented rendering representation: e.g. centreline data plus class-based road ribbons/meshes. Any inferred road width, pavement thickness, kerb or vertical offset is a rendering parameter, not a source fact; keep it configurable and clearly labelled.
- Avoid duplicate segments on chunk boundaries and preserve junction connectivity.
- Include paths/track classes only when supported by the canonical schema and style policy.

### Buildings
- Use the restored Google Open Buildings source bundle and existing canonical building layers.
- Preserve OSM and Google provenance and stable source identifiers in export metadata.
- Do not assume the enriched layer's deduplication is ground truth. The current strong-containment rule can match a small Google polygon inside a large OSM complex; preserve source-specific records and make any runtime selection/reconciliation reversible.
- Inspect representative high-overlap/low-IoU pairs and identify whether they are same-building matches or compound-building containment cases. This is a focused check required to avoid silently losing distinct structures, not a new broad dataset audit.
- If the current conflation cannot be trusted for a particular class of geometry, export source-separated records or use a conservative rendering precedence that does not delete either source record. Record the chosen policy.
- Produce efficient building geometry. Prefer merged chunk meshes, instancing or another measured representation over one heavyweight scene node per footprint.
- Do not fabricate real building heights, floors, materials, occupancy or use. If generic massing is required to make the world traversable/readable, use an explicitly synthetic configurable placeholder height/material policy, keep it separate from source attributes, and label it as provisional rendering geometry. Do not write those placeholders back into the geographic database.

### Land cover, water and imagery
- Evaluate land-cover and water layers for runtime value, but do not overload the first runtime with decorative layers that materially harm performance.
- Preserve ESA WorldCover 2021 class identity and its date/10 m nominal resolution in metadata.
- Use imagery only if its actual resolution, coverage, licence and device cost justify it. The current imagery is 10 m over approximately 77.2% of the AOI and 50 m in the gap-fill area; do not upscale it and call it 10 m everywhere.
- Do not make Google/Satellite Pro or other unacquired imagery part of the runtime.

## Chunked export format and reproducibility

Choose a practical, Godot 4.7-compatible format after checking current repository dependencies and importer capabilities. Prefer standard, inspectable formats such as glTF/GLB for static chunk geometry and compact binary/JSON sidecars for metadata, but do not force glTF if measured import/runtime behaviour makes it unsuitable.

The exporter must:
- write all generated runtime assets and the export manifest beneath `artifacts/runtime_world/`;
- write the primary manifest to `artifacts/runtime_world/runtime-manifest.json` and implement `scripts/verify_runtime_export.py --root . --manifest artifacts/runtime_world/runtime-manifest.json` for fail-closed verification;
- produce a deterministic `export_id` in the manifest, derived from canonical export settings, pinned source bundle IDs and the deterministic chunk/asset inventory;
- produce deterministic chunk IDs and output paths;
- process the complete AOI, not only the initial test region;
- clip or assign features to chunks without losing cross-boundary continuity;
- avoid duplicate geometry at chunk seams;
- emit a manifest containing export schema/version, world-coordinate contract, source bundle IDs, source dataset versions, per-chunk bounds, neighbour IDs, feature counts by class/source, asset paths, byte sizes, hashes, LOD information and build settings;
- preserve original feature IDs and source lineage in sidecar metadata or an equivalent queryable structure;
- support incremental rebuilds when source inputs or export settings change;
- verify all output hashes, counts, references and chunk adjacency before runtime use;
- fail closed when required source layers or manifests are missing;
- never modify source GeoPackages or raw publisher inputs in place.

Keep output size and import cost measurable. Avoid producing a single enormous mesh or a monolithic scene that must be loaded into memory. Do not commit large generated runtime assets to Git; publish them as a named workflow artifact with a manifest and retention metadata. Keep lightweight exporter/runtime source, tests, configuration and documentation in Git.

## Godot runtime and on-foot exploration

Build a minimal but real Godot runtime harness around the exported data. It is not a gameplay prototype and must not add cars, traffic, pedestrians, missions, weapons, inventory or UI systems unrelated to map loading.

Required behaviour:
- launch into a continuous, walkable 3D terrain area with visible roads and building massing;
- spawn the player at a documented, valid location on or near a mapped road/settlement, not below the terrain;
- provide basic first-person or third-person on-foot movement with collision against terrain and appropriate building/road geometry;
- stream adjacent chunks around the player and unload distant chunks using a deterministic radius/budget policy;
- show a simple diagnostic overlay with current chunk, loaded chunk count, memory/asset counters where available, and frame rate;
- handle chunk-load failures without freezing or leaving the player falling indefinitely;
- support Android touch controls suitable for movement and camera look, while retaining keyboard/mouse controls for desktop testing;
- keep the runtime functional when optional imagery or land-cover assets are absent.

Do not load the entire AOI at startup. The player must be able to walk across chunk boundaries without visible gaps, abrupt coordinate jumps or duplicated roads/buildings. Add a simple debug teleport or spawn selector for representative urban and eastern-corridor test locations, but do not expose development controls as polished game UI.

## Android and resource constraints

Target the user's known low-memory class of Android device, including a 4 GB RAM baseline, with a 6 GB device as a secondary test profile. Do not optimise only for the GitHub runner.

Measure:
- exported asset bytes, total and per chunk;
- import time and imported project size;
- initial scene load time;
- peak resident memory or best available process-memory metric;
- steady-state and traversal FPS;
- number and size of concurrently loaded chunks;
- chunk load/unload latency and hitch duration;
- terrain/building/road draw-call and node counts where available;
- behaviour during sustained traversal and repeated boundary crossings.

Use conservative initial budgets, then tune based on measurements. Record the actual device, OS, graphics renderer, resolution, build type and test method. If no Android device is available to the workflow, produce a debug APK and report desktop/runner measurements separately; never claim phone performance without an actual device run.

The map must remain explorable on the 4 GB class target. If a particular representation fails, change the representation or streaming strategy rather than silently shrinking the geographic ambition to a tiny map.

## Tests and validation

Add automated tests for:
- coordinate transforms, axis orientation, units and round-trip accuracy;
- deterministic chunk grid and IDs;
- feature assignment, cross-boundary splitting and no-loss/no-duplicate invariants;
- shared terrain edges and seam continuity;
- road continuity, junction preservation and boundary de-duplication;
- building source lineage and reversible source selection;
- manifest schema, hashes, file sizes, missing assets and invalid references;
- incremental rebuild invalidation;
- runtime chunk loading/unloading and player movement across chunk boundaries where Godot headless tests can exercise it;
- workflow building-bundle restore, exact run ID, verification ordering and persisted default;
- reproducibility: two exports from identical pinned inputs/settings must produce equivalent manifests and deterministic asset hashes, except where the chosen engine exporter demonstrably embeds nondeterministic metadata (in which case isolate and explain it).

Run the existing full GIS test suite and canonical validation before export, then run exporter tests and Godot headless/import tests. Inspect actual generated chunks and the runtime scene, not only unit-test output.

## Documentation and report

Update:
- `README.md` with Ticket 008 status and exact reproduction commands;
- `docs/DATA_MODEL.md` only where the runtime export contract needs clarification; do not rewrite the canonical GIS schema unnecessarily;
- `docs/SOURCES.md` only for source metadata/attribution changes actually required by runtime packaging;
- a new `docs/RUNTIME_EXPORT_FORMAT.md` describing coordinate contract, chunk grid, asset formats, metadata schema, LOD, source lineage, build settings and versioning;
- a detailed `docs/reports/RUNTIME_WORLD_BUILD_REPORT.md` with measured output sizes, chunk counts, test results, visual inspection, performance measurements, device profiles, limitations and exact artifact IDs;
- engine project documentation with desktop and Android build/run instructions.

Retain historical GIS reports and audit findings. Do not rewrite previous results to make the new runtime appear more complete than it is.

## Non-goals

- No cars, traffic, pedestrians, missions, combat, inventory, economy or multiplayer.
- No new broad source-dataset search or AOI expansion.
- No fabricated real-world building heights, road widths or terrain values.
- No destructive conflation or loss of source-specific building records.
- No single monolithic AOI mesh or startup load of the entire AOI.
- No claim of Android performance without device evidence.
- No raw source or large generated runtime binary committed to Git.
- No assumption that source-derived geometry is ground truth.

## Acceptance criteria

- [ ] Exact base, land-cover and building source artifacts are restored and independently verified before OpenCode starts.
- [ ] The building bundle run ID input is required, defaults to `53132730721`, is persisted after successful selection, and fails closed on any restoration or verification error.
- [ ] Existing GIS tests and canonical validation pass without new unexplained errors.
- [ ] A versioned world-coordinate contract is implemented and tested.
- [ ] A deterministic chunk grid and complete-AOI export pipeline exist.
- [ ] Terrain, road and building assets are exported with provenance and stable feature identity.
- [ ] Cross-chunk terrain, road and building continuity is tested; no unexplained gaps or duplicate geometry remain.
- [ ] Building export does not silently discard source records due to uncertain conflation; source-specific lineage is retained and the containment concern is explicitly resolved or safely bypassed.
- [ ] Export manifest records source bundle IDs, chunk metadata, asset hashes, counts, bounds and settings.
- [ ] Godot 4.7 loads a continuous 3D region with terrain, visible roads and building massing.
- [ ] Player can walk across multiple adjacent chunks; chunks stream in/out without indefinite falling, visible seams or coordinate jumps.
- [ ] Android touch controls and desktop controls both work.
- [ ] Startup does not load the complete AOI.
- [ ] A debug APK is built, or the exact evidenced blocker is documented.
- [ ] Resource measurements are recorded honestly, with no fabricated Android-device results.
- [ ] Full-AOI export and runtime test-region assets are published in a verified workflow artifact.
- [ ] README, runtime format documentation and report match the actual implementation.

## Completion standard

A successful run produces a reproducible, inspectable, chunked Greater Harare world that is actually loaded and traversable in Godot, with source lineage preserved and memory use bounded by streaming. A collection of meshes that has never been loaded by the runtime, or a green exporter test without an explorable scene, is not completion.
