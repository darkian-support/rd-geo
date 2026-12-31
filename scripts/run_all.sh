#!/usr/bin/env bash
# Reproduce the Greater Harare map pipeline from pinned sources.
# Requires: GDAL/OGR 3.12 + osmium-tool + QGIS 3.40 (apt packages in README),
# ~15 GB free disk for raw + derived data (data/raw, data/derived are gitignored).
# BGS selected entries are range-extracted (CRC-verified); pass --full-bgs to
# fetch_sources.py to also download and MD5-verify the whole 6.6 GB archive.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/env_check.py
python3 scripts/fetch_sources.py "$@"
python3 scripts/bgs_range_extract.py data/bgs_file_manifest.json \
  "Zimbabwe_SRTM.tif" "Harare_10m_Bands_2_3_4_8.tif" "Zimbabwe_OSM.gpkg" "README" "aux.xml" \
  --out data/raw/bgs_extracted
# National 50 m gap-fill source: extract locally only if the full BGS zip is present
if [ -f data/raw/zimbabwe_open_gis_data.zip ]; then
  unzip -o -q data/raw/zimbabwe_open_gis_data.zip \
    "zimbabwe_open_gis_data/Satellite Imagery/Zimbabwe_50m_Bands_2_3_4_5_6_7_8a_11_12.img" \
    "zimbabwe_open_gis_data/Satellite Imagery/Zimbabwe_50m_Bands_2_3_4_5_6_7_8a_11_12.hdr" \
    -d data/raw/bgs_extracted || true
fi
python3 scripts/build_aoi.py
python3 scripts/extract_osm_canonical.py
python3 scripts/build_rasters.py
python3 scripts/compare_bgs_osm.py
python3 scripts/validate.py
QT_QPA_PLATFORM=offscreen python3 scripts/make_qgis_maps.py
echo "Pipeline complete. See docs/reports/ACQUISITION_REPORT.md and VALIDATION_REPORT.md"
