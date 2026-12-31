# Ticket 003 — Acquire, classify and integrate Greater Harare land cover

## Objective

Extend the Greater Harare geographic package with a defensible, complete-AOI land-cover dataset. The terminal deliverable is a reproducible, validated categorical raster, integrated into the existing QGIS project and map exports, with exact upstream source data preserved in a reusable GitHub Actions artifact.

This is a geographic-data task. Do not begin 3D terrain generation, game-engine integration, runtime streaming or simulation.

## Starting state and invariants

Read the repository documentation, Tickets 001 and 002, scripts, manifests, reports and workflows before changing anything.

Current baseline:
- Project AOI: data/aoi_project_v1.geojson, approximately 2,780.49 km².
- Canonical vectors: data/derived/canonical.gpkg.
- Existing rasters: elevation, hillshade, Harare 10 m Sentinel-2 imagery, 40 m RGB derivative and national 50 m imagery gap-fill.
- QGIS project: qgis/greater_harare.qgs.
- Metric CRS: named custom Transverse Mercator RD_GreaterHarare_TM_v1. Preserve its definition and use existing CRS helpers.
- Existing base source artifact: red-dust-source-bundle, produced by source-acquisition run 53010516666, bundle ID rd-source-16b6e7d235af4ac68ad0ad6eb1131d41.

The ordinary processing workflow requires source_bundle_run_id. Use 53010516666 for this run. The workflow restores and verifies that exact artifact before OpenCode starts. Do not re-download the BGS archive or Geofabrik PBF.

Do not change the AOI, canonical OSM snapshot, existing feature geometries, elevation or imagery merely to simplify this task. Preserve existing outputs and provenance.

## Work

### 1. Audit candidate datasets

Investigate real, accessible datasets covering Zimbabwe and the complete project AOI. At minimum evaluate:

- ESA WorldCover, including available 2020/2021 products and version differences.
- Google/WRI Dynamic World, including whether unauthenticated, headless access is actually feasible.
- Copernicus Global Land Cover products, using their actual native resolution and reference years.
- Credible Zimbabwean or regional land-cover datasets discoverable through documented public catalogues or APIs.

For each candidate establish from primary publisher/catalogue metadata or actual product metadata:

- Publisher, exact product name, version and reference year/period.
- Native resolution, grid/tiling scheme and actual AOI coverage.
- Classification legend, class codes and nodata semantics.
- Native CRS, data type and file format.
- Acquisition method, approximate download size and headless unauthenticated availability.
- Applicable licence, redistribution terms and required attribution.
- Classification limitations, temporal mismatch and suitability for a regional world-geography layer.

Do not infer a dataset's licence from its hosting platform. Do not call a dataset open or commercially reusable without verifying its product-specific terms. Mark unverifiable candidates UNVERIFIED and do not use them as canonical input.

Prefer a recent, consistent, openly licensed source with complete AOI coverage and useful native resolution. Do not choose a nominally finer product if licensing, access, temporal consistency or coverage makes it unsuitable. Record the comparison and explain the selection.

### 2. Acquire and verify the selected source

Acquire all tiles needed to cover the complete AOI. Prefer documented regional tiles or cloud-optimized windows over global archives. Use publisher-documented URLs, STAC/catalogue APIs or documented public object-storage listings. Do not guess private endpoints, scrape interactive websites, bypass access controls or require interactive authentication.

Before large downloads:
- Inspect runner disk and memory capacity and estimate temporary/output storage.
- Record exact URLs, tile identifiers, retrieval timestamps, HTTP metadata where available, byte sizes and publisher checksums.
- Use resumable downloads when supported.
- Verify publisher checksums where available and always compute local SHA-256.
- Preserve original downloaded bytes unchanged.

If the best candidate cannot be safely acquired or its terms do not permit the intended use, choose the next-best verified candidate or stop with an evidence-based blocker. Never fabricate a complete raster from partial coverage.

### 3. Create a separate reusable land-cover source artifact

Do not mix land-cover raw files into the existing BGS/OSM source bundle.

Create a machine-readable manifest, for example data/landcover-source-manifest.json, containing:
- Schema version and deterministic bundle ID.
- Product, publisher, version/reference year and tile identifiers.
- Source URLs, retrieval timestamps, file paths, byte sizes and SHA-256 checksums.
- Publisher checksums where available.
- Licence, attribution text and source terms URL.
- Native CRS, resolution, data type, class legend and nodata value.
- Known limitations and selection rationale.

Implement a verifier that checks required files, sizes, SHA-256 values and manifest consistency, failing closed on missing or modified inputs.

Update .github/workflows/opencode.yml to support a separate optional landcover_bundle_run_id input:
- When supplied, download artifact red-dust-landcover-source-bundle from that exact run ID in the same repository; restore it to the documented raw-data location and verify it before OpenCode starts.
- Use actions/download-artifact@v4, the exact supplied run ID, same-repository scope and the minimum required actions: read permission.
- A supplied but missing, expired or invalid artifact must fail the workflow. Never silently fall back to downloading another version.
- When omitted, do not attempt a land-cover artifact download. This is required for this ticket's first acquisition run.
- Record the consumed artifact run ID and bundle ID when supplied.

Add a distinct upload step to the ordinary processing workflow. After a successful agent run, if a valid land-cover manifest and its referenced raw files exist, verify them and upload the actual raw files plus manifest/provenance documents as artifact red-dust-landcover-source-bundle. Use 90-day retention and compression level 0 for already-compressed or raster files where appropriate. Do not include derived rasters in this source artifact. Keep red-dust-source-bundle and red-dust-geographic-map-products separate and preserve their current behaviour.

The workflow summary must report the land-cover artifact name, bundle ID and producing run ID. Document that later processing tickets pass the producing run ID as landcover_bundle_run_id; do not hardcode this ticket's run ID in repository files.

### 4. Produce the canonical categorical raster

Build a reproducible processing script or extend the raster pipeline without destabilizing it.

The canonical output must:
- Cover the complete project AOI, with geometric footprint coverage and valid-data coverage measured separately.
- Preserve source categorical class codes in a lossless integer raster.
- Use a documented output CRS/geotransform consistent with the project data model.
- Use nearest-neighbour resampling for reprojection, alignment and resolution changes. Never use bilinear or cubic resampling on categorical class codes.
- Preserve a traceable mapping from each output code to the publisher's legend.
- Distinguish source nodata/outside coverage from valid classes.
- Use a suitable tiled GeoTIFF or Cloud Optimized GeoTIFF layout, compression and overviews where supported.
- Record native/output resolution, source tiles, processing options, GDAL version and transformations.

Store the primary output under data/derived/ with a clear product/year filename. Add machine-readable metadata to the existing raster reporting system or a linked land-cover metadata file.

Do not invent finer detail than the source provides. Do not fabricate vector polygons or silently collapse classes. If a simplified presentation classification is useful, make it a separate documented derivative while retaining the original class codes in the canonical raster.

### 5. Integrate into QGIS and map exports

Update the QGIS project and its generator so that:
- Land cover is an independent raster layer.
- Every source class has a readable, distinguishable legend based on the publisher's classification.
- Nodata is transparent.
- The layer can be toggled independently of imagery, hillshade and OSM vectors.
- Relative paths resolve when the project is reopened.
- Layer order/default visibility keep the regional map readable.

Add at least one regional land-cover overview export with legend, scale bar, AOI context and source attribution. Preserve existing layouts and exports; do not replace the existing overview with a land-cover-only map.

### 6. Validation and regression tests

Add automated validation. Verify at minimum:

1. Manifest parses and every required source file exists.
2. All file sizes and SHA-256 checksums match the manifest.
3. Selected product and licence are explicitly recorded and approved for the intended use.
4. Output opens with GDAL and has expected integer type, band count, CRS, geotransform, dimensions and positive pixel resolution.
5. Raster footprint covers the complete AOI. Report geometric footprint coverage separately from valid-data coverage using deterministic AOI sampling or a rasterized AOI mask.
6. Observed class codes are a subset of publisher-documented codes plus explicitly documented nodata.
7. Per-class pixel counts and area estimates are reported, with a note that these are raster-derived estimates, not surveyed ground truth.
8. Reprojection/alignment uses nearest-neighbour resampling.
9. QGIS loads the project and land-cover style without missing-layer errors.
10. Existing vector counts, geometry validity, CRS metadata, elevation and imagery remain valid and unchanged except for justified pipeline/report metadata updates.

Add tests for missing source files, checksum mismatch, unknown class codes, missing CRS, incomplete AOI coverage and invalid nodata handling. Use small synthetic fixtures where practical; unit tests must not require downloading the full source.

Extend scripts/validate.py or add a dedicated validator so the main validation report includes land-cover coverage, CRS, resolution, nodata, observed classes and per-class statistics. Genuine partial coverage must be reported as a warning or error according to a documented threshold; never suppress it to obtain a green run.

### 7. Documentation and reproducibility

Update as applicable:
- README.md — geographic layer status and reproduction commands.
- docs/SOURCES.md — selected source and rejected/unverified candidates.
- docs/DATA_MODEL.md — canonical land-cover raster schema.
- docs/SOURCE_BUNDLE.md or a new docs/LANDCOVER_SOURCE_BUNDLE.md — separate artifact lifecycle and restoration procedure.
- docs/reports/ — candidate comparison, acquisition/provenance and validation reports.
- Scripts/tests required to reproduce acquisition, verification, processing, styling and validation.

Document exact commands to verify a restored land-cover bundle, process it without re-downloading, run tests/full validation and open the updated QGIS project.

## Acceptance criteria

The ticket is complete only when:

- [ ] Candidate families are evaluated using evidence, not assumptions.
- [ ] One canonical source is selected with verified coverage, resolution, version, licence and attribution.
- [ ] Actual source files are acquired, checksummed and preserved unchanged.
- [ ] A fail-closed manifest verifier and reproducible processing pipeline exist.
- [ ] A complete-AOI categorical raster is produced, or a precise evidence-backed blocker is documented. A partial raster must never be represented as complete.
- [ ] Source class codes are retained, nearest-neighbour resampling is used and nodata is explicit.
- [ ] Land cover is styled and integrated into QGIS and a new map export.
- [ ] Automated validation and regression tests cover the conditions above.
- [ ] Existing vector, elevation and imagery products remain intact and their validation passes.
- [ ] A separate red-dust-landcover-source-bundle artifact containing actual raw data and its manifest is uploaded successfully.
- [ ] The workflow can optionally restore and verify that exact artifact using landcover_bundle_run_id, failing closed if missing, expired or invalid.
- [ ] Reports state exactly what was acquired, produced, tested, warned about, rejected or blocked.

## Execution rules

- This is an execution ticket, not an investigation-only task. Continue through acquisition, processing, QGIS integration, validation, artifact publication and documentation.
- Read actual repository code before changing it. Reuse existing helpers and conventions; do not duplicate functionality unnecessarily.
- Preserve all existing source and derived-data provenance. Do not rewrite historical reports to imply this dataset existed during Tickets 001 or 002.
- Never commit raw source files, large rasters, generated GeoPackages, QGIS caches or other generated binaries to Git. Keep them in ignored paths and appropriate Actions artifacts.
- Do not use web search, browser tools, MCP research tools or interactive login. Browser research is disabled in the runner. Direct requests to documented publisher APIs, catalogues, STAC endpoints and public data URLs are allowed.
- Do not invent URLs, licences, source metadata, checksums, class meanings, test results or successful artifact publication.
- Do not bypass access controls or depend on credentials not already available in the workflow.
- Do not change the AOI or weaken validation thresholds to make a candidate appear suitable.
- Do not push directly. The workflow owns publication. Create coherent local checkpoint commits at meaningful milestones so the runner can publish progress.
- Inspect the final diff, run relevant tests and validators, and report exact evidence. If a requirement is genuinely blocked, preserve completed work and state the precise missing evidence and remaining acceptance criteria.
