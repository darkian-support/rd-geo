# Ticket 004 — Recover and publish the land-cover source bundle

## Objective

Complete the one outstanding preservation requirement from Ticket 003: publish the actual, verified ESA WorldCover source files as a reusable GitHub Actions artifact named `red-dust-landcover-source-bundle`.

Ticket 003 successfully acquired the source tiles, built the canonical land-cover raster, integrated it into QGIS and passed its GIS validation. However, the run's workflow definition was loaded before the agent's in-run workflow edits, so the new upload steps did not execute. The producing run therefore has no `red-dust-landcover-source-bundle` artifact.

Build a dedicated, deterministic acquisition-and-publication workflow that downloads only the land-cover inputs, verifies them, and publishes the artifact. Do not rerun the full geographic pipeline.

## Starting state and evidence

Read the current repository state before editing. Relevant existing implementation:

- `scripts/fetch_landcover.py` downloads the pinned ESA WorldCover 10 m 2021 v200 inputs into `data/raw/landcover/` and writes `data/landcover_acquisition.json`.
- `scripts/build_landcover_bundle_manifest.py` builds `data/landcover-source-manifest.json` from those acquired files and checks embedded tile metadata with GDAL.
- `scripts/verify_landcover_bundle.py` verifies the manifest and source-file integrity.
- `scripts/landcover.py` defines the pinned product, source URLs, tile IDs, licence, legend and raw-data directory.
- The expected deterministic bundle ID is `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a`. Recompute it; do not hardcode it as proof.
- Expected inputs are two WorldCover map tiles plus the product user manual PDF and publisher tile-grid GeoJSON. The current manifest records their expected sizes and SHA-256 values.
- Ticket 003 report: `docs/reports/LANDCOVER_REPORT.md`.
- The base BGS/OSM source bundle is unrelated and must not be downloaded for this task.

The previous Ticket 003 run is not a valid source-artifact producer. Do not try to download a nonexistent artifact from that run.

## Required implementation

### 1. Audit the existing scripts and workflow conventions

Inspect the complete current contents of the scripts and workflows listed above. Confirm:

- Exact output paths and command-line interfaces.
- Runtime dependencies required by `fetch_landcover.py`, the manifest builder and verifier.
- Whether the runner's available GDAL/Python versions can execute the scripts.
- Whether the fetch script's size-only idempotence check is sufficient. A pre-existing file with the expected size but wrong bytes must not be accepted as a verified download. If necessary, improve the fetch path so it verifies/replaces corrupt files before manifest generation.
- Whether the generated acquisition JSON and manifest are deterministic enough for the intended provenance. Preserve retrieval timestamps as actual observations; do not pretend they are deterministic.

Do not duplicate existing acquisition or verification logic in a second implementation.

### 2. Add a dedicated workflow

Create `.github/workflows/landcover-source-acquisition.yml`.

The workflow must be independently dispatchable and must:

1. Check out the repository.
2. Inspect available disk space and memory before acquisition.
3. Install only the dependencies needed by the existing land-cover acquisition, manifest and verification scripts. Pin or record relevant tool versions.
4. Run `python3 scripts/fetch_landcover.py`.
5. Run `python3 scripts/build_landcover_bundle_manifest.py`.
6. Run `python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json`.
7. Independently confirm every file referenced by the manifest exists, its byte size and SHA-256 match, and all required source files are included.
8. Upload the actual raw files, acquisition record, manifest and necessary provenance documents as `red-dust-landcover-source-bundle`.
9. Set artifact retention to 90 days and compression level 0 for the already-compressed GeoTIFF/PDF payload.
10. Write a GitHub Actions step summary containing the artifact name, recomputed bundle ID, producing workflow run ID, file names, sizes, SHA-256 values, total payload size, licence/attribution and expiry date.

Use `actions/upload-artifact@v4`. Use `if-no-files-found: error`. Do not upload derived rasters, GeoPackages, QGIS exports, or the 6.8 GB BGS/OSM source bundle.

The artifact should include at least:

- `data/raw/landcover/ESA_WorldCover_10m_2021_v200_S18E030_Map.tif`
- `data/raw/landcover/ESA_WorldCover_10m_2021_v200_S21E030_Map.tif`
- `data/raw/landcover/WorldCover_PUM_V2.0.pdf`
- `data/raw/landcover/esa_worldcover_grid.geojson`
- `data/landcover_acquisition.json`
- `data/landcover-source-manifest.json`
- `docs/LANDCOVER_SOURCE_BUNDLE.md`
- The relevant source/licence documentation needed to interpret and reuse the data.

Preserve the directory structure required by the verifier and the existing processing workflow's artifact download/restore step. Confirm the artifact's extracted layout matches the paths expected by `verify_landcover_bundle.py`.

### 3. Keep the workflow independent

This workflow must not:

- Download or restore `red-dust-source-bundle`.
- Run the full `scripts/run_all.sh` GIS pipeline.
- Rebuild the canonical GeoPackage, elevation, imagery, land-cover raster or QGIS project.
- Invoke OpenCode or require an LLM API key.
- Require Earth Engine credentials, Google Cloud credentials or any GitHub Actions secrets.
- Modify the AOI, OSM snapshot, canonical layers, raster products or existing map exports.

The source files are public publisher downloads. Use the existing documented URLs and normal HTTP access. Do not bypass authentication or access controls.

### 4. Artifact consumption compatibility

Inspect the existing `.github/workflows/opencode.yml` land-cover restore step. Ensure the new artifact's directory layout and contents are compatible with its exact download path and the verifier invocation.

Do not change the established `landcover_bundle_run_id` contract unless an actual incompatibility is found. If a change is necessary, update both producer and consumer consistently and add a regression check.

A later processing run must be able to pass the new producer run ID as `landcover_bundle_run_id`, download this exact artifact from that run, restore it, and pass the existing verifier before OpenCode starts.

### 5. Tests and evidence

Add or extend tests for the parts that can be tested locally without downloading the full publisher files:

- Workflow YAML parses successfully.
- Required workflow steps, artifact name, retention, compression and upload paths are present.
- The workflow does not depend on the base source bundle, OpenCode or secrets.
- The uploaded directory layout matches the consumer's restore layout.
- Missing files and checksum mismatches fail before artifact upload.
- Existing manifest/verifier unit tests remain passing.

Run the relevant test suite and report exact results. Do not claim the artifact was published merely because the workflow YAML parses or the local verifier passes.

After committing the workflow, it must be dispatched in a **separate workflow run**. GitHub Actions loads workflow definitions at run start; adding or editing a workflow during an already-running job does not add its steps to that job. The dedicated workflow run is the actual publication test.

## Acceptance criteria

1. A dedicated `landcover-source-acquisition.yml` workflow exists and is dispatchable.
2. It acquires only the pinned land-cover inputs and does not download the BGS/OSM bundle.
3. Acquisition, manifest generation and verification use the existing scripts, with any integrity defects fixed rather than worked around.
4. The manifest bundle ID is recomputed from the acquired file identities and equals the expected ID when the source bytes are unchanged.
5. The workflow validates every file and checksum before upload.
6. The uploaded artifact is named exactly `red-dust-landcover-source-bundle`, retains the required directory structure, and has 90-day retention.
7. The artifact includes the actual source bytes and provenance, not only a manifest or derived raster.
8. The workflow summary records the real producing run ID, bundle ID, file checksums, payload size and expiry.
9. Existing `landcover_bundle_run_id` consumption remains compatible and fail-closed.
10. Tests pass, and the report distinguishes implementation/tests from an actual successful artifact publication.
11. No GIS products or existing geographic data are changed by this recovery task.

## Documentation

Update `docs/LANDCOVER_SOURCE_BUNDLE.md` with the dedicated producer workflow, dispatch procedure, artifact layout, retention limitation and consumer instructions. Update README/report status only to reflect evidence actually obtained.

The GitHub artifact's 90-day retention is temporary workflow storage, not permanent archival. State this explicitly.

## Execution constraints

- No browser research, web search or MCP research is needed. Use repository evidence and the already-documented publisher endpoints.
- Do not commit raw downloaded data or generated raster/GIS products to Git.
- Do not fabricate download, checksum, licence, validation or artifact-publication evidence.
- Do not push directly if the ticket runner owns publication. Commit coherent checkpoints and let the runner publish according to its configured process.
- Preserve unrelated user changes.
