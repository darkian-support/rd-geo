# Ticket 009 — Build a mobile-oriented multi-resolution world renderer and publish a diagnostic APK

## Objective

Turn the Ticket 008 geographic runtime harness into a measured, mobile-oriented rendering system. The current runtime proves chunk loading and on-foot traversal in Godot, but it does not yet demonstrate that the world is rendered efficiently on a 4 GB Android device.

Do not respond to performance uncertainty by arbitrarily shrinking the AOI, deleting geographic features, or merely lowering the global render resolution. Build a multi-resolution representation so nearby geography receives detail while distant geography is represented cheaply. Separate visual geometry from gameplay collision and make the resulting APK available for actual device testing.

The terminal deliverables are:
1. a measured baseline of the current renderer using representative dense, open and long-view locations;
2. deterministic offline generation of multiple visual detail levels for terrain and buildings, with roads treated according to their visual importance;
3. runtime selection and transition between detail levels, with spatial batching/instancing where supported and justified by measurements;
4. collision generation/activation separated from visual representation and limited to gameplay-relevant nearby geometry;
5. a diagnostic overlay and reproducible benchmark procedure;
6. a downloadable, verified Android debug APK artifact from this workflow run;
7. a report comparing baseline and optimized results, with explicit separation between CI/desktop measurements and physical-device measurements.

This ticket is about rendering architecture, not adding gameplay. Preserve the full Greater Harare geographic ambition and the existing complete-AOI export.

## Repository evidence and constraints

Ticket 008 currently provides:
- a Godot 4.7 project at `godot/`, using the GL Compatibility renderer;
- a full-AOI runtime export of 961 chunks, 1,800 m square each;
- a bounded Godot test-region subset currently prepared by `scripts/prepare_godot_world.py` (25 chunks around central Harare plus 9 around the eastern corridor in the Ticket 008 run);
- terrain meshes sampled at 60 m from the SRTM source;
- building geometry derived from OSM and Google Open Buildings records, with synthetic placeholder heights;
- `godot/scripts/main.gd` currently streams a square chunk radius, instantiates terrain/roads/buildings PackedScenes, and calls `create_trimesh_collision()` recursively on the complete buildings scene when building collision is enabled;
- `godot/scripts/player.gd` supplies desktop and touch on-foot controls;
- a diagnostic HUD with FPS, static memory, loaded chunk count and current position;
- the Android debug APK is built at `godot/build/red-dust-debug.apk`, but Ticket 008 did not upload it as a dedicated artifact.

Inspect the actual current source, generated asset structure, scene tree, exporter settings and workflow before changing anything. Do not assume the above summary is still exact if repository code differs. Keep the existing coordinate contract and source lineage.

The workflow is `.github/workflows/opencode.yml`. Add all required artifact verification/upload steps to the workflow now, before the agent starts; workflow steps added by OpenCode during an active run cannot execute in that run.

Do not use web search, browser research or MCP tools from the headless agent. Work from repository evidence and documented direct download endpoints only. Do not invent device results or claim the phone has been tested by CI.

## 1. Establish a trustworthy baseline

Before optimizing, reproduce the Ticket 008 runtime build from the pinned source bundles and current export settings. Record:
- export ID and exact input bundle IDs;
- full-AOI chunk count and selected runtime subset chunk count;
- total and per-chunk runtime asset bytes;
- Godot version, renderer, Android export preset and APK details;
- import duration and imported project size;
- desktop/runner frame rate and frame-time distribution where measurable;
- process/static memory and peak resident memory where measurable;
- loaded chunk count, instantiated node count, mesh/surface count, triangle count and draw-call count where Godot exposes reliable counters;
- chunk request, resource-load, scene-instantiation and collision-build durations;
- worst observed frame hitch during startup and traversal.

Benchmark at least:
- a dense central Harare residential/urban view;
- a less dense/open terrain view;
- a long-distance view across a representative urban area;
- continuous traversal across multiple chunk boundaries.

Automate repeatable camera/player positions and capture measurements. If a metric is unavailable or misleading in headless mode, say so and provide a valid alternative. Do not treat an empty headless renderer as a GPU performance benchmark.

Preserve the baseline output before optimization so the report can compare like with like.

## 2. Design and generate multi-resolution visual assets

Inspect the actual GLB/scene assets and their topology. Implement a deterministic offline asset-generation path that produces multiple levels of visual detail, rather than doing expensive simplification or mesh construction on the phone.

### Buildings

- Retain the highest useful detail for nearby buildings.
- Generate at least two cheaper representations for progressively greater distances, in addition to the near representation, unless repository measurements prove a different level count is materially better.
- Simplify geometry without changing the geographic footprint beyond a documented tolerance.
- Preserve synthetic-height status and source-specific lineage. Never turn placeholder heights into factual building attributes.
- Avoid one heavyweight runtime Node per footprint when merged chunk meshes, MultiMeshInstance3D, or another measured batching strategy is more efficient.
- Keep source-separated OSM/Google records and the Ticket 008 containment-audit policy. Do not reintroduce destructive conflation.
- Ensure building LODs share compatible origins, bounds and visual placement so switching does not cause visible translation or scale jumps.
- Use deterministic asset paths and hashes; identical inputs/settings must produce equivalent output.

### Terrain

- Produce at least near and distant terrain representations using the existing verified elevation source.
- Preserve terrain elevation and chunk-edge continuity. Simplification must not introduce cracks, flipped normals, holes or visible discontinuities.
- Use coarser meshes for distant terrain, not a lower-quality copy that still carries the original vertex count.
- Retain the current coordinate and vertical datum contract.

### Roads and other layers

- Keep major roads readable at distance; minor roads may be simplified or omitted at distance according to an explicit class policy.
- Preserve road junction and cross-chunk continuity. Do not create duplicate ribbons at boundaries.
- Do not add decorative vegetation/props merely to make the benchmark look richer. The purpose is to optimize the existing real geography.
- If land-cover or imagery is included in a LOD, preserve its real resolution, coverage, date and licensing metadata.

### LOD metadata

Extend the runtime manifest/asset metadata in a versioned, backwards-aware way. It must describe:
- LOD identity and intended distance/visibility range;
- per-LOD asset path, size, hash, bounds, vertex/triangle/surface counts where available;
- source feature counts and provenance;
- generation settings and simplification tolerances;
- any visual omissions or class filters.

Do not silently overwrite the Ticket 008 export contract. Add schema migration/version handling and update the verifier.

## 3. Runtime LOD selection and spatial rendering

Implement runtime selection using Godot 4.7-supported mechanisms after checking actual engine behaviour in the current project.

- Select detail based on camera/player distance and visibility, not only player chunk.
- Prefer Godot mesh LOD or visibility-range/HLOD mechanisms where they fit the exported asset model. If using explicit LOD nodes, ensure transitions are deterministic and do not instantiate all LODs simultaneously without a measured reason.
- Avoid visible popping where practical using appropriate transition/fade support; do not use expensive transparency across enormous building populations if it harms the target renderer.
- Batch static geometry by chunk/material/LOD where beneficial. Minimize scene-node count and draw calls without producing giant monolithic AOI meshes.
- Apply frustum and distance visibility appropriately. Do not assume engine frustum culling alone is sufficient.
- Keep loading asynchronous where supported, but ensure expensive main-thread instantiation and resource finalization are budgeted to prevent large frame hitches.
- Make streaming priorities account for player direction/velocity where practical, so the next traversed area is prepared before the player reaches it.
- Keep memory bounded: release obsolete LOD resources and distant chunk assets; avoid retaining every LOD indefinitely.

The player must continue to see a coherent world across chunk boundaries. No blank rings, missing buildings at LOD transitions, terrain cracks, duplicated geometry or persistent holes are acceptable.

## 4. Separate visual geometry from collision

The current recursive `create_trimesh_collision()` call over all building meshes is a known potential cost centre. Replace it with an explicit collision policy.

- Visual LOD selection must not automatically create collision for every visible building.
- Terrain collision remains available around the player and must be seam-safe.
- Building collision must be limited to a documented gameplay-relevant radius around the player.
- Generate collision from simplified footprint/box/compound representations or another measured low-cost representation. Do not use high-detail render meshes as collision by default.
- Keep distant visual buildings non-colliding.
- Load, activate, deactivate and release collision independently of visual LOD.
- Avoid expensive synchronous collision generation during traversal. Precompute collision offline where that is more efficient, or stage activation across frames.
- Preserve walkability and prevent the player from walking through nearby buildings.
- Include tests for collision activation/deactivation, boundary crossings and no collision holes around the player.

Measure collision build/activation time and physics-body/shape counts separately from visual load time.

## 5. Diagnostic overlay and benchmark harness

Extend the HUD or add a switchable diagnostic panel. It must report at least:
- current FPS and frame time;
- rolling frame-time statistics (average, p95 and worst over a documented window);
- current chunk, loaded visual chunks, loading chunks and active collision chunks;
- current visible/active LOD counts by category;
- static memory and available process-memory metric;
- node count and object/mesh/triangle/draw-call counters where reliably exposed by Godot;
- latest and maximum chunk resource-load, instantiate, LOD-switch and collision activation durations;
- dropped/failed chunk loads and streaming queue depth.

Do not label an estimate as an exact GPU metric. Include a concise explanation in the HUD/report for counters that are approximate or unavailable.

Add reproducible benchmark modes/arguments for fixed spawn/camera routes and a sustained traversal run. Save machine-readable JSON or CSV measurements under an ignored/generated benchmark output directory. Benchmark instrumentation must be switchable off or lightweight enough not to materially distort normal play.

## 6. Android APK artifact publication

Update `.github/workflows/opencode.yml` before the agent runs:
- after successful agent completion and APK build, verify `godot/build/red-dust-debug.apk` exists and is non-empty;
- verify APK package name is `org.reddust.harare` and ABI includes `arm64-v8a` using Android SDK tooling already installed by the build, or an equivalent reliable inspection method;
- verify APK signature using `apksigner verify`;
- calculate SHA-256 and byte size;
- write a small build metadata file containing producing workflow run ID, commit SHA, package name, ABI, byte size, SHA-256, Godot version and signing verification result;
- upload APK and metadata as artifact `red-dust-android-debug-apk` with 90-day retention;
- fail the APK publication step if the expected APK is missing, invalid, incorrectly packaged or unsigned;
- add the artifact name and digest to the workflow step summary.

The upload step must be predeclared in the workflow before dispatching this ticket. It must run only after the APK verification step succeeds. Preserve existing runtime-world and source-bundle artifact publication.

The APK must contain the exact test-region assets produced by the current deterministic preparation command. Report the subset boundary and explicitly state that it is not the complete 961-chunk AOI. Do not silently imply the APK contains the full AOI.

## 7. Physical-device validation

The GitHub runner is not the user's Android phone. If no physical Android device is connected, do not claim phone performance.

Provide a concise, exact installation and test procedure for the user, including:
- how to download the APK artifact from the Actions run;
- how to verify the SHA-256 if possible on-device or on a desktop;
- installation steps and package identity;
- which diagnostic settings/routes to run;
- how to capture logs and report frame-time/memory observations;
- a repeatable test duration and conditions (resolution, battery/power mode, background apps, thermal state).

The app should expose a visible build identifier/export ID so user feedback can be tied to the exact APK and world assets. Provide a simple way to export/copy the diagnostic report/log without requiring root.

If an Android device is available to the runner, test it and include the exact device model, Android version, RAM profile, renderer, resolution, test duration and measurements. Otherwise mark physical-device validation as PENDING USER TEST and do not fabricate it.

## 8. Tests and verification

Add or update automated tests for:
- deterministic LOD asset generation and hashes;
- geometry simplification bounds/tolerances;
- source lineage preservation across all LODs;
- terrain edge continuity at every LOD;
- road continuity and boundary de-duplication at every LOD;
- manifest schema, LOD references, hashes, sizes and invalid/missing assets;
- correct runtime LOD selection at threshold distances and chunk boundaries;
- no simultaneous residency of unnecessary LODs beyond documented policy;
- collision radius and activation/deactivation behaviour;
- no collision generation for distant-only visual geometry;
- streaming prioritization and queue handling;
- deterministic benchmark route/measurement output schema;
- workflow APK verification and artifact upload ordering;
- existing GIS/export/runtime regression suite.

Run the complete existing test suite, canonical GIS validation, full-AOI runtime export verification, Godot import/headless tests, desktop benchmark and Android APK build. Inspect representative generated LOD assets and runtime captures at dense, open and distant views.

If full export is too expensive to regenerate, use the pinned existing verified export artifact and document exact artifact/run ID and verification. Do not silently use stale or unverified assets.

## 9. Documentation and report

Update:
- `godot/README.md` with LOD architecture, runtime controls, benchmark commands, APK download/install steps and limitations;
- `docs/RUNTIME_EXPORT_FORMAT.md` with the versioned LOD metadata and asset contract;
- `README.md` with Ticket 009 status and artifact reference instructions;
- workflow tests for APK validation and publication;
- a new `docs/reports/MOBILE_RENDERING_REPORT.md` with baseline and optimized measurements, test methods, generated LOD counts/bytes, visual inspection, collision policy, device status, APK artifact metadata and known limitations.

Keep historical Ticket 008 report intact. Do not rewrite its measurements as if they were produced by the new architecture.

## Non-goals

- No vehicles, traffic, pedestrians, weapons, missions, combat, inventory or multiplayer.
- No AOI reduction or deletion of source geographic features to manufacture better performance.
- No broad new GIS source acquisition.
- No fabricated measured building heights or terrain detail.
- No replacement of Godot solely because optimization is difficult; only propose an engine change if repository evidence demonstrates a specific unresolvable limitation.
- No claims of physical-device performance without physical-device evidence.
- No committing APKs, generated LOD binaries or large runtime assets to Git.

## Acceptance criteria

- [ ] Existing Ticket 008 build can be reproduced and a trustworthy baseline report exists.
- [ ] The complete Greater Harare runtime export remains supported and verified.
- [ ] Terrain and building assets have deterministic multi-resolution representations; road distance policy is explicit.
- [ ] LOD assets preserve coordinates, alignment, source lineage and documented synthetic attributes.
- [ ] Runtime selects appropriate LODs by distance/visibility without loading all representations simultaneously unnecessarily.
- [ ] Static geometry batching/instancing is implemented where measurements justify it.
- [ ] Collision is independent of visual LOD and limited to nearby gameplay-relevant geometry.
- [ ] Player remains grounded and cannot walk through nearby buildings; no collision holes appear at chunk boundaries.
- [ ] Diagnostic overlay and benchmark harness expose frame-time, memory, streaming, LOD and collision measurements honestly.
- [ ] Baseline and optimized results are compared using equivalent scenes/routes and methods.
- [ ] Android debug APK is built, package/ABI/signature verified, hashed and uploaded as `red-dust-android-debug-apk`.
- [ ] APK build metadata includes run ID, commit, package, ABI, size, digest and toolchain version.
- [ ] APK test-region scope is explicitly documented; no claim that it contains all 961 chunks.
- [ ] Physical-device validation is performed if hardware is available; otherwise clearly marked pending user test with exact test instructions.
- [ ] Full existing GIS, exporter, Godot and workflow tests pass.
- [ ] Runtime export and APK artifacts are available from the workflow run with correct retention.
- [ ] Documentation and report match the actual implementation and evidence.

## Completion standard

A successful run produces a genuinely more efficient, multi-resolution Greater Harare renderer with independently managed collision, repeatable profiling evidence, and a downloadable Android APK. A green CI run, an LOD data generator that the runtime never uses, or a desktop-only FPS claim is not completion.
