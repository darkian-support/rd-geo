# Land-Cover Bundle Publication Report — Ticket 004 (2027-01-01)

Outcome: a dedicated, deterministic producer workflow
(`.github/workflows/landcover-source-acquisition.yml`) now exists that
acquires only the pinned ESA WorldCover inputs, verifies them with the
existing scripts (plus an independent checksum/bundle-ID confirmation),
and uploads the actual raw bytes as `red-dust-landcover-source-bundle`
(90-day retention, compression level 0). The one integrity defect found
in audit — `fetch_landcover.py` accepting a same-size file with wrong
bytes — is fixed in the fetch path itself. **Artifact publication is
UNVERIFIED from inside this session:** GitHub loads workflow definitions
at run start, so the artifact can only be published by dispatching the
new workflow in a separate run after this commit. Nothing below claims
otherwise; local evidence and the pending dispatch are stated separately.

Why this ticket exists: the Ticket 003 producing run has no
`red-dust-landcover-source-bundle` artifact (its workflow definition was
loaded before the agent's in-run edits adding the upload steps). That run
ID must not be used as `landcover_bundle_run_id`. The base BGS/OSM bundle
was not downloaded or restored for this recovery task, and no GIS product
(AOI, OSM layers, elevation, imagery, land-cover raster, QGIS project or
exports) was changed — see the diff scope in §5.

## 1. Audit of existing scripts (before editing)

- `scripts/fetch_landcover.py` — stdlib + `curl`; HEADs each publisher URL,
  downloads resumably (`curl -L -C -`) into `data/raw/landcover/`, records
  HEAD metadata + locally computed SHA-256/MD5 in
  `data/landcover_acquisition.json`. **Defect confirmed:** idempotence was
  size-only (`present-size-matches`), so a pre-existing file with the
  expected size but wrong bytes would be accepted and hashed into a new
  acquisition record as if verified.
- `scripts/build_landcover_bundle_manifest.py` — stdlib + GDAL (`osgeo`)
  only for embedded tile-metadata checks (licence/copyright/legend/nodata/
  grid); recomputes size/SHA-256 against the acquisition record and fails
  closed on mismatch; deterministic `bundle_id`; keeps an existing
  manifest (including `created_at_utc`/`retrieved_at_utc`) untouched when
  file identities are unchanged.
- `scripts/verify_landcover_bundle.py` — stdlib only (reuses
  `verify_source_bundle.verify_bundle`; `landcover.py` imports are stdlib
  at module level). Fail-closed on missing files, size/SHA-256 mismatch,
  licence/attribution/legend/nodata/tile inconsistencies.
- Determinism: `bundle_id` recomputed from the tracked manifest identities
  (`schema_version`, product name, DOI, per-file name/size/SHA-256) equals
  the manifest value and the expected
  `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a` (recomputed, not assumed).
  Retrieval timestamps in the acquisition record/manifest are actual
  per-run observations and are preserved as such, never normalised.
- GDAL availability: this session's runner initially had **no** GDAL
  (`gdalinfo`/`osgeo` missing; the pre-existing GDAL test class also errored
  at import in that state). GDAL 3.12.2 (`apt-get install python3-gdal
  gdal-bin`, Ubuntu 26.04, Python 3.14.4) was installed locally for proof
  runs. The workflow installs the same apt packages for the runner's system
  `python3`, verifies `from osgeo import gdal`, and records
  `python3 --version`, `curl --version`, `gdalinfo --version` and the GDAL
  binding version in the log. The manifest builder uses only long-stable
  GDAL APIs (Open/GetMetadata/GetRasterBand/GetNoDataValue/GetGeoTransform);
  an older runner-image GDAL (e.g. 3.8.x) was not separately exercised here
  — its version will be recorded by the dispatch run itself.

## 2. Fix: fetch integrity (`scripts/fetch_landcover.py`)

No logic was duplicated into the workflow. The fetch script now:

- loads pinned SHA-256 values from the tracked
  `data/landcover-source-manifest.json` (`load_pinned_hashes()`; a present
  but unparsable manifest fails closed);
- accepts a pre-existing file only when size **and**, when a pin exists,
  SHA-256 match (`existing_file_verified()`; action `present-verified`);
- deletes a full-size file rejected by the pin before re-downloading
  (`curl -C -` would treat it as complete; action `redownloaded-corrupt`)
  and still resumes genuinely partial files;
- fails closed if freshly downloaded bytes differ from the pin instead of
  silently re-pinning changed publisher bytes;
- records `pinned_sha256`/`pinned_sha256_verified` per file. The legacy
  size-only path remains only when no manifest exists at all (first-ever
  acquisition); the dedicated workflow always checks out the tracked
  manifest, so pins always apply there.

## 3. Dedicated workflow (`.github/workflows/landcover-source-acquisition.yml`)

Independently dispatchable (`workflow_dispatch`, no inputs), `contents:
read` only, no agent/LLM step, no secrets, no Earth Engine/Google
credentials, no base-bundle download, no `run_all.sh`, no GIS rebuild.
Steps, in order: checkout (`persist-credentials: false`) → capacity check
(`df`/`free`, fails if < 2 GiB free; payload is 357,852,424 bytes) → apt
install of only `curl`/`ca-certificates`/`python3`/`python3-gdal`/`gdal-bin`
with versions recorded → `python3 scripts/fetch_landcover.py` →
`python3 scripts/build_landcover_bundle_manifest.py` →
`python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json`
→ independent confirmation (every manifest file exists with exact size and
SHA-256, required set is exactly the four source files, `bundle_id`
recomputed from actual file identities) → upload
`actions/upload-artifact@v4` as **`red-dust-landcover-source-bundle`** with
explicit paths (the four raw files, `data/landcover_acquisition.json`,
`data/landcover-source-manifest.json`, `docs/LANDCOVER_SOURCE_BUNDLE.md`,
`docs/SOURCES.md`, `scripts/verify_landcover_bundle.py`),
`if-no-files-found: error`, `retention-days: 90`, `compression-level: 0`
→ step summary (artifact name, producer workflow, recomputed `bundle_id`,
**producing run ID**, per-file sizes/SHA-256, total payload bytes/MiB,
licence/attribution, expiry = run date + 90 days).

Consumer compatibility: `.github/workflows/opencode.yml` downloads this
artifact to `data/landcover-bundle-download/` and copies
`data/raw/landcover/.`, `data/landcover-source-manifest.json` and
`data/landcover_acquisition.json`, then runs the same verifier invocation.
The producer's explicit upload paths preserve exactly that relative layout;
no change to the `landcover_bundle_run_id` contract was needed.

## 4. Local evidence (this session; not a publication claim)

Environment: 145 GB disk, 73 GB free before downloads; GDAL 3.12.2,
Python 3.14.4, PyYAML 6.0.3.

- **Fetch (real publisher bytes):** all four files downloaded from the
  documented S3 URLs in ~22 s; sizes and full SHA-256 values match the
  tracked manifest pins (S18E030 `904b6e51…f4bb`, S21E030 `90e57700…c9f5c9`,
  PUM `4301a3d9…9107`, grid `eeb5074b…f5b`). Action: `downloaded` ×4.
- **Manifest builder:** `landcover bundle unchanged:
  bundle_id=rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a (manifest kept)`
  — recomputed ID equals the expected ID; embedded tile metadata checks
  passed under GDAL 3.12.2.
- **Verifier:** `verify_landcover_bundle.py` → OK, 4 files, same bundle ID.
- **Corrupt-file proof:** one byte flipped in `esa_worldcover_grid.geojson`
  (same size, 543,674 B); rerunning fetch reported the intact files
  `present-verified` and the corrupted file `redownloaded-corrupt`,
  restoring the pinned hash. The tracked
  `data/landcover_acquisition.json` was then restored to its Ticket 003
  contents (the regenerated record from this proof run is not committed;
  the dedicated dispatch run generates its own).
- **Workflow steps executed from the parsed YAML:** the independent
  confirmation and step-summary scripts were extracted from the loaded
  YAML and executed locally — confirmation OK with recomputed bundle ID;
  summary rendered with all required fields (run ID shown as the literal
  placeholder `local-proof-only`, explicitly not a GitHub run ID).
- **Artifact-layout simulation:** the nine upload files were staged into a
  clean temporary root preserving the artifact layout; the verifier with
  `--root <staged>` passed (same bundle ID, 4 files), proving the extracted
  layout matches the consumer restore expectations.
- **Tests:** `python3 -m unittest discover -s tests -v` → **53 ran, OK
  (skipped=1)** — the skip is the PyQGIS project test (PyQGIS absent in this
  session). The 16 new tests in `tests/test_landcover_workflow.py` cover:
  YAML parsing/dispatchability, required step sequence with verification
  before upload, dependency/version recording, upload name/retention/
  compression/`if-no-files-found`/paths, summary contents (run ID, bundle
  ID, +90-day expiry, licence/attribution, payload), absence of base-bundle/
  OpenCode/secret/`run_all.sh` dependencies, upload-layout vs consumer
  restore compatibility, same-size-corrupt fetch rejection, tracked-manifest
  pins, and synthetic missing-file/checksum-mismatch verifier failures.
  Pre-existing suites (source bundle, land-cover raster/logic, GeoPackage
  CRS) remain passing.

## 5. Acceptance status

| # | Criterion | Status |
|---|---|---|
| 1 | Dedicated workflow exists and is dispatchable | **VERIFIED** (YAML parses; `workflow_dispatch`; steps structurally tested) |
| 2 | Acquires only pinned land-cover inputs; no BGS/OSM bundle | **VERIFIED** (workflow inspection + tests; local fetch used only the four publisher URLs) |
| 3 | Existing scripts used; integrity defect fixed in fetch path | **VERIFIED** (§2, §4 corrupt-file proof) |
| 4 | Bundle ID recomputed from acquired identities equals expected | **VERIFIED** locally (`rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a`, builder + independent confirmation + summary all recompute it) |
| 5 | Every file/checksum validated before upload | **VERIFIED** in workflow order (verifier + independent confirmation precede upload; both fail closed) |
| 6 | Artifact name/layout/90-day retention correct | **VERIFIED** in workflow definition + layout simulation; actual uploaded artifact **UNVERIFIED** until dispatch |
| 7 | Artifact includes actual source bytes + provenance | **UNVERIFIED until dispatch** (upload paths are the real raw files, proven locally present and valid; no upload has occurred yet) |
| 8 | Summary records run ID, bundle ID, checksums, payload, expiry | **VERIFIED** locally via executing the summary step; real run ID/expiry exist only in the dispatch run |
| 9 | `landcover_bundle_run_id` consumption compatible + fail-closed | **VERIFIED** (no contract change; layout + verifier invocation match; consumer unchanged) |
| 10 | Tests pass; report distinguishes tests from publication | **VERIFIED** (§4; this report) |
| 11 | No GIS products/existing geographic data changed | **VERIFIED** (diff limited to fetch script, new workflow, new tests, docs/README; raw downloads gitignored and uncommitted) |

**Remaining work (publication):** after this commit is published, dispatch
`landcover-source-acquisition.yml` in a separate run
(`gh workflow run landcover-source-acquisition.yml --ref <branch>`), then
confirm from that run's summary/artifact (`red-dust-landcover-source-bundle`,
9 files, payload 357,852,424 bytes) and use **that run's ID** as
`landcover_bundle_run_id` for later processing tickets. The GitHub artifact
expires 90 days after the producing run — re-dispatch before expiry to
republish the identical bundle; GitHub artifact storage is not permanent
archival. **Blocked:** none. **Unverified:** the artifact upload itself and
older-runner GDAL versions (recorded at dispatch time).
