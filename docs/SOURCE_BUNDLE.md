# Source Bundle — preserved pinned inputs

The **source bundle** is the reusable, verifiable copy of the two pinned
national source files plus their provenance metadata. It is published by
the dedicated *Geographic Source Acquisition* workflow
(`.github/workflows/source-acquisition.yml`, Ticket 002) as a GitHub
artifact named **`red-dust-source-bundle`** with **90-day retention**.
It is kept completely separate from derived map artifacts
(`red-dust-geographic-map-products`, produced by the processing runner).

GitHub artifact retention is **not permanent archival storage**. Before
the retention window expires, re-run the source-acquisition workflow to
publish a fresh artifact under the same identity, and point later ticket
runs at the new run ID.

## Contents

| Path in artifact | Role |
|---|---|
| `data/raw/zimbabwe_open_gis_data.zip` | Original BGS/ZGS *Zimbabwe Open GIS Data* archive, Zenodo record 17425387 v2 (6,638,135,411 bytes, publisher MD5 `6564430f3f60e86791c649362ef39c2a`) |
| `data/raw/zimbabwe-261230.osm.pbf` | Original dated Geofabrik Zimbabwe OSM snapshot (182,821,582 bytes, publisher MD5 `defa78825cf42ffc3e28c6bb6583bca5`, replication 2026-12-30T21:21:26Z, seq 3741) |
| `data/raw/zenodo_17425387_record.json` | Zenodo API record JSON as retrieved (identity cross-check) |
| `data/source-bundle-manifest.json` | Machine-readable bundle manifest (schema 1.0.0): deterministic `bundle_id`, sizes, SHA-256, publisher checksums, licences, attributions, pinned versions |
| `data/manifest.json` | Ticket 001 source manifest (URLs, versions, licences, timestamps) |
| `data/bgs_file_manifest.json` | ZIP64 central-directory inventory of the BGS archive (28 entries) |
| `docs/SOURCES.md`, `docs/SOURCE_BUNDLE.md`, `tool-versions.json` | Source catalogue, this document, recorded tool versions |

The bundle contains the **original files byte-for-byte**. It deliberately
excludes derived GeoPackages, extracted multi-gigabyte rasters, caches
and duplicate copies: the original BGS ZIP already preserves every entry;
downstream processing extracts only the specific components it needs
from the local ZIP (see `scripts/run_all.sh`).

## Verification

```bash
python3 scripts/verify_source_bundle.py --root . --manifest data/source-bundle-manifest.json
```

The verifier (stdlib only, CI- and locally-runnable) fails closed on:
unsupported manifest schema, missing required source/file, wrong byte
size, wrong SHA-256, or publisher-MD5 mismatch. Regression tests:
`python3 -m unittest discover -s tests -v`.

`scripts/build_source_bundle_manifest.py` regenerates the manifest from
the preserved files and `data/manifest.json`; it refuses to write a
manifest if any recorded size/publisher checksum does not match the
bytes on disk. The `bundle_id` is deterministic
(`rd-source-` + first 32 hex chars of SHA-256 over the canonical JSON of
the pinned source identities) — not time- or run-derived.

## Licence and attribution obligations (per component)

Record licences do not override component terms; keep components
attributable separately in every output.

- **BGS/ZGS Zenodo record (CC BY 4.0)**: British Geological Survey /
  Zimbabwe Geological Survey, *Zimbabwe Open GIS Data*, Zenodo 17425387.
- **SRTM DEM component**: NASA public domain — cite SRTMGL1.003.
- **Sentinel-2 imagery component**: free Copernicus access; products
  must carry **“Contains modified Copernicus Sentinel data 2025”**.
- **OSM data inside the BGS archive**: ODbL — “Contains OpenStreetMap
  data: openstreetmap.org/copyright”.
- **Geofabrik Zimbabwe PBF**: ODbL 1.0 — “© OpenStreetMap contributors,
  see openstreetmap.org/copyright”. Geofabrik extracts exclude OSM user
  IDs/changeset IDs.

Full register: `docs/SOURCES.md`.

## How downstream workflows restore the bundle

Ordinary processing tickets run through `.github/workflows/opencode.yml`,
which now **requires** the `source_bundle_run_id` input (a successful
source-acquisition workflow run ID). Before the agent starts, the
workflow:

1. downloads artifact `red-dust-source-bundle` from that exact run ID in
   the same repository (`actions/download-artifact@v4`, `GITHUB_TOKEN`,
   minimum permissions `contents: write` + `actions: read`);
2. restores files to `data/raw/zimbabwe_open_gis_data.zip` and
   `data/raw/zimbabwe-261230.osm.pbf` (plus `data/manifest.json`,
   `data/bgs_file_manifest.json`, `data/source-bundle-manifest.json`);
3. verifies the manifest (sizes + SHA-256 + publisher MD5) with
   `scripts/verify_source_bundle.py` — fail closed on any mismatch;
4. records the consumption (`source_bundle_run_id`, artifact name,
   `bundle_id`) in `data/source_bundle_consumption.json`, the run
   summary, and the agent prompt.

There is **no fallback re-download** of the national datasets in
processing runs: a missing/expired bundle fails the workflow, and the
remedy is a new source-acquisition run. Locally, restore the artifact
contents into the repository root and run the verifier above, then
`bash scripts/run_all.sh` extracts needed BGS entries from the local ZIP.

First bundle-producing run: once the Ticket 002 source-acquisition run
succeeds and uploads `red-dust-source-bundle`, use **its run ID** as the
required `source_bundle_run_id` input for every later processing ticket.

The ESA WorldCover land-cover tiles (Ticket 003) are deliberately **not**
part of this bundle; they have their own separate artifact
`red-dust-landcover-source-bundle` with manifest
`data/landcover-source-manifest.json` — see
`docs/LANDCOVER_SOURCE_BUNDLE.md` (restored via the optional
`landcover_bundle_run_id` workflow input).
