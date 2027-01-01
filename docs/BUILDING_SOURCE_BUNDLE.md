# Building Source Bundle — Google Open Buildings V3 tile 193 (Ticket 007)

The **building source bundle** preserves the **original downloaded Google
Open Buildings V3 publisher file byte-for-byte**, completely separate from
the BGS/OSM source bundle (`red-dust-source-bundle`, see
`docs/SOURCE_BUNDLE.md`) and from the ESA WorldCover land-cover bundle
(`red-dust-landcover-source-bundle`, see `docs/LANDCOVER_SOURCE_BUNDLE.md`).
It is published by the predeclared post-agent step in
`.github/workflows/opencode.yml` as GitHub artifact
**`red-dust-building-source-bundle`**, retention **90 days**,
`compression-level: 0` (GitHub retention is temporary workflow storage,
**not permanent archival storage** — re-acquire/republish before expiry
with `scripts/fetch_buildings.py`).

> The producing run ID / artifact ID / expiry for the Ticket 007 bundle are
> reported in `docs/reports/BUILDING_FOOTPRINT_INTEGRATION_REPORT.md` from
> the workflow step summary of the run that uploaded it; they are never
> hardcoded as a future input in repository files before a consuming
> workflow input exists.

## Contents

| Path in artifact | Role |
|---|---|
| `data/raw/buildings/193_buildings.csv.gz` | Publisher polygon tile, S2 level-4 cell 193 (the only tile intersecting the AOI per the publisher tile index), 1,001,652,343 B |
| `data/raw/buildings/score_thresholds_s2_level_4.csv` | Publisher per-cell confidence thresholds (cell 193 row pins the 0.755 @ 90% precision policy threshold) |
| `data/raw/buildings/tiles.geojson` | Publisher tile index ("Tile geometry and URLs") used for tile selection |
| `data/raw/buildings/google_open_buildings_documentation.html` | Publisher documentation page as retrieved (dataset description, data format, download, version history, FAQ licence statement) |
| `data/building-source-manifest.json` | Machine-readable manifest (schema 1.0.0): deterministic `bundle_id`, sizes, SHA-256, publisher MD5 (tile, from GCS object metadata), licence election, attribution, thresholds |
| `data/building_acquisition.json` | Acquisition record (URLs, HEAD headers, retrieval timestamps, download actions, local hashes) |
| `docs/BUILDING_SOURCE_BUNDLE.md`, `docs/SOURCES.md` | This document and the source catalogue |
| `scripts/verify_building_bundle.py` | The verifier, shipped for exact restoration |

Derived GeoPackage layers are **not** in this bundle. Total payload is
1,001,652,343 + 75,976 + 250,366 + 111,503 bytes across the four manifest
files.

## Licence (election recorded per feature)

Publisher FAQ (preserved documentation page): *"The data is shared under
the Creative Commons Attribution (CC BY 4.0) license and the Open Data
Commons Open Database License (ODbL) v1.0 license. As the user, you can
pick which of the two licenses you prefer."*

This project **elects CC BY 4.0** for Google-sourced rows
(`licence_elected` in the manifest; `source_licence = CC BY 4.0` on every
Google row of `buildings_external_google_v3` / `buildings_enriched`).
Attribution: *Google Open Buildings V3 dataset, Google Research (CC BY 4.0
elected; also available under ODbL v1.0)*. Enriched OSM-origin rows remain
ODbL 1.0 — licences are recorded per row and the layers remain separately
queryable by `origin`/`source_dataset`; the combined enriched layer does
not carry a single licence.

## Verification (fail closed)

```bash
python3 scripts/verify_building_bundle.py --root . --manifest data/building-source-manifest.json
```

Fails on: unsupported schema, missing required source/file, wrong byte
size, wrong SHA-256, publisher-MD5 mismatch (when recorded), product
name/version/tile mismatch, elected licence not CC BY 4.0, missing Google
attribution, wrong cell-193 threshold, tile entry mismatch, recomputed
`bundle_id` mismatch, manifest file set not exactly the four expected
files under `data/raw/buildings/`, or any **unexpected file** in that
directory. Regression tests: `python3 -m unittest discover -s tests -v`
(building suite in `tests/test_buildings.py`).

`scripts/build_building_bundle_manifest.py` regenerates the manifest from
`data/building_acquisition.json` (written by `scripts/fetch_buildings.py`);
it recomputes every hash and cross-checks the threshold row, the tile
index entry and the documentation licence evidence before writing.
`bundle_id` (`rd-buildings-1cd686dbd35f6ca5281ac87da8384361` for the
Ticket 007 acquisition) is deterministic — `rd-buildings-` + first 32 hex
chars of SHA-256 over canonical JSON `{schema_version, product, tile,
files:[{name,size_bytes,sha256}]}` (`scripts/buildings.py:
compute_bundle_id`) — not time- or run-derived, and independently
recomputed by the verifier from manifest content. The tile publisher MD5
comes from GCS JSON API object metadata (`md5Hash`, base64-decoded to hex
`05132c058e10d7e1642e4fa93ba7554c`); SHA-256 values are computed locally.

## Acquisition (first run)

```bash
python3 scripts/fetch_buildings.py            # resumable, disk-checked, hash-pinned on rerun
python3 scripts/build_building_bundle_manifest.py
python3 scripts/verify_building_bundle.py --root . --manifest data/building-source-manifest.json
```

`fetch_buildings.py` HEADs all four URLs, checks free disk against the
summed sizes + 2 GiB margin, downloads with `curl -C -`, and on rerun
accepts a pre-existing file only at the HEAD size with the manifest-pinned
SHA-256 (same-size corrupt files are re-downloaded; changed publisher
bytes fail closed).

## Restoration in later processing runs

A future consuming workflow must download artifact
`red-dust-building-source-bundle` from the producing run (recorded in the
Ticket 007 integration report / step summary), restore
`data/raw/buildings/` plus `data/building-source-manifest.json` /
`data/building_acquisition.json`, verify with the command above (fail
closed, no fallback download), then rebuild the derived layers offline:

```bash
python3 scripts/verify_building_bundle.py --root . --manifest data/building-source-manifest.json
python3 scripts/build_buildings_enriched.py   # -> canonical.gpkg layers + building_integration_info.json
python3 scripts/validate.py
python3 -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen python3 scripts/make_qgis_maps.py
```

Until a `building_bundle_run_id` consumer input exists, `run_all.sh
--bundle` verifies and uses the bundle when its manifest and restored
files are present locally, and otherwise warns and skips the enriched
layers (layouts fall back to the OSM `buildings` layer) — it never
downloads a replacement tile in bundle mode.
