# Land-Cover Source Bundle — separate reproducible artifact (Ticket 003)

The land-cover source bundle preserves the **original downloaded ESA
WorldCover tiles byte-for-byte**, completely separate from the BGS/OSM
source bundle (`red-dust-source-bundle`, see `docs/SOURCE_BUNDLE.md`) and
from derived map products (`red-dust-geographic-map-products`). It is
published by the ordinary processing workflow
(`.github/workflows/opencode.yml`) as GitHub artifact
**`red-dust-landcover-source-bundle`**, retention **90 days**
(GitHub retention is not permanent archival storage).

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

Derived rasters are **not** in this bundle. Total payload ≈ 358 MB.

## Verification (fail closed)

```bash
python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json
```

Fails on: unsupported schema, missing required source/file, wrong byte
size, wrong SHA-256, product licence not recorded as CC BY 4.0, missing
ESA attribution, wrong reference year/version/nodata/legend, or a product
tile with no matching source file. Regression tests:
`python3 -m unittest discover -s tests -v` (land-cover suite in
`tests/test_landcover.py`).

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
(this was the case for the first acquisition run, Ticket 003).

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
