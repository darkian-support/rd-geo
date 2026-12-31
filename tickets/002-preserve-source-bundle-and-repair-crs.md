# Ticket 002 — Preserve Reproducible Source Bundle and Repair GeoPackage CRS Metadata

## Mission

Turn the successful Ticket 001 acquisition into a reusable, verifiable source bundle that subsequent geographic ticket runs can restore without downloading the national datasets again. At the same time, investigate and correct the reported `unknown` CRS metadata on every canonical vector layer.

This ticket is executed by the dedicated **Source Acquisition & Preservation** workflow. It must produce a downloadable artifact named `red-dust-source-bundle` containing the original pinned source files and machine-readable provenance. It must not merely document how to create one.

## Context and known inputs

Ticket 001 produced:

- BGS/ZGS *Zimbabwe Open GIS Data*, Zenodo record 17425387, version index 2, published 2025-10-23.
- Archive: `zimbabwe_open_gis_data.zip`, 6,638,135,411 bytes, publisher MD5 `6564430f3f60e86791c649362ef39c2a`.
- Geofabrik Zimbabwe OSM snapshot: `zimbabwe-261230.osm.pbf`, 182,821,582 bytes, MD5 `defa78825cf42ffc3e28c6bb6583bca5`.
- AOI v1: 2,780.49 km², defined in `data/aoi_project_v1.geojson`.
- Existing source metadata: `data/manifest.json`, `data/bgs_file_manifest.json`, `docs/SOURCES.md`, `tool-versions.json`.
- Canonical vectors: `data/derived/canonical.gpkg`, with 474,802 features across 10 layers.
- Ticket 001 validation reports every canonical GeoPackage layer CRS as `unknown`, despite the processing pipeline using a custom Transverse Mercator CRS:
  `+proj=tmerc +lat_0=-17.85 +lon_0=31.10 +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs +type=crs`.

Treat these as evidence to re-verify, not unquestionable truth. The prior hosted runner is ephemeral; its raw files are not available to this run unless reacquired.

## Part A — Reacquire and preserve exact source inputs

1. Read the existing reports, source catalogue, manifests, acquisition scripts and complete Ticket 001 implementation.
2. Inspect runner disk capacity before downloading. The archive itself is 6.64 GB and selected archive entries total approximately 12.4 GB uncompressed. Do not extract the whole archive merely to create the bundle.
3. Reacquire the exact BGS Zenodo archive from the recorded API/file URL. Use resumable download. Verify byte size and publisher MD5 exactly. If the publisher's current record has changed, do not silently substitute it: retrieve the recorded version/file or stop and report the exact mismatch.
4. Reacquire the exact dated Geofabrik PBF snapshot, not the mutable `latest` URL. Verify byte size and MD5 against the recorded publisher sidecar. If the dated URL is no longer available, resolve and document the exact immutable equivalent; do not silently use a newer snapshot.
5. Preserve the original downloaded files byte-for-byte under:
   - `data/raw/zimbabwe_open_gis_data.zip`
   - `data/raw/zimbabwe-261230.osm.pbf`
   Keep the raw files ignored by Git. Do not commit them.
6. Preserve the BGS ZIP64 entry inventory and the source metadata needed to interpret the archive. Include the Zenodo record JSON if available and permitted.
7. Calculate SHA-256 for each preserved source file in addition to the publisher MD5. Record file name, byte size, SHA-256, publisher checksum and verification result.
8. Create `data/source-bundle-manifest.json` with a schema version, bundle ID, creation timestamp, source IDs, exact record/snapshot versions, retrieval URLs, file paths, sizes, SHA-256, publisher checksums, licences, component-level terms, required attributions, and the exact acquisition workflow run-independent identity. The bundle ID must be deterministic from the pinned source identities/checksums, not the current time.
9. Create a short `docs/SOURCE_BUNDLE.md` explaining contents, component licence/attribution obligations, how downstream workflows restore it, and the 90-day GitHub artifact retention limitation.
10. Do not include derived GeoPackages, extracted multi-gigabyte rasters, caches or duplicate copies in the source bundle. The original BGS ZIP plus pinned OSM PBF and small metadata files are the preserved source of truth. Extract only the specific BGS components needed by the existing pipeline during processing.

## Part B — Diagnose and repair GeoPackage CRS metadata

1. Inspect the actual `canonical.gpkg` SQLite tables:
   - `gpkg_spatial_ref_sys`
   - `gpkg_contents`
   - `gpkg_geometry_columns`
   - relevant extension tables if present.
2. Use independent tools where available (`sqlite3`, GDAL/OGR, and QGIS headless) to determine whether the CRS is absent, malformed, inconsistent, or merely misreported by the validation script.
3. Establish the actual coordinate values and intended CRS from the AOI and pipeline transformations. Do not assign EPSG:4326, EPSG:32736 or any other CRS merely to make a warning disappear. The documented custom Transverse Mercator CRS must be represented correctly if that is indeed the CRS of the stored coordinates.
4. Correct the GeoPackage metadata using standards-compliant GeoPackage metadata, including a valid SRS row, matching `srs_id` references, correct WKT/definition, organization fields and per-layer geometry metadata. Prefer GDAL/OGR-supported operations or a tested standards-compliant writer over ad hoc SQL.
5. Update the vector validation code to inspect the GeoPackage metadata tables directly and compare them with the expected CRS. A report must not say `unknown` when the file contains a valid custom CRS, nor pass when the metadata is genuinely missing or inconsistent.
6. Rebuild `canonical.gpkg` from the reproducible source pipeline where feasible. If the problem is only a validator defect, fix the validator and provide independent evidence that the GeoPackage metadata is already correct. Do not modify coordinate values just to repair metadata.
7. Reopen the resulting GeoPackage in GDAL/OGR and QGIS headlessly. Confirm every canonical layer reports the same intended CRS, geometry types, feature counts and valid geometries. Verify the AOI and representative feature coordinates align with the rasters and QGIS project.
8. Add regression tests that deliberately create a missing-CRS GeoPackage and a mismatched-layer-CRS GeoPackage; both must fail. A valid custom-CRS GeoPackage must pass.

## Part C — Make the processing runner consume preserved bundles

Update `.github/workflows/opencode.yml` and its documentation so future ticket runs require an explicit `source_bundle_run_id` input.

- Before OpenCode starts, download artifact `red-dust-source-bundle` from that exact workflow run ID in the same repository using `actions/download-artifact@v4` and the workflow's `GITHUB_TOKEN`.
- Restore the files into the exact `data/raw/` paths expected by the pipeline.
- Verify the bundle manifest and SHA-256 checksums before starting the agent. Fail closed if the artifact, manifest, required source file, or checksum is missing/mismatched.
- Do not fall back to re-downloading the source datasets. A missing/expired bundle is a clear workflow failure requiring a new source-acquisition run.
- Record the consumed source bundle run ID, artifact name and bundle ID in the processing run report.
- Grant only the minimum permissions required: contents write for checkpoint publication and actions read for artifact download.
- Keep the existing checkpoint/push behaviour and do not change the agent's no-direct-push rule.
- Keep derived map products and reports as a separate artifact from the source bundle.

The first run of this ticket itself uses the dedicated source-acquisition workflow and therefore does not need a prior source bundle. Once it succeeds, use its run ID as the required input for every later processing ticket.

## Part D — Tests, documentation and evidence

- Add a script such as `scripts/verify_source_bundle.py` that validates schema, required files, sizes and SHA-256. It must be runnable in CI and locally.
- Add tests for valid bundle, missing file, wrong checksum, wrong size and unsupported manifest schema.
- Document exact workflow invocation and artifact restoration paths.
- Update README, source catalogue and data model as appropriate.
- Update the processing runner workflow with explicit bundle input and preflight verification.
- Keep source acquisition and processing artifacts distinct.
- Produce `docs/reports/SOURCE_BUNDLE_REPORT.md` and update `docs/reports/VALIDATION_REPORT.md` with the final CRS findings.
- Ensure all tracked documentation and manifests agree. Do not claim a bundle was preserved until the workflow artifact upload step succeeds.

## Acceptance criteria

1. Exact BGS archive and dated Geofabrik PBF are reacquired and verified against the recorded publisher checksums and sizes.
2. Both original files and their metadata are present in the uploaded `red-dust-source-bundle` artifact. The artifact is not just derived products or a manifest.
3. The source bundle manifest contains SHA-256, exact pinned identities, licences and attribution requirements, and passes its verifier.
4. The source artifact uploads successfully with a 90-day retention period. Report actual artifact size and upload outcome.
5. The processing ticket runner accepts a source workflow run ID, downloads that exact artifact and verifies it before agent execution. No silent network-download fallback exists.
6. CRS diagnosis is evidence-based; all 10 canonical vector layers report the correct, consistent CRS in SQLite, GDAL/OGR and QGIS, or a clearly evidenced validator-only correction is documented.
7. Missing and mismatched CRS regression tests fail as expected; valid custom CRS passes.
8. Feature counts, geometries, raster alignment and AOI remain correct after any rebuild.
9. Existing map products remain reproducible from the pinned sources.
10. All scripts/tests/docs are committed; no raw datasets or large derived GIS files enter Git.
11. The final report clearly distinguishes verified, partial, blocked and unverified items.

## Non-goals

- Expanding the AOI.
- Acquiring new imagery or land-cover products.
- Solving the Geoportal's Cloudflare challenge or bypassing access controls.
- Creating 3D terrain, game-engine integration, player traversal, roads for runtime rendering, traffic, pedestrians or gameplay.
- Uploading the entire extracted BGS contents when the original archive already preserves them.
- Treating GitHub artifact retention as permanent archival storage.

## Execution rule

This is one coherent outcome, not a planning exercise. Continue through reacquisition, verification, source-bundle publication, CRS diagnosis/repair, runner integration and regression tests. Do not stop after creating a manifest or workflow draft. If a hard limit interrupts execution, commit coherent partial progress and report precisely which acceptance criteria remain incomplete.