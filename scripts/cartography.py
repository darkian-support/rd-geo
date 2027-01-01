#!/usr/bin/env python3
"""Canonical cartographic definitions for the Greater Harare QGIS map (Ticket 006).

Pure-Python (no QGIS/GDAL imports) so tests can assert renderer completeness,
layout geometry and legend/outside-frame placement without a GIS stack.
scripts/make_qgis_maps.py consumes these definitions.

Findings addressed (docs/reports/MAP_AUDIT_FINDINGS.json):
  MAP-001 legend obscured Goromonzi/Arcturus -> legend in a reserved side
          panel OUTSIDE the map frame on every layout (see PAGE_GEOMETRY).
  MAP-003 *_link/steps roads missing from renderer -> ROAD_STYLES covers every
          highway class actually present in the pinned data (measured
          2027-01-01 from canonical.gpkg; see PRESENT_HIGHWAY_CLASSES).
  MAP-004 minor roads washed out on hillshade -> dark casings under every
          paved class, darker minor colours.
  MAP-005 halo-free settlement labels -> hierarchical haloed labels
          (SETTLEMENT_LABEL_*), persisted by make_qgis_maps.py.
  MAP-002 coverage layout showed no footprints -> layout 04 uses
          scripts/build_coverage_footprints.py output.
  MAP-006 eastern building gap -> WorldCover built-up context layer (never
          footprints); Ticket 007 adds the enriched Google/OSM buildings
          layer and Goromonzi/Arcturus detail layouts 11-12 on top.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from landcover import LEGEND as WC_PUBLISHER_LEGEND  # noqa: E402

# --- Page / layout geometry (A3 landscape, mm) ----------------------------
PAGE_W_MM = 420.0
PAGE_H_MM = 297.0
EXPORT_DPI = 200  # 420x297 mm @200 dpi -> 3307x2338 px
MAP_X_MM = 8.0
MAP_Y_MM = 34.0
# Map frame occupies the left ~68% of the page; the legend sits in a reserved
# column to its right, OUTSIDE the map frame, so no legend/rendered furniture
# can cover settlements (MAP-001). The map frame rectangle is:
MAP_W_MM = PAGE_W_MM * 0.68 - 16.0          # 269.6 mm
MAP_H_MM = PAGE_H_MM - MAP_Y_MM - 46.0      # 217 mm
LEGEND_X_MM = PAGE_W_MM * 0.68 + 2.0        # 287.6 mm, right of the map frame
LEGEND_Y_MM = 38.0
LEGEND_W_MM = PAGE_W_MM - LEGEND_X_MM - 8.0
LEGEND_H_MM = PAGE_H_MM - LEGEND_Y_MM - 52.0
# North arrow sits inside the map frame's top-right corner (small, 12 mm).
NORTH_ARROW_X_MM = MAP_X_MM + MAP_W_MM - 18.0
NORTH_ARROW_Y_MM = MAP_Y_MM + 4.0
SCALE_BAR_Y_MM = PAGE_H_MM - 43.0
ATTRIBUTION_Y_MM = PAGE_H_MM - 25.0
CRS_Y_MM = PAGE_H_MM - 11.0
NOTE_Y_MM = PAGE_H_MM - 50.0  # eastern MAP-006 note, below the legend panel


def legend_overlaps_map():
    """True if the legend rectangle intersects the map frame (must be False)."""
    return not (LEGEND_X_MM >= MAP_X_MM + MAP_W_MM)


# --- Roads ------------------------------------------------------------------
# width/casing_width in millimetres (QGIS symbol units on the printed page).
# Casing is drawn underneath in a dark tone so every paved class stays legible
# on bright imagery, pale hillshade and bright WorldCover classes (MAP-004).
# Links use their parent class hue at a slightly reduced width (MAP-003).
_CASING_MAJOR = (62, 48, 34)
_CASING_MINOR = (48, 48, 48)
ROAD_STYLES = {
    # class: (colour RGB, casing RGB or None, width mm, casing width mm, style)
    "motorway":        ((215, 30, 30), _CASING_MAJOR, 1.00, 1.35, "solid"),
    "motorway_link":   ((215, 30, 30), _CASING_MAJOR, 0.65, 0.95, "solid"),
    "trunk":           ((238, 95, 26), _CASING_MAJOR, 0.85, 1.20, "solid"),
    "trunk_link":      ((238, 95, 26), _CASING_MAJOR, 0.55, 0.82, "solid"),
    "primary":         ((242, 168, 8), _CASING_MAJOR, 0.65, 0.95, "solid"),
    "primary_link":    ((242, 168, 8), _CASING_MAJOR, 0.45, 0.70, "solid"),
    "secondary":       ((250, 205, 70), _CASING_MAJOR, 0.45, 0.68, "solid"),
    "secondary_link":  ((250, 205, 70), _CASING_MAJOR, 0.32, 0.52, "solid"),
    "tertiary":        ((245, 245, 245), _CASING_MINOR, 0.32, 0.52, "solid"),
    "tertiary_link":   ((245, 245, 245), _CASING_MINOR, 0.22, 0.40, "solid"),
    "unclassified":    ((228, 228, 228), _CASING_MINOR, 0.26, 0.44, "solid"),
    "residential":     ((208, 208, 208), _CASING_MINOR, 0.20, 0.36, "solid"),
    "living_street":   ((208, 208, 208), _CASING_MINOR, 0.20, 0.36, "solid"),
    "service":         ((188, 188, 188), _CASING_MINOR, 0.16, 0.30, "solid"),
    "steps":           ((150, 150, 150), _CASING_MINOR, 0.14, 0.26, "solid"),
    "track":           ((170, 128, 84), None, 0.18, 0.18, "dash"),
    "path":            ((185, 152, 104), None, 0.14, 0.14, "dash"),
    "footway":         ((192, 158, 112), None, 0.12, 0.12, "dash"),
    "cycleway":        ((192, 158, 112), None, 0.12, 0.12, "dash"),
    "pedestrian":      ((192, 158, 112), None, 0.12, 0.12, "dash"),
}
ROAD_LABELS = {
    "motorway": "Motorway", "motorway_link": "Motorway link",
    "trunk": "Trunk", "trunk_link": "Trunk link",
    "primary": "Primary", "primary_link": "Primary link",
    "secondary": "Secondary", "secondary_link": "Secondary link",
    "tertiary": "Tertiary", "tertiary_link": "Tertiary link",
    "unclassified": "Unclassified", "residential": "Residential",
    "living_street": "Living street", "service": "Service",
    "steps": "Steps", "track": "Track", "path": "Path",
    "footway": "Footway", "cycleway": "Cycleway", "pedestrian": "Pedestrian",
}
# Highway classes actually present in canonical.gpkg from the pinned snapshot
# (counts/lengths measured for Ticket 006; agrees with Ticket 005 audit):
#   residential 20447/6095.87km, track 4464/2428.73, service 8777/1445.36,
#   unclassified 1309/1214.34, path 3559/811.57, tertiary 740/793.38,
#   trunk 372/290.56, secondary 337/269.64, primary 251/172.30,
#   cycleway 74/61.44, footway 169/23.34, trunk_link 152/13.43,
#   primary_link 70/5.12, secondary_link 69/4.51, living_street 19/2.37,
#   pedestrian 16/1.69, tertiary_link 28/1.62, steps 5/0.38.
# No motorway/motorway_link occurs in the AOI (trunk is the highest class),
# so those definitions exist above for completeness but are NOT rendered or
# listed in legends (MAP-003: phantom legend entries are a defect).
PRESENT_HIGHWAY_CLASSES = [
    "trunk", "trunk_link", "primary", "primary_link",
    "secondary", "secondary_link", "tertiary", "tertiary_link",
    "unclassified", "residential", "living_street", "service",
    "track", "path", "footway", "cycleway", "pedestrian", "steps",
]
RENDERED_ROAD_CLASSES = list(PRESENT_HIGHWAY_CLASSES)

# --- WorldCover (ESA WorldCover 10 m 2021 v200, CC BY 4.0) ------------------
# Classes observed inside the AOI (Ticket 003/005 + Ticket 006 rebuild):
# 10,20,30,40,50,60,80,90. Publisher codes 70/95/100 do not occur in the AOI.
# The QGIS paletted renderer keeps the FULL publisher legend (11 classes,
# Ticket 003 contract asserted by tests/test_landcover.py); the three absent
# classes are harmless phantom entries in inland Zimbabwe, as the Ticket 005
# audit recorded. The raster itself is never recoded either way.
WC_CLASSES_PRESENT_IN_AOI = [10, 20, 30, 40, 50, 60, 80, 90]
WC_RENDERER_LEGEND = list(WC_PUBLISHER_LEGEND)
WC_ATTRIBUTION = ("Land cover: \u00a9 ESA WorldCover project 2021 / Contains modified Copernicus Sentinel "
                  "data (2021) processed by ESA WorldCover consortium (ESA WorldCover 10 m 2021 v200, "
                  "CC BY 4.0). Reference year 2021 - not current land cover.")
WC_PRODUCT_LABEL = "ESA WorldCover 10 m 2021 v200 (10 m nominal, reference year 2021)"

# --- Common attribution -----------------------------------------------------
ATTR_OSM = "\u00a9 OpenStreetMap contributors (ODbL 1.0), Geofabrik snapshot 2026-12-30"
ATTR_S2_10M = ("Contains modified Copernicus Sentinel data 2025 (Sentinel-2 Harare 10 m tile, "
               "acquired 2025-08-21\u20132025-08-30; displayed at 40 m overview except layout 02 at native 10 m)")
ATTR_S2_50M = ("Contains modified Copernicus Sentinel data 2025 (Sentinel-2 Zimbabwe 50 m national "
               "product - coarse fringe context only, not 10 m detail)")
ATTR_SRTM = ("SRTM elevation/hillshade (NASA, public domain) via BGS Zimbabwe Open GIS Data "
             "(Zenodo 10.5281/zenodo.17425387, CC BY 4.0 record)")
ATTR_BGS = "BGS Zimbabwe Open GIS Data, Zenodo 10.5281/zenodo.17425387 (CC BY 4.0 record)"
CRS_LABEL = ("CRS: RD_GreaterHarare_TM_v1 - project transverse Mercator, lat_0=-17.85, lon_0=31.10, "
             "k=1, WGS84 (custom TM centred on AOI); units: metres")
# Ticket 007: the MAP-006 eastern gap is closed for the enriched layer by the
# acquired Google source (measured counts in
# docs/reports/BUILDING_FOOTPRINT_INTEGRATION_REPORT.md). The rust WorldCover
# context remains labelled context, never footprints.
EASTERN_ENRICHED_NOTE = ("Eastern buildings (Ticket 007): warm polygons = OSM-origin footprints "
                         "(pinned 2026-12-30, ODbL); teal polygons = Google-only external footprints "
                         "(Google Open Buildings V3, CC BY 4.0, confidence >= 0.755), deduplicated "
                         "against OSM by polygon-overlap/centroid matching (OSM geometry wins; "
                         "see integration report). Rust patches = ESA "
                         "WorldCover 2021 built-up 10 m pixels (context), NOT footprints. Google "
                         "footprints are model-derived roofprints (inference 2023-05), not surveyed "
                         "ground truth.")
EASTERN_GAP_NOTE = EASTERN_ENRICHED_NOTE
ATTR_GOOGLE_OB = ("External footprints: Google Open Buildings V3 tile 193 (Google Research, "
                  "CC BY 4.0 elected from the publisher dual CC BY 4.0/ODbL licence; "
                  "inference 2023-05; enriched layer confidence >= 0.755) - model-derived "
                  "roofprints, not surveyed ground-truth footprints")
# Building symbology (Ticket 007): warm = OSM origin, teal = Google-only external.
BUILDING_OSM_FILL = (224, 206, 184, 235)
BUILDING_OSM_EDGE = (112, 92, 70)
BUILDING_GOOGLE_FILL = (72, 170, 178, 235)
BUILDING_GOOGLE_EDGE = (18, 84, 98)
BUILDING_ORIGIN_LABELS = {
    "osm": "Buildings - OSM origin (ODbL)",
    "google_open_buildings_v3": "Buildings - Google-only external (CC BY 4.0)",
}

# --- Settlement anchors (metric CRS, measured from aoi_info.json) -----------
SETTLEMENT_ANCHORS_METRIC = {
    "Harare": (-5757.6, 2016.5), "Chitungwiza": (-2893.8, -18190.0),
    "Epworth": (6018.9, -4177.5), "Norton": (-42820.9, -2762.4),
    "Ruwa": (14527.2, -5224.4), "Domboshava": (5426.7, 25444.4),
    "Goromonzi": (29263.7, -623.2), "Arcturus": (22919.5, 7393.9),
}
# Hierarchical haloed settlement labels (MAP-005). Sizes are data-defined by
# place class so city/town names dominate at every scale; suburbs stay small.
SETTLEMENT_LABEL_SHOW_EXPR = ("CASE WHEN \"place\" IN ('city','town','village','suburb','neighbourhood') "
                              "THEN 1 ELSE 0 END")
SETTLEMENT_LABEL_SIZE_EXPR = ("CASE WHEN \"place\" = 'city' THEN 15 "
                              "WHEN \"place\" = 'town' THEN 12.5 "
                              "WHEN \"place\" = 'village' THEN 10.5 "
                              "WHEN \"place\" = 'suburb' THEN 7 "
                              "WHEN \"place\" = 'neighbourhood' THEN 6.5 ELSE 0 END")
SETTLEMENT_LABEL_PRIORITY_EXPR = ("CASE WHEN \"place\" = 'city' THEN 10 "
                                  "WHEN \"place\" = 'town' THEN 9 "
                                  "WHEN \"place\" = 'village' THEN 7 "
                                  "WHEN \"place\" = 'suburb' THEN 4 "
                                  "WHEN \"place\" = 'neighbourhood' THEN 3 ELSE 0 END")
SETTLEMENT_LABEL_BUFFER_MM = 1.6
# place -> (marker size mm, RGB)
SETTLEMENT_POINT_STYLES = {
    "city": (3.4, (165, 30, 30)), "town": (2.7, (190, 60, 25)),
    "village": (2.1, (60, 60, 60)), "suburb": (1.5, (90, 90, 90)),
    "neighbourhood": (1.3, (100, 100, 100)), "quarter": (1.3, (100, 100, 100)),
    "locality": (1.2, (110, 110, 110)),
}
SETTLEMENT_POINT_DEFAULT = (1.1, (120, 120, 120))

# --- Canonical layouts --------------------------------------------------------
# extent: metric [xmin, ymin, xmax, ymax]; layer_keys bottom->top draw order.
# Regional/local extents reuse the Ticket 005 audit-panel extents (measured
# centred on the OSM anchors) that were proven to frame every required
# settlement at panel scale.
AOI_EXTENT_PADDED = [-56000, -29500, 39000, 35000]
LAYOUTS = [
    {
        "name": "01_regional_overview",
        "title": "Greater Harare \u2014 Regional Overview (Project AOI v1)",
        "subtitle": "Imagery (10 m tile where available, 50 m fringe context) \u2022 road hierarchy \u2022 railways \u2022 water \u2022 settlements \u2022 AOI",
        "extent": AOI_EXTENT_PADDED, "scale_seg_m": 10000.0,
        "layers": ["imagery50", "imagery", "hydro_water_bodies", "hydro_waterways",
                   "transport_railways", "transport_roads", "settlements_places", "aoi_project_v1"],
        "attribution": ATTR_S2_10M + "\n" + ATTR_S2_50M + " \u2022 Vectors: " + ATTR_OSM + " \u2022 " + ATTR_BGS,
        "note": None,
    },
    {
        "name": "02_central_greater_harare",
        "title": "Central Harare \u2014 Streets and Buildings",
        "subtitle": "Native 10 m Sentinel-2 (B4/B3/B2) \u2022 enriched buildings (OSM + Google, deduplicated) \u2022 roads/POIs \u2022 Harare CBD neighbourhood scale",
        "extent": [-11757, -2983, 2257, 7016], "scale_seg_m": 1000.0,
        "layers": ["imagery10native", "hydro_waterways", "buildings_enriched", "transport_railways",
                   "transport_roads", "pois", "settlements_places"],
        "attribution": ATTR_S2_10M.replace("displayed at 40 m overview except layout 02 at native 10 m", "native 10 m here") + "\nVectors: " + ATTR_OSM + " (snapshot 2026-12-30) in enriched layer. Buildings are source-derived footprints, not verified against imagery.\n" + ATTR_GOOGLE_OB,
        "note": None,
    },
    {
        "name": "03_corridor_map",
        "title": "Wider Region \u2014 Transport Corridors and Terrain",
        "subtitle": "SRTM hillshade base \u2022 cased road hierarchy (incl. link roads) \u2022 railways \u2022 waterways \u2022 settlements \u2022 AOI",
        "extent": AOI_EXTENT_PADDED, "scale_seg_m": 10000.0,
        "layers": ["hillshade", "hydro_waterways", "transport_railways", "transport_roads",
                   "admin_boundaries", "settlements_places", "aoi_project_v1"],
        "attribution": ATTR_SRTM + "\nVectors: " + ATTR_OSM + ". Dashed grey = administrative boundaries (Harare Province etc., OSM-derived).",
        "note": None,
    },
    {
        "name": "04_coverage_data_quality",
        "title": "Coverage / Data Quality \u2014 What Each Raster Actually Covers",
        "subtitle": "Footprint outlines: Sentinel-2 Harare 10 m tile (77.2% of AOI samples) vs 50 m context, SRTM and WorldCover extents",
        "extent": AOI_EXTENT_PADDED, "scale_seg_m": 10000.0,
        "layers": ["hillshade", "coverage_footprints", "settlements_places", "aoi_project_v1"],
        "attribution": ("Valid-data fractions are 500 m-grid AOI samples (scripts/validate.py; Ticket 005 audit): "
                        "10 m imagery 0.772, elevation 1.000, WorldCover 2021 1.000, 50 m context ~1.000.\n"
                        + ATTR_SRTM + "\nLand cover: ESA WorldCover 10 m 2021 v200 (CC BY 4.0) - see layout 05. "
                        "Imagery: Sentinel-2 2025-08-21\u20132025-08-30 (see layout 01)."),
        "note": None,
    },
    {
        "name": "05_landcover_overview",
        "title": "Greater Harare \u2014 Land Cover Overview",
        "subtitle": "ESA WorldCover 10 m 2021 v200 categorical classes (nearest-neighbour, not interpolated) \u2022 roads/water/settlements for orientation",
        "extent": AOI_EXTENT_PADDED, "scale_seg_m": 10000.0,
        "layers": ["landcover", "hydro_waterways", "transport_roads", "settlements_places", "aoi_project_v1"],
        "attribution": WC_ATTRIBUTION + "\nVectors: " + ATTR_OSM + ". Full publisher legend (codes 70/95/100 do not occur in this AOI).",
        "note": None,
    },
    {
        "name": "06_eastern_corridor",
        "title": "Eastern Corridor \u2014 Ruwa, Goromonzi and Arcturus",
        "subtitle": "Enriched building footprints (OSM warm / Google-only teal) \u2022 50 m imagery context (Arcturus also inside the 10 m tile; Goromonzi east of it) \u2022 roads \u2022 settlements \u2022 WorldCover built-up context",
        "extent": [3000, -11500, 40000, 13500], "scale_seg_m": 5000.0,
        "layers": ["imagery50", "imagery", "eastern_builtup", "buildings_enriched", "hydro_waterways",
                   "transport_railways", "transport_roads", "settlements_places", "aoi_project_v1"],
        # (ATTR_S2_10M omitted here: its Copernicus notice is already carried by
        # ATTR_S2_50M above, and the extra line collided with the CRS label.)
        "attribution": ATTR_S2_50M + "\nVectors: " + ATTR_OSM + " \u2022 " + ATTR_GOOGLE_OB + " \u2022 " + WC_ATTRIBUTION,
        "note": EASTERN_ENRICHED_NOTE,
    },
    {
        "name": "07_norton_western_corridor",
        "title": "Western Corridor \u2014 Norton",
        "subtitle": "Norton lies OUTSIDE the Harare 10 m tile: 50 m context imagery \u2022 trunk corridor \u2022 enriched buildings/roads",
        "extent": [-55000, -13000, -29000, 7000], "scale_seg_m": 2000.0,
        "layers": ["imagery50", "buildings_enriched", "hydro_water_bodies", "hydro_waterways",
                   "transport_railways", "transport_roads", "settlements_places", "aoi_project_v1"],
        "attribution": ATTR_S2_50M + "\nVectors: " + ATTR_OSM + ". 50 m pixels cannot resolve individual buildings; building polygons are the enriched layer (OSM + Google deduplicated).\n" + ATTR_GOOGLE_OB,
        "note": None,
    },
    {
        "name": "08_chitungwiza_epworth",
        "title": "Southern Towns \u2014 Chitungwiza and Epworth",
        "subtitle": "40 m display overview of the 10 m tile \u2022 dense enriched building fabric (OSM + Google) \u2022 roads/railways/airport vicinity",
        "extent": [-13500, -22000, 16500, 2000], "scale_seg_m": 2000.0,
        "layers": ["imagery", "buildings_enriched", "hydro_waterways", "transport_railways",
                   "transport_roads", "settlements_places", "aoi_project_v1"],
        "attribution": ATTR_S2_10M + "\nVectors: " + ATTR_OSM + "\n" + ATTR_GOOGLE_OB,
        "note": None,
    },
    {
        "name": "09_domboshava_northern_corridor",
        "title": "Northern Corridor \u2014 Domboshava (Domboshawa)",
        "subtitle": "Northern lobe: 10 m tile in the south, 50 m context in the north \u2022 Bindura-road corridor \u2022 enriched buildings/roads",
        "extent": [-9500, 11000, 20500, 33000], "scale_seg_m": 2000.0,
        "layers": ["imagery50", "imagery", "buildings_enriched", "hydro_water_bodies", "hydro_waterways",
                   "transport_roads", "settlements_places", "aoi_project_v1"],
        "attribution": ATTR_S2_10M + "\n" + ATTR_S2_50M + "\nVectors: " + ATTR_OSM + " (OSM place name: Domboshawa) in enriched layer.\n" + ATTR_GOOGLE_OB,
        "note": None,
    },
    {
        "name": "10_lakes_rural_terrain",
        "title": "Lakes, Rural West and Terrain",
        "subtitle": "SRTM hillshade \u2022 Lake Manyame / Lake Chivero water bodies \u2022 waterways \u2022 rural roads/settlements",
        "extent": [-56000, -20000, -14000, 8000], "scale_seg_m": 5000.0,
        "layers": ["hillshade", "hydro_water_bodies", "hydro_waterways", "transport_roads",
                   "settlements_places", "aoi_project_v1"],
        "attribution": ATTR_SRTM + "\nVectors: " + ATTR_OSM,
        "note": None,
    },
    {
        "name": "11_goromonzi_detail",
        "title": "Goromonzi Detail \u2014 Enriched Building Footprints",
        "subtitle": "Ticket 007: pinned OSM had zero footprints within 3 km of Goromonzi; warm = OSM origin, teal = Google-only external (CC BY 4.0) \u2022 roads/settlements",
        "extent": [25700, -3500, 32800, 2200], "scale_seg_m": 500.0,
        "layers": ["imagery50", "buildings_enriched", "hydro_waterways",
                   "transport_roads", "settlements_places", "aoi_project_v1"],
        "attribution": ATTR_S2_50M + "\nVectors: " + ATTR_OSM + "\n" + ATTR_GOOGLE_OB + ". 50 m pixels cannot resolve individual buildings; polygons are source-derived footprints, not ground truth.",
        "note": EASTERN_ENRICHED_NOTE,
    },
    {
        "name": "12_arcturus_detail",
        "title": "Arcturus Detail \u2014 Enriched Building Footprints",
        "subtitle": "Ticket 007: pinned OSM had zero footprints within 3 km of Arcturus; warm = OSM origin, teal = Google-only external (CC BY 4.0) \u2022 roads/settlements",
        "extent": [19400, 4600, 26400, 10200], "scale_seg_m": 500.0,
        "layers": ["imagery50", "imagery", "buildings_enriched", "hydro_waterways",
                   "transport_railways", "transport_roads", "settlements_places", "aoi_project_v1"],
        "attribution": ATTR_S2_50M + "\n" + ATTR_S2_10M + "\nVectors: " + ATTR_OSM + "\n" + ATTR_GOOGLE_OB + ". Polygons are source-derived footprints, not ground truth.",
        "note": EASTERN_ENRICHED_NOTE,
    },
]
LAYOUT_NAMES = [l["name"] for l in LAYOUTS]


def extent_contains(extent, x, y, margin=0.0):
    return extent[0] + margin <= x <= extent[2] - margin and extent[1] + margin <= y <= extent[3] - margin


def layout_by_name(name):
    return next(l for l in LAYOUTS if l["name"] == name)
