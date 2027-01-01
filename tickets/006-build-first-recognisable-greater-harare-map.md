# Ticket 006 — Build the first recognisable Greater Harare map

## Objective

Turn the existing Greater Harare geographic foundation into a materially better, recognisable map by correcting the actual map products and their presentation. This is an implementation ticket, not another audit.

Tickets 001–005 acquired the source data, built the canonical geographic layers, integrated ESA WorldCover, preserved reusable source bundles and audited the resulting map. Ticket 005 already identified actionable defects. Do not repeat its investigation as the primary work product.

The terminal deliverable is a corrected, polished, inspectable Greater Harare map whose regional and local views communicate the real road network, settlements, buildings, terrain, water and land cover clearly. The map must remain reproducible from the exact pinned inputs.

## Pinned inputs and workflow behaviour

The workflow now has these known-good defaults:

- `source_bundle_run_id=53010516666` — `red-dust-source-bundle`.
- `landcover_bundle_run_id=53096199807` — `red-dust-landcover-source-bundle`.

Both are required inputs and default values in `.github/workflows/opencode.yml`. The workflow also has a pre-agent step that persists the selected numeric IDs back into those YAML defaults. Therefore, if a dispatch supplies newer run IDs, those selected IDs become the defaults for the next dispatch. Do not replace this mechanism with documentation that asks the user to manually copy IDs into the workflow.

Before changing workflow code, inspect the current workflow and verify the persistence step is present. Do not remove, duplicate or move it after the agent. The workflow definition is loaded at run start; changes made by OpenCode cannot add steps to the currently executing run. The pre-agent persistence step is deliberately executed before OpenCode and its working-tree change is committed by the existing runner publication logic.

The workflow already contains a predeclared `Upload lightweight map products and reports` step that publishes `red-dust-geographic-map-products` after the agent. Use that artifact for this ticket's outputs. **Do not add a new post-agent upload step, a new artifact name, or a dedicated artifact that requires another dispatch to become active.** Ensure the required outputs are included in the existing artifact paths and verify the actual artifact after the run. The existing map-products artifact includes `data/derived/**`, `qgis/**`, `artifacts/**` and `docs/reports/**`.

The runner already restores and verifies both exact source artifacts before OpenCode starts. Use those restored inputs. Do not fetch a newer OSM snapshot or reacquire either bundle.

## Starting evidence

Read the full Ticket 005 report, finding register and audit-panel index. The following findings are actionable starting evidence, not permission to blindly apply changes:

- MAP-001 (High): regional map legends obscure eastern settlements, including Goromonzi and Arcturus.
- MAP-003 (Medium): approximately 24.68 km of `*_link` road features exist in the data but are not represented by the current QGIS renderer.
- MAP-006 (High): the pinned OSM snapshot contains zero building footprints within 3 km of the Goromonzi and Arcturus settlement anchors. This is a confirmed absence in the acquired dataset, not proof that buildings do not exist in reality.
- MAP-013 (Medium): `scripts/run_all.sh` can mutate source provenance/pins before verifying a restored source bundle because it invokes `env_check.py` and `fetch_sources.py` first.

Other audit findings may be addressed when directly relevant to producing the map, but do not turn this ticket into a general-purpose refactor.

## Required implementation

### 1. Reproduce the current map from pinned inputs

- Confirm both exact bundle IDs and bundle IDs from their manifests.
- Run the reproducible pipeline from the restored bundles without fetching or substituting source data.
- Fix the MAP-013 ordering/integrity defect before relying on `scripts/run_all.sh` in bundle mode.
- In bundle mode, verify the restored source bundle and land-cover bundle **before any command can rewrite manifests, pin files, acquisition metadata or source files**.
- Make bundle mode explicitly offline with respect to source acquisition: it must not call `fetch_sources.py`, resolve mutable `latest` URLs, rewrite pinned source manifests, or download replacement inputs. If a required restored input is absent or fails verification, stop with a clear error.
- Preserve a deliberate first-acquisition path if the repository still needs one, but make the distinction explicit in CLI arguments or modes. Do not silently infer that a partially restored directory is permission to fetch different data.
- Add regression tests proving that bundle-mode verification happens before mutating operations and that failed verification leaves tracked source pins/manifests byte-identical.
- Do not weaken or bypass existing validation.

### 2. Correct the cartography and map layouts

Implement and regenerate the canonical QGIS project and map exports. At minimum:

- Reposition/rebuild legends so they do not cover required settlements, important corridors or meaningful map content. Prefer compact, deliberately curated legends over automatically listing every layer.
- Add renderer categories for the actual road classes present in the data, including `*_link` classes. Verify that motorway/trunk/primary/secondary/tertiary and their link roads are styled coherently and are visible at appropriate scales.
- Establish a clear visual hierarchy between major roads, local streets, tracks/paths, railways and water features. Avoid a single high-contrast treatment that makes every road equally prominent.
- Make settlement labels readable and hierarchical. Ensure the named regional settlements are not hidden by legends, clipped at map edges or visually subordinate to irrelevant labels.
- Improve building-footprint rendering so dense urban areas read as urban texture without becoming an opaque dark mass. Use scale-dependent visibility or suitable outline/fill treatment where appropriate.
- Integrate the WorldCover raster as a legible categorical land-cover layer with the correct ESA WorldCover 2021 v200 class names and attribution. Do not interpolate categorical values.
- Keep terrain, hillshade, water, imagery and land cover visually compatible. The map must communicate geography, not merely display every layer simultaneously.
- Review every canonical layout and export at its actual output resolution. Regenerate the canonical exports and QGIS project from the updated styles/layout definitions.

Do not simply move the legend to another arbitrary corner if it still obscures useful content. Use reserved layout space, a side/bottom legend panel, or a deliberate inset as appropriate to each layout.

### 3. Address the eastern settlement building-data gap honestly

The Goromonzi and Arcturus gap must be handled as a real map-quality issue, not hidden by styling.

- Inspect the existing source imagery and available vector layers around both settlement anchors.
- Determine whether any existing acquired layer provides defensible evidence of building locations or settlement extent.
- Do not fabricate building footprints, infer individual buildings from 10 m Sentinel-2 pixels, or treat WorldCover built-up pixels as building footprints.
- If reliable evidence and a reusable licence are available within the pinned inputs, add a separately identified derived/enrichment layer with explicit provenance and preserve the original OSM buildings unchanged.
- If the available inputs cannot support defensible building geometry, retain the gap as an explicit source-data limitation. Improve the regional map's settlement representation using the actual settlement anchors, roads, land cover and available built-up context, without presenting those as building footprints.
- Ensure the Goromonzi and Arcturus map panels are not visually empty or obscured merely because OSM building footprints are absent.

The goal is a truthful, recognisable map, not a cosmetically complete but invented dataset.

### 4. Improve the regional and local map products

Produce canonical exports that make the following areas legible and recognisable:

- Full Greater Harare region and all connecting corridors.
- Central Harare at neighbourhood/street scale.
- Chitungwiza and Epworth.
- Norton and the western corridor.
- Ruwa, Goromonzi and Arcturus / eastern corridor.
- Domboshava and the northern corridor.
- Representative rural/countryside, terrain and water areas.

Use a consistent cartographic system across layouts while allowing scale-appropriate differences. Include title, scale, north indication where useful, CRS, data dates and source attribution. Do not imply that 50 m context imagery is 10 m imagery or that 2021 WorldCover is current land cover.

Keep audit-only panels under `qgis/audit/`; canonical user-facing exports belong under the established canonical export directory. Do not silently overwrite or delete the Ticket 005 audit evidence.

### 5. Reconcile the outputs and document the actual result

- Update the README status and relevant map/product documentation to describe the corrected map, its actual input dates and its remaining limitations.
- Add a concise implementation report, e.g. `docs/reports/MAP_CARTOGRAPHY_REPORT.md`, recording the changes, source bundle run IDs and bundle IDs, map export names/dimensions, QGIS project details, validation results and known limitations.
- Include before/after comparisons using the existing Ticket 005 panels/exports where practical. Do not invent a visual improvement score.
- Preserve the Ticket 005 findings register as historical audit evidence. Mark findings resolved only when the new outputs and tests prove resolution; do not rewrite history or silently delete findings.
- Ensure the final workflow summary and the existing `red-dust-geographic-map-products` artifact contain the updated QGIS project, canonical exports, report and relevant lightweight machine-readable checks.

## Tests and verification

Add focused automated tests for:

- Workflow run-ID defaults and persistence behaviour (including an override becoming the next default).
- Bundle-mode pipeline ordering and fail-closed behaviour.
- Renderer definitions covering the road classes actually present, including link roads.
- Required layout exports and non-empty output files.
- Correct WorldCover class legend/metadata and attribution.
- QGIS project layer validity and datasource resolution.
- No accidental modification of raw source files, source bundle manifests or pinned acquisition metadata during bundle-mode processing.

Run the full existing test suite and canonical GIS validation. Open the generated QGIS project in the supported headless QGIS environment and export all canonical layouts. Inspect the actual rendered files at full resolution; passing tests alone is not sufficient.

For map-quality verification, compare the new outputs with Ticket 005's evidence. Explicitly confirm:
- Goromonzi and Arcturus are visible and not covered by layout furniture.
- Link roads are represented in the renderer and visible at appropriate scales.
- Major corridors remain distinguishable from local roads.
- Labels and legends do not obscure one another or important map content.
- The map still communicates the full AOI rather than cropping away the surrounding settlements.

## Non-goals and constraints

- No Godot, Unity, game runtime, player, vehicle, pedestrian or simulation implementation.
- No new broad geographic audit or another investigation-only deliverable.
- No new source acquisition, web research, Earth Engine setup or credentials.
- No new OSM snapshot and no silent substitution of source inputs.
- No fabricated or guessed building/road geometry.
- No changes to the AOI boundary or raw source data.
- Do not commit raw source archives, large rasters, GeoPackages, caches or generated GIS binaries to Git.
- Preserve source attribution, component licence notices and the distinction between OSM, Sentinel-2, SRTM and ESA WorldCover.
- Keep the project engine-independent.
- Do not add or modify post-agent artifact-upload steps for this ticket. The existing workflow upload step is already part of the workflow definition and will run after the agent.

## Acceptance criteria

- [ ] Both pinned source bundles are restored and verified before OpenCode starts; the exact run IDs and bundle IDs are recorded.
- [ ] The run-ID defaults are populated, and dispatch overrides are persisted as the next defaults by the pre-agent workflow step.
- [ ] Bundle-mode pipeline execution verifies inputs before any mutating/fetch operation; failed verification does not alter source pins or manifests.
- [ ] The pipeline reproduces canonical geographic products from the exact pinned inputs without silently downloading replacements.
- [ ] Regional legends no longer obscure Goromonzi, Arcturus or other required map content.
- [ ] Road renderer includes the actual link-road categories and a coherent hierarchy across major/local roads, tracks and railways.
- [ ] Settlement labels are legible and the required settlements/corridors are visible at appropriate scales.
- [ ] Building rendering communicates urban form without obscuring detail.
- [ ] The eastern building-data gap is represented honestly; no unsupported building footprints are fabricated.
- [ ] The canonical QGIS project opens headlessly with all referenced layers valid and datasources resolved.
- [ ] All canonical map layouts are regenerated, non-empty and inspected at full resolution.
- [ ] WorldCover is represented categorically, correctly labelled and attributed.
- [ ] Existing tests and new focused tests pass; canonical validation has no new unexplained errors.
- [ ] Raw inputs, AOI geometry and pinned source manifests remain unchanged.
- [ ] `docs/reports/MAP_CARTOGRAPHY_REPORT.md` and README describe the actual output and remaining limitations.
- [ ] The existing `red-dust-geographic-map-products` artifact is uploaded by the already-declared workflow step and contains the updated project, exports and report. No second dispatch is required to activate new workflow steps.

## Completion standard

A successful run must leave the repository with a visibly improved, reproducible Greater Harare map—not merely a report describing how it could be improved. Judge completion from the rendered map exports, the valid QGIS project, the exact pinned inputs, the test/validation evidence and the actual uploaded map-products artifact.
