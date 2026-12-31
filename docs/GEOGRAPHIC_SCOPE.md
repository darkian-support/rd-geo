# Geographic Scope

## Objective

Build a geographic dataset for a large, continuous and explorable region centred on Harare, Zimbabwe. The scope must include the metropolitan urban area and meaningful surrounding countryside and transport corridors. It must not be limited to the City of Harare administrative boundary or to the previous Red Dust world-package extent.

## Required coverage

The AOI must cover and connect Harare, Chitungwiza, Epworth, Norton, Ruwa, Domboshava and the northern corridor, Goromonzi and eastern settlements, Arcturus and the eastern corridor, plus intervening countryside, roads, rivers, dams and natural terrain. This list is a minimum coverage checklist, not a claim that these places define an official metropolitan boundary.

## Final AOI — project AOI v1.0.0 (2026-12-31)

Authoritative Zimbabwe Geoportal boundaries were **not** obtainable headlessly (see `docs/SOURCES.md`, Source 003). The AOI is therefore a clearly labelled **project AOI** built by reproducible rules (`scripts/build_aoi.py`) from the pinned Geofabrik OSM snapshot 2026-12-30 (ODbL):

1. **Core administrative polygons** (OSM relations in snapshot): Harare Province (rel 318467), Norton town (rel 10686840), Epworth (rel 5130399).
2. **Settlement extents**: for required settlements without an admin polygon in the snapshot — Chitungwiza, Ruwa, Goromonzi (4 km point buffers) and Arcturus, Domboshava (3 km) around their OSM `place` points.
3. **Corridors**: Dijkstra shortest paths over the OSM motorway/trunk/primary/secondary network between settlement place points (Harare–Norton 39.9 km, Harare–Chitungwiza 27.6 km, Harare–Epworth 14.6 km, Harare–Ruwa 23.1 km, Ruwa–Goromonzi 18.3 km, Harare–Goromonzi 39.7 km, Goromonzi–Arcturus 12.7 km, Harare–Domboshava 27.9 km, Epworth–Ruwa 16.7 km, Chitungwiza–Epworth 27.2 km), each buffered 5 km.
4. Union of 1–3, outer buffer 3 km, holes filled, largest part kept, simplified 100 m in metric CRS.

Not a guessed rectangle: the search bbox (29.8…32.4°E, −18.6…−17.1°) was used only to extract OSM data for path-finding.

**Naming note:** the required settlement "Domboshava" is the OSM node named **Domboshawa** (node 5614929209, 31.1511326, −17.620096, `place=village`). The alias is explicit in `scripts/build_aoi.py` and validation.

### AOI facts (measured, `data/derived/aoi_info.json`)

- Area: **2780.49 km²**, single valid polygon (holes filled).
- Bounds EPSG:4326: lon **30.5868 … 31.4533**, lat **−18.1020 … −17.5473**.
- Stored: `data/derived/aoi.gpkg` layer `aoi_project_v1` (metric CRS, gitignored) and tracked interchange copy `data/aoi_project_v1.geojson` (EPSG:4326).
- Required settlements inside AOI (place points, all verified True by `scripts/validate.py`): Harare (node 282335934, 31.045686, −17.831773), Chitungwiza (3049269847), Epworth (2617611732), Norton (3802043943), Ruwa (4092359007), Domboshava/Domboshawa (5614929209), Goromonzi (4226449008), Arcturus (4226449007).

### Coverage maps

`qgis/exports/01_regional_overview.png` (AOI over imagery/vectors) and `04_coverage_data_quality.png` (AOI vs raster coverage).

### Known exclusions / rationale

- Marondera, Kadoma/Chegutu, Bindura, Murehwa districts and other towns beyond the buffered corridors are outside AOI v1 — inclusion criterion is the required-settlement/corridor rule above, not provincial extent.
- Imagery fringe gaps (Norton west, Goromonzi/Arcturus east, Domboshava north outside the Harare 10 m tile) are a *data* gap, not an AOI exclusion; see validation report (77.1 % AOI sample coverage at 10 m; national 50 m context used as gap-fill where noted in the acquisition report).

## Coordinate reference systems

- Source/native CRS preserved in raw inputs (OSM EPSG:4326; BGS SRTM and Harare imagery EPSG:32735).
- Interchange/indexing: EPSG:4326 (AOI GeoJSON).
- **Metric analysis CRS (canonical outputs): custom transverse Mercator** `+proj=tmerc +lat_0=-17.85 +lon_0=31.10 +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs` (centred on AOI; point-scale deviation at AOI extremes ≲2×10⁻⁵). It has no EPSG code. Since Ticket 002 it is stored under the explicit name **`RD_GreaterHarare_TM_v1`** (named WKT in `scripts/metric_crs.py`, same parameters) in the GeoPackage SRS and `aoi_info.json`; previously bare-PROJ storage left the SRS name as `unknown`.
- EPSG:32736 was evaluated, not assumed: finite-difference point scales at AOI settlement extremes are **1.00026–1.00058**, i.e. up to +0.058 % distortion (area error up to ~0.12 %). Acceptable for many uses but inferior to the centred TM, which is why the custom TM was adopted. No coordinates are mixed without explicit transformation (`ogr2ogr`/`gdalwarp -t_srs` with recorded proj strings).

## Expansion policy

The initial AOI is broad enough to support future expansion without immediate re-acquisition. Do not expand it arbitrarily to all of Mashonaland or Zimbabwe; any extension must be justified by a Red Dust world requirement and recorded as a scope revision (AOI v2).
