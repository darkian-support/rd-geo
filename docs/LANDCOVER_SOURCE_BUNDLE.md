# Land-Cover Source Bundle — separate reproducible artifact (Ticket 003)

The land-cover source bundle preserves the **original downloaded ESA
WorldCover tiles byte-for-byte**, completely separate from the BGS/OSM
source bundle (`red-dust-source-bundle`, see `docs/SOURCE_BUNDLE.md`) and
from derived map products (`red-dust-geographic-map-products`). It is
published by the dedicated workflow
`.github/workflows/landcover-source-acquisition.yml` (Ticket 004) as
GitHub artifact **`red-dust-landcover-source-bundle`**, retention
**90 days** (GitHub retention is temporary workflow storage, **not
permanent archival storage** — re-dispatch the producer workflow before
expiry to republish the same bundle). The ordinary processing workflow
(`.github/workflows/opencode.yml`) is the *consumer* of this artifact
(see Restoration below); its post-agent upload step can also publish the
same artifact after a successful acquisition run, but the dedicated
workflow is the deterministic recovery producer.

> **Ticket 003 correction (Ticket 004 evidence):** the Ticket 003
> producing run has **no** `red-dust-landcover-source-bundle` artifact —
> GitHub loaded that run's workflow definition before the agent's in-run
> edits adding the upload steps, so they never executed. Do not use the
> Ticket 003 run ID as a `landcover_bundle_run_id`. Publication requires
> a separate dispatch of the dedicated workflow (below) after this file
> is committed; a parsed workflow YAML or a local verifier pass is not
> evidence that the artifact exists.

## Contents

| Path in artifact | Role |
|---|---|
| `data/raw/landcover/ESA_WorldCover_10m_2021_v200_S18E030_Map.tif` | Publisher tile (30–33°E, −18…−15°), 167,873,915 B |
| `data/raw/landcover/ESA_WorldCover_10m_2021_v200_S21E030_Map.tif` | Publisher tile (30–33°E, −21…−18°), 185,331,883 B |
| `data/raw/landcover/WorldCover_PUM_V2.0.pdf` | Publisher Product User Manual V2.0 (legend §Table 3, licence §5.1) |
| `data/raw/landcover/esa_worldcover_grid.geojson` | Publisher 3×3° tile grid used for AOI tile selection |
| `data/landcover-source-manifest.json` | Machine-readable manifest (schema 1.0.0): deterministic `bundle_id`, sizes, SHA-256, HTTP metadata, licence, attribution, legend, tiles |
| `data/landcover_acquisition.json` | Acquisition record (URLs, HEAD headers, retrieval timestamps, local hashes) |
| `docs/LANDCOVER_SOURCE_BUNDLE.md`, `docs/SOURCES.md` | This document and the source catalogue |
| `scripts/verify_landcover_bundle.py` | The verifier, shipped for exact restoration |

Derived rasters are **not** in this bundle. Total payload 357,852,424
bytes (341.27 MiB) across the four manifest files.

## Producer workflow — dedicated dispatch (Ticket 004)

`.github/workflows/landcover-source-acquisition.yml` is independently
dispatchable (`workflow_dispatch`, no inputs, no secrets, no LLM/agent
step) and acquires **only** these pinned land-cover inputs:

```bash
gh workflow run landcover-source-acquisition.yml --ref <branch>
# or: GitHub Actions tab -> "Land-Cover Source Acquisition" -> Run workflow
```

GitHub loads workflow definitions at run start, so the dispatch must be
a **separate run started after** the workflow file is committed to the
selected ref. Each run:

1. checks out the repository (`contents: read` only);
2. inspects disk/memory and fails before downloading if < 2 GiB is free;
3. installs only `curl`/`ca-certificates`/`python3`/`python3-gdal`/
   `gdal-bin` via apt and records the runtime tool versions
   (`python3 --version`, `gdalinfo --version`, GDAL Python binding
   version) in the log — versions are recorded, not pinned to an apt
   snapshot, so the job adapts to the runner image;
4. runs `python3 scripts/fetch_landcover.py`, then
   `python3 scripts/build_landcover_bundle_manifest.py`, then
   `python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json`;
5. **independently** re-checks every manifest file (exists, exact byte
   size, SHA-256, required set is exactly the four files above) and
   recomputes the deterministic `bundle_id` from the actual file
   identities, failing before upload on any mismatch;
6. uploads the actual raw bytes plus provenance (the nine paths in the
   Contents table, preserving the `data/raw/landcover/…`, `data/…`,
   `docs/…`, `scripts/…` layout) with `actions/upload-artifact@v4`,
   `if-no-files-found: error`, `compression-level: 0`, 90-day retention;
7. writes a step summary with the artifact name, recomputed `bundle_id`,
   **producing run ID** (`github.run_id` — pass this value later as
   `landcover_bundle_run_id`), per-file sizes/SHA-256, total payload,
   licence/attribution, and the expiry date (run date + 90 days).

The workflow never downloads the BGS/OSM source bundle, never runs
`scripts/run_all.sh`, and rebuilds no GeoPackage, raster or QGIS product.
`scripts/fetch_landcover.py` verifies pre-existing files against the
SHA-256 pins in the tracked manifest (a same-size file with wrong bytes
is deleted and re-downloaded; changed publisher bytes fail closed), so
the recomputed `bundle_id` equals
`rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a` whenever the source bytes
are unchanged. Retrieval timestamps in the generated
`data/landcover_acquisition.json` are actual per-run observations, not
deterministic values.

## Verification (fail closed)

```bash
python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json
```

Fails on: unsupported schema, missing required source/file, wrong byte
size, wrong SHA-256, product licence not recorded as CC BY 4.0, missing
ESA attribution, wrong reference year/version/nodata/legend, or a product
tile with no matching source file. Regression tests:
`python3 -m unittest discover -s tests -v` (land-cover suite in
`tests/test_landcover.py`; producer-workflow structure/layout and fetch
integrity suite in `tests/test_landcover_workflow.py`).

The manifest is built by `scripts/build_landcover_bundle_manifest.py`
from `data/landcover_acquisition.json` (written by
`scripts/fetch_landcover.py`); it recomputes every hash and cross-checks
each tile's embedded publisher metadata (licence, copyright attribution,
legend, NoData, grid) before writing. `bundle_id`
`rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a` is deterministic
(`rd-landcover-` + first 32 hex chars of SHA-256 over the canonical JSON
of product/DOI/file identities) — not time- or run-derived. No publisher
checksum is published for the individual S3 tiles (only for Zenodo
macrotiles); S3 ETags are multipart and are recorded as HTTP metadata,
not as checksums. SHA-256 values are computed locally.

## Restoration in later processing runs

Pass the producing run's ID as the optional workflow input
**`landcover_bundle_run_id`** (do not hardcode a run ID in repository
files; the producing run ID is reported in the workflow step summary).
When supplied, the workflow before the agent starts:

1. validates the input is numeric;
2. downloads artifact `red-dust-landcover-source-bundle` from that exact
   run ID in the same repository (`actions/download-artifact@v4`,
   `GITHUB_TOKEN`, permissions `contents: write` + `actions: read`);
3. restores files to `data/raw/landcover/` and the manifest/acquisition
   record to `data/`; and
4. verifies the bundle with `scripts/verify_landcover_bundle.py` —
   **fail closed** on any missing/expired/invalid item. There is no
   fallback download of another version. Consumption (run ID, artifact
   name, `bundle_id`) is recorded in `data/landcover_bundle_consumption.json`
   and the step summary.

When the input is omitted, no land-cover artifact download is attempted
(this was the case for the first acquisition run, Ticket 003). To
(re)publish the artifact itself, dispatch the dedicated producer
workflow above and use **its** run ID from the step summary — never a
run ID from a workflow whose definition predated the upload steps.

Process a restored bundle without re-downloading:

```bash
python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json
python3 scripts/build_landcover.py     # -> data/derived/landcover_esa_worldcover_2021_v200_aoi.tif
python3 scripts/validate.py
python3 -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen python3 scripts/make_qgis_maps.py
```

## Licence and attribution

ESA WorldCover 10 m 2021 v200 is **CC BY 4.0** (PUM V2.0 §5.1; Zenodo
record 7254221 licence `cc-by-4.0`; tiles embed
`license=CC-BY 4.0 - https://creativecommons.org/licenses/by/4.0/`).

Required attribution on maps/products:

> © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium

Citation: Zanaga, D., et al., 2022. ESA WorldCover 10 m 2021 v200.
doi:10.5281/zenodo.7254221.
