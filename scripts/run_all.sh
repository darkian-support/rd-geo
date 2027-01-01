#!/usr/bin/env bash
# Reproduce the Greater Harare map pipeline from pinned sources.
# Requires: GDAL/OGR 3.12 + osmium-tool + QGIS 3.40 (apt packages in README),
# ~15 GB free disk for raw + derived data (data/raw, data/derived are gitignored).
#
# Modes (Ticket 006, fixes MAP-013):
#   --bundle   OFFLINE bundle mode (explicit). Verifies the restored source
#              bundle AND (when present) land-cover and building bundles FIRST, before any
#              command that could rewrite manifests, pin files, acquisition
#              metadata or source files. Never calls env_check.py (it rewrites
#              tool-versions.json, a bundle pin), never calls fetch_sources.py,
#              never downloads replacement inputs. If a restored input is
#              absent or fails verification the run stops, fail-closed.
#   --acquire  First-acquisition mode (explicit opt-in). Runs env_check.py and
#              fetch_sources.py, which may download inputs and (re)write
#              acquisition pins/manifests such as data/manifest.json. Pass
#              --full-bgs (implies --acquire) to also download + MD5-verify the
#              whole 6.6 GB BGS archive.
#   (no mode)  If data/source-bundle-manifest.json is present, bundle mode;
#              otherwise the run refuses to guess and exits: pass --bundle for
#              a restored bundle or --acquire for a first acquisition. A
#              partially restored data/raw/ directory is never treated as
#              permission to fetch different data.
set -euo pipefail
cd "$(dirname "$0")/.."

MODE=""
FULL_BGS=0
for arg in "$@"; do
  case "$arg" in
    --bundle) [ -z "$MODE" ] || { echo "ERROR: conflicting modes ($MODE and --bundle)" >&2; exit 2; }; MODE=bundle ;;
    --acquire) [ -z "$MODE" ] || { echo "ERROR: conflicting modes ($MODE and --acquire)" >&2; exit 2; }; MODE=acquire ;;
    --full-bgs) [ -z "$MODE" ] || { echo "ERROR: conflicting modes ($MODE and --full-bgs)" >&2; exit 2; }; MODE=acquire; FULL_BGS=1 ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
    *) echo "ERROR: unknown argument '$arg' (bundle mode is offline; acquisition is --acquire/--full-bgs only)" >&2; exit 2 ;;
  esac
done
if [ -z "$MODE" ]; then
  if [ -f data/source-bundle-manifest.json ]; then
    MODE=bundle
  else
    echo "ERROR: no mode given and no restored source bundle manifest (data/source-bundle-manifest.json)." >&2
    echo "Pass --bundle after restoring both bundles, or --acquire for a first acquisition. Refusing to fetch silently." >&2
    exit 2
  fi
fi

if [ "$MODE" = bundle ]; then
  # --- FAIL-CLOSED VERIFICATION FIRST (MAP-013) ---
  # Nothing before this block may write files. In particular env_check.py
  # (rewrites tool-versions.json) and fetch_sources.py (rewrites
  # data/manifest.json, re-probes mutable URLs, may download) are NOT run.
  if [ ! -f data/source-bundle-manifest.json ]; then
    echo "ERROR: bundle mode requires restored data/source-bundle-manifest.json; refusing to fetch (offline)." >&2
    exit 1
  fi
  python3 scripts/verify_source_bundle.py --root . --manifest data/source-bundle-manifest.json
  if [ -f data/landcover-source-manifest.json ]; then
    python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json
  fi
  if [ -f data/building-source-manifest.json ]; then
    python3 scripts/verify_building_bundle.py --root . --manifest data/building-source-manifest.json
  fi
  # Verification passed: pinned files are now read-only inputs. Extract only
  # the needed BGS entries from the local ZIP (no re-download).
  unzip -o -q data/raw/zimbabwe_open_gis_data.zip \
    "zimbabwe_open_gis_data/Digital Elevation Model/Zimbabwe_SRTM.tif" \
    "zimbabwe_open_gis_data/Digital Elevation Model/Zimbabwe_SRTM.tif.aux.xml" \
    "zimbabwe_open_gis_data/Satellite Imagery/Harare_10m_Bands_2_3_4_8.tif" \
    "zimbabwe_open_gis_data/Satellite Imagery/Harare_10m_Bands_2_3_4_8.tif.aux.xml" \
    "zimbabwe_open_gis_data/Satellite Imagery/Harare_10m_Bands_2_3_4_8.tif.ovr" \
    "zimbabwe_open_gis_data/Satellite Imagery/Zimbabwe_50m_Bands_2_3_4_5_6_7_8a_11_12.img" \
    "zimbabwe_open_gis_data/Satellite Imagery/Zimbabwe_50m_Bands_2_3_4_5_6_7_8a_11_12.hdr" \
    "zimbabwe_open_gis_data/OpenStreetMap/Zimbabwe_OSM.gpkg" \
    "zimbabwe_open_gis_data/README.md" \
    "zimbabwe_open_gis_data/Satellite Imagery/README.txt" \
    -d data/raw/bgs_extracted || true
else
  # --- Explicit first-acquisition mode ---
  python3 scripts/env_check.py
  if [ "$FULL_BGS" = 1 ]; then
    python3 scripts/fetch_sources.py --full-bgs
  else
    python3 scripts/fetch_sources.py
  fi
  if [ -f data/raw/zimbabwe_open_gis_data.zip ]; then
    if [ -f data/source-bundle-manifest.json ]; then
      python3 scripts/verify_source_bundle.py --root . --manifest data/source-bundle-manifest.json
    fi
    unzip -o -q data/raw/zimbabwe_open_gis_data.zip \
      "zimbabwe_open_gis_data/Digital Elevation Model/Zimbabwe_SRTM.tif" \
      "zimbabwe_open_gis_data/Digital Elevation Model/Zimbabwe_SRTM.tif.aux.xml" \
      "zimbabwe_open_gis_data/Satellite Imagery/Harare_10m_Bands_2_3_4_8.tif" \
      "zimbabwe_open_gis_data/Satellite Imagery/Harare_10m_Bands_2_3_4_8.tif.aux.xml" \
      "zimbabwe_open_gis_data/Satellite Imagery/Harare_10m_Bands_2_3_4_8.tif.ovr" \
      "zimbabwe_open_gis_data/Satellite Imagery/Zimbabwe_50m_Bands_2_3_4_5_6_7_8a_11_12.img" \
      "zimbabwe_open_gis_data/Satellite Imagery/Zimbabwe_50m_Bands_2_3_4_5_6_7_8a_11_12.hdr" \
      "zimbabwe_open_gis_data/OpenStreetMap/Zimbabwe_OSM.gpkg" \
      "zimbabwe_open_gis_data/README.md" \
      "zimbabwe_open_gis_data/Satellite Imagery/README.txt" \
      -d data/raw/bgs_extracted || true
  else
    python3 scripts/bgs_range_extract.py data/bgs_file_manifest.json \
      "Zimbabwe_SRTM.tif" "Harare_10m_Bands_2_3_4_8.tif" "Zimbabwe_OSM.gpkg" "README" "aux.xml" \
      --out data/raw/bgs_extracted
  fi
fi

python3 scripts/build_aoi.py
python3 scripts/extract_osm_canonical.py
python3 scripts/build_rasters.py
python3 scripts/build_coverage_footprints.py
# Ticket 003 land cover: a restored bundle is verified and used as-is; only a
# first-acquisition run (--acquire, no manifest yet) downloads from the publisher.
if [ -f data/landcover-source-manifest.json ]; then
  python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json
  python3 scripts/build_landcover.py
  if [ -f scripts/build_eastern_builtup_context.py ]; then
    python3 scripts/build_eastern_builtup_context.py
  fi
elif [ "$MODE" = acquire ]; then
  python3 scripts/fetch_landcover.py
  python3 scripts/build_landcover_bundle_manifest.py
  python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json
  python3 scripts/build_landcover.py
  if [ -f scripts/build_eastern_builtup_context.py ]; then
    python3 scripts/build_eastern_builtup_context.py
  fi
else
  echo "WARNING: bundle mode without data/landcover-source-manifest.json - skipping land cover (offline; no fetch). Use --acquire for first land-cover acquisition."
fi
# Ticket 007 buildings: a tracked building bundle is verified and used as-is
# (offline in bundle mode; the tile must be restored to data/raw/buildings/
# by a future building_bundle workflow input or a prior --acquire run); only
# a first-acquisition run (--acquire, no manifest yet) downloads tile 193.
if [ -f data/building-source-manifest.json ]; then
  python3 scripts/verify_building_bundle.py --root . --manifest data/building-source-manifest.json
  python3 scripts/build_buildings_enriched.py
elif [ "$MODE" = acquire ]; then
  python3 scripts/fetch_buildings.py
  python3 scripts/build_building_bundle_manifest.py
  python3 scripts/verify_building_bundle.py --root . --manifest data/building-source-manifest.json
  python3 scripts/build_buildings_enriched.py
else
  echo "WARNING: bundle mode without data/building-source-manifest.json - skipping enriched buildings (offline; no fetch). Use --acquire for first building acquisition."
fi
python3 scripts/compare_bgs_osm.py
python3 scripts/validate.py
QT_QPA_PLATFORM=offscreen python3 scripts/make_qgis_maps.py
echo "Pipeline complete ($MODE mode). See docs/reports/ACQUISITION_REPORT.md and VALIDATION_REPORT.md"
