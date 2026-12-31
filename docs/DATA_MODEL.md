# Geographic Data Model

## Purpose

Define the engine-independent map data products. This is a target model, not a claim that all layers have already been acquired.

## Canonical products

| Product | Preferred format | Geometry/content |
|---|---|---|
| Area of interest | GeoPackage | Polygon/multipolygon with scope version |
| Administrative boundaries | GeoPackage | Polygon/multipolygon |
| Settlements and named places | GeoPackage | Points and polygons |
| Roads and paths | GeoPackage | Directed/attributed linework; source topology preserved |
| Railways | GeoPackage | Linework |
| Buildings | GeoPackage | Footprints and source attributes |
| Waterways | GeoPackage | Linework |
| Water bodies/wetlands | GeoPackage | Polygon and line features |
| Land use | GeoPackage | Polygon classification |
| Land cover | GeoPackage or raster | Classification with source legend |
| Elevation | GeoTIFF/COG | Elevation raster with vertical metadata |
| Imagery | GeoTIFF/COG | Georeferenced raster with acquisition metadata |
| Hillshade | GeoTIFF/COG | Derived visualisation raster |

## Data integrity

- Preserve source feature IDs and source tags/attributes.
- Preserve source geometry separately from normalised/derived geometry.
- Do not silently deduplicate features from different providers.
- Cross-source matching must retain both source identities and record match confidence/method.
- Distinguish observed attributes from inferred attributes.
- Inferred building height, type, material or vegetation class must carry an inference flag, method and confidence; never present it as source truth.
- Keep topology and routing semantics in explicit fields or related tables; do not infer direction solely from line geometry.
- Store source provenance at layer and, where practical, feature level.

## Naming

Use stable, lower_snake_case layer and field names. Prefix raw source layers with a source namespace (for example `osm_roads_raw`) and use separate canonical/derived layers (for example `transport_roads`). Do not overwrite raw layers during normalisation.

## Coordinate conventions

Every vector layer and raster must declare its CRS. For rasters, also record pixel size, NoData value, vertical units/datum where known, acquisition date and resampling method. For vectors, record linear/area units used by derived measurements.

## Output packaging

Prefer one GeoPackage per logical vector collection or a carefully organised multi-layer GeoPackage. Large rasters should be tiled/COG where practical. Avoid one giant monolithic file if it makes incremental acquisition, validation or inspection difficult.

Every delivery includes:
- data manifest;
- source/licence attribution;
- layer catalogue;
- CRS and units report;
- coverage report;
- validation report;
- QGIS project with sensible layer order, styles and map extent;
- lightweight overview exports for quick inspection.
