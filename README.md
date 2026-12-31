# Red Dust Geographic Data

Authoritative, engine-independent geographic data project for **Red Dust**.

This repository starts independently of the previous Red Dust game baseline. It owns the geographic source acquisition, provenance, processing pipeline, validation, and inspectable map products. It does not contain a Godot game, player controller, vehicle simulation, or game-specific runtime.

## Immediate objective

Acquire and validate a complete geographic map of **Greater Harare and its surrounding region**, then produce an inspectable 2D GIS project and map exports.

The intended wide coverage includes:

- Harare metropolitan urban area;
- Chitungwiza and Epworth;
- Norton and Ruwa;
- Domboshava and the northern expansion corridor;
- Goromonzi and eastern settlements;
- Arcturus and associated eastern corridor;
- western and southern countryside, road connections, rivers, dams, and natural terrain.

The final area of interest (AOI) must be a documented polygon assembled from defensible administrative, settlement, and connectivity evidence. The place list above is an initial coverage requirement, not a substitute for a surveyed boundary.

## First deliverable

A reproducible, inspectable GIS map containing, where source data supports them:

- AOI boundary and settlement/administrative boundaries;
- roads, paths, railways and transport features;
- building footprints and selected points of interest;
- waterways, water bodies and wetlands;
- land use and land cover;
- elevation raster and hillshade;
- satellite imagery suitable for regional context;
- source attribution, licence records, timestamps and checksums.

**No 3D game implementation is part of the first deliverable.** The map must be inspectable independently of Godot or any other game engine.

## Source-first policy

Prefer authoritative or well-documented open datasets. Candidate starting sources:

1. British Geological Survey / Zimbabwe Geological Survey, *Zimbabwe Open GIS Data*, Zenodo record [10.5281/zenodo.17425387](https://doi.org/10.5281/zenodo.17425387). The record describes SRTM elevation, Sentinel-2 imagery, OSM vectors/vector tiles and an example QGIS project. Inspect the record metadata and file manifest before downloading the 6.6 GB archive.
2. Geofabrik Zimbabwe OSM extract: [download page](https://download.geofabrik.de/africa/zimbabwe.html). Acquire a dated snapshot and record its checksum.
3. Zimbabwe Geoportal: [zimgeoportal.org.zw](https://www.zimgeoportal.org.zw/). Investigate relevant administrative boundaries and other authoritative datasets; record access and licence conditions for each dataset.
4. Additional elevation, imagery, hydrography, land-cover and settlement sources may be added only after their coverage, resolution, date, licence and suitability are documented.

Do not assume that a dataset is commercially reusable merely because it is publicly downloadable. Record each source's exact licence and attribution requirements. Keep datasets with incompatible licences separate where necessary.

## Repository principles

- Raw source files are not committed to Git.
- Large source archives and derived rasters belong in documented external storage/artifact locations, not ordinary Git history.
- Every acquired source gets a manifest entry with source URL, publisher, dataset/version, retrieval timestamp, checksum, licence, attribution and known limitations.
- Processing must be reproducible from pinned inputs and documented tool versions.
- Preserve raw data unchanged; all clipping, reprojection, cleaning and enrichment happen in derived outputs.
- Never silently merge conflicting sources or overwrite source attributes.
- Every output layer declares its CRS, units, provenance and processing history.
- Use open GIS formats. GeoPackage is the preferred vector container; GeoTIFF/COG is preferred for rasters where practical.
- Keep this repository engine-independent.

## Initial structure

- `docs/GEOGRAPHIC_SCOPE.md` — geographic coverage definition.
- `docs/SOURCES.md` — source catalogue and licensing register.
- `docs/DATA_MODEL.md` — target layer model and coordinate conventions.
- `tickets/001-acquire-and-validate-regional-map.md` — first acquisition ticket.
- `data/raw/` — local-only source downloads (gitignored).
- `data/derived/` — local-only processed data (gitignored).
- `artifacts/` — local-only large outputs (gitignored).
- `scripts/` — reproducible acquisition and processing tools.
- `qgis/` — QGIS project and styles.
- `reports/` — validation and coverage reports.

## Status

Project initialized. No geographic dataset has yet been acquired or validated in this repository.
