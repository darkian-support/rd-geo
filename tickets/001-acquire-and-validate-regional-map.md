# Ticket 001 — Acquire and Validate the Wide Greater Harare Geographic Map

## Terminal objective

Deliver a **complete, independently inspectable 2D geographic map** of Greater Harare and the surrounding region defined in `docs/GEOGRAPHIC_SCOPE.md`.

This repository is independent of the old Red Dust game baseline. Do not import, copy, port, or depend on the old Red Dust world package, Godot project, scripts, screenshots, or previous ticket implementation. Geographic sources may overlap with earlier work only when independently acquired, versioned, licensed and processed in this repository.

The ticket is complete only when the AOI is defensibly defined, source data is acquired and catalogued, canonical GIS layers are produced, coverage and geometry are validated, and a QGIS project/map exports make the result inspectable. A plan or source list alone is not completion.

## Operating constraints

- Work only in this repository.
- No game engine, 3D world, player, vehicles, pedestrians, traffic simulation, asset-store assets or gameplay.
- Do not perform broad unrelated asset/library research. This sprint is map acquisition and GIS processing.
- Do not invent source URLs, licences, versions, checksums, coverage or dataset contents.
- Do not silently accept a source because it is labelled open or downloadable.
- Preserve raw source files unchanged outside Git. Never commit large raw archives, rasters, GeoPackages, caches or generated binaries.
- Use reproducible scripts and machine-readable manifests. Do not make manual-only QGIS edits that cannot be regenerated or documented.
- If network access is unavailable, do not fabricate successful downloads. Implement the reproducible acquisition tooling, record the exact blocker and leave source status UNVERIFIED.
- Do not use mutable `latest` endpoints as the sole provenance identifier. Record retrieval timestamp and checksum for every downloaded snapshot.
- Do not merge datasets with incompatible licensing into one redistributable product without documenting the obligations and separation strategy.
- Do not claim the whole AOI is complete if any required settlement/corridor is missing.

## Work continuously to the terminal objective

This is one coherent acquisition deliverable, not a sequence of phase-gated tickets. Organise work by dependencies, but continue through AOI definition, source inspection, acquisition, processing, validation and map publication in this run. Do not stop after writing a plan or completing only one source. If a hard execution limit prevents completion, preserve all reproducible progress and report exactly what remains, including file URLs, download state, checksums and blockers.

## Required work

### 1. Inspect the repository and environment

- Read README, scope, sources and data model.
- Inspect available OS, disk space, memory, Python, GDAL/OGR, PROJ, QGIS and other GIS tooling.
- Select a reproducible toolchain appropriate for headless execution.
- Record exact versions.
- Estimate storage requirements before downloading the 6.6 GB BGS collection and any additional sources. Do not start a large download if disk space is insufficient.

### 2. Define the AOI

- Build the wide regional AOI described in `docs/GEOGRAPHIC_SCOPE.md`.
- Prefer authoritative administrative boundaries where accessible and licensed.
- Include Harare, Chitungwiza, Epworth, Norton, Ruwa, Domboshava, Goromonzi, Arcturus, and the connecting countryside/road corridors.
- Use settlement extents and connectivity evidence to establish a coherent region.
- Do not use a guessed rectangle as the final boundary.
- If official boundary data is unavailable, produce a clearly labelled project AOI using documented source geometry and explicit corridor/buffer rules.
- Validate that every required settlement and corridor is included.
- Store the AOI as a versioned GeoPackage layer and, if useful, GeoJSON.

### 3. Inspect the BGS Zimbabwe Open GIS Data collection

- Query the Zenodo record API: `https://zenodo.org/api/records/17425387`.
- Read the live record metadata and file manifest.
- Verify current record version, licence, file names, sizes, checksums and download URLs.
- Inspect component-level attribution/licensing, especially the OSM-derived data and imagery.
- Determine whether the archive contains the relevant Harare imagery, elevation, vector layers and QGIS project described in the record.
- Check disk space before downloading. If sufficient, download the archive with resume support, verify its checksum, extract safely, and inventory every file. If not, identify whether Zenodo supports selective file download and retrieve only the relevant files.
- Do not treat the reported 6.6 GB size or any previously reported metadata as current until confirmed from the API response.

### 4. Acquire current OSM vectors

- Inspect `https://download.geofabrik.de/africa/zimbabwe.html`.
- Acquire the Zimbabwe PBF snapshot if useful and feasible.
- Record its exact source timestamp, size, checksum, licence and direct URL.
- If the OSM vectors bundled in the BGS package are demonstrably sufficient for the first map, still compare them with the dated Geofabrik snapshot and document the choice.
- Clip to the AOI without losing ways crossing the AOI boundary; use a suitable buffer during extraction and clip final outputs after topology-sensitive processing.
- Preserve original OSM IDs, tags and direction/oneway semantics.
- Produce at minimum roads/paths, railways, building footprints, waterways, water bodies, land use/natural areas and useful POIs where present.

### 5. Investigate authoritative and complementary sources

- Inspect Zimbabwe Geoportal catalogue for administrative boundaries and relevant regional layers.
- Use only actual dataset pages and documented downloads; do not guess endpoints or bypass access controls.
- Record licence/access status. If login or approval is required, report that precisely.
- Compare relevant layers with OSM rather than silently replacing OSM data.
- Do not expand into a lengthy global dataset research exercise. Prioritise data needed to create the first complete regional map.

### 6. Elevation, imagery and land cover

- Inspect BGS SRTM and Sentinel-2 assets first.
- Verify geographic coverage, pixel resolution, acquisition dates, cloud/NoData coverage, CRS, vertical units/datum and licence.
- Produce a regional elevation mosaic if source tiles cover the AOI. Preserve the original raster and document resampling; do not imply that interpolated pixels improve native resolution.
- Produce a hillshade for inspection.
- Produce a satellite/imagery mosaic only if the available imagery is suitable and legally reusable. Record bands, resolution, dates and any compositing method.
- If imagery coverage is incomplete or too coarse, document gaps rather than fabricating detail.
- Land-cover data may be added where a suitable source is available and licence verified.

### 7. Build canonical GIS outputs

Produce the best-supported available layers:
- AOI and administrative/settlement boundaries;
- roads and paths;
- railways;
- building footprints;
- waterways and water bodies;
- land use/natural areas;
- points of interest;
- elevation;
- hillshade;
- imagery;
- land cover if available.

Keep raw and canonical/derived layers separate. Use a documented metric CRS for area/length analysis after validating suitability across the AOI; preserve native CRS metadata and use explicit transformations. Do not assume EPSG:32736 is suitable without checking the full AOI extent and distortion.

### 8. Validation

Create automated checks for:
- all required settlements/corridors included in AOI;
- each layer's CRS and units declared;
- geometries valid or invalid counts and repair policy documented;
- no unexplained empty layers;
- road and waterway features clipped without boundary truncation artefacts;
- building footprints valid and non-empty;
- raster coverage, NoData percentage, pixel size and alignment;
- imagery coverage and acquisition metadata;
- no duplicate or conflicting features silently removed;
- source attribution and licence recorded for every output;
- deterministic processing where inputs and tool versions are fixed.

Report actual counts, coverage, geometry validity, raster dimensions/resolution and known gaps. Distinguish source-observed values from inferred/estimated attributes.

### 9. QGIS project and map exports

Create a QGIS project that opens with:
- AOI boundary;
- satellite imagery or hillshade base;
- road hierarchy styled legibly;
- buildings;
- waterways/water bodies;
- settlement/administrative labels;
- useful POIs where available;
- sensible layer grouping and visibility.

Export at least:
- regional overview map;
- central Greater Harare map;
- wider corridor map;
- coverage/data-quality map.

Include scale bars, north arrow where appropriate, legend, CRS and attribution. Ensure exports are genuine renderings of acquired GIS layers, not illustrative mockups.

### 10. Documentation and reproducibility

Update:
- `docs/SOURCES.md` with exact verified source records and licence decisions;
- `docs/GEOGRAPHIC_SCOPE.md` with final AOI methodology and coverage;
- `docs/DATA_MODEL.md` with actual produced layers and deviations;
- `docs/reports/ACQUISITION_REPORT.md` with acquisition outcomes, counts, coverage, limitations and unresolved access issues;
- `docs/reports/VALIDATION_REPORT.md` with automated results;
- `data/manifest.json` with exact provenance and checksums;
- scripts and dependency/tool version lock or environment specification;
- QGIS project and lightweight map exports.

Add clear commands to reproduce the pipeline from raw inputs. Keep data files out of Git and document where/how the raw inputs and derived large outputs are stored.

## Acceptance criteria

All of the following are required for completion:

1. A defensible, versioned AOI covers the wide regional scope and all required settlements/corridors.
2. At least one verified vector source supplies the regional transport network and buildings where mapped; additional thematic layers are included where available.
3. Elevation is acquired and validated across the broad AOI, or a precise, evidenced source-coverage blocker is documented. A full map must not be falsely claimed if terrain coverage is missing.
4. Imagery is included if a suitable licensed source is available; otherwise the missing imagery is explicitly documented and the map remains inspectable using hillshade/vector styling.
5. Canonical GeoPackage and raster outputs are generated outside Git.
6. Every acquired source has verified provenance, timestamp, checksum and licence/attribution.
7. Automated validation passes, with all warnings and gaps disclosed.
8. QGIS project opens and displays the regional data layers.
9. Regional overview, central map and wider corridor map exports are produced.
10. Reproduction instructions work from the pinned source manifest.
11. No old Red Dust game baseline or package is used.

## Completion report

End with a concise but evidence-rich report:
- AOI bounds and area;
- required settlements/corridors covered;
- exact source versions and licences;
- files downloaded, sizes and checksums;
- output layers, feature counts and raster resolutions;
- validation counts and warnings;
- map export paths;
- reproducibility command;
- what is complete, partial, blocked or unverified.

Never mark a requirement complete merely because a script or documentation file exists. Completion requires generated outputs and verification evidence.
