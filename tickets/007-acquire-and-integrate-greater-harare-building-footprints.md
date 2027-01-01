# Ticket 007 — Acquire and integrate Greater Harare building footprints

## Objective

Close the building-coverage deficiency in the Greater Harare geographic database by acquiring and integrating a defensible, reusable building-footprint dataset that materially improves coverage across the complete project AOI.

This is an implementation and data-acquisition ticket, not another general audit. Ticket 005 established that the pinned OSM snapshot has no mapped building footprints within 3 km of the Goromonzi and Arcturus settlement anchors. Subsequent visual inspection by the project owner using Satellite Pro indicates that these areas are in fact substantially developed residential areas. Treat that observation as a strong lead that the current OSM building layer is incomplete, not as a source of digitised building geometry or ground-truth polygons.

The terminal deliverable is:
1. one or more licence-verified, checksum-pinned building-footprint source extracts covering the AOI;
2. a reproducible, provenance-preserving integration into the canonical GeoPackage;
3. an updated QGIS project and map exports that show the improved building coverage;
4. a reusable `red-dust-building-source-bundle` GitHub Actions artifact containing the exact acquired source inputs and manifests.

Do not stop after comparing candidate datasets or writing a report. Acquire and integrate the best defensible source(s) that can be processed in the available runner environment.

## Pinned workflow inputs

The current workflow defaults are expected to be:
- `source_bundle_run_id=53010516666` — `red-dust-source-bundle`.
- `landcover_bundle_run_id=53104845426` — `red-dust-landcover-source-bundle` produced by the successful Ticket 006 run.

The workflow restores and verifies both exact artifacts before OpenCode starts. Use those restored inputs. Do not reacquire or substitute the OSM, BGS or WorldCover inputs.

The workflow contains a pre-agent step that persists selected source and land-cover run IDs as the next dispatch defaults. Preserve it.

The workflow also has a predeclared post-agent upload step for `red-dust-building-source-bundle` added for this ticket. Do not add, rename, duplicate or defer that step during the agent run. GitHub Actions loads workflow steps at run start; edits made by OpenCode cannot add steps to the already-running job. The ticket's bundle manifest and source files must match the exact paths expected by that predeclared upload step.

The existing `red-dust-geographic-map-products` artifact remains the destination for the updated GeoPackage, QGIS project, exports and reports. Do not create another map-products artifact.

## Candidate sources to evaluate

Evaluate these candidates using actual publisher documentation, current release metadata, AOI coverage and licence terms. The list is a shortlist, not an instruction to download entire global datasets.

1. **Overture Maps — Buildings theme.** Investigate the current stable release and its public GeoParquet/Parquet distribution. Prefer spatially selective retrieval of partitions or rows intersecting the project AOI.
2. **Google Open Buildings.** Investigate the current Africa/Zimbabwe coverage, available country/region files, confidence attributes and current published terms. Do not assume coverage from the dataset's Africa-wide availability.
3. **Microsoft Global ML Building Footprints.** Investigate current release availability, Zimbabwe coverage, download granularity and exact licence/attribution requirements.

Additional sources may be considered only if they offer a demonstrable improvement and can be acquired reproducibly without credentials or interactive browser access.

For each candidate, record:
- publisher and canonical dataset/release identifier;
- exact source URL(s), retrieval timestamp and release/date metadata;
- actual Zimbabwe and AOI coverage evidence;
- footprint count and spatial distribution inside the AOI where measurable;
- geometry format, CRS, schema, confidence/quality fields and known limitations;
- exact licence and attribution text from the applicable publisher terms;
- data size and acquisition/processing resource requirements;
- whether the data is suitable for commercial game use and redistribution, with unresolved legal questions explicitly marked.

Do not infer a licence from a repository badge, search snippet or the fact that files are publicly downloadable. Inspect the terms applicable to the exact dataset version and record source-level obligations. Keep incompatible sources separate.

## Acquisition and source-bundle requirements

- Use the already-restored AOI and exact pinned source bundles. Do not alter the AOI.
- Acquire only the spatial coverage needed for the AOI, with a documented buffer sufficient to avoid clipping edge-crossing buildings. Avoid downloading a worldwide archive when country/region partitions or spatially selective reads are available.
- Use documented, reproducible, non-interactive publisher endpoints. No web browser, login, credentials, web search or MCP research.
- Check disk space and expected download/extraction size before acquisition. Use resumable downloads where possible.
- Preserve downloaded publisher inputs unchanged under `data/raw/buildings/`. Never rewrite publisher files in place.
- Record source URL, publisher, release/version, retrieval timestamp, source CRS, original size, SHA-256, licence, attribution and any publisher checksum in a machine-readable manifest at `data/building-source-manifest.json`.
- Implement `scripts/verify_building_bundle.py` to verify every source file's existence, byte size, SHA-256, source identity and manifest structure. It must fail closed on missing or changed files.
- Implement a deterministic bundle ID derived from canonicalised manifest content and file hashes. Document its derivation and independently recompute it during verification.
- Create `docs/BUILDING_SOURCE_BUNDLE.md` documenting bundle contents, provenance, restoration and verification.
- The post-agent workflow upload must publish the exact verified inputs and manifests as `red-dust-building-source-bundle`, with 90-day retention and compression level 0. Confirm the actual artifact exists and report its producing run ID, artifact ID, size and expiry.
- If no candidate can be legally or technically acquired, do not fabricate a bundle or claim success. Preserve exact evidence and explain the blocker. However, make a serious attempt to acquire viable candidates rather than stopping at a paper comparison.

## Dataset selection and integration

Choose the best source based on actual AOI coverage, geometry quality, confidence/attributes, update date, licence suitability and reproducible acquisition. It is acceptable to use one strong source rather than combining all three. Add a second source only when it fills demonstrated gaps and can be reconciled without degrading quality.

Keep the existing OSM `buildings` layer unchanged. Do not overwrite it, discard its tags/IDs or silently replace the canonical source.

Create a separate enriched/combined building layer with a stable, documented schema. At minimum retain:
- stable output feature ID;
- source dataset and release;
- original source feature ID where provided;
- original source confidence/quality value where provided;
- source observation or publication date where provided;
- source licence identifier;
- source-specific attributes needed for later game generation;
- geometry in `RD_GreaterHarare_TM_v1`.

Preserve source-native attributes in a separate table/layer or documented source payload where the target schema cannot represent them without loss. Do not invent building heights, floors, materials, use, occupancy or construction dates.

### Conflation and duplicate handling

Do not concatenate every provider's polygons and call the result complete.

- Preserve each provider's acquired source data unchanged.
- Keep OSM-origin buildings distinguishable from externally sourced footprints.
- Measure overlaps and likely duplicates between candidate sources and the existing OSM layer.
- Use a documented, deterministic deduplication/conflation rule. Prefer a source with better geometry/attributes when two records represent the same building; retain source lineage and all relevant source IDs.
- Do not merge nearby but distinct structures into one footprint.
- Do not discard low-confidence features silently. Define an explicit confidence policy, retain excluded counts/reasons in a report, and preserve the original source data.
- Validate geometry before and after reprojection/repair. Record any repairs and rejected geometries.
- Do not infer footprints from Sentinel-2 10 m pixels, WorldCover built-up classes, road density, settlement points or visual inspection alone.

The enriched output must make it possible to query OSM-only, external-only and deduplicated combined building footprints separately.

## Required geographic coverage and quality checks

Evaluate coverage across the complete AOI, with explicit subregion summaries for:
- central Harare;
- Chitungwiza;
- Epworth;
- Norton and the western corridor;
- Ruwa;
- Goromonzi;
- Arcturus;
- Domboshava and the northern corridor;
- the remaining rural/countryside AOI.

For each subregion, report footprint count, footprint area, density per km², valid geometry count, source composition and confidence distribution where available. Use reproducible spatial definitions derived from the existing settlement anchors / documented AOI, not arbitrary hand-drawn sample boxes.

Explicitly compare:
- original OSM building counts;
- each acquired candidate's counts;
- final enriched/deduplicated counts;
- counts and spatial distribution within 3 km of the Goromonzi and Arcturus anchors.

A large count increase is not itself proof of accuracy. Include representative geometry/imagery overlays in the report and inspect them at full resolution. If visual comparison is unavailable or imagery cannot resolve individual roofs, state that limitation. Satellite Pro's appearance is contextual evidence only; it is not a licensed source dataset for this pipeline.

## QGIS and map products

Update the existing canonical QGIS project and relevant map layouts to display the new building data without making dense urban areas unreadable.

At minimum:
- add distinct styles for OSM buildings and externally sourced/enriched footprints;
- make provenance/source distinctions available in layer names, metadata and legend;
- avoid drawing duplicate polygons on top of one another;
- use scale-appropriate rendering so dense residential texture remains legible;
- update the eastern corridor layout to show the actual enriched building coverage around Ruwa, Goromonzi and Arcturus;
- update the regional map only where building detail is meaningful at that scale;
- retain all existing roads, settlements, terrain, water, land cover, attribution and coverage disclosures;
- preserve Ticket 005 audit panels and historical reports;
- regenerate affected canonical exports and inspect the rendered outputs at full resolution.

Do not imply that every footprint has verified ground truth. Label the dataset as source-derived building footprints and include the source date/version and limitations in map/report metadata.

## Pipeline and tests

Implement reproducible scripts for acquisition, transformation, conflation, validation and map integration. Reuse existing project conventions and toolchain rather than introducing an unrelated framework.

Add focused tests for:
- source manifest schema, file hashes, byte sizes and deterministic bundle ID;
- bundle verifier failure on missing, modified or unexpected files;
- source CRS and geometry validation;
- preservation of OSM source layer and attributes;
- provenance fields and stable IDs in the enriched layer;
- duplicate/conflation behaviour, including nearby distinct buildings that must not be merged;
- confidence filtering and explicit excluded-feature accounting;
- complete AOI and named-subregion coverage summaries;
- QGIS datasource resolution, renderer/layer inclusion and export generation;
- workflow's predeclared artifact upload paths matching actual bundle outputs.

Run the full existing test suite and canonical GIS validation. Test the pipeline from the exact restored source bundles. Inspect the actual GeoPackage, QGIS project and rendered map exports; tests alone are insufficient.

## Documentation and reporting

Update:
- `docs/SOURCES.md` with every accepted and rejected candidate, exact licence evidence and source status;
- `docs/DATA_MODEL.md` with the enriched building-layer schema and provenance semantics;
- `README.md` with Ticket 007's actual outcome and remaining limitations;
- a detailed `docs/reports/BUILDING_FOOTPRINT_INTEGRATION_REPORT.md` containing candidate comparison, source selection rationale, AOI/subregion metrics, deduplication policy, quality checks, source bundle IDs, test results, export names and limitations;
- `docs/BUILDING_SOURCE_BUNDLE.md` with bundle restoration and verification instructions.

Keep Ticket 005's audit findings register as historical evidence. Update a finding's status only when the new data and tests establish that it is resolved; do not rewrite or erase the original finding.

## Non-goals and constraints

- No Godot/Unity/game-engine integration in this ticket. This ticket completes the geographic building data layer first.
- No changes to AOI geometry, CRS definition or existing pinned OSM/WorldCover inputs.
- No replacement of the existing OSM buildings layer.
- No fabricated footprints or attributes.
- No whole-world download when a spatially selective acquisition is possible.
- No unverified licence assumptions or silent mixing of incompatible licences.
- No browser research, interactive login or credentials.
- Do not commit raw source files, large GeoPackages, rasters, caches or generated binaries to Git.
- Keep the geographic project engine-independent.
- Do not add post-agent workflow steps during the run. The source-bundle upload step is already declared before dispatch.

## Acceptance criteria

- [ ] Exact base and land-cover source bundles are restored and verified before OpenCode starts.
- [ ] Current release metadata, actual AOI coverage, data quality and exact licence terms have been checked for the candidate sources.
- [ ] At least one suitable building-footprint source is acquired and checksum-pinned, unless a specific, evidenced technical or legal blocker prevents it.
- [ ] Acquired source inputs are preserved unchanged and packaged into a deterministic, independently verifiable building-source bundle.
- [ ] The actual `red-dust-building-source-bundle` artifact is uploaded by the predeclared workflow step and its run/artifact IDs are recorded.
- [ ] Existing OSM buildings remain unchanged and independently queryable.
- [ ] A provenance-preserving enriched/deduplicated building layer is added to the canonical GeoPackage.
- [ ] Duplicate handling, confidence policy, geometry repairs and exclusions are deterministic and documented.
- [ ] Coverage and density are reported across the full AOI and all named subregions, including Goromonzi and Arcturus.
- [ ] Goromonzi and Arcturus receive a material, evidence-backed improvement in building-footprint coverage if the selected source contains suitable data there; no claim of improvement without measured evidence.
- [ ] QGIS project and affected map exports display the new layer legibly with source attribution and date/version disclosures.
- [ ] Full-resolution visual inspection is documented; no unsupported ground-truth claims are made.
- [ ] Existing and new tests pass; canonical GIS validation has no new unexplained errors.
- [ ] README, source catalogue, data model, bundle documentation and integration report match the actual result.
- [ ] No raw source data or large generated GIS binaries are committed to Git.

## Completion standard

A successful run leaves a materially better Greater Harare building dataset in the canonical geographic database, with reproducible source inputs, transparent provenance, honest quality limits and updated inspectable map products. A candidate comparison without acquisition and integration is not completion.
