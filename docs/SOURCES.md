# Geographic Source Catalogue

This file is the source-of-truth register for geographic inputs. A source is not approved for processing or redistribution until its exact version, coverage, licence and attribution are verified.

## Source 001 — Zimbabwe Open GIS Data (BGS/ZGS via Zenodo) — APPROVED_WITH_COMPONENT_TERMS

Verified from the live Zenodo API on 2026-12-31 (`https://zenodo.org/api/records/17425387`, saved to `data/raw/zenodo_17425387_record.json`):

- Publisher: British Geological Survey (BGS) with Zimbabwe Geological Survey (ZGS); FCDO Growth Gateway support.
- Record: Zenodo 17425387, DOI 10.5281/zenodo.17425387, published 2025-10-23, version index 2 (`is_last: true`), record licence CC BY 4.0.
- Single archive file: `zimbabwe_open_gis_data.zip`, 6,638,135,411 bytes, MD5 `6564430f3f60e86791c649362ef39c2a` (publisher checksum from API).
- ZIP64 central directory (fetched by HTTP Range; full inventory in `data/bgs_file_manifest.json`): 28 entries, 12,387,231,670 bytes uncompressed. Key entries:
  - `Digital Elevation Model/Zimbabwe_SRTM.tif` — 4,516,017,812 B, CRC32 `600a8d7b` (locally verified after range extraction).
  - `Satellite Imagery/Harare_10m_Bands_2_3_4_8.tif` (+ `.ovr`, `.aux.xml`) — 241,458,546 B, CRC32 `02586241` (verified).
  - `Satellite Imagery/Zimbabwe_50m_Bands_2_3_4_5_6_7_8a_11_12.img` — 4,949,901,900 B (national 50 m gap-fill; see acquisition report).
  - `OpenStreetMap/Zimbabwe_OSM.gpkg` — 1,383,395,328 B, CRC32 `1fb63cbc` (verified); Geofabrik OSM downloaded October 2025 per archive README.
  - `zimababwe_open_data.qgz`, `.qlr` styles, `README.md` files.
- Component terms (archive `README.md`, governing over the collection licence):
  - SRTM DEM: NASA public domain ("can be used without restriction", cite SRTMGL1.003).
  - Sentinel-2 imagery (acquired 2025-08-21 to 2025-08-30, orbits R078/R035/R135 in UTM 35S + R135/R092 in UTM 36S per `Satellite Imagery/README.txt`): free Copernicus access; products must carry **"Contains modified Copernicus Sentinel data 2025"**.
  - OSM vectors/tiles: ODbL attribution applies ("Contains OpenStreetMap data: openstreetmap.org/copyright").
- Harare 10 m raster facts (GDAL + `.aux.xml`): EPSG:32735, 6440×4919 px @10 m, bands B2/B3/B4/B8 (UInt16 DN), extent lon 30.739–31.356, lat −18.077…−17.621. It does **not** cover the full project AOI (Norton, Goromonzi/Arcturus east, Domboshava north lie outside); AOI sample coverage of the derived mosaic is 77.1 % (see validation report). The national 50 m image is used only as coarse fringe context where licence terms above are met.
- SRTM facts: EPSG:32735 mosaic, 58345×38697 px, ~1 arc-second (~30 m); Harare-area elevations 1149–1650 m.
- Acquisition method: disk checked first (86 GB free); selected entries range-extracted with per-entry CRC32 verification (`scripts/bgs_range_extract.py`) to avoid depending on the full 6.6 GB download. Full-archive download state and locally computed MD5 are recorded in `data/manifest.json`.
- Status: `APPROVED_WITH_COMPONENT_TERMS` — components kept attributable separately in every output; not merged into a single redistributable product that strips component obligations.

## Source 002 — Geofabrik Zimbabwe OSM extract — APPROVED (canonical vector source)

- Publisher: Geofabrik. Page: https://download.geofabrik.de/africa/zimbabwe.html
- Mutable URL `https://download.geofabrik.de/africa/zimbabwe-latest.osm.pbf` redirects (301 → 307) to dated snapshot `zimbabwe-261230.osm.pbf`. The **dated** file is the pinned input:
  - Size 182,821,582 bytes; HTTP Last-Modified 2026-12-30T23:53:50Z.
  - PBF header: `osmosis_replication_timestamp=2026-12-30T21:21:26Z`, sequence 3741, generator osmium/1.16.0.
  - Publisher MD5 sidecar (`zimbabwe-latest.osm.pbf.md5`): `defa78825cf42ffc3e28c6bb6583bca5`; local MD5 matches exactly (verified 2026-12-31).
- Licence: ODbL 1.0 (OpenStreetMap contributors); attribution "© OpenStreetMap contributors" carried on all derived layers/maps. Geofabrik extracts exclude OSM user IDs/changeset IDs.
- Status: `APPROVED`. This snapshot (2026-12-30) is the canonical vector source. The BGS-bundled OSM GeoPackage (Oct 2025) was compared in AOI bbox (`data/derived/bgs_osm_comparison.json`): buildings 421,497 (BGS, bbox) vs 428,120 (canonical, AOI polygon), roads 42,296 vs 40,858, railways 404 vs 386, waterways 796 vs 868. The newer pinned snapshot was chosen; BGS layers were not merged into canonical outputs.

## Source bundle (Ticket 002, 2026-12-31) — preserved and verified

Both pinned files were reacquired byte-for-byte and re-verified before preservation (see `docs/SOURCE_BUNDLE.md` and `docs/reports/SOURCE_BUNDLE_REPORT.md`):

- `data/raw/zimbabwe_open_gis_data.zip`: 6,638,135,411 B; live Zenodo API record 17425387 still v2 (`is_last: true`), publisher MD5 `6564430f3f60e86791c649362ef39c2a` == local MD5; SHA-256 `3e1c154124c540eb6250c66cace2db9b393bc03fdc0c4b4e3711a005a2ba6dc4`. ZIP entry names (28) match `data/bgs_file_manifest.json` exactly; total uncompressed 12,387,231,670 B.
- `data/raw/zimbabwe-261230.osm.pbf`: dated URL HEAD Content-Length 182,821,582 B, Last-Modified `Wed, 30 Dec 2026 23:53:50 GMT`; dated MD5 sidecar (`.../zimbabwe-261230.osm.pbf.md5`) `defa78825cf42ffc3e28c6bb6583bca5` == local MD5; SHA-256 `2f08e41e90b87ad5607e21095302770e1f1e7f44ef618a14f24b040a3fadb6f5`; osmium header seq 3741 / 2026-12-30T21:21:26Z. (`data/manifest.json` http_last_modified corrected from a redirect-chain header to this dated-HEAD value.)
- Bundle manifest `data/source-bundle-manifest.json` (schema 1.0.0), deterministic `bundle_id` `rd-source-16b6e7d235af4ac68ad0ad6eb1131d41`; published as GitHub artifact `red-dust-source-bundle` (90-day retention, not permanent archival) by `.github/workflows/source-acquisition.yml`. Processing runs consume it via the required `source_bundle_run_id` input — see `docs/SOURCE_BUNDLE.md`.

## Source 003 — Zimbabwe Geoportal — UNVERIFIED (no data obtained)

- Portal: https://www.zimgeoportal.org.zw/
- Headless probes on 2026-12-31 returned a Cloudflare "Just a moment…" JS challenge (size 4902) and, on repeat probe via `scripts/fetch_sources.py`, HTTP 403. No catalogue, dataset page or licence could be read without a browser/interactive flow, and no endpoints were guessed and no access control bypassed.
- Consequence: no authoritative Zimbabwean administrative-boundary dataset was obtained from this source. The project AOI therefore uses OSM administrative boundaries + settlement/corridor rules and is explicitly labelled a **project AOI**, not an official boundary (see `docs/GEOGRAPHIC_SCOPE.md`). Status remains `UNVERIFIED` until a dataset page and licence can be inspected.

## Not acquired (documented decisions)

- Standalone raster land-cover product: no licence-verified source in the candidate set; OSM `landuse`/`natural` polygons are delivered as the land-use/natural layer instead. Not fabricated.
- BGS `Zimbabwe_OSM_tiles.mbtiles` and example QGIS project: inventoried, not used as canonical inputs (vector source of truth is the pinned Geofabrik snapshot above).

## Approval states

- `APPROVED` — licence, provenance, coverage and technical suitability verified (Source 002).
- `APPROVED_WITH_COMPONENT_TERMS` — verified record, but component licences apply separately (Source 001).
- `UNVERIFIED` — information could not be established (Source 003).

Every acquired file's provenance (URL, version, timestamps, size, checksum, licence, attribution) is machine-readable in `data/manifest.json` with the full BGS entry inventory in `data/bgs_file_manifest.json`.
