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

## Source 004 — ESA WorldCover 10 m 2021 v200 — APPROVED (canonical land-cover source, Ticket 003)

Verified 2026-12-31 from primary publisher sources (bucket PUM PDF, Zenodo record API, embedded tile metadata, Planetary Computer STAC cross-check):

- Publisher: European Space Agency (ESA WorldCover consortium). Product: ESA WorldCover 10 m 2021 v200, reference period 2021-01-01…2021-12-31 (Sentinel-1/2 observations for 2021), DOI 10.5281/zenodo.7254221 (Zenodo record 7254221, published 2022-10-28). Supersedes the 2020 v100 product.
- Acquired tiles (publisher S3 bucket `esa-worldcover`, unauthenticated, resumable download; preserved unchanged in gitignored `data/raw/landcover/`):
  - `ESA_WorldCover_10m_2021_v200_S18E030_Map.tif` — 167,873,915 B, SHA-256 `904b6e51…f4bb` (local), HTTP Last-Modified 2022-10-26.
  - `ESA_WorldCover_10m_2021_v200_S21E030_Map.tif` — 185,331,883 B, SHA-256 `90e57700…f5c9`, HTTP Last-Modified 2022-10-26.
  - Plus `WorldCover_PUM_V2.0.pdf` and `esa_worldcover_grid.geojson` as provenance metadata. No publisher checksum is published per S3 tile (only Zenodo macrotiles); S3 ETags are multipart HTTP metadata, not checksums. Full record: `data/landcover_acquisition.json`, `data/landcover-source-manifest.json` (bundle `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a`).
- Native facts (PUM V2.0 + embedded tile metadata, cross-checked by `scripts/build_landcover_bundle_manifest.py`): EPSG:4326 COG, 3×3° `ll_tile` cells of 36000×36000 px, grid 1/12000° (~10 m; ≈9.3×8.8 m at AOI latitude), uint8 palette, NoData 0, 11 classes (10 tree cover, 20 shrubland, 30 grassland, 40 cropland, 50 built-up, 60 bare/sparse vegetation, 70 snow and ice, 80 permanent water bodies, 90 herbaceous wetland, 95 mangroves, 100 moss and lichen).
- AOI coverage: tiles S18E030 + S21E030 selected from the publisher grid against AOI v1 bounds; canonical raster footprint and valid-data coverage both 1.0000.
- Licence: **CC BY 4.0** (PUM V2.0 §5.1; Zenodo `cc-by-4.0`; embedded `license=CC-BY 4.0`). Attribution required on maps/products: “© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium”. Citation: Zanaga et al. 2022, doi:10.5281/zenodo.7254221.
- Limitations: reference year 2021 (predates 2025 imagery / 2026 OSM); global classification confusions per PUM §4. Areas derived from pixel counts are estimates, not ground truth.
- Status: `APPROVED`. Separate bundle lifecycle: `docs/LANDCOVER_SOURCE_BUNDLE.md`; evidence: `docs/reports/LANDCOVER_REPORT.md`.

## Source 005 — Google Open Buildings V3, tile 193 — APPROVED (CC BY 4.0 elected, Ticket 007)

Verified 2027-01-01 from primary publisher sources (documentation page preserved in the bundle, GCS JSON API object metadata, publisher tile index and score-threshold table):

- Publisher: Google Research (Open Buildings). Product: Google Open Buildings **V3** polygons; version history on the publisher page: v1 inference April 2021, v2 August 2022, **v3 inference carried out during May 2023** on 58M km² including Africa. The FAQ country list explicitly includes `ZWE Zimbabwe` (coverage is nevertheless measured, below, not assumed from the list).
- Acquired tile (publisher GCS bucket `open-buildings-data`, unauthenticated HTTPS; preserved unchanged in gitignored `data/raw/buildings/`):
  - `193_buildings.csv.gz` (S2 level-4 cell 193, the **only** tile intersecting the AOI per the publisher `tiles.geojson` index) — 1,001,652,343 B, publisher MD5 `05132c058e10d7e1642e4fa93ba7554c` (GCS JSON API `md5Hash`, base64-decoded; local MD5 matches), local SHA-256 `8ad1dd5aaf84c31e2b556a7f89165fdd9fff0bdc54b8a11cc2004d6ea22e059c`, HTTP Last-Modified 2023-06-23.
  - Plus `score_thresholds_s2_level_4.csv` (75,976 B), `tiles.geojson` (250,366 B) and the documentation page HTML as provenance metadata. Bundle manifest `data/building-source-manifest.json`, bundle `rd-buildings-1cd686dbd35f6ca5281ac87da8384361` (separate artifact `red-dust-building-source-bundle`; see `docs/BUILDING_SOURCE_BUNDLE.md`).
- Format: gzipped CSV per S2 level-4 cell, one row per building — `latitude`, `longitude` (polygon centroid), `area_in_meters`, `confidence` [0.65, 1.0], `geometry` (WKT POLYGON/MULTIPOLYGON, EPSG:4326), `full_plus_code`. Tile 193 contains 10,699,257 rows in total.
- Publisher quality table (cell 193 row of the thresholds file): confidence ≥0.657 / 0.697 / **0.755** estimated for 80% / 85% / **90% precision** (6,486,396 of 10,699,257 tile buildings at the 90% threshold; `num_samples` 27,953). The enriched layer keeps AOI footprints at/above the cell 0.755 threshold; below-threshold rows are retained in `building_exclusions` with counts, never silently discarded.
- Measured AOI coverage (2027-01-01, pipeline in `scripts/build_buildings_enriched.py`): 1,317,912 valid footprints intersect the AOI (all confidences); **908,761** meet the 0.755 policy; within 3 km of the Goromonzi anchor 10,629 raw / 6,669 policy-meeting centroid counts (Arcturus 1,915 / 1,235), versus **0** in the pinned OSM layer. Full subregion table in `docs/reports/BUILDING_FOOTPRINT_INTEGRATION_REPORT.md`.
- Licence: publisher FAQ offers the dataset **under CC BY 4.0 or ODbL v1.0, user's choice**. This project **elects CC BY 4.0** for Google-sourced rows (`source_licence` per row; attribution “Google Open Buildings V3 dataset, Google Research (CC BY 4.0 elected; also available under ODbL v1.0)”). Commercial use/redistribution is permitted under CC BY 4.0 with attribution. The pre-existing OSM rows in the enriched layer remain ODbL — the two licence portions are kept separately queryable (`origin`/`source_dataset`), and downstream game redistribution obligations for the ODbL portion remain an open legal question (see integration report).
- Limitations: model-derived roofprints from May-2023 inference imagery (per-feature imagery dates not provided); publisher FAQ errors include imagery-completeness gaps, contiguous-building delineation, small-building and natural-material rural misses, and high-rise offset. Thresholds are publisher estimates, not Harare ground truth.
- Status: `APPROVED` (CC BY 4.0 elected) as the single accepted external building source for Ticket 007.

## Evaluated building-footprint candidates not used (Ticket 007)

- **Microsoft Global ML Building Footprints (legacy Zimbabwe)** — Planetary Computer STAC collection `ms-globalbuildingfootprints`, item `legacy-zimbabwe` (`bfp:source` github.com/microsoft/GlobalMLBuildingFootprints, `source_release legacy-2026-02-03`, 6,524,553 rows nationwide; `*.original` GeoParquet 477,530,787 B, local SHA-256 `d106dafae22b0f6d0851bc289566c6b80a9316a6bc0d69bd61cdce4fc00dfe93`). Measured AOI-intersecting footprints: **775,621** (3 km centroid counts: Goromonzi 7,003, Arcturus 1,127) — fewer than Google. Rejected for this integration: (1) in the legacy Zimbabwe file **ModelConfidence and MeanHeightMeters are NULL for every AOI row** (count = 0 of 775,621), so no confidence policy can be applied; (2) **licence discrepancy unresolved in this run** — the publisher GitHub README (accessed 2027-01-01) states CDLA Permissive 2.0, while the Planetary Computer STAC collection record states `ODbL-1.0` (and Overture's attribution page likewise says Microsoft ML buildings are under the Open Database License); no licence was inferred. Publisher README evaluation (Africa region): precision 94.4%, recall 70.9%, mean IoU 64.5%; legacy imagery vintage 2014–2021 per its FAQ. Status: `EVALUATED_NOT_USED`.
- **Overture Maps Buildings theme, release 2026-12-16.0** — STAC catalog `https://stac.overturemaps.org/catalog.json` (`latest: 2026-12-16.0` at acquisition; building collection `license: ODbL-1.0`; schema 2.1.0; 512 GeoParquet partitions of ~520 MB). Publisher docs (guides/buildings + attribution page): OSM is the primary/conflation-priority source, ML roofprints (Microsoft, Google) fill gaps (IoU > 0.5 matching, >10 m² ML area filter), and the **theme is published under ODbL** with per-source attribution lines (OSM ODbL; Microsoft under ODbL; Google CC BY 4.0; Esri CC BY 4.0). Measured via the publisher Python client with an AOI-buffered bbox (1,221,094 rows; local SHA-256 of the derived GeoJSONSeq extract `8006fa06e2492d4e4bfbc623a86480f8ad660de05e218d182b0bd4b5fdff334b`): **1,060,177 AOI-intersecting buildings** — OSM-sourced 428,100, Google-sourced 554,940, Microsoft-sourced 77,137 (3 km centroid: Goromonzi 9,099, Arcturus 1,756). Rejected as primary: it is a conflated product whose OSM geometry comes from a different OSM ingest than the pinned snapshot, its external-only portion (632,077) is smaller than the direct Google policy-meeting set, a row-selective extract is a derived file (preserving publisher partitions unchanged would bundle ~520 MB partitions spanning far beyond the AOI), and theme-level ODbL would subject Google/Microsoft-sourced polygons to share-alike outside their direct-source terms. Status: `EVALUATED_NOT_USED`.

## Evaluated and rejected as canonical land cover (Ticket 003 audit)

- **Google/WRI Dynamic World V1** — 10 m per-scene land cover (2015–present), CC BY 4.0 per the Earth Engine Data Catalog page (fetched directly). Rejected for this run: canonical access is the authenticated Google Earth Engine asset (`GOOGLE/DYNAMICWORLD_V1`); no unauthenticated headless route was found (Planetary Computer STAC probed: no `dynamic-world` collection, 404; Earth Search: 404), and interactive authentication is prohibited. A per-scene time series would also need a compositing/reference-date decision. Status: licence verified, **access UNVERIFIED headlessly — not used**.
- **Copernicus Global Land Cover (CGLS)** — CLMS Global/Dynamic Land Cover family exists (site probed directly). Rejected: the CGLS catalogue host (`catalogue.cgls.copernicus.eu`) did not resolve from the runner, the Copernicus Data Space STAC collection list contains no land-cover collection, and no unauthenticated tile endpoint could be verified; nominal LC100-class resolution is coarser than WorldCover in any case. Product licence/legend therefore **UNVERIFIED** in this run — not used.
- **Zimbabwe Geoportal land cover** — re-probed 2026-12-31: HTTP 403 Cloudflare challenge (as in Tickets 001/002). No dataset page or licence readable headlessly. **UNVERIFIED — not used.**

## Not acquired (documented decisions)

- Raster land-cover product from Dynamic World / Copernicus CGLS / Zimbabwe Geoportal: rejected/unverified above; ESA WorldCover (Source 004) is the canonical raster instead. OSM `landuse`/`natural` polygons remain a separate vector layer and are not merged with the raster.
- BGS `Zimbabwe_OSM_tiles.mbtiles` and example QGIS project: inventoried, not used as canonical inputs (vector source of truth is the pinned Geofabrik snapshot above).

## Approval states

- `APPROVED` — licence, provenance, coverage and technical suitability verified (Sources 002, 004, 005).
- `APPROVED_WITH_COMPONENT_TERMS` — verified record, but component licences apply separately (Source 001).
- `UNVERIFIED` — information could not be established (Source 003; Dynamic World access and Copernicus CGLS access in Ticket 003).
- `EVALUATED_NOT_USED` — measured (Microsoft Global ML legacy Zimbabwe; Overture Buildings 2026-12-16.0, Ticket 007) but not acquired into a bundle or integrated; a recorded licence discrepancy (Microsoft CDLA Permissive 2.0 vs ODbL) remains unresolved and no licence was inferred.

Every acquired file's provenance (URL, version, timestamps, size, checksum, licence, attribution) is machine-readable in `data/manifest.json` with the full BGS entry inventory in `data/bgs_file_manifest.json`; land-cover provenance is machine-readable in `data/landcover-source-manifest.json` (+ `data/landcover_acquisition.json`); building provenance is machine-readable in `data/building-source-manifest.json` (+ `data/building_acquisition.json`).

## Runtime packaging (Ticket 008)

No new source is acquired for the runtime world. The Godot export
(`artifacts/runtime_world/`, contract in `docs/RUNTIME_EXPORT_FORMAT.md`)
derives only from the canonical layers above and records the three
consumed bundle ids (source `rd-source-16b6e7d235af4ac68ad0ad6eb1131d41`,
land-cover `rd-landcover-e40e0b59c98ec01d7ade4dc13033ed9a`, buildings
`rd-buildings-1cd686dbd35f6ca5281ac87da8384361`) plus per-dataset
licences in its manifest, with per-feature lineage in each chunk's
`lineage.json`. Licences are **not** merged or relicensed by packaging:
OSM-derived geometry (roads/railways/OSM buildings, and terrain sampled
from the BGS SRTM entry) remains under its source terms (ODbL-1.0 for
OSM content; SRTM public domain per the BGS record), Google footprints
remain CC BY 4.0 elected, and ESA WorldCover (CC BY 4.0) is evaluated
but not baked into the v1 runtime meshes. Synthetic building heights
and road widths in the export are rendering parameters, not source
attributes, and carry no licence claim. The open ODbL redistribution
question for game use noted in Ticket 007 is unchanged by packaging.
