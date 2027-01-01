# Ticket 005 — Inspect and audit the Greater Harare geographic map

## Objective

Produce an evidence-backed **map inspection and geographic quality audit** of the current Greater Harare dataset before making corrections or adding new source products.

Tickets 001–004 established the project AOI, acquired the base BGS/OSM source bundle, built the canonical GIS products, integrated ESA WorldCover, and published the land-cover source bundle. The next job is to determine what the map actually represents well, what is visibly or structurally deficient, and which defects matter most to a recognisable, explorable Zimbabwe game world.

This is an **audit ticket, not a correction ticket**. Do not edit source data, canonical features, AOI geometry, raster values, or map semantics to make the audit look better. Do not add roads, interchanges, buildings, settlements, or other features. Record defects and recommend a separately scoped correction plan.

The audit must inspect the real generated data and rendered map outputs, not merely restate existing reports or feature counts.

## Required inputs

Use the existing Red Dust Ticket Runner. Required input:

- `source_bundle_run_id=53010516666` — the verified BGS + Geofabrik source bundle.

Optional but expected input:

- `landcover_bundle_run_id=53096199807` — the published ESA WorldCover source bundle.

The land-cover artifact is named `red-dust-landcover-source-bundle` and was published by run 53096199807. Do not substitute the Ticket 003 run ID.

The runner restores exact artifacts and verifies their manifests before the agent starts. If either artifact cannot be restored or verified, stop and report the exact failure; do not silently download a different snapshot or substitute unpinned data.

## Scope

Audit the actual products described in:

- `docs/GEOGRAPHIC_SCOPE.md`
- `docs/DATA_MODEL.md`
- `docs/SOURCES.md`
- `docs/reports/ACQUISITION_REPORT.md`
- `docs/reports/VALIDATION_REPORT.md`
- `docs/reports/LANDCOVER_REPORT.md`
- `data/manifest.json`
- `data/source-bundle-manifest.json`
- `data/landcover-source-manifest.json`

Inspect, at minimum:

1. AOI shape and coverage of the required settlements and connecting corridors.
2. Road network structure and classification, including major-road continuity, obvious disconnected segments, suspicious geometry, and whether the regional/corridor maps communicate the network clearly.
3. Building footprint coverage and density variation, distinguishing actual data gaps from genuine low-density/rural areas where possible.
4. Settlement points, names, hierarchy and label readability.
5. Railway, hydrography, water bodies, land use/natural features and POIs.
6. Elevation, hillshade, Sentinel-2 imagery and WorldCover alignment, coverage, visual legibility and known date/resolution limitations.
7. QGIS project integrity: datasource resolution, CRS, layer validity, layer visibility/order, styles, layouts, legends, scale bars, north indicators, attribution and reproducible export.
8. Suitability of the current data products as a foundation for later game-world construction. This is a geographic-data audit, not a game-engine performance test.

Required settlements/corridors to inspect explicitly: Harare, Chitungwiza, Epworth, Norton, Ruwa, Domboshava/Domboshawa, Goromonzi and Arcturus, including the road corridors connecting them. Do not claim that every named place or road is accurate merely because its point lies inside the AOI.

## Investigation requirements

### A. Reproduce and inspect actual products

- Restore and verify both source bundles using the runner's existing fail-closed path.
- Run the existing reproducible processing and validation pipeline using the restored pinned inputs. Do not fetch newer or alternative source data.
- Inspect the canonical GeoPackage and all canonical rasters with GDAL/OGR or equivalent tools.
- Open the QGIS project headlessly with the repository's supported QGIS environment. Verify every referenced layer and datasource resolves and is valid.
- Inspect the existing five map exports at full resolution, not only their filenames or metadata.
- If the current exports do not expose enough detail for an audit, create additional **audit-only** map panels at useful scales. Include named settlement and corridor views so that the report is spatially specific. Do not overwrite the five canonical exports merely to make audit panels.
- Record exact input bundle IDs, source snapshot dates, tool versions, output dimensions, CRS and checksums for audit outputs.

### B. Spatial and attribute checks

Use reproducible code for checks where practical. At minimum:

- Confirm the AOI is valid and all required settlement anchor points are inside it.
- Check major-road graph connectivity and report disconnected components with enough context to distinguish genuine disconnected roads from expected isolated driveways, tracks, cul-de-sacs or clipping artefacts.
- Report road feature counts and lengths by important `highway` classes; inspect whether major corridors are continuous across settlement boundaries.
- Quantify building footprint density by sensible spatial units or settlement windows. Do not interpret sparse buildings outside urban areas as missing data without corroborating evidence.
- Check null/empty names and relevant classification attributes for settlement, road, railway, hydrography and POI layers.
- Check invalid geometries, duplicate source identifiers, empty geometries, unexpected CRS/units and raster alignment/NoData issues.
- Check whether the raster products share the expected grid/CRS and whether the land-cover raster is being interpreted categorically rather than interpolated.
- Inspect major-road intersections and junction geometry as candidates for later targeted correction. Do not label a junction as a missing/new interchange without independent evidence.
- Reconcile any new findings with existing validation warnings. Identify checks that the existing validator does not currently perform.

Every metric must state its method, denominator, units and limitations. Avoid impressive but meaningless counts. For graph checks, document the graph construction rules (e.g. endpoint snapping tolerance, included highway classes, treatment of bridges/tunnels and one-way tags). Do not treat every graph component as an error.

### C. Visual inspection

Create an audit atlas or equivalent set of map panels covering:

- Full AOI / regional overview.
- Central Harare at a scale where streets and building footprints can be assessed.
- Chitungwiza and Epworth.
- Norton and the western corridor.
- Ruwa, Goromonzi and Arcturus / eastern corridor.
- Domboshava and the northern corridor.
- Representative rural/countryside, water and terrain areas.
- Any suspicious gaps, abrupt cut-offs, misalignment or rendering defects found during inspection.

Use legible scale, north indication, CRS, source attribution and panel titles. Make sure the panels show enough context to identify their location. If a panel uses imagery, state its actual acquisition date/resolution and do not imply that 40 m display overviews are native 10 m imagery. If a panel uses WorldCover, label it as ESA WorldCover 2021 v200 (10 m nominal), not current land cover.

Do not use a map panel as proof of ground truth. Satellite imagery and OSM are themselves source datasets with dates and limitations.

### D. Findings and prioritisation

Create a finding register. Each finding must contain:

- Stable ID (e.g. `MAP-001`).
- Category: coverage, geometry, topology, attributes, temporal freshness, rendering/project, provenance, or game-world relevance.
- Severity: critical / high / medium / low / informational.
- Geographic location or affected layer/extent.
- Evidence: map panel, feature IDs, query, metric, or exact report section.
- Whether it is confirmed, suspected, or merely unverified.
- Impact if left unresolved.
- Recommended next action (manual correction, source update, further investigation, no action, or defer).
- Confidence and rationale.

Prioritise defects by their likely impact on the recognisability and continuity of the future Greater Harare game world, not by how easy they are to fix. Clearly separate:
- confirmed data defects;
- source-data limitations;
- rendering/presentation problems;
- real-world changes that may have occurred after the source snapshot;
- questions that cannot be resolved from the current inputs.

Do not claim external real-world accuracy without a source that supports it. This ticket is primarily an internal audit of the data we actually acquired.

## Deliverables

1. `docs/reports/MAP_AUDIT_REPORT.md`
   - Executive verdict on current map readiness for the next geographic-data stage.
   - Inputs, provenance, dates and tools.
   - Methodology and reproducibility commands.
   - Findings by layer and geographic area.
   - Quantitative checks with methods and limitations.
   - Visual assessment referencing exact audit panel filenames.
   - Prioritised finding register.
   - Explicit unresolved questions and known blind spots.
   - Recommended scope for the next ticket, without implementing it.

2. `docs/reports/MAP_AUDIT_FINDINGS.json`
   - Machine-readable version of the finding register.
   - Include schema/version, stable IDs, severity, category, status, location/extent, evidence, confidence, impact and recommendation.
   - JSON must parse and agree with the Markdown report.

3. Audit map panels under `qgis/audit/`
   - Keep these separate from canonical `qgis/exports/`.
   - Include a README or index describing each panel, extent, layers, scale and source dates.
   - Do not commit large raw or derived source datasets.

4. Reproducible audit scripts/tests where useful under `scripts/` and `tests/`.
   - Avoid a large one-off framework. Prefer focused scripts that can be rerun against the pinned inputs.
   - Existing canonical outputs and source files must remain unchanged by audit-only checks.

5. Update `README.md` with Ticket 005's actual outcome and links to the audit report/panels. Do not mark the map as ground-truth verified or game-ready merely because this audit completed.

6. Publish an artifact named `red-dust-map-audit` containing the report, JSON register, audit panels, and relevant machine-readable check outputs. Use a suitable retention period (90 days) and avoid expensive compression for already-compressed imagery. Include artifact name, run ID, bundle IDs, checksums and expiry in the workflow summary.

## Non-goals and constraints

- No Godot, Unity, game runtime, player, vehicle, pedestrian or simulation work.
- No manual feature corrections or AOI changes.
- No new source acquisition, no Dynamic World / Earth Engine setup, and no credentials.
- No web research or unpinned external downloads. Use only the restored pinned sources and repository documentation.
- No edits to the source bundles or their manifests.
- No changes to the meaning or values of canonical geographic products.
- Do not silently regenerate and commit large binary datasets.
- Do not claim the map is accurate, complete or current beyond what the evidence establishes.
- Preserve all existing source attribution and licence notices.
- Do not change the standard source-acquisition workflow or source-bundle lifecycle unless a concrete defect blocks this ticket; if blocked, document the blocker rather than expanding scope.

## Acceptance criteria

- [ ] Both exact source bundles are restored and independently verified before audit execution.
- [ ] The existing pipeline is reproducibly run against those pinned inputs, with command output and tool versions recorded.
- [ ] Canonical vector/raster products are inspected directly; results are not inferred solely from previous reports.
- [ ] All five existing map exports and the QGIS project are inspected.
- [ ] The required settlement areas and corridors receive explicit visual and structural inspection.
- [ ] The report distinguishes confirmed defects, source limitations, suspected issues and unresolved questions.
- [ ] Spatial metrics include methods, units, denominators and limitations.
- [ ] Audit atlas panels are legible, spatially identified, attributed and stored under `qgis/audit/`.
- [ ] Finding register is complete, stable-ID'd, valid JSON and consistent with Markdown.
- [ ] No canonical source data, AOI geometry, feature values or raster values are changed by audit-only work.
- [ ] Tests for new audit scripts pass; existing tests and canonical validation pass.
- [ ] `red-dust-map-audit` artifact is uploaded and its contents/checksums are verified.
- [ ] README and final report state what remains unverified and do not overstate readiness.

## Completion standard

The ticket is complete when another engineer can use the reports, panels, finding register and exact source-bundle IDs to understand the current map's strengths, weaknesses and next highest-value geographic corrections without rerunning the investigation or guessing what the evidence means.

A successful CI run is not itself evidence that the map is geographically correct. The audit must expose that distinction.
