# Geographic Source Catalogue

This file is the source-of-truth register for geographic inputs. A source is not approved for processing or redistribution until its exact version, coverage, licence and attribution are verified.

## Candidate 001 — Zimbabwe Open GIS Data

- Publisher/creator: British Geological Survey (BGS), with collaboration from the Zimbabwe Geological Survey (ZGS).
- Record: [Zenodo 10.5281/zenodo.17425387](https://doi.org/10.5281/zenodo.17425387)
- Record API: https://zenodo.org/api/records/17425387
- Dataset title: Zimbabwe Open GIS Data.
- Record version: inspect the live Zenodo metadata; do not assume the record remains unchanged.
- Reported contents: SRTM elevation, Copernicus Sentinel-2 imagery, OpenStreetMap vector and vector-tile data, and an example QGIS project.
- Reported archive size: approximately 6.6 GB.
- Reported licence: CC BY 4.0; verify the record's current licence and any component-specific terms before reuse.
- Intended use: inspect as a preassembled national/regional source collection, particularly the detailed Harare imagery and included GIS layers.
- Acquisition: retrieve record JSON first, enumerate file names, sizes, checksums and download URLs from the metadata, then decide whether to download the full archive or selected files.
- Important: a collection-level licence does not automatically override third-party component licences. Inspect OSM attribution/ODbL obligations and any imagery terms independently.

## Candidate 002 — Geofabrik Zimbabwe OpenStreetMap extract

- Publisher: Geofabrik.
- Download page: https://download.geofabrik.de/africa/zimbabwe.html
- Expected PBF URL: https://download.geofabrik.de/africa/zimbabwe-latest.osm.pbf
- Expected checksum sidecar: https://download.geofabrik.de/africa/zimbabwe-latest.osm.pbf.md5 (verify availability and format).
- Data: OpenStreetMap roads, buildings, land use, waterways, transport, points of interest and other mapped features.
- Licence: Open Database License (ODbL) 1.0; preserve attribution and assess database/produced-work obligations for distribution.
- Intended use: current vector coverage and comparison with the OSM content bundled in the BGS collection.
- Acquisition: pin the actual timestamp and checksum of the downloaded snapshot. Never treat the mutable `latest` URL as a reproducible version identifier.
- Important: the Geofabrik extract excludes OSM contributor usernames, user IDs and changeset IDs.

## Candidate 003 — Zimbabwe Geoportal

- Portal: https://www.zimgeoportal.org.zw/
- Data catalogue: discover through the portal's current catalogue; do not guess dataset download URLs.
- Candidate themes: administrative boundaries, settlements, transport, hydrography, land cover and other national datasets.
- Intended use: locate authoritative boundary and thematic data that improves or validates OSM coverage.
- Access: determine whether registration is required for each dataset.
- Licence: inspect per dataset; portal-wide openness must not be assumed.
- Acquisition: record the exact dataset page, publisher, version/date, file URL, licence and attribution.

## Additional candidates — not yet approved

Potential sources for later comparison include Copernicus DEM, ESA WorldCover, additional Sentinel products, and other openly licensed elevation, hydrography and imagery products. Do not add them merely because they are available. Compare their actual AOI coverage, resolution, vertical datum, acquisition date, cloud conditions, licence and processing cost against the existing candidates first.

## Required manifest fields

Each acquired file must have a machine-readable manifest entry containing:

- stable source ID;
- dataset title and publisher;
- source record/page URL;
- direct download URL or API endpoint;
- version, publication date and source snapshot timestamp;
- retrieval timestamp (UTC);
- original filename and byte size;
- checksum algorithm and checksum;
- licence identifier, licence URL and required attribution;
- native format and CRS;
- geographic coverage;
- resolution/scale where applicable;
- processing status and derived outputs;
- known limitations and validation notes.

## Approval states

Use exactly one of:

- `CANDIDATE` — discovered but not fully checked.
- `APPROVED` — licence, provenance, coverage and technical suitability verified.
- `REJECTED` — unsuitable; record why.
- `UNVERIFIED` — information could not be established.

Never upgrade a source to APPROVED based solely on its availability or a search-result snippet.
