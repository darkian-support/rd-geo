# Acquisition Report — Ticket 001 (2026-12-31)

## Outcome summary

A complete wide-AOI GIS map of Greater Harare was produced and validated: project AOI v1 (2780.49 km²) covering all required settlements/corridors, canonical OSM vector layers from the pinned 2026-12-30 Geofabrik snapshot, SRTM elevation + hillshade at 100 % AOI sample coverage, Sentinel-2 Harare 10 m imagery at 77.1 % AOI coverage (fringe gaps evidenced and mapped, national 50 m used as coarse context — see below), QGIS project with 4 genuine map exports, automated validation with 0 errors. Remaining partial/blocked items are listed at the end; nothing below is marked complete on documentation alone.

## Environment (recorded in `tool-versions.json`)

Ubuntu 26.04, Python 3.14.4, GDAL/OGR 3.12.2 (`gdal-bin`/`python3-gdal`), osmium-tool 1.19.0 (libosmium 2.23.0), QGIS 3.40.15-Bratislava, SQLite 3.46.1. Disk before downloads: 145 GB total, 86 GB free — sufficient for the 6.6 GB BGS archive + 12.4 GB uncompressed entries + derived products (~15 GB working set). RAM 16 GB.

## Sources acquired (verified; `data/manifest.json`)

| Source | Version / snapshot | Size | Checksum (verified) | Licence | Status |
|---|---|---|---|---|---|
| BGS Zimbabwe Open GIS Data, Zenodo 17425387 | v2 (last), 2025-10-23 | zip 6,638,135,411 B | publisher MD5 `6564430f3f60e86791c649362ef39c2a`; per-entry CRC32 verified locally for extracted entries | CC BY 4.0 record; components: SRTM public domain, Sentinel-2 Copernicus notice, OSM ODbL | APPROVED_WITH_COMPONENT_TERMS |
| Geofabrik Zimbabwe OSM PBF | `zimbabwe-261230.osm.pbf`, replication 2026-12-30T21:21:26Z seq 3741 | 182,821,582 B | MD5 `defa78825cf42ffc3e28c6bb6583bca5` = publisher sidecar = local | ODbL 1.0 | APPROVED (canonical vectors) |
| Zimbabwe Geoportal | — | — | — | UNVERIFIED | Blocked: Cloudflare challenge/403 headless; no dataset/licence readable, none guessed |

BGS acquisition detail: single-file archive inventoried via ZIP64 central directory over HTTP Range (28 entries, `data/bgs_file_manifest.json`). Range-extracted + CRC32-verified entries: `Zimbabwe_SRTM.tif` (4,516,017,812 B, CRC `600a8d7b`), `Harare_10m_Bands_2_3_4_8.tif` (+ovr, CRC `02586241`/`7ea72dbc`), `Zimbabwe_OSM.gpkg` (1,383,395,328 B, CRC `1fb63cbc`), READMEs/aux XML. The full archive was also downloaded with `curl -C -` resume and its local MD5 (`6564430f3f60e86791c649362ef39c2a`) matches the publisher checksum exactly (recorded in `data/manifest.json` as `downloaded_md5:...`). The national 50 m `.img` entry was then extracted locally from the verified zip for gap-fill.

BGS OSM comparison (`data/derived/bgs_osm_comparison.json`, AOI bbox counts): BGS (Oct 2025) buildings 421,497 / roads 42,296 / railways 404 / waterways 796 vs canonical (2026-12-30, AOI polygon) 428,120 / 40,858 / 386 / 868. Canonical choice: dated 2026 snapshot (newer, pinned, MD5-verified). No merging.

## AOI (measured)

Project AOI v1: 2780.49 km², lon 30.5868…31.4533, lat −18.1020…−17.5473, valid single polygon. Method: OSM admin polygons (Harare Province rel 318467, Norton rel 10686840, Epworth rel 5130399) ∪ settlement point buffers (Chitungwiza/Ruwa/Goromonzi 4 km; Arcturus/Domboshava 3 km) ∪ 5 km buffers on shortest-path road corridors (10 corridors, 12.7–39.9 km each) + 3 km outer buffer, holes filled, 100 m simplify. All 8 required settlement place points verified inside (validation report). Metric CRS: custom TM (lat_0 −17.85, lon_0 31.10, k=1); EPSG:32736 scale range 1.00026–1.00058 documented as inferior alternative.

## Outputs produced (outside Git in `data/derived/`; lightweight exports tracked)

- `canonical.gpkg` (154 MB): transport_roads 40,858; transport_railways 386; buildings 428,120; hydro_waterways 868; hydro_water_bodies 629; landuse_natural 2,049; pois 1,722 (points); settlements_places 124; admin_boundaries 14; aoi_project_v1 1. Total features 474,802. All geometries valid post-`--makevalid`; 0 duplicate OSM refs; roads preserve `oneway` tags (1,954 features).
- `elevation_srtm_aoi.tif` 3208×2197 @30 m (1149–1650 m), `hillshade_srtm_aoi.tif`; AOI valid fraction 1.000 (500 m grid samples, n=11,120).
- `imagery_sentinel2_harare10m_aoi.tif` 9625×6591 @10 m (B4/B3/B2/B8), `imagery_sentinel2_harare10m_rgb8.tif` 2406×1648 @40 m display; AOI valid fraction 0.771/0.772 — gaps are the Harare-tile footprint edges (west of lon 30.739 incl. Norton town centre, east of 31.356 incl. Goromonzi/Arcturus, north of −17.621 incl. Domboshava). The national 50 m RGB (`imagery_sentinel2_zimbabwe50m_rgb8.tif`, 1925×1318 @50 m) stacked under the 10 m layer covers those fringes at coarse resolution (AOI valid fraction 1.000); the 10 m/50 m seam is visible in export 01. No detail is fabricated beyond source resolution.
- `qgis/greater_harare.qgs` (~720 KB, relative datasources `../data/derived/...`) + exports `qgis/exports/01_regional_overview.png` … `04_coverage_data_quality.png` (A3 @200 dpi, ~31 MB total, genuine renders with legend/scale bar/north arrow/CRS/attribution). Project reopen verified headlessly: 14 layers valid, 4 layouts present.
- Tracked lightweight artefacts: `data/aoi_project_v1.geojson`, `data/manifest.json`, `data/bgs_file_manifest.json`, `tool-versions.json`, docs + scripts.

## Validation

See `docs/reports/VALIDATION_REPORT.md` (machine-readable `data/derived/validation.json`): **0 errors, 2 warnings** (imagery10m and rgb8 AOI coverage <100 % — the evidenced tile-footprint gap above). Checks include settlement containment, CRS presence, geometry validity, empty layers, duplicate OSM references, oneway-tag preservation sample, raster size/resolution/NoData and AOI sample coverage, per-layer source attribution.

## Complete / partial / blocked

- **Complete:** AOI v1 + coverage validation; Geofabrik snapshot acquisition/checksum; canonical vector layers; SRTM elevation/hillshade; BGS inventory + component licence inspection + OSM comparison; Harare 10 m imagery within footprint; QGIS project + 4 exports; validation; reproducibility scripts/manifest.
- **Partial:** 10 m imagery covers 77.1 % of AOI (Harare tile footprint); the remaining fringes are covered at 50 m by the national BGS image (`imagery50m_gapfill` AOI valid fraction 1.000) — combined stack is 100 % at ≥50 m, 77.1 % at 10 m. The 50 m layer must not be presented as 10 m detail. Raster land-cover product not produced (OSM land-use vectors instead); POIs are points only (area POIs not promoted).
- **Blocked:** Zimbabwe Geoportal authoritative boundaries/licences (Cloudflare challenge/403 to headless HTTP; recorded precisely, status UNVERIFIED). AOI therefore remains a documented *project* AOI.

## Reproduce

```bash
bash scripts/run_all.sh            # full pipeline (needs GDAL/osmium/QGIS, ~15 GB disk)
bash scripts/run_all.sh --full-bgs # additionally downloads + MD5-verifies the whole BGS zip
```
