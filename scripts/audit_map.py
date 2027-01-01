#!/usr/bin/env python3
"""Ticket 005 audit checks over the canonical Greater Harare products.

Read-only: opens data/derived/canonical.gpkg + rasters with GDAL/OGR and
writes data/derived/audit_checks.json. It never modifies canonical data,
the AOI, the QGIS project, or the five canonical exports.

Graph construction (documented rules):
- Nodes are vertices snapped to a 1 m grid (round(x), round(y) in the
  metric CRS). Consecutive vertices within a geometry part are unioned.
- Multi-part geometries contribute one chain per part.
- Crossings without a shared snapped vertex are NOT connected
  (planar-graph assumption); bridges/tunnels are not special-cased and
  oneway direction is ignored (undirected connectivity only).
- Two class sets are reported: ``major`` (motorway/trunk/primary/
  secondary) and ``routable`` (major + tertiary/unclassified/
  residential/living_street/service). Tracks/paths are excluded from
  both, so isolated footways do not count as disconnect defects.
"""
import json
import math
import os
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DER = os.path.join(ROOT, "data/derived")
GPKG = os.path.join(DER, "canonical.gpkg")
OUT = os.path.join(DER, "audit_checks.json")

# Required settlements: OSM node ids recorded in docs/GEOGRAPHIC_SCOPE.md.
REQUIRED = [
    ("Harare", "282335934"), ("Chitungwiza", "3049269847"),
    ("Epworth", "2617611732"), ("Norton", "3802043943"),
    ("Ruwa", "4092359007"), ("Domboshawa (Domboshava)", "5614929209"),
    ("Goromonzi", "4226449008"), ("Arcturus", "4226449007"),
]
MAJOR = {"motorway", "trunk", "primary", "secondary"}
ROUTABLE = MAJOR | {"tertiary", "unclassified", "residential",
                    "living_street", "service"}
RASTERS = [
    "elevation_srtm_aoi.tif", "hillshade_srtm_aoi.tif",
    "imagery_sentinel2_harare10m_aoi.tif",
    "imagery_sentinel2_harare10m_rgb8.tif",
    "imagery_sentinel2_zimbabwe50m_rgb8.tif",
    "landcover_esa_worldcover_2021_v200_aoi.tif",
]


def snap(x, y, grid=1.0):
    """Pure helper (unit-tested): snap a coordinate to the audit grid."""
    return (round(x / grid) * grid, round(y / grid) * grid)


class UnionFind:
    """Pure helper (unit-tested): minimal union-find."""

    def __init__(self):
        self.parent = {}

    def find(self, a):
        p = self.parent.setdefault(a, a)
        if p != a:
            self.parent[a] = self.find(p)
            return self.parent[a]
        return p

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def parts_of(geom):
    """Yield line parts (lists of (x, y)) from a line/multiline geometry."""
    if geom is None or geom.IsEmpty():
        return
    t = geom.GetGeometryName().upper()
    if "LINESTRING" in t and "MULTI" not in t:
        yield [(geom.GetX(i), geom.GetY(i)) for i in range(geom.GetPointCount())]
    elif "MULTI" in t:
        for j in range(geom.GetGeometryCount()):
            part = geom.GetGeometryRef(j)
            if part.GetPointCount() >= 2:
                yield [(part.GetX(i), part.GetY(i)) for i in range(part.GetPointCount())]


def graph_stats(features, snap_grid=1.0):
    """features: list of dicts {classes:set/str, parts, length_m, fid, cls, name}."""
    uf = UnionFind()
    degree = Counter()
    comp_len = defaultdict(float)
    comp_feats = defaultdict(set)
    total_len = 0.0
    for f in features:
        total_len += f["length_m"]
        roots = set()
        for part in f["parts"]:
            pts = [snap(x, y, snap_grid) for x, y in part]
            for a, b in zip(pts, pts[1:]):
                if a != b:
                    uf.union(a, b)
                    degree[a] += 1
                    degree[b] += 1
            if pts:
                roots.add(uf.find(pts[0]))
        for r in roots:
            comp_feats[r].add(f["fid"])
    # attribute length/features to the component of the feature's first vertex
    # (roots change as later features union earlier ones, so do this last)
    comp_feats = defaultdict(set)
    for f in features:
        if f["parts"] and f["parts"][0]:
            r = uf.find(snap(*f["parts"][0][0], grid=snap_grid))
            comp_len[r] += f["length_m"]
            comp_feats[r].add(f["fid"])
    comps = sorted(comp_len.items(), key=lambda kv: -kv[1])
    return {
        "n_features": len(features),
        "total_length_km": round(total_len / 1000.0, 2),
        "n_components": len(comps),
        "largest_component_km": round(comps[0][1] / 1000.0, 2) if comps else 0.0,
        "largest_share_pct": round(100.0 * comps[0][1] / total_len, 2) if comps and total_len else 0.0,
        "components_ge_1km": sum(1 for _, v in comps if v >= 1000),
        "components_ge_5km": sum(1 for _, v in comps if v >= 5000),
        "_uf": uf, "_degree": degree, "_comps": comps, "_comp_feats": comp_feats,
    }


def main():
    from osgeo import gdal, ogr

    result = {"tool": {"gdal": gdal.VersionInfo("VERSION_NUM")}}
    ds = ogr.Open(GPKG)
    assert ds is not None, "canonical.gpkg missing - run pipeline first"

    def layer(name):
        return ds.GetLayerByName(name)

    result["layers"] = {}
    aoi_geom = None
    for lyr_name in ["aoi_project_v1", "admin_boundaries", "settlements_places",
                     "transport_roads", "transport_railways", "buildings",
                     "hydro_waterways", "hydro_water_bodies",
                     "landuse_natural", "pois"]:
        lyr = layer(lyr_name)
        fields = [lyr.GetLayerDefn().GetFieldDefn(i).GetNameRef()
                  for i in range(lyr.GetLayerDefn().GetFieldCount())]
        info = {"fields": fields, "feature_count": lyr.GetFeatureCount(),
                "invalid": 0, "empty": 0, "null_name": 0,
                "dup_canon_source_id": 0, "geom_types": Counter()}
        canon = Counter(); osm_ids = Counter()
        lyr.ResetReading()
        for f in lyr:
            g = f.GetGeometryRef()
            info["geom_types"][g.GetGeometryName() if g else "None"] += 1
            if g is None or g.IsEmpty():
                info["empty"] += 1
            elif not g.IsValid():
                info["invalid"] += 1
            if "name" in fields:
                v = f.GetField("name")
                if v is None or str(v).strip() == "":
                    info["null_name"] += 1
            if "canon_source_id" in fields:
                canon[f.GetField("canon_source_id")] += 1
            if "osm_id" in fields:
                _oid = f.GetField("osm_id")
                if _oid not in (None, ""):
                    osm_ids[str(_oid)] += 1
            if lyr_name == "aoi_project_v1" and g is not None:
                aoi_geom = g.Clone()
        info["dup_canon_source_id"] = sum(1 for c in canon.values() if c > 1)
        info["dup_osm_id_values"] = sum(1 for c in osm_ids.values() if c > 1)
        info["distinct_canon_source_id"] = len(canon)
        info["geom_types"] = dict(info["geom_types"])
        result["layers"][lyr_name] = info

    # --- AOI + required settlements ---
    _gt = aoi_geom.GetGeometryName()
    aoi = {"valid": aoi_geom.IsValid(), "is_empty": aoi_geom.IsEmpty(),
           "geom_type": _gt,
           "parts": aoi_geom.GetGeometryCount() if "Multi" in _gt else 1,
           "interior_rings": aoi_geom.GetRingCount() - 1 if "Multi" not in _gt and hasattr(aoi_geom, "GetRingCount") else None,
           "area_km2": round(aoi_geom.GetArea() / 1e6, 4)}
    env = aoi_geom.GetEnvelope()
    aoi["bbox_metric_m"] = [round(v, 1) for v in env]
    boundary = aoi_geom.Boundary()
    aoi["min_boundary_margin_m"] = {}
    settlements = {}
    lyr = layer("settlements_places")
    lyr.ResetReading()
    for f in lyr:
        oid = str(f.GetField("osm_id")) if "osm_id" in [lyr.GetLayerDefn().GetFieldDefn(i).GetNameRef() for i in range(lyr.GetLayerDefn().GetFieldCount())] else None
        settlements[f.GetFID()] = f
    by_osm = {}
    lyr.ResetReading()
    for f in lyr:
        by_osm[str(f.GetField("osm_id"))] = f
    req = []
    anchors = {}
    for label, oid in REQUIRED:
        f = by_osm.get(oid)
        if f is None:
            req.append({"settlement": label, "osm_id": oid, "found": False})
            continue
        g = f.GetGeometryRef()
        inside = g.Within(aoi_geom) or aoi_geom.Contains(g)
        margin = boundary.Distance(g)
        anchors[label] = (g.GetX(), g.GetY())
        req.append({"settlement": label, "osm_id": oid, "found": True,
                    "name_in_layer": f.GetField("name"), "place": f.GetField("place"),
                    "inside_aoi": bool(inside), "boundary_margin_m": round(margin, 1),
                    "x_m": round(g.GetX(), 1), "y_m": round(g.GetY(), 1)})
    aoi["required_settlements"] = req
    aoi["min_boundary_margin_m"] = {k: v["boundary_margin_m"] for k, v in
                                    [(r["settlement"], r) for r in req if r.get("found")]}
    # settlement hierarchy + naming
    place_counts = Counter()
    lyr.ResetReading()
    for f in lyr:
        place_counts[f.GetField("place") or "(null)"] += 1
    aoi["place_class_counts"] = dict(place_counts.most_common())
    result["aoi"] = aoi

    # --- Roads: counts/lengths by class, names, graphs ---
    road_feats = []
    by_class = defaultdict(lambda: {"n": 0, "length_km": 0.0, "unnamed_n": 0, "unnamed_km": 0.0})
    lyr = layer("transport_roads")
    lyr.ResetReading()
    for f in lyr:
        g = f.GetGeometryRef()
        if g is None or g.IsEmpty():
            continue
        cls = f.GetField("highway") or "(null)"
        length = g.Length()
        c = by_class[cls]
        c["n"] += 1
        c["length_km"] += length / 1000.0
        nm = f.GetField("name")
        unnamed = nm is None or str(nm).strip() == ""
        if unnamed:
            c["unnamed_n"] += 1
            c["unnamed_km"] += length / 1000.0
        road_feats.append({"fid": f.GetFID(), "cls": cls, "length_m": length,
                           "name": nm, "parts": list(parts_of(g))})
    result["roads_by_class"] = {k: {"n": v["n"], "length_km": round(v["length_km"], 2),
                                    "unnamed_n": v["unnamed_n"],
                                    "unnamed_km": round(v["unnamed_km"], 2)}
                                for k, v in sorted(by_class.items(), key=lambda kv: -kv[1]["length_km"])}
    graphs = {}
    for gname, classes in [("major", MAJOR), ("routable", ROUTABLE)]:
        subset = [f for f in road_feats if f["cls"] in classes]
        meme = {f["fid"]: f for f in subset}
        st = graph_stats(subset)
        comp_info = []
        for root_, length_m in st["_comps"][:12]:
            fids = st["_comp_feats"].get(root_, set())
            # component bbox from its features
            xs, ys = [], []
            top_cls = Counter()
            for fid in list(fids)[:2000]:
                ff = meme.get(fid)
                if ff:
                    top_cls[ff["cls"]] += 1
                    for part in ff["parts"]:
                        for x, y in part[::max(1, len(part) // 20)]:
                            xs.append(x); ys.append(y)
            comp_info.append({
                "length_km": round(length_m / 1000.0, 2),
                "n_features": len(fids),
                "dominant_classes": top_cls.most_common(3),
                "bbox_metric_m": [round(min(xs), 0), round(min(ys), 0),
                                  round(max(xs), 0), round(max(ys), 0)] if xs else None,
            })
        graphs[gname] = {k: v for k, v in st.items() if not k.startswith("_")}
        graphs[gname]["largest_components"] = comp_info
        # degree-1 nodes (dead ends) for this graph, interior ones flagged
        deg1 = [pt for pt, d in st["_degree"].items() if d == 1]
        interior = 0
        examples = []
        for pt in deg1:
            p = ogr.Geometry(ogr.wkbPoint)
            p.AddPoint(pt[0], pt[1])
            if aoi_geom.Contains(p) and boundary.Distance(p) > 500:
                interior += 1
                if len(examples) < 8:
                    examples.append([round(pt[0], 0), round(pt[1], 0)])
        graphs[gname]["degree1_nodes"] = len(deg1)
        graphs[gname]["degree1_interior_gt500m_from_aoi_boundary"] = interior
        graphs[gname]["degree1_interior_examples_xy_m"] = examples
    result["road_graphs"] = graphs

    # distance from each required anchor to nearest major road / any road
    lyr = layer("transport_roads")
    for dist_key, classes in [("major", MAJOR), ("any", None)]:
        nearest = {}
        for label, (ax, ay) in anchors.items():
            pt = ogr.Geometry(ogr.wkbPoint); pt.AddPoint(ax, ay)
            best = None
            lyr.ResetReading(); lyr.SetSpatialFilter(pt.Buffer(30000))
            for f in lyr:
                if classes is not None and (f.GetField("highway") or "") not in classes:
                    continue
                g = f.GetGeometryRef()
                if g:
                    d = g.Distance(pt)
                    if best is None or d < best:
                        best = d
            lyr.SetSpatialFilter(None)
            nearest[label] = None if best is None else round(best, 1)
        result.setdefault("anchor_road_distance_m", {})[dist_key] = nearest

    # --- Railways / hydro / POIs / landuse attribute summaries ---
    def line_layer(name, class_field):
        lyr = layer(name)
        byc = defaultdict(lambda: {"n": 0, "unnamed_n": 0, "length_km": 0.0, "area_km2": 0.0})
        feats = []
        lyr.ResetReading()
        for f in lyr:
            g = f.GetGeometryRef()
            if g is None or g.IsEmpty():
                continue
            cls = f.GetField(class_field) if class_field in [lyr.GetLayerDefn().GetFieldDefn(i).GetNameRef() for i in range(lyr.GetLayerDefn().GetFieldCount())] else None
            cls = cls or "(null)"
            byc[cls]["n"] += 1
            nm = f.GetField("name")
            if nm is None or str(nm).strip() == "":
                byc[cls]["unnamed_n"] += 1
            byc[cls]["length_km"] += g.Length() / 1000.0
            byc[cls]["area_km2"] += g.GetArea() / 1e6
            feats.append({"fid": f.GetFID(), "cls": cls, "length_m": g.Length(),
                          "name": nm, "parts": list(parts_of(g))})
        return {k: {"n": v["n"], "unnamed_n": v["unnamed_n"],
                    "length_km": round(v["length_km"], 2), "area_km2": round(v["area_km2"], 3)}
                for k, v in sorted(byc.items(), key=lambda kv: -kv[1]["n"])}, feats

    rail_by, rail_feats = line_layer("transport_railways", "railway")
    result["railways_by_class"] = rail_by
    rst = graph_stats(rail_feats)
    result["railway_graph"] = {k: v for k, v in rst.items() if not k.startswith("_")}
    result["waterways_by_class"], _ = line_layer("hydro_waterways", "waterway")
    result["water_bodies_by_class"], _ = line_layer("hydro_water_bodies", "natural")
    # largest named water bodies
    lyr = layer("hydro_water_bodies")
    named = []
    lyr.ResetReading()
    for f in lyr:
        g = f.GetGeometryRef()
        if g and not g.IsEmpty():
            named.append((f.GetField("name") or "(unnamed)", round(g.GetArea() / 1e6, 3), f.GetFID()))
    result["largest_water_bodies"] = sorted(named, key=lambda t: -t[1])[:10]
    # landuse_natural: landuse + natural fields
    for fld in ["landuse", "natural"]:
        try:
            summary, _ = line_layer("landuse_natural", fld)
            result[f"landuse_natural_by_{fld}"] = summary
        except Exception as e:  # field absent in this layer
            result[f"landuse_natural_by_{fld}"] = {"error": str(e)}
    # POIs: distinct values of present categorical fields
    lyr = layer("pois")
    poi_fields = [lyr.GetLayerDefn().GetFieldDefn(i).GetNameRef()
                  for i in range(lyr.GetLayerDefn().GetFieldCount())]
    poi_summary = {}
    for fld in ["amenity", "shop", "tourism", "leisure", "office", "healthcare", "public_transport"]:
        if fld in poi_fields:
            c = Counter()
            lyr.ResetReading()
            for f in lyr:
                v = f.GetField(fld)
                if v:
                    c[v] += 1
            poi_summary[fld] = c.most_common(12)
    result["pois_by_field_top"] = poi_summary
    # POI category tags are NOT promoted to fields; they live in other_tags.
    import re as _re
    _poi_parsed = {}
    for _fld in ["amenity", "shop", "tourism", "leisure", "office", "healthcare", "public_transport"]:
        _c = Counter()
        lyr.ResetReading()
        _pat = _re.compile(r'"%s"=>"([^"]*)"' % _fld)
        for _f in lyr:
            _m = _pat.search(_f.GetField("other_tags") or "")
            if _m:
                _c[_m.group(1)] += 1
        _poi_parsed[_fld] = _c.most_common(15)
    result["pois_parsed_from_other_tags"] = _poi_parsed
    result["pois_promoted_category_fields"] = [fld for fld in
        ["amenity", "shop", "tourism", "leisure", "office", "healthcare", "public_transport"]
        if fld in poi_fields]

    # --- Buildings: windows + 5 km grid ---
    centroids = []
    b_unnamed = b_nulltype = 0
    total_area = 0.0
    lyr = layer("buildings")
    lyr.ResetReading()
    for f in lyr:
        g = f.GetGeometryRef()
        if g is None or g.IsEmpty():
            continue
        c = g.Centroid()
        centroids.append((c.GetX(), c.GetY()))
        total_area += g.GetArea()
        nm = f.GetField("name")
        if nm is None or str(nm).strip() == "":
            b_unnamed += 1
        bt = f.GetField("building") if "building" in [lyr.GetLayerDefn().GetFieldDefn(i).GetNameRef() for i in range(lyr.GetLayerDefn().GetFieldCount())] else None
        if bt is None or str(bt).strip() == "":
            b_nulltype += 1
    windows = {}
    for label, (ax, ay) in anchors.items():
        for radius in (3000.0,):
            n = sum(1 for x, y in centroids if (x - ax) ** 2 + (y - ay) ** 2 <= radius ** 2)
            windows[label] = {"radius_m": radius, "buildings": n,
                              "density_per_km2_window": round(n / (math.pi * radius ** 2 / 1e6), 2)}
        _d2 = [(x - ax) ** 2 + (y - ay) ** 2 for x, y in centroids]
        windows[label]["nearest_building_centroid_m"] = round(math.sqrt(min(_d2)), 1) if _d2 else None
        windows[label]["buildings_within_10km"] = sum(1 for v in _d2 if v <= 10000.0 ** 2)
    # 5 km grid over AOI bbox, density uses AOI-intersected cell area
    minx, maxx, miny, maxy = env
    cell = 5000.0
    grid_counts = Counter()
    for x, y in centroids:
        grid_counts[(int((x - minx) // cell), int((y - miny) // cell))] += 1
    grid_rows = []
    nx = int(math.ceil((maxx - minx) / cell)); ny = int(math.ceil((maxy - miny) / cell))
    for i in range(nx):
        for j in range(ny):
            cx0, cy0 = minx + i * cell, miny + j * cell
            cell_geom = ogr.Geometry(ogr.wkbPolygon)
            ring = ogr.Geometry(ogr.wkbLinearRing)
            for px, py in [(cx0, cy0), (cx0 + cell, cy0), (cx0 + cell, cy0 + cell), (cx0, cy0 + cell), (cx0, cy0)]:
                ring.AddPoint(px, py)
            cell_geom.AddGeometry(ring)
            inter = cell_geom.Intersection(aoi_geom)
            if inter is None or inter.IsEmpty():
                continue
            area = inter.GetArea() / 1e6
            if area <= 0:
                continue
            n = grid_counts.get((i, j), 0)
            grid_rows.append({"cell_i": i, "cell_j": j, "aoi_area_km2": round(area, 3),
                              "buildings": n, "density_per_km2_aoi": round(n / area, 2),
                              "centre_xy_m": [round(cx0 + cell / 2, 0), round(cy0 + cell / 2, 0)]})
    grid_rows.sort(key=lambda r: r["density_per_km2_aoi"])
    result["buildings"] = {
        "total": len(centroids), "unnamed": b_unnamed, "null_building_type": b_nulltype,
        "total_footprint_area_km2": round(total_area / 1e6, 3),
        "settlement_windows_3km": windows,
        "grid_5km_cells_in_aoi": len(grid_rows),
        "grid_zero_building_cells": sum(1 for r in grid_rows if r["buildings"] == 0),
        "grid_lowest_density_cells": grid_rows[:8],
        "grid_highest_density_cells": list(reversed(grid_rows[-8:])),
    }

    # --- Rasters ---
    rast = {}
    grid_groups = defaultdict(list)
    for name in RASTERS:
        path = os.path.join(DER, name)
        if not os.path.exists(path):
            rast[name] = {"present": False}
            continue
        rds = gdal.Open(path)
        gt = rds.GetGeoTransform()
        srs = rds.GetSpatialRef()
        entry = {"present": True, "size_px": [rds.RasterXSize, rds.RasterYSize],
                 "bands": rds.RasterCount,
                 "proj_name": srs.GetAttrValue("PROJCRS") if srs else None,
                 "geotransform": [round(v, 3) for v in gt],
                 "driver": rds.GetDriver().ShortName}
        b1 = rds.GetRasterBand(1)
        entry["dtype"] = gdal.GetDataTypeName(b1.DataType)
        entry["nodata"] = b1.GetNoDataValue()
        st = b1.GetStatistics(True, True)
        entry["band1_stats_min_max_mean"] = [round(v, 3) if v is not None else None for v in st[:3]] if st else None
        entry["metadata"] = {k: rds.GetMetadataItem(k) for k in rds.GetMetadata().keys()}
        grid_groups[(round(gt[1], 3), round(gt[3], 3), round(gt[0], 1), round(gt[3 + 2], 1) if False else round(gt[5], 3))].append(name)
        rast[name] = entry
        rds = None
    # geotransform grouping on (origin rounded, pixel) -- kept simple/explicit
    gt_groups = {}
    for name, e in rast.items():
        if e.get("present"):
            gt = e["geotransform"]
            key = f"origin=({gt[0]},{gt[3]}) pixel=({gt[1]},{gt[5]}) size={e['size_px']}"
            gt_groups.setdefault(key, []).append(name)
    result["rasters"] = rast
    result["raster_grid_groups"] = gt_groups
    # AOI sample coverage per raster (500 m grid points inside AOI)
    samples = []
    sx = minx + 250
    while sx < maxx:
        sy = miny + 250
        while sy < maxy:
            samples.append((sx, sy))
            sy += 500
        sx += 500
    in_aoi = []
    for x, y in samples:
        p = ogr.Geometry(ogr.wkbPoint); p.AddPoint(x, y)
        if aoi_geom.Contains(p):
            in_aoi.append((x, y))
    cov = {"n_samples_in_aoi": len(in_aoi)}
    for name in RASTERS:
        path = os.path.join(DER, name)
        if not os.path.exists(path):
            continue
        rds = gdal.Open(path)
        gt = rds.GetGeoTransform()
        inv = gdal.InvGeoTransform(gt)
        band = rds.GetRasterBand(1)
        nodata = band.GetNoDataValue()
        valid = 0
        for x, y in in_aoi:
            col, row = inv[0] + inv[1] * x + inv[2] * y, inv[3] + inv[4] * x + inv[5] * y  # InvGeoTransform layout
            ci, ri = int(col), int(row)
            if 0 <= ci < rds.RasterXSize and 0 <= ri < rds.RasterYSize:
                _arr = band.ReadAsArray(ci, ri, 1, 1)
                if _arr is None:
                    continue
                v = _arr[0, 0]
                if nodata is None or v != nodata:
                    valid += 1
        cov[name] = {"valid_fraction_band1": round(valid / len(in_aoi), 4) if in_aoi else None}
        rds = None
    result["raster_aoi_sample_coverage_500m"] = cov
    # landcover classes in AOI (from derived landcover_info.json, cross-checked)
    lc_info_path = os.path.join(DER, "landcover_info.json")
    if os.path.exists(lc_info_path):
        result["landcover_info_classes"] = json.load(open(lc_info_path)).get("aoi_classes") or \
            json.load(open(lc_info_path)).get("classes")

    with open(OUT, "w") as fh:
        json.dump(result, fh, indent=1, default=str)
    print(f"wrote {OUT}")
    print("roads major graph:", graphs["major"]["n_components"], "components, largest",
          graphs["major"]["largest_share_pct"], "%")
    print("roads routable graph:", graphs["routable"]["n_components"], "components, largest",
          graphs["routable"]["largest_share_pct"], "%")
    print("buildings:", len(centroids), "railway components:", result["railway_graph"]["n_components"])


if __name__ == "__main__":
    main()
