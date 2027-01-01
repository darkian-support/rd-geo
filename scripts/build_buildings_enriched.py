#!/usr/bin/env python3
"""Integrate Google Open Buildings V3 footprints with the canonical OSM
buildings layer (Ticket 007).

Inputs (all preserved/restored, never rewritten):
  - data/derived/canonical.gpkg layer `buildings` (pinned OSM, unchanged)
    and layer `aoi_project_v1` (metric CRS);
  - data/raw/buildings/193_buildings.csv.gz (publisher tile, verified
    against data/building-source-manifest.json before processing);
  - data/raw/buildings/score_thresholds_s2_level_4.csv (publisher
    per-cell precision thresholds).

Outputs appended to data/derived/canonical.gpkg (idempotently recreated):
  - buildings_external_google_v3: valid Google footprints intersecting the
    AOI that meet the confidence policy, with publisher-native fields;
  - buildings_enriched: deduplicated union - every OSM building exactly
    once (origin=osm) plus policy-meeting Google footprints that do not
    duplicate an OSM building (origin=google_open_buildings_v3);
  - building_exclusions: AOI-relevant Google rows rejected for confidence
    or geometry reasons (centroid points, publisher coordinates).

Conflation (deterministic, documented in docs/DATA_MODEL.md): a Google
footprint duplicates an OSM building when overlap_small (intersection /
smaller polygon area, AOI-clipped metric geometries) >= 0.75, or >= 0.50
with centroid agreement (see buildings.is_duplicate_match; best match by
overlap desc, centroid distance asc, OSM reference asc). Measured
same-building pairs in this AOI have IoU 0.42-0.70 yet >=59% overlap of
the smaller polygon, so the overlap/centroid rule (not IoU alone) is
used. OSM geometry
wins for matched pairs (newer, human-mapped pinned snapshot); the Google
row id is retained in the OSM row's duplicate_source_refs and in the
external layer's dup_osm_id/dup_iou. Nearby distinct buildings
(overlap_small near zero) are never merged.

Confidence policy: keep Google footprints with confidence >= the S2
cell's publisher 90%-precision threshold (cell 193: 0.755). Below-
threshold rows are counted row-by-row in building_exclusions; the
publisher tile itself is preserved unchanged in the source bundle.

Coverage statistics (data/derived/building_integration_info.json) use
feature centroids in the metric CRS: 3 km anchor circles (overlapping,
comparable with Ticket 005) and a nearest-anchor subregion partition
(10 km, rural remainder beyond) with 100 m-grid subregion areas.
"""
import csv
import gzip
import json
import math
import os
import sys

from osgeo import ogr, osr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from metric_crs import METRIC_WKT1  # noqa: E402
import buildings as B  # noqa: E402
from verify_building_bundle import verify_buildings  # noqa: E402

ogr.UseExceptions()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DER = os.path.join(ROOT, "data/derived")
CANONICAL = os.path.join(DER, "canonical.gpkg")
AOI_GPKG = os.path.join(DER, "aoi.gpkg")
AOI_INFO = os.path.join(DER, "aoi_info.json")
TILE_PATH = os.path.join(ROOT, "data/raw/buildings", B.TILE_FILENAME)
THR_PATH = os.path.join(ROOT, "data/raw/buildings", B.THRESHOLDS_FILENAME)
MANIFEST = os.path.join(ROOT, "data/building-source-manifest.json")
INFO_OUT = os.path.join(DER, "building_integration_info.json")
GRID_CELL_M = 250.0
BBOX_BUFFER_DEG = 0.05  # centroid prefilter only; exact AOI intersection follows


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def srs4326():
    s = osr.SpatialReference(); s.ImportFromEPSG(4326)
    s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER); return s


def srs_metric():
    s = osr.SpatialReference(); s.ImportFromWkt(METRIC_WKT1)
    s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER); return s


def polygonal_parts(g):
    """Polygon components of a geometry (exploding multi/collection)."""
    if g is None or g.IsEmpty():
        return []
    name = g.GetGeometryName()
    if name == "POLYGON":
        return [g.Clone()]
    if name == "MULTIPOLYGON":
        return [g.GetGeometryRef(i).Clone() for i in range(g.GetGeometryCount())]
    if name == "GEOMETRYCOLLECTION":
        out = []
        for i in range(g.GetGeometryCount()):
            out.extend(polygonal_parts(g.GetGeometryRef(i)))
        return out
    return []


def to_multipolygon(g):
    parts = polygonal_parts(g)
    if not parts:
        return None
    mp = ogr.Geometry(ogr.wkbMultiPolygon)
    for p in parts:
        mp.AddGeometry(p)
    return mp


def iou(a, b):
    """Intersection-over-Union area of two metric geometries (0..1)."""
    if a is None or b is None:
        return 0.0
    inter = a.Intersection(b)
    inter_area = inter.GetArea() if inter is not None and not inter.IsEmpty() else 0.0
    union_area = a.GetArea() + b.GetArea() - inter_area
    if union_area <= 0:
        return 0.0
    return inter_area / union_area


def aoi_boundary_edge_grid(aoi_geom, cell_m=100.0):
    """Grid of AOI boundary segments (conservative near-boundary detector).

    A building whose envelope overlaps no boundary segment cell cannot
    cross the AOI boundary, so a representative-point test decides
    inside/outside exactly, reserving true overlay clipping for the few
    boundary-crossing envelopes. (Per-candidate Intersection against the
    full AOI polygon rebuilds a segment index every call and dominates
    runtime; this keeps results identical to clip-to-AOI for the
    inside/outside decision and uses Intersection near the boundary.)"""
    grid = {}
    seg_id = 0
    for part in polygonal_parts(aoi_geom):
        for ring_i in range(part.GetGeometryCount()):
            ring = part.GetGeometryRef(ring_i)
            n = ring.GetPointCount()
            for i in range(n - 1):
                x1, y1 = ring.GetX(i), ring.GetY(i)
                x2, y2 = ring.GetX(i + 1), ring.GetY(i + 1)
                for gx in range(int(math.floor(min(x1, x2) / cell_m)),
                                int(math.floor(max(x1, x2) / cell_m)) + 1):
                    for gy in range(int(math.floor(min(y1, y2) / cell_m)),
                                    int(math.floor(max(y1, y2) / cell_m)) + 1):
                        grid.setdefault((gx, gy), set()).add(seg_id)
                seg_id += 1
    return grid, cell_m


def envelope_near_boundary(env, grid, cell_m):
    for gx in range(int(math.floor(env[0] / cell_m)), int(math.floor(env[1] / cell_m)) + 1):
        for gy in range(int(math.floor(env[2] / cell_m)), int(math.floor(env[3] / cell_m)) + 1):
            if (gx, gy) in grid:
                return True
    return False


def load_threshold_cells(path, aoi_bbox4326):
    cells = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                g = ogr.CreateGeometryFromWkt(row["geometry"])
            except Exception:
                continue
            if g is None:
                continue
            env = g.GetEnvelope()  # (minx, maxx, miny, maxy)
            # aoi_bbox4326 is (min_lon, max_lon, min_lat, max_lat)
            if env[1] < aoi_bbox4326[0] or env[0] > aoi_bbox4326[1] or \
               env[3] < aoi_bbox4326[2] or env[2] > aoi_bbox4326[3]:
                continue
            cells.append({
                "token": row["s2_token"],
                "geom": g,
                "thr90": float(row[B.CONFIDENCE_THRESHOLD_FIELD]),
                "thr80": float(row["confidence_threshold_80%_precision"]),
                "thr85": float(row["confidence_threshold_85%_precision"]),
            })
    return cells


def threshold_for(lon, lat, cells):
    pt = ogr.Geometry(ogr.wkbPoint); pt.AddPoint(lon, lat)
    for c in cells:
        if c["geom"].Intersects(pt):
            return c
    return None


class Counters:
    """Per-dataset anchor/subregion counters keyed by feature centroid."""

    def __init__(self, anchors_xy):
        self.anchors_xy = anchors_xy
        self.anchor3 = {ds: {a: 0 for a in B.ANCHORS}
                        for ds in ("osm", "google_raw", "google_kept", "enriched")}
        self.sub = {ds: {s: {"count": 0, "area_m2": 0.0, "valid": 0}
                         for s in B.SUBREGIONS}
                    for ds in ("osm", "google_raw", "google_kept", "enriched")}
        self.conf_sub = {s: {"count": 0, "sum": 0.0, "min": None, "max": None,
                             "bins": {"0.755-0.8": 0, "0.8-0.85": 0,
                                      "0.85-0.9": 0, ">=0.9": 0}}
                         for s in B.SUBREGIONS}

    def add(self, dataset, cx, cy, area_m2, valid=True, confidence=None):
        for a in B.ANCHORS:
            ax, ay = self.anchors_xy[a]
            if B.within_radius(cx, cy, ax, ay, B.ANCHOR3KM_RADIUS_M):
                self.anchor3[dataset][a] += 1
        sub = B.assign_subregion(cx, cy, self.anchors_xy)
        cell = self.sub[dataset][sub]
        cell["count"] += 1
        cell["area_m2"] += float(area_m2 or 0.0)
        if valid:
            cell["valid"] += 1
        if confidence is not None and dataset == "google_kept":
            cs = self.conf_sub[sub]
            cs["count"] += 1; cs["sum"] += float(confidence)
            cs["min"] = float(confidence) if cs["min"] is None else min(cs["min"], float(confidence))
            cs["max"] = float(confidence) if cs["max"] is None else max(cs["max"], float(confidence))
            c = float(confidence)
            cs["bins"]["0.755-0.8" if c < 0.8 else "0.8-0.85" if c < 0.85
                       else "0.85-0.9" if c < 0.9 else ">=0.9"] += 1
        return sub


def subregion_areas_km2(aoi_geom, anchors_xy):
    """100 m grid approximation of partition areas inside the AOI."""
    minx, maxx, miny, maxy = aoi_geom.GetEnvelope()  # OGR order (minx, maxx, miny, maxy)
    counts = {s: 0 for s in B.SUBREGIONS}
    y = miny + 50.0
    while y < maxy:
        x = minx + 50.0
        while x < maxx:
            pt = ogr.Geometry(ogr.wkbPoint); pt.AddPoint(x, y)
            if aoi_geom.Contains(pt):
                counts[B.assign_subregion(x, y, anchors_xy)] += 1
            x += 100.0
        y += 100.0
    return {s: c * 0.01 for s, c in counts.items()}  # 100x100 m = 0.01 km2


def create_layer(ds, name, geom_type, fields):
    lyr = ds.CreateLayer(name, srs_metric(), geom_type)
    for fname, ftype, width in fields:
        fd = ogr.FieldDefn(fname, ftype)
        if width:
            fd.SetWidth(width)
        lyr.CreateField(fd)
    return lyr


def set_fields(feat, values):
    for k, v in values.items():
        if v is not None:
            feat.SetField(k, v)


def main():
    for p in (CANONICAL, AOI_GPKG, AOI_INFO, TILE_PATH, THR_PATH, MANIFEST):
        if not os.path.isfile(p):
            fail(f"missing required input: {p}")
    errors, _man = verify_buildings(ROOT, MANIFEST)
    if errors:
        for e in errors:
            print(f"ERROR: building source bundle: {e}", file=sys.stderr)
        fail("building source bundle verification failed")
    aoi_info = json.load(open(AOI_INFO))
    bbox = aoi_info["bbox_4326"]
    aoi_bbox4326 = (bbox["min_lon"], bbox["max_lon"], bbox["min_lat"], bbox["max_lat"])
    ct_4326_metric = osr.CoordinateTransformation(srs4326(), srs_metric())

    def to_metric(geom):
        g = geom.Clone(); g.Transform(ct_4326_metric); return g

    # Anchors in metric CRS.
    anchors_xy = {}
    for name, s in aoi_info["settlements"].items():
        pt = ogr.Geometry(ogr.wkbPoint); pt.AddPoint(s["lon"], s["lat"])
        pt.Transform(ct_4326_metric)
        anchors_xy[name] = (pt.GetX(), pt.GetY())
    # AOI geometry (metric).
    ds_aoi = ogr.Open(AOI_GPKG)
    lyr_aoi = ds_aoi.GetLayerByName("aoi_project_v1")
    lyr_aoi.ResetReading(); _aoi_feat = lyr_aoi.GetNextFeature()
    aoi_geom = _aoi_feat.GetGeometryRef().Clone()
    ds_aoi = None
    edge_grid, edge_cell_m = aoi_boundary_edge_grid(aoi_geom)
    print(f"AOI boundary edge grid cells: {len(edge_grid)}", flush=True)

    counters = Counters(anchors_xy)

    # --- OSM store + grid index -------------------------------------------
    ds = ogr.Open(CANONICAL)
    lyr = ds.GetLayerByName("buildings")
    if lyr is None:
        fail("canonical.gpkg has no 'buildings' layer")
    osm_store = []
    grid = {}
    lyr.ResetReading()
    for f in lyr:
        g = f.GetGeometryRef()
        if g is None or g.IsEmpty():
            continue
        env = g.GetEnvelope()
        idx = len(osm_store)
        osm_store.append({
            "ref": str(f.GetField("osm_id") or ""),
            "wkb": g.ExportToWkb(),
            "building": f.GetField("building"),
            "name": f.GetField("name"),
            "other_tags": f.GetField("other_tags"),
            "area": g.GetArea(),
            "centroid": _centroid_xy(g),
        })
        for gx in range(int(math.floor(env[0] / GRID_CELL_M)), int(math.floor(env[1] / GRID_CELL_M)) + 1):
            for gy in range(int(math.floor(env[2] / GRID_CELL_M)), int(math.floor(env[3] / GRID_CELL_M)) + 1):
                grid.setdefault((gx, gy), []).append(idx)
    ds = None
    print(f"OSM buildings in store: {len(osm_store)}")
    for e in osm_store:
        if e["centroid"]:
            counters.add("osm", e["centroid"][0], e["centroid"][1], e["area"])

    # --- Google stream ------------------------------------------------------
    cells = load_threshold_cells(THR_PATH, (aoi_bbox4326[0] - 1, aoi_bbox4326[1] + 1,
                                            aoi_bbox4326[2] - 1, aoi_bbox4326[3] + 1))
    print(f"threshold cells near AOI: {len(cells)}")
    prefilter = (aoi_bbox4326[0] - BBOX_BUFFER_DEG, aoi_bbox4326[2] - BBOX_BUFFER_DEG,
                 aoi_bbox4326[1] + BBOX_BUFFER_DEG, aoi_bbox4326[3] + BBOX_BUFFER_DEG)
    kept = []
    exclusions = []
    stats = {"tile_rows_total": 0, "bbox_candidates": 0,
             "bbox_candidates_outside_aoi": 0, "invalid_before_repair": 0,
             "repaired": 0, "invalid_geometry": 0, "invalid_confidence": 0,
             "no_threshold_cell": 0, "below_threshold": 0,
             "google_raw_valid_aoi": 0, "google_kept": 0}
    with gzip.open(TILE_PATH, "rt", newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row_index, row in enumerate(reader):
            stats["tile_rows_total"] += 1
            try:
                lon = float(row["longitude"]); lat = float(row["latitude"])
            except (TypeError, ValueError, KeyError):
                continue
            if not (prefilter[0] <= lon <= prefilter[2] and prefilter[1] <= lat <= prefilter[3]):
                continue
            stats["bbox_candidates"] += 1
            centroid_metric = None

            def centroid_point_metric():
                pt = ogr.Geometry(ogr.wkbPoint); pt.AddPoint(lon, lat)
                pt.Transform(ct_4326_metric)
                return pt

            def note_in_aoi_centroid():
                pt = centroid_point_metric()
                return aoi_geom.Contains(pt) or aoi_geom.Intersects(pt)

            try:
                confidence = float(row["confidence"])
            except (TypeError, ValueError, KeyError):
                stats["invalid_confidence"] += 1
                if note_in_aoi_centroid():
                    exclusions.append((row_index, row.get("full_plus_code"), None,
                                       None, None, "invalid_confidence", lat, lon))
                continue
            try:
                g4326 = ogr.CreateGeometryFromWkt(row["geometry"])
            except Exception:
                g4326 = None
            if g4326 is None or g4326.IsEmpty() or not polygonal_parts(g4326):
                stats["invalid_geometry"] += 1
                if note_in_aoi_centroid():
                    exclusions.append((row_index, row.get("full_plus_code"), confidence,
                                       None, None, "invalid_geometry", lat, lon))
                continue
            g = to_metric(g4326)
            if not g.IsValid():
                stats["invalid_before_repair"] += 1
                repaired = g.MakeValid()
                parts = polygonal_parts(repaired)
                if not parts:
                    stats["invalid_geometry"] += 1
                    if note_in_aoi_centroid():
                        exclusions.append((row_index, row.get("full_plus_code"), confidence,
                                           None, None, "invalid_geometry", lat, lon))
                    continue
                stats["repaired"] += 1
                mp = ogr.Geometry(ogr.wkbMultiPolygon)
                for p in parts:
                    mp.AddGeometry(p)
                g = mp
            env_g = g.GetEnvelope()
            if not envelope_near_boundary(env_g, edge_grid, edge_cell_m):
                # No AOI boundary segment can cross this envelope: the
                # representative point (guaranteed inside the footprint)
                # decides inside/outside exactly; no clipping needed.
                rep = g.PointOnSurface()
                if rep is None or not aoi_geom.Contains(rep):
                    stats["bbox_candidates_outside_aoi"] += 1
                    continue
                clipped = to_multipolygon(g)
            else:
                inter = g.Intersection(aoi_geom)
                if inter is None or inter.IsEmpty() or not polygonal_parts(inter):
                    stats["bbox_candidates_outside_aoi"] += 1
                    continue
                clipped = to_multipolygon(inter)
            cen = clipped.Centroid()
            cx, cy = cen.GetX(), cen.GetY()
            stats["google_raw_valid_aoi"] += 1
            counters.add("google_raw", cx, cy, clipped.GetArea())
            cell = threshold_for(lon, lat, cells)
            if cell is None:
                stats["no_threshold_cell"] += 1
                exclusions.append((row_index, row.get("full_plus_code"), confidence,
                                   None, None, "no_threshold_cell", lat, lon))
                continue
            if not B.meets_confidence(confidence, cell["thr90"]):
                stats["below_threshold"] += 1
                exclusions.append((row_index, row.get("full_plus_code"), confidence,
                                   cell["thr90"], cell["token"],
                                   "confidence_below_cell90_precision_threshold", lat, lon))
                continue
            stats["google_kept"] += 1
            counters.add("google_kept", cx, cy, clipped.GetArea(), confidence=confidence)
            try:
                pub_area = float(row["area_in_meters"])
            except (TypeError, ValueError):
                pub_area = None
            kept.append({
                "row_index": row_index, "plus_code": row.get("full_plus_code"),
                "confidence": confidence, "threshold90": cell["thr90"],
                "token": cell["token"], "publisher_area": pub_area,
                "lat": lat, "lon": lon, "wkb": clipped.ExportToWkb(),
                "area": clipped.GetArea(), "centroid": (cx, cy),
                "envelope": clipped.GetEnvelope(),
            })
            if row_index % 500000 == 0 and row_index:
                print(f"  ...row {row_index}: kept {len(kept)}", flush=True)
    print(f"Google kept: {len(kept)}; exclusions stored: {len(exclusions)}")

    # --- Deduplication vs OSM (overlap/centroid rule, OSM wins) -----------
    google_match = {}
    osm_dups = {}
    iou_sum = 0.0; iou_min = None; iou_max = 0.0
    for item in kept:
        env = item["envelope"]
        cand_idx = set()
        for gx in range(int(math.floor(env[0] / GRID_CELL_M)), int(math.floor(env[1] / GRID_CELL_M)) + 1):
            for gy in range(int(math.floor(env[2] / GRID_CELL_M)), int(math.floor(env[3] / GRID_CELL_M)) + 1):
                cand_idx.update(grid.get((gx, gy), []))
        if not cand_idx:
            continue
        ggeom = ogr.CreateGeometryFromWkb(item["wkb"])
        gc_x, gc_y = item["centroid"]
        cands = []
        for idx in cand_idx:
            ogeom = ogr.CreateGeometryFromWkb(osm_store[idx]["wkb"])
            if not ggeom.Intersects(ogeom):
                continue
            inter = ggeom.Intersection(ogeom)
            inter_area = inter.GetArea() if inter is not None and not inter.IsEmpty() else 0.0
            if inter_area <= 0:
                continue
            min_area = min(item["area"], osm_store[idx]["area"])
            overlap_small = inter_area / min_area if min_area > 0 else 0.0
            oc = osm_store[idx]["centroid"]
            dist = math.hypot(gc_x - oc[0], gc_y - oc[1]) if oc else float("inf")
            union_area = item["area"] + osm_store[idx]["area"] - inter_area
            v = inter_area / union_area if union_area > 0 else 0.0
            cands.append((overlap_small, dist, min_area, v, osm_store[idx]["ref"]))
        best = B.choose_match(cands)
        if best is not None:
            _ov, _dist, _min_area, v, ref = best
            google_match[item["row_index"]] = (ref, v)
            osm_dups.setdefault(ref, []).append((item["row_index"], v))
            iou_sum += v
            iou_min = v if iou_min is None else min(iou_min, v)
            iou_max = max(iou_max, v)
    for ref in osm_dups:
        osm_dups[ref].sort()
    matched_osm = len(osm_dups)
    print(f"dedup: google matched {len(google_match)} rows to {matched_osm} OSM buildings")

    # --- Write layers ---------------------------------------------------------
    ds = ogr.Open(CANONICAL, 1)
    for lname in (B.EXTERNAL_LAYER, B.ENRICHED_LAYER, B.EXCLUSIONS_LAYER):
        for i in range(ds.GetLayerCount()):
            if ds.GetLayerByIndex(i).GetName() == lname:
                ds.DeleteLayer(i)
                break
    ext_fields = [
        ("feature_id", ogr.OFTString, 48), ("source_dataset", ogr.OFTString, 64),
        ("source_release", ogr.OFTString, 32), ("source_row_index", ogr.OFTInteger64, 0),
        ("plus_code", ogr.OFTString, 32), ("confidence", ogr.OFTReal, 0),
        ("threshold_90", ogr.OFTReal, 0), ("s2_token", ogr.OFTString, 16),
        ("publisher_area_m2", ogr.OFTReal, 0), ("centroid_lat", ogr.OFTReal, 0),
        ("centroid_lon", ogr.OFTReal, 0), ("area_m2", ogr.OFTReal, 0),
        ("source_licence", ogr.OFTString, 80), ("source_date", ogr.OFTString, 32),
        ("dup_osm_id", ogr.OFTString, 64), ("dup_iou", ogr.OFTReal, 0),
    ]
    enl_fields = [
        ("feature_id", ogr.OFTString, 64), ("origin", ogr.OFTString, 32),
        ("source_dataset", ogr.OFTString, 64), ("source_release", ogr.OFTString, 32),
        ("source_feature_id", ogr.OFTString, 64), ("source_refs", ogr.OFTString, 0),
        ("confidence", ogr.OFTReal, 0), ("confidence_policy", ogr.OFTString, 64),
        ("source_licence", ogr.OFTString, 80), ("source_date", ogr.OFTString, 32),
        ("dedup_status", ogr.OFTString, 40), ("duplicate_source_refs", ogr.OFTString, 0),
        ("area_m2", ogr.OFTReal, 0), ("plus_code", ogr.OFTString, 32),
        ("google_area_m2", ogr.OFTReal, 0), ("osm_building", ogr.OFTString, 64),
        ("osm_name", ogr.OFTString, 255), ("source_payload", ogr.OFTString, 0),
    ]
    exc_fields = [
        ("feature_id", ogr.OFTString, 48), ("source_dataset", ogr.OFTString, 64),
        ("source_row_index", ogr.OFTInteger64, 0), ("plus_code", ogr.OFTString, 32),
        ("confidence", ogr.OFTReal, 0), ("threshold_90", ogr.OFTReal, 0),
        ("s2_token", ogr.OFTString, 16), ("reason", ogr.OFTString, 64),
    ]
    lyr_ext = create_layer(ds, B.EXTERNAL_LAYER, ogr.wkbMultiPolygon, ext_fields)
    lyr_enr = create_layer(ds, B.ENRICHED_LAYER, ogr.wkbMultiPolygon, enl_fields)
    lyr_exc = create_layer(ds, B.EXCLUSIONS_LAYER, ogr.wkbPoint25D, exc_fields)
    defn_ext, defn_enr, defn_exc = lyr_ext.GetLayerDefn(), lyr_enr.GetLayerDefn(), lyr_exc.GetLayerDefn()

    # Bulk writes run in one transaction per layer: without this the GPKG
    # driver commits per feature and 2.4M inserts take ~1 hour of journal
    # churn on this runner; with it they complete in well under a minute.
    ds.StartTransaction()
    for item in kept:
        f = ogr.Feature(defn_ext)
        ref, v = google_match.get(item["row_index"], (None, None))
        set_fields(f, {
            "feature_id": B.stable_google_id(item["row_index"]),
            "source_dataset": B.GOOGLE_DATASET_LABEL,
            "source_release": B.PRODUCT_VERSION,
            "source_row_index": item["row_index"],
            "plus_code": item["plus_code"],
            "confidence": item["confidence"],
            "threshold_90": item["threshold90"],
            "s2_token": item["token"],
            "publisher_area_m2": item["publisher_area"],
            "centroid_lat": item["lat"],
            "centroid_lon": item["lon"],
            "area_m2": item["area"],
            "source_licence": B.LICENCE_ELECTED,
            "source_date": B.SOURCE_DATE_GOOGLE,
            "dup_osm_id": (B.stable_osm_id(ref) if ref else None),
            "dup_iou": v,
        })
        f.SetGeometry(ogr.CreateGeometryFromWkb(item["wkb"]))
        lyr_ext.CreateFeature(f); f = None
    ds.CommitTransaction()
    print(f"wrote {B.EXTERNAL_LAYER}", flush=True)

    ds.StartTransaction()
    osm_refs_seen = set()
    for e in osm_store:
        ref = e["ref"]
        fid = B.stable_osm_id(ref) if ref else None
        dups = osm_dups.get(ref, [])
        dup_ids = [B.stable_google_id(r) for r, _v in dups]
        dup_refs = ";".join(dup_ids)
        refs = ";".join(([fid] if fid else []) + dup_ids)
        f = ogr.Feature(defn_enr)
        set_fields(f, {
            "feature_id": fid,
            "origin": B.ORIGIN_OSM,
            "source_dataset": B.OSM_DATASET_LABEL,
            "source_release": "geofabrik-zimbabwe-261230",
            "source_feature_id": ref or None,
            "source_refs": refs or None,
            "confidence_policy": "osm_source_layer_unchanged",
            "source_licence": "ODbL-1.0",
            "source_date": B.SOURCE_DATE_OSM,
            "dedup_status": ("osm_preferred_duplicate_of_google" if dup_ids else "osm_only"),
            "duplicate_source_refs": dup_refs or None,
            "area_m2": e["area"],
            "osm_building": e["building"],
            "osm_name": e["name"],
            "source_payload": e["other_tags"],
        })
        f.SetGeometry(ogr.CreateGeometryFromWkb(e["wkb"]))
        lyr_enr.CreateFeature(f); f = None
        if fid:
            osm_refs_seen.add(fid)
        if e["centroid"]:
            counters.add("enriched", e["centroid"][0], e["centroid"][1], e["area"])

    google_only = 0
    for item in kept:
        if item["row_index"] in google_match:
            continue
        google_only += 1
        fid = B.stable_google_id(item["row_index"])
        payload = json.dumps({
            "latitude": item["lat"], "longitude": item["lon"],
            "area_in_meters": item["publisher_area"],
            "confidence": item["confidence"],
            "full_plus_code": item["plus_code"],
            "s2_token": item["token"],
            "confidence_threshold_90pct_precision": item["threshold90"],
        }, sort_keys=True)
        f = ogr.Feature(defn_enr)
        set_fields(f, {
            "feature_id": fid,
            "origin": B.ORIGIN_GOOGLE,
            "source_dataset": B.GOOGLE_DATASET_LABEL,
            "source_release": B.PRODUCT_VERSION,
            "source_feature_id": fid,
            "source_refs": fid,
            "confidence": item["confidence"],
            "confidence_policy": "google_ge_cell90_precision_threshold",
            "source_licence": B.LICENCE_ELECTED,
            "source_date": B.SOURCE_DATE_GOOGLE,
            "dedup_status": "google_only",
            "area_m2": item["area"],
            "plus_code": item["plus_code"],
            "google_area_m2": item["publisher_area"],
            "source_payload": payload,
        })
        f.SetGeometry(ogr.CreateGeometryFromWkb(item["wkb"]))
        lyr_enr.CreateFeature(f); f = None
        counters.add("enriched", item["centroid"][0], item["centroid"][1], item["area"])
    ds.CommitTransaction()
    print(f"wrote {B.ENRICHED_LAYER}", flush=True)

    ds.StartTransaction()
    for (row_index, plus_code, confidence, thr, token, reason, lat, lon) in exclusions:
        f = ogr.Feature(defn_exc)
        set_fields(f, {
            "feature_id": B.stable_google_id(row_index),
            "source_dataset": B.GOOGLE_DATASET_LABEL,
            "source_row_index": row_index,
            "plus_code": plus_code,
            "confidence": confidence,
            "threshold_90": thr,
            "s2_token": token,
            "reason": reason,
        })
        pt = ogr.Geometry(ogr.wkbPoint); pt.AddPoint(lon, lat)
        pt.Transform(ct_4326_metric)
        f.SetGeometry(pt)
        lyr_exc.CreateFeature(f); f = None
    ds.CommitTransaction()
    print(f"wrote {B.EXCLUSIONS_LAYER}", flush=True)
    ds = None

    # --- Coverage summaries ---------------------------------------------------
    areas = subregion_areas_km2(aoi_geom, anchors_xy)
    subregions = {}
    for s in B.SUBREGIONS:
        enr = counters.sub["enriched"][s]
        origin_counts = {"osm": 0, "google_open_buildings_v3": 0}
        # origin split per subregion is derived below from enriched totals:
        # osm subregion count is counters.sub['osm'][s]; google-only is the rest.
        origin_counts["osm"] = counters.sub["osm"][s]["count"]
        origin_counts["google_open_buildings_v3"] = max(
            0, enr["count"] - origin_counts["osm"])
        cs = counters.conf_sub[s]
        subregions[s] = {
            "subregion_area_km2_grid100m": round(areas.get(s, 0.0), 4),
            "osm": counters.sub["osm"][s],
            "google_raw_valid_aoi": counters.sub["google_raw"][s],
            "google_kept": counters.sub["google_kept"][s],
            "enriched": enr,
            "enriched_origin_counts": origin_counts,
            "enriched_density_per_km2": (round(enr["count"] / areas[s], 3)
                                           if areas.get(s) else None),
            "google_kept_confidence": {
                "count": cs["count"],
                "mean": (round(cs["sum"] / cs["count"], 4) if cs["count"] else None),
                "min": cs["min"], "max": cs["max"],
                "bins": cs["bins"],
            },
        }
    info = {
        "generated_by": "scripts/build_buildings_enriched.py",
        "inputs": {
            "canonical_gpkg": "data/derived/canonical.gpkg (buildings layer unchanged)",
            "google_tile": f"data/raw/buildings/{B.TILE_FILENAME}",
            "thresholds": f"data/raw/buildings/{B.THRESHOLDS_FILENAME}",
            "building_bundle_id": _man.get("bundle_id"),
            "aoi_area_km2": aoi_info.get("area_km2"),
        },
        "confidence_policy": {
            "rule": ("keep Google footprints with confidence >= publisher "
                     "90%-precision threshold for their S2 cell "
                     f"({B.CONFIDENCE_THRESHOLD_FIELD}); AOI cell 193 threshold "
                     f"{B.CELL193_THRESHOLDS['confidence_threshold_90pct_precision']}"),
            "cell_thresholds_193": B.CELL193_THRESHOLDS,
        },
        "dedup_policy": {
            "rule": ("Google footprint duplicates an OSM building when "
                     "overlap_small (intersection/smaller area on AOI-clipped "
                     "metric geometries) >= 0.75, or >= 0.50 with centroid "
                     "distance <= max(3 m, 0.10*sqrt(min_area_m2)); best match "
                     "by overlap desc, distance asc, OSM ref asc; OSM geometry "
                     "preferred; Google row retained in duplicate_source_refs "
                     "and external dup_osm_id"),
            "overlap_min": B.MATCH_OVERLAP_MIN,
            "overlap_strong": B.MATCH_OVERLAP_STRONG,
            "centroid_base_m": B.MATCH_CENTROID_BASE_M,
            "centroid_area_fraction": B.MATCH_CENTROID_AREA_FRACTION,
            "google_rows_matched": len(google_match),
            "osm_buildings_with_google_duplicate": matched_osm,
            "matched_iou_mean": (round(iou_sum / len(google_match), 4) if google_match else None),
            "matched_iou_min": (round(iou_min, 4) if iou_min is not None else None),
            "matched_iou_max": (round(iou_max, 4) if google_match else None),
        },
        "counts": {
            **stats,
            "osm_buildings_canonical": len(osm_store),
            "google_only_in_enriched": google_only,
            "enriched_total": len(osm_store) + google_only,
            "exclusions_in_layer": len(exclusions),
        },
        "anchor_3km_centroid_counts": counters.anchor3,
        "subregions": subregions,
        "subregion_method": ("feature centroid assigned to nearest settlement "
                             "anchor when within 10000 m, else rural_remainder; "
                             "subregion AOI areas from 100 m grid centres inside "
                             "the AOI polygon (approximation)"),
        "layers": {
            B.EXTERNAL_LAYER: len(kept),
            B.ENRICHED_LAYER: len(osm_store) + google_only,
            B.EXCLUSIONS_LAYER: len(exclusions),
        },
        "licences": {
            "osm_rows": "ODbL-1.0 (OpenStreetMap contributors, Geofabrik snapshot 2026-12-30)",
            "google_rows": "CC BY 4.0 (elected from publisher dual CC BY 4.0 / ODbL v1.0)",
        },
    }
    with open(INFO_OUT, "w") as fh:
        json.dump(info, fh, indent=1); fh.write("\n")
    print(f"enriched total: {info['counts']['enriched_total']} "
          f"(osm {len(osm_store)} + google_only {google_only})")
    print(f"anchor 3km enriched Goromonzi={counters.anchor3['enriched']['Goromonzi']} "
          f"Arcturus={counters.anchor3['enriched']['Arcturus']}")
    print(f"wrote {INFO_OUT}")


def _centroid_xy(g):
    try:
        c = g.Centroid()
        return (c.GetX(), c.GetY()) if c is not None else None
    except Exception:
        return None


if __name__ == "__main__":
    main()
