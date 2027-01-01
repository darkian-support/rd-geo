#!/usr/bin/env python3
"""Shared Google Open Buildings V3 definitions (Ticket 007).

Constants are taken from the publisher documentation page (preserved in the
building source bundle as google_open_buildings_documentation.html):
dataset description, data-format fields, download section, version history
(v3 inference carried out during May 2023) and the FAQ licence statement
(dual CC BY 4.0 / ODbL v1.0, user's choice). This project elects CC BY 4.0
for the Google-sourced rows and records that election per feature; the
existing OSM/canonical rows remain ODbL. Used by scripts/fetch_buildings.py,
scripts/build_building_bundle_manifest.py, scripts/verify_building_bundle.py,
scripts/build_buildings_enriched.py, scripts/validate.py and tests.
"""
import hashlib
import json
import math
import os

SOURCE_ID = "google-open-buildings-v3"
PRODUCT_NAME = "Google Open Buildings V3"
PUBLISHER = "Google Research (Open Buildings)"
PRODUCT_VERSION = "v3"
INFERENCE_DATE = "2023-05"
TILE_ID = "193"
TILE_FILENAME = "193_buildings.csv.gz"
THRESHOLDS_FILENAME = "score_thresholds_s2_level_4.csv"
TILES_GEOJSON_FILENAME = "tiles.geojson"
DOC_FILENAME = "google_open_buildings_documentation.html"
RAW_DIR = "data/raw/buildings"
BUNDLE_FILES = [TILE_FILENAME, THRESHOLDS_FILENAME, TILES_GEOJSON_FILENAME, DOC_FILENAME]

TILE_URL = ("https://storage.googleapis.com/open-buildings-data/v3/"
            "polygons_s2_level_4_gzip/193_buildings.csv.gz")
THRESHOLDS_URL = "https://storage.googleapis.com/open-buildings-data/v3/score_thresholds_s2_level_4.csv"
TILES_GEOJSON_URL = "https://openbuildings-public-dot-gweb-research.uw.r.appspot.com/public/tiles.geojson"
DOC_URL = "https://sites.research.google/gr/open-buildings/"
DOC_PAGE_URL = "https://sites.research.google/open-buildings/"

LICENCE_DUAL = ("Creative Commons Attribution 4.0 International (CC BY 4.0) or "
                "Open Data Commons Open Database License (ODbL) v1.0 - user's choice "
                "(publisher FAQ)")
LICENCE_ELECTED = "CC BY 4.0"
LICENCE_URL = "https://creativecommons.org/licenses/by/4.0/"
ATTRIBUTION = ("Google Open Buildings V3 dataset, Google Research "
               "(CC BY 4.0 elected; also available under ODbL v1.0)")

# Publisher score-threshold table (score_thresholds_s2_level_4.csv), cell 193
# row as acquired 2027-01-01: estimated confidence needed for 80/85/90%
# precision, with the corresponding tile-wide building counts.
CELL193_THRESHOLDS = {
    "s2_token": "193",
    "confidence_threshold_80pct_precision": 0.657,
    "confidence_threshold_85pct_precision": 0.697,
    "confidence_threshold_90pct_precision": 0.755,
    "building_count_80pct_precision": 10458436,
    "building_count_85pct_precision": 9038361,
    "building_count_90pct_precision": 6486396,
    "building_count": 10699257,
    "num_samples": 27953,
}
CONFIDENCE_PRECISION_LEVEL = 90
CONFIDENCE_THRESHOLD_FIELD = "confidence_threshold_90%_precision"

# Enriched-layer conventions.
EXTERNAL_LAYER = "buildings_external_google_v3"
ENRICHED_LAYER = "buildings_enriched"
EXCLUSIONS_LAYER = "building_exclusions"
# Conflation rule (calibrated on measured Google/OSM pairs in the AOI, see
# docs/reports/BUILDING_FOOTPRINT_INTEGRATION_REPORT.md): same-building
# pairs showed IoU of 0.42-0.70 with centroid offsets of 1-3 m and >=59%
# of the smaller polygon overlapping the other, so an IoU>=0.5-only rule
# misses rotated/rough-digitisation pairs (e.g. IoU 0.42 at 59% overlap,
# 2.9 m centroid offset). A Google
# footprint duplicates an OSM building when overlap_small (intersection /
# smaller area) >= MATCH_OVERLAP_STRONG, or >= MATCH_OVERLAP_MIN together
# with a centroid distance within max(BASE, FRACTION*sqrt(min_area)).
MATCH_OVERLAP_MIN = 0.50
MATCH_OVERLAP_STRONG = 0.75
MATCH_CENTROID_BASE_M = 3.0
MATCH_CENTROID_AREA_FRACTION = 0.10
ORIGIN_OSM = "osm"
ORIGIN_GOOGLE = "google_open_buildings_v3"
GOOGLE_DATASET_LABEL = "google-open-buildings-v3-tile-193"
OSM_DATASET_LABEL = "geofabrik-zimbabwe-261230"
SOURCE_DATE_GOOGLE = "2023-05"
SOURCE_DATE_OSM = "2026-12-30"

# Subregion partition (documented in docs/DATA_MODEL.md): a feature belongs
# to the subregion of its nearest settlement anchor when its centroid is
# within SUBREGION_RADIUS_M of that anchor, otherwise to the rural remainder.
# 10 km captures town extents (Harare's built-up area extends well beyond a
# 5 km core); this is a reporting partition only, not an AOI definition -
# the separate 3 km anchor-circle table remains the Ticket-005-comparable
# measure.
SUBREGION_RADIUS_M = 10000.0
ANCHOR3KM_RADIUS_M = 3000.0
# anchor key -> (subregion key, display handled in reports)
ANCHORS = ["Harare", "Chitungwiza", "Epworth", "Norton", "Ruwa",
           "Domboshava", "Goromonzi", "Arcturus"]
SUBREGION_OF_ANCHOR = {
    "Harare": "central_harare",
    "Chitungwiza": "chitungwiza",
    "Epworth": "epworth",
    "Norton": "norton_western_corridor",
    "Ruwa": "ruwa",
    "Goromonzi": "goromonzi",
    "Arcturus": "arcturus",
    "Domboshava": "domboshava_northern_corridor",
}
SUBREGIONS = list(SUBREGION_OF_ANCHOR.values()) + ["rural_remainder"]


def compute_bundle_id(file_identities):
    """Deterministic bundle id: 'rd-buildings-' + first 32 hex chars of
    SHA-256 over canonical JSON of {schema_version, product, tile, files}
    where each file identity is {name, size_bytes, sha256}. Not time- or
    run-derived; independently recomputed by the verifier."""
    identity = {
        "schema_version": "1.0.0",
        "product": PRODUCT_NAME,
        "tile": TILE_ID,
        "files": [
            {"name": f["name"], "size_bytes": int(f["size_bytes"]),
             "sha256": f["sha256"]}
            for f in file_identities
        ],
    }
    digest = hashlib.sha256(
        json.dumps(identity, sort_keys=True).encode()).hexdigest()
    return "rd-buildings-" + digest[:32]


def stable_google_id(row_index):
    """Stable id for a Google tile row: 0-based data-row index in the
    preserved publisher CSV (header excluded)."""
    return f"google-ob-v3-193-{int(row_index)}"


def stable_osm_id(osm_id):
    return f"osm:{osm_id}"


def meets_confidence(confidence, threshold):
    if confidence is None or threshold is None:
        return False
    return float(confidence) >= float(threshold)


def is_duplicate_match(overlap_small, centroid_distance_m, min_area_m2):
    """True when a Google/OSM pair represents the same building.

    overlap_small = intersection area / min(google_area, osm_area).
    Strong containment (>= MATCH_OVERLAP_STRONG of the smaller polygon)
    is decisive on its own; moderate containment also requires centroid
    agreement within max(MATCH_CENTROID_BASE_M,
    MATCH_CENTROID_AREA_FRACTION * sqrt(min_area_m2)) metres. Distinct
    neighbouring buildings have overlap_small near zero and never match."""
    if overlap_small is None or centroid_distance_m is None:
        return False
    overlap_small = float(overlap_small)
    if overlap_small >= MATCH_OVERLAP_STRONG:
        return True
    if overlap_small < MATCH_OVERLAP_MIN:
        return False
    thr = max(MATCH_CENTROID_BASE_M,
              MATCH_CENTROID_AREA_FRACTION * math.sqrt(max(float(min_area_m2 or 0.0), 0.0)))
    return float(centroid_distance_m) <= thr


def choose_match(candidates):
    """Deterministic conflation choice.

    candidates: iterable of (overlap_small, centroid_distance_m, min_area_m2,
    iou, osm_ref). Returns the qualifying candidate ranked by overlap
    (desc), then centroid distance (asc), then osm_ref (asc); None when no
    candidate is a duplicate match, leaving the Google footprint as
    external-only (nearby distinct buildings are never merged)."""
    best = None
    best_key = None
    for overlap_small, dist, min_area, iou, ref in candidates:
        if not is_duplicate_match(overlap_small, dist, min_area):
            continue
        cand = (float(overlap_small), float(dist), float(min_area),
                float(iou) if iou is not None else 0.0, str(ref))
        key = (-cand[0], cand[1], cand[4])
        if best_key is None or key < best_key:
            best, best_key = cand, key
    return best


def assign_subregion(x, y, anchor_xy):
    """Nearest-anchor subregion for a metric-CRS centroid.

    anchor_xy: {anchor_name: (x, y)} in RD_GreaterHarare_TM_v1 metres.
    Returns the subregion key, or 'rural_remainder' when the nearest anchor
    is more than SUBREGION_RADIUS_M away. Ties go to the anchor that comes
    first in ANCHORS order (stable, documented)."""
    best_name, best_d = None, None
    for name in ANCHORS:
        if name not in anchor_xy:
            continue
        ax, ay = anchor_xy[name]
        d = math.hypot(float(x) - float(ax), float(y) - float(ay))
        if best_d is None or d < best_d:
            best_name, best_d = name, d
    if best_name is None or best_d > SUBREGION_RADIUS_M:
        return "rural_remainder"
    return SUBREGION_OF_ANCHOR[best_name]


def within_radius(x, y, ax, ay, radius_m):
    return math.hypot(float(x) - float(ax), float(y) - float(ay)) <= float(radius_m)


def bundle_file_identities(manifest):
    """File identities used for bundle_id recomputation, in manifest order."""
    out = []
    for e in manifest.get("files", []) or []:
        if isinstance(e, dict):
            out.append({"name": os.path.basename(str(e.get("path", ""))),
                        "size_bytes": e.get("size_bytes"),
                        "sha256": e.get("sha256")})
    return out
