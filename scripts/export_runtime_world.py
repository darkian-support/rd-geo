#!/usr/bin/env python3
"""Ticket 008: export the canonical Greater Harare GIS products into a
chunked, Godot 4.7-ready runtime world under artifacts/runtime_world/.

Reads only (never writes) data/derived/canonical.gpkg and the canonical
SRTM raster. Writes deterministic per-chunk glTF/GLB terrain, road and
building meshes plus JSON sidecars and runtime-manifest.json. Chunk
grid, coordinate contract and rendering parameters live in
scripts/runtime_world.py (see docs/RUNTIME_EXPORT_FORMAT.md).

Building policy (default "osm_preferred_source_separated"): OSM
geometry is rendered for every OSM building; Google Open Buildings V3
geometry is rendered only where it has no OSM duplicate. Matched Google
records are NOT discarded: they are preserved per chunk in
lineage.json (`google_matched_not_rendered`) with their matched OSM id,
and the alternative policies "google_preferred" and "both" re-export
the other source-separated record set reversibly. Synthetic placeholder
heights are rendering parameters in the settings, never source facts,
and are never written back to the GeoPackage.
"""
import argparse
import copy
import hashlib
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runtime_world as rw  # noqa: E402
from osgeo import gdal, ogr, osr  # noqa: E402

gdal.UseExceptions()
ogr.UseExceptions()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DER = os.path.join(ROOT, "data/derived")
CANONICAL = os.path.join(DER, "canonical.gpkg")
ELEVATION = os.path.join(DER, "elevation_srtm_aoi.tif")
CACHE_NAME = ".build-cache.json"

MATERIALS = {
    "terrain_band0": {"name": "terrain_low", "pbrMetallicRoughness": {"baseColorFactor": [0.42, 0.48, 0.30, 1.0], "roughnessFactor": 1.0, "metallicFactor": 0.0}},
    "terrain_band1": {"name": "terrain_mid_low", "pbrMetallicRoughness": {"baseColorFactor": [0.52, 0.52, 0.33, 1.0], "roughnessFactor": 1.0, "metallicFactor": 0.0}},
    "terrain_band2": {"name": "terrain_mid", "pbrMetallicRoughness": {"baseColorFactor": [0.58, 0.53, 0.36, 1.0], "roughnessFactor": 1.0, "metallicFactor": 0.0}},
    "terrain_band3": {"name": "terrain_high", "pbrMetallicRoughness": {"baseColorFactor": [0.62, 0.55, 0.42, 1.0], "roughnessFactor": 1.0, "metallicFactor": 0.0}},
    "terrain_band4": {"name": "terrain_peak", "pbrMetallicRoughness": {"baseColorFactor": [0.66, 0.60, 0.52, 1.0], "roughnessFactor": 1.0, "metallicFactor": 0.0}},
    "osm_top": {"name": "building_osm_top", "pbrMetallicRoughness": {"baseColorFactor": [0.78, 0.62, 0.45, 1.0], "roughnessFactor": 0.9, "metallicFactor": 0.0}},
    "osm_side": {"name": "building_osm_side", "pbrMetallicRoughness": {"baseColorFactor": [0.62, 0.47, 0.34, 1.0], "roughnessFactor": 0.95, "metallicFactor": 0.0}},
    "google_top": {"name": "building_google_top", "pbrMetallicRoughness": {"baseColorFactor": [0.45, 0.72, 0.68, 1.0], "roughnessFactor": 0.9, "metallicFactor": 0.0}},
    "google_side": {"name": "building_google_side", "pbrMetallicRoughness": {"baseColorFactor": [0.34, 0.58, 0.54, 1.0], "roughnessFactor": 0.95, "metallicFactor": 0.0}},
}
ROAD_MATERIALS = {
    "motorway": [0.16, 0.16, 0.18, 1.0], "motorway_link": [0.20, 0.20, 0.22, 1.0],
    "trunk": [0.20, 0.18, 0.16, 1.0], "trunk_link": [0.24, 0.22, 0.19, 1.0],
    "primary": [0.26, 0.23, 0.19, 1.0], "primary_link": [0.30, 0.27, 0.22, 1.0],
    "secondary": [0.38, 0.34, 0.28, 1.0], "secondary_link": [0.42, 0.38, 0.31, 1.0],
    "tertiary": [0.50, 0.46, 0.38, 1.0], "tertiary_link": [0.54, 0.50, 0.41, 1.0],
    "unclassified": [0.55, 0.51, 0.43, 1.0], "residential": [0.58, 0.54, 0.46, 1.0],
    "residential_link": [0.62, 0.58, 0.50, 1.0], "living_street": [0.64, 0.60, 0.52, 1.0],
    "service": [0.66, 0.62, 0.54, 1.0], "track": [0.70, 0.64, 0.52, 1.0],
    "path": [0.74, 0.68, 0.55, 1.0], "footway": [0.74, 0.68, 0.55, 1.0],
    "cycleway": [0.74, 0.68, 0.55, 1.0], "steps": [0.70, 0.66, 0.56, 1.0],
    "pedestrian": [0.68, 0.64, 0.55, 1.0], "construction": [0.76, 0.68, 0.50, 1.0],
    "_railway": [0.22, 0.20, 0.18, 1.0], "_default": [0.60, 0.56, 0.48, 1.0],
}

SPAWNS_LONLAT = [
    ("central_harare", "Harare place node 282335934", 31.045686, -17.831773),
    ("chitungwiza", "Chitungwiza place node 3049269847 (docs/GEOGRAPHIC_SCOPE.md)", None, None),
    ("goromonzi_eastern_corridor", "Goromonzi place node 4226449008", None, None),
    ("norton_western_corridor", "Norton place node 3802043943", None, None),
]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def normalize_osm_ref(v):
    """dup_osm_id values are stored as 'osm:<id>' while the canonical
    OSM layers carry the bare numeric osm_id; normalize to bare id."""
    s = str(v)
    return s[len("osm:"):] if s.startswith("osm:") else s


def field_idx(layer, name):
    return layer.GetLayerDefn().GetFieldIndex(name)


def fval(feat, idx, default=None):
    if idx < 0:
        return default
    v = feat.GetField(idx)
    return default if v is None else v


def flatten2d(geom):
    g = geom.Clone()
    g.FlattenTo2D()
    return g


def line_parts(geom):
    g = flatten2d(geom)
    t = g.GetGeometryName()
    if t == "LINESTRING":
        return [[(g.GetPoint(i)[0], g.GetPoint(i)[1]) for i in range(g.GetPointCount())]]
    if t == "MULTILINESTRING":
        out = []
        for i in range(g.GetGeometryCount()):
            part = g.GetGeometryRef(i)
            out.append([(part.GetPoint(j)[0], part.GetPoint(j)[1]) for j in range(part.GetPointCount())])
        return out
    if t == "GEOMETRYCOLLECTION":
        out = []
        for i in range(g.GetGeometryCount()):
            out.extend(line_parts(g.GetGeometryRef(i)))
        return out
    return []


def polygon_parts(geom):
    """List of (outer_ring, [hole_rings]) per polygon part, points (x,y)."""
    g = flatten2d(geom)
    t = g.GetGeometryName()
    if t == "POLYGON":
        polys = [g]
    elif t == "MULTIPOLYGON":
        polys = [g.GetGeometryRef(i) for i in range(g.GetGeometryCount())]
    elif t == "GEOMETRYCOLLECTION":
        out = []
        for i in range(g.GetGeometryCount()):
            out.extend(polygon_parts(g.GetGeometryRef(i)))
        return out
    else:
        return []
    out = []
    for poly in polys:
        rings = []
        for r in range(poly.GetGeometryCount()):
            ring_geom = poly.GetGeometryRef(r)
            rings.append([(ring_geom.GetPoint(i)[0], ring_geom.GetPoint(i)[1])
                          for i in range(ring_geom.GetPointCount())])
        if rings:
            out.append((rings[0], rings[1:]))
    return out


class HeightGrid:
    """Global 60 m terrain grid anchored at projected-origin multiples,
    bilinearly sampled from the canonical 30 m SRTM raster. Nodata is
    filled by documented nearest-neighbour dilation (counted), never by
    invented zero heights."""

    def __init__(self, minx, miny, maxx, maxy):
        import numpy as np
        self.np = np
        step = rw.TERRAIN_STEP_M
        self.minx = minx; self.miny = miny; self.step = step
        self.cols = int(round((maxx - minx) / step)) + 1
        self.rows = int(round((maxy - miny) / step)) + 1
        ds = gdal.Open(ELEVATION)
        gt = ds.GetGeoTransform()
        band = ds.GetRasterBand(1)
        nodata = band.GetNoDataValue()
        arr = band.ReadAsArray().astype("float64")
        ds = None
        H, W = arr.shape
        xs = minx + np.arange(self.cols) * step
        ys = miny + np.arange(self.rows) * step  # south -> north rows
        # fractional pixel coords (pixel-centre convention of ReadAsArray)
        det = gt[1] * gt[5] - gt[2] * gt[4]
        X, Y = np.meshgrid(xs, ys)
        dx = X - gt[0]; dy = Y - gt[3]
        col_f = (gt[5] * dx - gt[2] * dy) / det - 0.5
        row_f = (-gt[4] * dx + gt[1] * dy) / det - 0.5
        c0 = np.floor(col_f).astype("int64"); r0 = np.floor(row_f).astype("int64")
        fc = col_f - c0; fr = row_f - r0
        valid = (c0 >= 0) & (c0 < W - 1) & (r0 >= 0) & (r0 < H - 1)
        c0c = np.clip(c0, 0, W - 2); r0c = np.clip(r0, 0, H - 2)
        v00 = arr[r0c, c0c]; v10 = arr[r0c, c0c + 1]; v01 = arr[r0c + 1, c0c]; v11 = arr[r0c + 1, c0c + 1]
        if nodata is not None:
            nd = (v00 == nodata) | (v10 == nodata) | (v01 == nodata) | (v11 == nodata)
            valid = valid & ~nd
        vals = (v00 * (1 - fc) * (1 - fr) + v10 * fc * (1 - fr) +
                v01 * (1 - fc) * fr + v11 * fc * fr)
        grid = np.where(valid, vals, np.nan)
        self.nodata_source_count = int((~valid).sum())
        self.filled_count = self._fill_nan(grid)
        if np.isnan(grid).any():
            raise SystemExit(f"terrain grid still has {int(np.isnan(grid).sum())} unfilled "
                             "nodata points inside the chunk-grid extent; refusing to invent elevations")
        self.grid = grid
        self.min_elev = float(grid.min()); self.max_elev = float(grid.max())

    def _fill_nan(self, grid):
        """Iterative frontier fill: each unfilled point takes the mean of
        its valid 4-neighbours (nearest-neighbour dilation). Counted."""
        np = self.np
        filled = 0
        for _ in range(10000):
            nan_mask = np.isnan(grid)
            if not nan_mask.any():
                break
            valid = ~nan_mask
            if not valid.any():
                break
            acc = np.zeros_like(grid); cnt = np.zeros_like(grid)
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                shifted_v = np.roll(valid, shift=(dr, dc), axis=(0, 1))
                shifted_g = np.roll(np.where(valid, grid, 0.0), shift=(dr, dc), axis=(0, 1))
                # zero out wrapped edges introduced by roll
                if dr == 1: shifted_v[0, :] = False
                elif dr == -1: shifted_v[-1, :] = False
                if dc == 1: shifted_v[:, 0] = False
                elif dc == -1: shifted_v[:, -1] = False
                acc += np.where(shifted_v, shifted_g, 0.0); cnt += shifted_v
            frontier = nan_mask & (cnt > 0)
            if not frontier.any():
                break
            grid[frontier] = acc[frontier] / cnt[frontier]
            filled += int(frontier.sum())
        return filled

    def height_at(self, x, y):
        fx = (x - self.minx) / self.step; fy = (y - self.miny) / self.step
        fx = min(max(fx, 0.0), self.cols - 1); fy = min(max(fy, 0.0), self.rows - 1)
        c0 = int(math.floor(fx)); r0 = int(math.floor(fy))
        if c0 >= self.cols - 1: c0 = self.cols - 2
        if r0 >= self.rows - 1: r0 = self.rows - 2
        tx = fx - c0; ty = fy - r0
        g = self.grid
        return float(g[r0, c0] * (1 - tx) * (1 - ty) + g[r0, c0 + 1] * tx * (1 - ty) +
                     g[r0 + 1, c0] * (1 - tx) * ty + g[r0 + 1, c0 + 1] * tx * ty)

    def indices_for(self, x, y):
        c = int(round((x - self.minx) / self.step)); r = int(round((y - self.miny) / self.step))
        return r, c

    def normal_at_grid(self, r, c):
        g = self.grid
        r0 = max(r - 1, 0); r1 = min(r + 1, self.rows - 1)
        c0 = max(c - 1, 0); c1 = min(c + 1, self.cols - 1)
        dzdx = float(g[r, c1] - g[r, c0]) / ((c1 - c0) * self.step)
        dzdy = float(g[r1, c] - g[r0, c]) / ((r1 - r0) * self.step)
        # Godot coords: east=(1,dzdx,0), north=(0,dzdy,-1); up = east x north
        nx, ny, nz = 0.0 * 1 - 0.0 * 0, 0.0, 0.0  # recomputed below cleanly
        # cross(east_vec, north_vec) with east_vec=(1,dzdx,0), north_vec=(0,dzdy,-1)
        nx = dzdx * (-1) - 0.0 * dzdy
        ny = 0.0 * 0.0 - 1.0 * (-1)
        nz = 1.0 * dzdy - dzdx * 0.0
        # cross((1,dzdx,0),(0,dzdy,-1)) = (dzdx*(-1)-0*dzdy, 0*0-1*(-1), 1*dzdy-dzdx*0)
        length = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        return (nx / length, ny / length, nz / length)


def load_bundle_info():
    """Bundle ids from tracked manifests (authoritative) + consumed run
    ids from the workflow-written consumption records when present."""
    info = {}
    specs = [
        ("source", "data/source-bundle-manifest.json", "data/source_bundle_consumption.json",
         "source_bundle_run_id", "red-dust-source-bundle"),
        ("landcover", "data/landcover-source-manifest.json", "data/landcover_bundle_consumption.json",
         "landcover_bundle_run_id", "red-dust-landcover-source-bundle"),
        ("buildings", "data/building-source-manifest.json", "data/building_bundle_consumption.json",
         "building_bundle_run_id", "red-dust-building-source-bundle"),
    ]
    for key, man_rel, cons_rel, run_key, artifact in specs:
        entry = {"artifact_name": artifact, "bundle_id": None, "run_id": None}
        man_path = os.path.join(ROOT, man_rel)
        if os.path.exists(man_path):
            man = json.load(open(man_path))
            entry["bundle_id"] = man.get("bundle_id")
            entry["manifest"] = man_rel
        cons_path = os.path.join(ROOT, cons_rel)
        if os.path.exists(cons_path):
            cons = json.load(open(cons_path))
            entry["run_id"] = str(cons.get(run_key)) if cons.get(run_key) else None
            if cons.get("bundle_id") and entry["bundle_id"] and cons["bundle_id"] != entry["bundle_id"]:
                raise SystemExit(f"{key}: consumption bundle_id {cons['bundle_id']} != manifest {entry['bundle_id']}")
            entry["bundle_id"] = cons.get("bundle_id") or entry["bundle_id"]
        if not entry["bundle_id"]:
            raise SystemExit(f"missing bundle id for {key} (manifest {man_rel} absent/unreadable bundle_id)")
        info[key] = entry
    return info


def containment_audit(ds):
    """Focused check of the enriched conflation's dangerous case:
    rows where a small Google polygon is strongly contained in a large
    OSM polygon (overlap_small high, IoU low). Deterministic sample
    spanning the dup_iou range, geometries intersected directly.
    The runtime policy below does not rely on this conflation for
    rendering (source-separated records are preserved either way)."""
    lyr = ds.GetLayerByName("buildings_external_google_v3")
    fi_dup = field_idx(lyr, "dup_osm_id"); fi_iou = field_idx(lyr, "dup_iou")
    fi_fid = field_idx(lyr, "feature_id")
    if fi_dup < 0 or fi_fid < 0:
        raise SystemExit("buildings_external_google_v3 lacks dup_osm_id/feature_id fields")
    rows = []
    lyr.ResetReading()
    for f in lyr:
        dup = fval(f, fi_dup)
        if dup:
            rows.append((str(fval(f, fi_fid)), normalize_osm_ref(dup), float(fval(f, fi_iou, 0.0) or 0.0)))
    rows.sort(key=lambda r: (r[2], r[0], r[1]))
    n = len(rows)
    sample_idx = set()
    if n:
        step = max(1, n // 200)
        sample_idx.update(range(0, n, step))
        sample_idx.update(range(min(50, n)))  # lowest-IoU tail explicitly
    sample = [rows[i] for i in sorted(sample_idx)]
    wanted_osm = {r[1] for r in sample}
    wanted_google = {r[0] for r in sample}
    osm_geoms = {}
    olyr = ds.GetLayerByName("buildings")
    fi_oid = field_idx(olyr, "osm_id"); fi_way = field_idx(olyr, "osm_way_id")
    olyr.ResetReading()
    for f in olyr:
        oid = fval(f, fi_oid) or fval(f, fi_way)
        if oid is not None and str(oid) in wanted_osm:
            osm_geoms[str(oid)] = f.GetGeometryRef().Clone()
    google_geoms = {}
    lyr.ResetReading()
    for f in lyr:
        fid = fval(f, fi_fid)
        if fid is not None and str(fid) in wanted_google:
            google_geoms[str(fid)] = f.GetGeometryRef().Clone()
    results = []
    cats = {"similar_size_high_iou": 0, "strong_containment_low_iou": 0,
            "moderate_overlap": 0, "other": 0, "missing_geometry": 0}
    for gid, dup, iou in sample:
        gg = google_geoms.get(gid); og = osm_geoms.get(dup)
        if gg is None or og is None:
            cats["missing_geometry"] += 1
            continue
        ga = gg.GetArea(); oa = og.GetArea()
        inter = gg.Intersection(og)
        ia = inter.GetArea() if inter else 0.0
        small = min(ga, oa)
        overlap_small = ia / small if small > 0 else 0.0
        area_ratio = small / max(ga, oa) if max(ga, oa) > 0 else 0.0
        gc = gg.Centroid(); oc = og.Centroid()
        dist = math.hypot(gc.GetX() - oc.GetX(), gc.GetY() - oc.GetY())
        if overlap_small >= 0.75 and area_ratio < 0.4:
            cat = "strong_containment_low_iou"
        elif iou >= 0.35 and area_ratio >= 0.4:
            cat = "similar_size_high_iou"
        elif overlap_small >= 0.5:
            cat = "moderate_overlap"
        else:
            cat = "other"
        cats[cat] += 1
        results.append({"google_id": gid, "osm_id": dup, "dup_iou": iou,
                        "google_area_m2": round(ga, 2), "osm_area_m2": round(oa, 2),
                        "intersection_m2": round(ia, 2), "overlap_small": round(overlap_small, 4),
                        "area_ratio_min_over_max": round(area_ratio, 4),
                        "centroid_distance_m": round(dist, 2), "classification": cat})
    summary = {"matched_google_rows_total": n, "sample_size": len(results),
               "categories": cats,
               "policy": ("Runtime rendering uses source-separated records with OSM "
                          "geometry precedence (settings.building_policy); matched "
                          "Google records are preserved in per-chunk lineage.json and "
                          "are re-renderable via google_preferred/both policies, so "
                          "no source record depends on this conflation being correct."),
               "sample_note": ("Deterministic sample: every (n//200)-th row of the "
                               "matched rows sorted by (dup_iou, google_id, osm_id) "
                               "union the 50 lowest-IoU rows.")}
    return summary, results


class ChunkBuilder:
    def __init__(self, ds, heights, cx, cy, settings, matched_by_osm):
        self.ds = ds; self.heights = heights
        self.cx = cx; self.cy = cy
        self.cid = rw.chunk_id(cx, cy)
        self.bounds = rw.chunk_bounds(cx, cy)
        self.settings = settings
        self.matched_by_osm = matched_by_osm

    # ---------- terrain ----------
    def build_terrain(self):
        bands = {i: {"positions": [], "normals": [], "indices": [], "vmap": {}}
                 for i in range(5)}
        heights_rows = []
        filled = 0
        src_filled_total = self.heights.nodata_source_count
        verts_per = rw.TERRAIN_VERTS_PER_SIDE
        minx, miny, _, _ = self.bounds
        for j in range(verts_per):          # south -> north
            row_h = []
            for i in range(verts_per):      # west -> east
                x = minx + i * rw.TERRAIN_STEP_M
                y = miny + j * rw.TERRAIN_STEP_M
                r, c = self.heights.indices_for(x, y)
                h = float(self.heights.grid[r, c])
                row_h.append(round(h, 2))
            heights_rows.append(row_h)
        for j in range(verts_per - 1):
            for i in range(verts_per - 1):
                quad_h = [heights_rows[j][i], heights_rows[j][i + 1],
                          heights_rows[j + 1][i], heights_rows[j + 1][i + 1]]
                avg = sum(quad_h) / 4.0
                band = 0 if avg < 1200 else 1 if avg < 1350 else 2 if avg < 1500 else 3 if avg < 1600 else 4
                b = bands[band]
                corners = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
                local_idx = []
                for (i2, j2) in corners:
                    key = (i2, j2)
                    if key not in b["vmap"]:
                        x = minx + i2 * rw.TERRAIN_STEP_M
                        y = miny + j2 * rw.TERRAIN_STEP_M
                        r, c = self.heights.indices_for(x, y)
                        pos = rw.projected_to_chunk_local_godot(x, y, float(self.heights.grid[r, c]), self.cx, self.cy)
                        b["positions"].append(pos)
                        b["normals"].append(self.heights.normal_at_grid(r, c))
                        b["vmap"][key] = len(b["positions"]) - 1
                    local_idx.append(b["vmap"][key])
                # two triangles (winding irrelevant: double-sided material,
                # explicit up normals supplied)
                a, bb, cc, d = local_idx
                b["indices"].extend([a, bb, cc, a, cc, d])
        prims = []; mats = []
        total_v = 0; total_t = 0
        for bi in range(5):
            b = bands[bi]
            if not b["indices"]:
                continue
            mats.append(MATERIALS[f"terrain_band{bi}"])
            prims.append({"positions": b["positions"], "normals": b["normals"],
                          "indices": b["indices"], "material": len(mats) - 1})
            total_v += len(b["positions"]); total_t += len(b["indices"]) // 3
        glb = rw.write_glb([{"name": "terrain", "primitives": prims}], mats)
        lod_heights = {}
        for lod_name, stride in (("lod1", self.settings.get("lod", {}).get("terrain_strides", {}).get("lod1", 2)),
                                 ("lod2", self.settings.get("lod", {}).get("terrain_strides", {}).get("lod2", 5))):
            sub, _idx = rw.subsample_heights(heights_rows, int(stride))
            lod_heights[lod_name] = {"stride": int(stride),
                                     "step_m": rw.TERRAIN_STEP_M * int(stride),
                                     "heights_m": sub}
        meta = {
            "terrain_grid": {"cols_west_to_east": verts_per, "rows_south_to_north": verts_per,
                             "step_m": rw.TERRAIN_STEP_M,
                             "southwest_projected": [minx, miny],
                             "note": "heightmap row 0 = southern edge; Godot HeightMapShape rows run north->south, runtime reverses"},
            "heights_m": heights_rows,
            "lod_heights": lod_heights,
            "terrain_source_nodata_points_in_global_grid": src_filled_total,
            "counts": {"vertices": total_v, "triangles": total_t, "surfaces": len(prims)},
        }
        return glb, meta

    def build_terrain_lod(self, stride):
        """Coarser terrain mesh (Ticket 009): vertices are the subset
        of the global 60 m grid at every `stride`-th sample, so chunk
        edges at this stride coincide exactly with the neighbouring
        chunk's edge samples (no cracks) and normals come from the
        same global grid as lod0."""
        bands = {i: {"positions": [], "normals": [], "indices": [], "vmap": {}}
                 for i in range(5)}
        minx, miny, _, _ = self.bounds
        idx = list(range(0, rw.TERRAIN_VERTS_PER_SIDE, stride))
        if idx[-1] != rw.TERRAIN_VERTS_PER_SIDE - 1:
            idx.append(rw.TERRAIN_VERTS_PER_SIDE - 1)
        verts_per = len(idx)
        rows_sub = []
        for j in idx:
            row_h = []
            for i in idx:
                x = minx + i * rw.TERRAIN_STEP_M
                y = miny + j * rw.TERRAIN_STEP_M
                r, c = self.heights.indices_for(x, y)
                row_h.append(round(float(self.heights.grid[r, c]), 2))
            rows_sub.append(row_h)
        for jj in range(verts_per - 1):
            for ii in range(verts_per - 1):
                quad_h = [rows_sub[jj][ii], rows_sub[jj][ii + 1],
                          rows_sub[jj + 1][ii], rows_sub[jj + 1][ii + 1]]
                avg = sum(quad_h) / 4.0
                band = 0 if avg < 1200 else 1 if avg < 1350 else 2 if avg < 1500 else 3 if avg < 1600 else 4
                b = bands[band]
                corners = [(ii, jj), (ii + 1, jj), (ii + 1, jj + 1), (ii, jj + 1)]
                local_idx = []
                for (i2, j2) in corners:
                    key = (i2, j2)
                    if key not in b["vmap"]:
                        x = minx + idx[i2] * rw.TERRAIN_STEP_M
                        y = miny + idx[j2] * rw.TERRAIN_STEP_M
                        r, c = self.heights.indices_for(x, y)
                        pos = rw.projected_to_chunk_local_godot(x, y, float(self.heights.grid[r, c]), self.cx, self.cy)
                        b["positions"].append(pos)
                        b["normals"].append(self.heights.normal_at_grid(r, c))
                        b["vmap"][key] = len(b["positions"]) - 1
                    local_idx.append(b["vmap"][key])
                a, bb, cc, d = local_idx
                b["indices"].extend([a, bb, cc, a, cc, d])
        prims = []; mats = []
        total_v = 0; total_t = 0
        for bi in range(5):
            b = bands[bi]
            if not b["indices"]:
                continue
            mats.append(MATERIALS[f"terrain_band{bi}"])
            prims.append({"positions": b["positions"], "normals": b["normals"],
                          "indices": b["indices"], "material": len(mats) - 1})
            total_v += len(b["positions"]); total_t += len(b["indices"]) // 3
        glb = rw.write_glb([{"name": "terrain", "primitives": prims}], mats)
        meta = {"counts": {"vertices": total_v, "triangles": total_t,
                           "surfaces": len(prims),
                           "step_m": rw.TERRAIN_STEP_M * stride,
                           "verts_per_side": verts_per, "stride": stride}}
        return glb, meta

    # ---------- roads ----------
    def _ribbon(self, pts, width, group):
        base = len(group["positions"])
        lift = self.settings["road_lift_m"]
        hw = width / 2.0
        for k, (x, y) in enumerate(pts):
            if k == 0:
                dx, dy = pts[1][0] - x, pts[1][1] - y
            elif k == len(pts) - 1:
                dx, dy = x - pts[k - 1][0], y - pts[k - 1][1]
            else:
                dx, dy = pts[k + 1][0] - pts[k - 1][0], pts[k + 1][1] - pts[k - 1][1]
            ln = math.hypot(dx, dy)
            if ln < 1e-12:
                dx, dy, ln = 1.0, 0.0, 1.0
            px, py = -dy / ln, dx / ln  # left perpendicular in projected space
            xl, yl = x + px * hw, y + py * hw
            xr, yr = x - px * hw, y - py * hw
            group["positions"].append(rw.projected_to_chunk_local_godot(xl, yl, self.heights.height_at(xl, yl) + lift, self.cx, self.cy))
            group["positions"].append(rw.projected_to_chunk_local_godot(xr, yr, self.heights.height_at(xr, yr) + lift, self.cx, self.cy))
            group["normals"].extend([(0.0, 1.0, 0.0), (0.0, 1.0, 0.0)])
        for k in range(len(pts) - 1):
            a = base + 2 * k; b = a + 1; c = a + 2; d = a + 3
            group["indices"].extend([a, b, c, b, d, c])

    def build_roads(self, global_seen, far=False):
        # Ticket 009: far=True builds the distant-road representation:
        # major classes only (settings.lod.roads_far_classes) with
        # Douglas-Peucker-simplified centrelines (endpoints kept, so
        # cross-chunk continuity is preserved). Full call unchanged.
        groups = {}   # class_key -> {positions,normals,indices}
        lineage = []
        counts_by_class = {}
        seen_here = set()
        rect = self.bounds
        for layer_name, id_field_candidates, class_field in (
                ("transport_roads", ["canon_source_id", "osm_id", "osm_way_id"], "highway"),
                ("transport_railways", ["canon_source_id", "osm_id", "osm_way_id"], "railway")):
            lyr = self.ds.GetLayerByName(layer_name)
            if lyr is None:
                raise SystemExit(f"missing canonical layer {layer_name}")
            # canon_source_id is per-layer ("osm:transport_roads"), NOT a
            # unique feature ref; use osm_id/osm_way_id (one is populated
            # per feature: relations vs ways), falling back to the OGR FID.
            fi_osm = field_idx(lyr, "osm_id"); fi_way = field_idx(lyr, "osm_way_id")
            fi_canon = field_idx(lyr, "canon_source_id")
            fi_class = field_idx(lyr, class_field)
            fi_name = field_idx(lyr, "name")
            lyr.SetSpatialFilterRect(*rect)
            lyr.ResetReading()
            for feat in lyr:
                ref = fval(feat, fi_osm) or fval(feat, fi_way)
                fid = str(ref) if ref is not None else f"fid:{feat.GetFID()}"
                cls = str(fval(feat, fi_class, "") or "")
                name = str(fval(feat, fi_name, "") or "")
                key = "_railway" if layer_name.endswith("railways") else cls
                if far and key not in self.settings.get("lod", {}).get("roads_far_classes", []):
                    continue
                global_seen[layer_name].add(fid)
                parts_total = 0
                for line in line_parts(feat.GetGeometryRef()):
                    subs = rw.clip_polyline_to_rect(line, rect)
                    for sub in subs:
                        if len(sub) < 2:
                            continue
                        if far:
                            sub = rw.simplify_polyline(
                                sub, float(self.settings.get("lod", {}).get(
                                    "roads_far_simplify_tolerance_m", 4.0)))
                            if len(sub) < 2:
                                continue
                        w = self.settings["rail_width_m"] if key == "_railway" else rw.road_width_for_class(cls, self.settings)
                        grp = groups.setdefault(key, {"positions": [], "normals": [], "indices": []})
                        self._ribbon(sub, w, grp)
                        parts_total += 1
                if parts_total:
                    seen_here.add((layer_name, fid, cls))
                    counts_by_class[f"{layer_name}:{cls or '(none)'}"] = counts_by_class.get(f"{layer_name}:{cls or '(none)'}", 0) + 1
                    lineage.append([layer_name, fid, cls, name, parts_total])
            lyr.SetSpatialFilter(None)
        prims = []; mats = []
        total_v = total_t = 0
        for key in sorted(groups.keys()):
            grp = groups[key]
            if not grp["indices"]:
                continue
            color = ROAD_MATERIALS.get(key, ROAD_MATERIALS["_default"])
            mats.append({"name": f"road_{key}", "pbrMetallicRoughness": {"baseColorFactor": color, "roughnessFactor": 1.0, "metallicFactor": 0.0}})
            prims.append({"positions": grp["positions"], "normals": grp["normals"],
                          "indices": grp["indices"], "material": len(mats) - 1})
            total_v += len(grp["positions"]); total_t += len(grp["indices"]) // 3
        lineage.sort()
        glb = rw.write_glb([{"name": "roads", "primitives": prims}], mats)
        meta = {"counts": {"source_features_in_chunk": len(seen_here),
                           "vertices": total_v, "triangles": total_t},
                "counts_by_class": dict(sorted(counts_by_class.items())),
                "lineage": lineage}
        return glb, meta

    # ---------- buildings ----------
    def _add_building(self, geom, origin, groups, stats, mode="full", collision_boxes=None):
        height = (self.settings["building_height_synthetic_m"]["osm"] if origin == "osm"
                  else self.settings["building_height_synthetic_m"]["google_open_buildings_v3"])
        drop = self.settings["building_base_drop_m"]
        rect = self.bounds
        top = groups[(origin, "top")]; side = groups[(origin, "side")]
        for outer, holes in polygon_parts(geom):
            env = (min(p[0] for p in outer), min(p[1] for p in outer),
                   max(p[0] for p in outer), max(p[1] for p in outer))
            crosses = env[0] < rect[0] or env[1] < rect[1] or env[2] > rect[2] or env[3] > rect[3]
            outer_pts = rw.clip_ring_to_rect(outer, rect) if crosses else outer
            hole_rings = []
            for hole in holes:
                henv = (min(p[0] for p in hole), min(p[1] for p in hole),
                        max(p[0] for p in hole), max(p[1] for p in hole))
                hcross = henv[0] < rect[0] or henv[1] < rect[1] or henv[2] > rect[2] or henv[3] > rect[3]
                hole_rings.append(rw.clip_ring_to_rect(hole, rect) if hcross else hole)
            if mode == "full" and collision_boxes is not None and len(outer_pts) >= 3:
                # Precomputed gameplay collision (Ticket 009): the
                # clipped footprint is rasterised on a fixed metric
                # grid (settings.lod.collision_cell_m) and greedily
                # decomposed into maximal rectangles. This preserves
                # footprint concavities and alleys down to the cell
                # size (a single bbox per footprint was measured to
                # seal alleys and trap the harness) with few boxes.
                # Chunk-local Godot coords (x east, y up, z south);
                # heights from run-corner terrain + synthetic height.
                cell = float(self.settings.get("lod", {}).get("collision_cell_m", 3.0))
                bx0, by0, bx1, by1 = rw.ring_bbox(outer_pts)
                origin_code = 0 if origin == "osm" else 1
                nx = max(1, int(math.ceil((bx1 - bx0) / cell)))
                ny = max(1, int(math.ceil((by1 - by0) / cell)))
                holes_ok = [h for h in hole_rings if len(h) >= 3]
                inside_grid = []
                for row_j in range(ny):
                    cy = min(by1, by0 + (row_j + 0.5) * cell)
                    row_flags = []
                    for col_i in range(nx):
                        cxp = min(bx1, bx0 + (col_i + 0.5) * cell)
                        row_flags.append(rw.point_in_ring(cxp, cy, outer_pts) and not any(
                            rw.point_in_ring(cxp, cy, h) for h in holes_ok))
                    inside_grid.append(row_flags)
                # Greedy maximal-rectangle decomposition of the inside
                # cells (width-first, then height): a rectangular
                # footprint becomes ONE box; concavities/alleys at
                # cell fidelity are preserved with far fewer boxes
                # than per-row runs (measured: ~3x fewer shapes).
                covered = [[False] * nx for _ in range(ny)]
                for r0 in range(ny):
                    for c0 in range(nx):
                        if not inside_grid[r0][c0] or covered[r0][c0]:
                            continue
                        w = 1
                        while c0 + w < nx and inside_grid[r0][c0 + w] and not covered[r0][c0 + w]:
                            w += 1
                        h = 1
                        while r0 + h < ny and all(inside_grid[r0 + h][c0 + k] and not covered[r0 + h][c0 + k]
                                                  for k in range(w)):
                            h += 1
                        for rr in range(r0, r0 + h):
                            for cc in range(c0, c0 + w):
                                covered[rr][cc] = True
                        rx0 = bx0 + c0 * cell
                        rx1 = min(bx1, bx0 + (c0 + w) * cell)
                        ry0 = by0 + r0 * cell
                        ry1 = min(by1, by0 + (r0 + h) * cell)
                        corners_h = [self.heights.height_at(rx0, ry0), self.heights.height_at(rx0, ry1),
                                     self.heights.height_at(rx1, ry0), self.heights.height_at(rx1, ry1)]
                        collision_boxes.append([
                            round(rx0 - rect[0], 2), round(min(corners_h) - drop, 2),
                            round(-(ry1 - rect[1]), 2),
                            round(rx1 - rect[0], 2), round(max(corners_h) + height, 2),
                            round(-(ry0 - rect[1]), 2),
                            origin_code])
            if mode == "lod1":
                tol = float(self.settings.get("lod", {}).get(
                    "buildings_lod1_simplify_tolerance_m", 1.5))
                outer_pts = rw.simplify_ring(outer_pts, tol)
                hole_rings = [rw.simplify_ring(h, tol) for h in hole_rings]
            elif mode == "lod2":
                # Far representation: axis-aligned bounding-box prism
                # of the clipped footprint (documented footprint
                # deviation: the bbox; holes are not represented).
                if len(outer_pts) < 3:
                    continue
                bx0, by0, bx1, by1 = rw.ring_bbox(outer_pts)
                if bx1 <= bx0 or by1 <= by0:
                    continue
                outer_pts = [(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)]
                hole_rings = []
            pts, tris = rw.triangulate_ring(outer_pts)
            if len(pts) < 3 or not tris:
                continue
            stats["polygon_parts"] += 1
            if hole_rings:
                stats["parts_with_holes_top_filled"] += 1  # documented limitation
            top_base = len(top["positions"])
            side_base = len(side["positions"])
            for (x, y) in pts:
                h = self.heights.height_at(x, y)
                top["positions"].append(rw.projected_to_chunk_local_godot(x, y, h + height, self.cx, self.cy))
                side["positions"].append(rw.projected_to_chunk_local_godot(x, y, h - drop, self.cx, self.cy))
                side["positions"].append(rw.projected_to_chunk_local_godot(x, y, h + height, self.cx, self.cy))
            for (a, b, c) in tris:
                top["indices"].extend([top_base + a, top_base + b, top_base + c])
            n = len(pts)
            for i in range(n):
                j = (i + 1) % n
                ba, ta = side_base + 2 * i, side_base + 2 * i + 1
                bb, tb = side_base + 2 * j, side_base + 2 * j + 1
                side["indices"].extend([ba, bb, ta, bb, tb, ta])
            for hole in hole_rings:
                hpts = [(float(x), float(y)) for x, y in hole]
                if len(hpts) >= 2 and math.hypot(hpts[0][0] - hpts[-1][0], hpts[0][1] - hpts[-1][1]) < 1e-9:
                    hpts = hpts[:-1]
                if len(hpts) < 3:
                    continue
                hb = len(side["positions"])
                for (x, y) in hpts:
                    h = self.heights.height_at(x, y)
                    side["positions"].append(rw.projected_to_chunk_local_godot(x, y, h - drop, self.cx, self.cy))
                    side["positions"].append(rw.projected_to_chunk_local_godot(x, y, h + height, self.cx, self.cy))
                m = len(hpts)
                for i in range(m):
                    j = (i + 1) % m
                    ba, ta = hb + 2 * i, hb + 2 * i + 1
                    bb, tb = hb + 2 * j, hb + 2 * j + 1
                    side["indices"].extend([ba, ta, bb, bb, ta, tb])

    def build_buildings(self, seen_osm, seen_google, mode="full", collision_boxes=None):
        groups = {(o, s): {"positions": [], "indices": []}
                  for o in ("osm", "google") for s in ("top", "side")}
        stats = {"polygon_parts": 0, "parts_with_holes_top_filled": 0}
        rendered = []       # [feature_id, origin, source_feature_id, matched_ref]
        google_matched_not_rendered = []
        osm_matched_not_rendered = []
        rect = self.bounds
        policy = self.settings["building_policy"]
        # OSM pass
        lyr = self.ds.GetLayerByName("buildings")
        fi_id = field_idx(lyr, "osm_id"); fi_way = field_idx(lyr, "osm_way_id")
        lyr.SetSpatialFilterRect(*rect); lyr.ResetReading()
        for feat in lyr:
            oid = fval(feat, fi_id) or fval(feat, fi_way)
            oid = str(oid) if oid is not None else ""
            seen_osm.add(oid)
            matched = self.matched_by_osm.get(oid, [])
            if policy == "google_preferred" and matched:
                osm_matched_not_rendered.append([f"osm:{oid}", ";".join(sorted(matched))])
                continue
            self._add_building(feat.GetGeometryRef(), "osm", groups, stats, mode, collision_boxes)
            rendered.append([f"osm:{oid}", "osm", oid, ";".join(sorted(matched))])
        lyr.SetSpatialFilter(None)
        # Google pass
        g_lyr = self.ds.GetLayerByName("buildings_external_google_v3")
        fi_gid = field_idx(g_lyr, "feature_id"); fi_dup = field_idx(g_lyr, "dup_osm_id")
        g_lyr.SetSpatialFilterRect(*rect); g_lyr.ResetReading()
        for feat in g_lyr:
            gid = str(fval(feat, fi_gid, "") or "")
            dup = fval(feat, fi_dup)
            dup = normalize_osm_ref(dup) if dup else ""
            seen_google.add(gid)
            if dup and policy == "osm_preferred_source_separated":
                google_matched_not_rendered.append([gid, f"osm:{dup}"])
                continue
            self._add_building(feat.GetGeometryRef(), "google", groups, stats, mode, collision_boxes)
            rendered.append([gid, "google_open_buildings_v3", gid, (f"osm:{dup}" if dup else "")])
        g_lyr.SetSpatialFilter(None)
        rendered.sort(); google_matched_not_rendered.sort(); osm_matched_not_rendered.sort()
        prims = []; mats = []
        total_v = total_t = 0
        for origin, kind in (("osm", "top"), ("osm", "side"), ("google", "top"), ("google", "side")):
            grp = groups[(origin, kind)]
            if not grp["indices"]:
                continue
            mats.append(MATERIALS[f"{origin}_{kind}"])
            prims.append({"positions": grp["positions"], "normals": None,
                          "indices": grp["indices"], "material": len(mats) - 1})
            total_v += len(grp["positions"]); total_t += len(grp["indices"]) // 3
        glb = rw.write_glb([{"name": "buildings", "primitives": prims}], mats)
        by_origin = {}
        for r in rendered:
            by_origin[r[1]] = by_origin.get(r[1], 0) + 1
        meta = {"counts": {"rendered_buildings": len(rendered),
                           "by_origin": dict(sorted(by_origin.items())),
                           "google_matched_preserved_not_rendered": len(google_matched_not_rendered),
                           "osm_matched_preserved_not_rendered": len(osm_matched_not_rendered),
                           "vertices": total_v, "triangles": total_t, **stats},
                "rendered": rendered,
                "google_matched_not_rendered": google_matched_not_rendered,
                "osm_matched_not_rendered": osm_matched_not_rendered}
        return glb, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--out", default="artifacts/runtime_world")
    ap.add_argument("--force", action="store_true", help="rebuild all chunks (ignore cache)")
    ap.add_argument("--building-policy", default=None,
                    choices=["osm_preferred_source_separated", "google_preferred", "both"])
    ap.add_argument("--building-height-osm", type=float, default=None)
    ap.add_argument("--building-height-google", type=float, default=None)
    args = ap.parse_args()
    global ROOT
    ROOT = os.path.abspath(args.root)
    out_root = os.path.join(ROOT, args.out)
    os.makedirs(out_root, exist_ok=True)

    if not os.path.exists(CANONICAL):
        raise SystemExit(f"missing canonical GeoPackage {CANONICAL} (run scripts/run_all.sh --bundle first)")
    if not os.path.exists(ELEVATION):
        raise SystemExit(f"missing canonical elevation {ELEVATION} (run scripts/build_rasters.py)")

    settings = copy.deepcopy(rw.DEFAULT_SETTINGS)
    if args.building_policy:
        settings["building_policy"] = args.building_policy
        if args.building_policy == "both":
            settings["building_policy"] = "both"
        elif args.building_policy == "google_preferred":
            settings["building_policy"] = "google_preferred"
    if args.building_height_osm is not None:
        settings["building_height_synthetic_m"]["osm"] = args.building_height_osm
    if args.building_height_google is not None:
        settings["building_height_synthetic_m"]["google_open_buildings_v3"] = args.building_height_google
    if settings["building_policy"] == "osm_preferred_source_separated":
        pass  # canonical default

    bundles = load_bundle_info()
    bundles_for_id = {k: v["bundle_id"] for k, v in bundles.items()}
    source_hashes = {
        "canonical_gpkg_sha256": sha256_file(CANONICAL),
        "elevation_tif_sha256": sha256_file(ELEVATION),
        "bundles": bundles_for_id,
    }

    ds = ogr.Open(CANONICAL)
    aoi_layer = ds.GetLayerByName("aoi_project_v1")
    if aoi_layer is None:
        raise SystemExit("canonical.gpkg lacks aoi_project_v1 layer")
    aoi_layer.ResetReading()
    aoi_feat = aoi_layer.GetNextFeature()
    aoi_geom = aoi_feat.GetGeometryRef().Clone(); aoi_srs = aoi_layer.GetSpatialRef()
    minx, maxx, miny, maxy = aoi_geom.GetEnvelope()  # OGR order: (minx, maxx, miny, maxy)
    aoi_area_m2 = aoi_geom.GetArea()

    grid_chunks = rw.chunks_for_envelope(minx, miny, maxx, maxy)
    cx_vals = [c[0] for c in grid_chunks]; cy_vals = [c[1] for c in grid_chunks]
    selected = []
    for (cx, cy) in grid_chunks:
        b = rw.chunk_bounds(cx, cy)
        rect_geom = ogr.Geometry(ogr.wkbPolygon)
        ring = ogr.Geometry(ogr.wkbLinearRing)
        for (x, y) in [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3]), (b[0], b[1])]:
            ring.AddPoint(float(x), float(y))
        rect_geom.AddGeometry(ring)
        if rect_geom.Intersects(aoi_geom):
            selected.append((cx, cy))
    selected.sort(key=lambda c: (c[1], c[0]))
    selected_set = set(selected)
    print(f"AOI envelope projected: {minx:.1f},{miny:.1f} .. {maxx:.1f},{maxy:.1f}; "
          f"grid chunks intersecting AOI: {len(selected)}", flush=True)

    gx0 = min(cx_vals) * rw.CHUNK_SIZE_M; gy0 = min(cy_vals) * rw.CHUNK_SIZE_M
    gx1 = (max(cx_vals) + 1) * rw.CHUNK_SIZE_M; gy1 = (max(cy_vals) + 1) * rw.CHUNK_SIZE_M
    print("building global terrain grid ...", flush=True)
    t0 = time.time()
    heights = HeightGrid(gx0, gy0, gx1, gy1)
    print(f"terrain grid {heights.cols}x{heights.rows} step {heights.step} m, "
          f"source-nodata {heights.nodata_source_count}, dilation-filled {heights.filled_count}, "
          f"elev {heights.min_elev:.1f}..{heights.max_elev:.1f} m ({time.time()-t0:.1f}s)", flush=True)

    print("building containment audit ...", flush=True)
    audit_summary, audit_sample = containment_audit(ds)
    with open(os.path.join(out_root, "building_containment_audit.json"), "w") as f:
        json.dump({"summary": audit_summary, "sample": audit_sample}, f, indent=1, sort_keys=True)
    print(f"containment audit: {audit_summary['categories']}", flush=True)

    # matched google by osm (for lineage + google_preferred skip set)
    print("indexing Google/OSM duplicate matches ...", flush=True)
    matched_by_osm = {}
    g_lyr = ds.GetLayerByName("buildings_external_google_v3")
    fi_gid = field_idx(g_lyr, "feature_id"); fi_dup = field_idx(g_lyr, "dup_osm_id")
    g_lyr.ResetReading()
    for feat in g_lyr:
        dup = fval(feat, fi_dup)
        if dup:
            matched_by_osm.setdefault(normalize_osm_ref(dup), []).append(str(fval(feat, fi_gid, "") or ""))
    print(f"matched OSM ids with >=1 Google duplicate: {len(matched_by_osm)}", flush=True)

    # spawns (settlement place coords from derived aoi_info when present)
    spawns = []
    settle_coords = {}
    aoi_info_path = os.path.join(DER, "aoi_info.json")
    if os.path.exists(aoi_info_path):
        info = json.load(open(aoi_info_path))
        for name, s in (info.get("settlements") or {}).items():
            settle_coords[name] = (s["lon"], s["lat"], s.get("osm_id"))
    src_srs = osr.SpatialReference(); src_srs.ImportFromEPSG(4326)
    src_srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    dst_srs = aoi_srs.Clone(); dst_srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    ct = osr.CoordinateTransformation(src_srs, dst_srs)
    spawn_specs = [("central_harare", "Harare"), ("chitungwiza", "Chitungwiza"),
                   ("goromonzi_eastern_corridor", "Goromonzi"), ("norton_western_corridor", "Norton")]
    for spawn_name, settle in spawn_specs:
        if settle in settle_coords:
            lon, lat, oid = settle_coords[settle]
            note = f"{settle} place node {oid}"
        else:
            hard = {s[0]: s for s in SPAWNS_LONLAT}
            _, note, lon, lat = hard[spawn_name]
            if lon is None:
                continue
        pt = ogr.Geometry(ogr.wkbPoint); pt.AddPoint(lon, lat); pt.Transform(ct)
        px, py = pt.GetX(), pt.GetY()
        # Snap the runtime spawn to the nearest canonical road centreline
        # point within 1 km (documented placement rule; the place point
        # itself is retained below). This guarantees a walkable start on
        # mapped road geometry instead of possibly inside a footprint.
        snap = None
        rlyr = ds.GetLayerByName("transport_roads")
        fi_rid = field_idx(rlyr, "osm_id"); fi_rway = field_idx(rlyr, "osm_way_id")
        fi_rcls = field_idx(rlyr, "highway")
        rlyr.SetSpatialFilterRect(px - 1000, py - 1000, px + 1000, py + 1000)
        rlyr.ResetReading()
        for rfeat in rlyr:
            rref = fval(rfeat, fi_rid) or fval(rfeat, fi_rway)
            for line in line_parts(rfeat.GetGeometryRef()):
                for i in range(len(line) - 1):
                    ax, ay = line[i]; bx, by = line[i + 1]
                    dx, dy = bx - ax, by - ay
                    seg2 = dx * dx + dy * dy
                    t = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
                    qx, qy = ax + dx * t, ay + dy * t
                    d = math.hypot(px - qx, py - qy)
                    if snap is None or d < snap[0]:
                        snap = (d, qx, qy, str(rref) if rref is not None else "", str(fval(rfeat, fi_rcls, "") or ""))
        rlyr.SetSpatialFilter(None)
        spawn_x, spawn_y = (snap[1], snap[2]) if snap else (px, py)
        spawns.append({"name": spawn_name, "settlement": settle, "note": note,
                       "place_lonlat": [lon, lat], "place_projected_m": [round(px, 3), round(py, 3)],
                       "spawn_snapped_to_nearest_road": bool(snap),
                       "nearest_road": ({"osm_ref": snap[3], "highway": snap[4],
                                         "distance_from_place_m": round(snap[0], 2)} if snap else None),
                       "lonlat_note": "lon/lat here are the settlement place point; godot_world_m/projected_m are the snapped spawn",
                       "projected_m": [round(spawn_x, 3), round(spawn_y, 3)],
                       "godot_world_m": [round(v, 3) for v in rw.projected_to_godot_world(spawn_x, spawn_y, heights.height_at(spawn_x, spawn_y))],
                       "terrain_elevation_m": round(heights.height_at(spawn_x, spawn_y), 3),
                       "chunk_id": rw.chunk_id(*rw.chunk_of_point(spawn_x, spawn_y))})

    # cache
    cache_path = os.path.join(out_root, CACHE_NAME)
    cache = {"chunk_keys": {}}
    prev_manifest = None
    prev_by_cid = {}
    if not args.force and os.path.exists(cache_path):
        try:
            cache = json.load(open(cache_path))
        except Exception:
            cache = {"chunk_keys": {}}
    prev_manifest_path = os.path.join(out_root, "runtime-manifest.json")
    if not args.force and os.path.exists(prev_manifest_path):
        try:
            prev_manifest = json.load(open(prev_manifest_path))
            for ch in prev_manifest.get("chunks", []):
                prev_by_cid[ch.get("chunk_id")] = ch
        except Exception:
            prev_manifest = None

    seen_roads = {"transport_roads": set(), "transport_railways": set()}
    seen_osm = set(); seen_google = set()
    chunk_entries = []
    inventory = []
    reused = rebuilt = 0
    t_start = time.time()
    for idx, (cx, cy) in enumerate(selected):
        cid = rw.chunk_id(cx, cy)
        bounds = rw.chunk_bounds(cx, cy)
        chunk_dir_rel = f"chunks/{cid}"
        chunk_dir = os.path.join(out_root, "chunks", cid)
        key = rw.asset_cache_key("chunk", settings, source_hashes, cid)
        prev = prev_by_cid.get(cid)
        cache_hit = (not args.force and cache.get("chunk_keys", {}).get(cid) == key and prev is not None)
        if cache_hit:
            # verify every previous asset still hash-matches before reuse
            for asset in prev.get("assets", {}).values():
                p = os.path.join(out_root, asset["path"])
                if not os.path.exists(p) or sha256_file(p) != asset["sha256"]:
                    cache_hit = False
                    break
        if cache_hit:
            chunk_entries.append(prev)
            inventory.append({"chunk_id": cid,
                              "assets": {k: v["sha256"] for k, v in prev["assets"].items()}})
            # still need global seen-sets: lineage records carry ids
            lin = json.load(open(os.path.join(out_root, prev["assets"]["lineage"]["path"])))
            for rec in lin.get("roads", []):
                seen_roads[rec[0]].add(rec[1])
            for rec in lin.get("buildings_rendered", []):
                if rec[1] == "osm":
                    seen_osm.add(rec[2])
                else:
                    seen_google.add(rec[2])
            for rec in lin.get("google_matched_not_rendered", []):
                seen_google.add(rec[0])
            for rec in lin.get("osm_matched_not_rendered", []):
                seen_osm.add(rec[0][4:] if rec[0].startswith("osm:") else rec[0])
            reused += 1
            if (idx + 1) % 100 == 0:
                print(f"[{idx+1}/{len(selected)}] chunk {cid} reused ({time.time()-t_start:.0f}s)", flush=True)
            continue
        rebuilt += 1
        builder = ChunkBuilder(ds, heights, cx, cy, settings, matched_by_osm)
        os.makedirs(chunk_dir, exist_ok=True)
        terrain_glb, terrain_meta = builder.build_terrain()
        lod_cfg = settings.get("lod", {})
        terrain_lod1_glb, terrain_lod1_meta = builder.build_terrain_lod(
            int(lod_cfg.get("terrain_strides", {}).get("lod1", 2)))
        terrain_lod2_glb, terrain_lod2_meta = builder.build_terrain_lod(
            int(lod_cfg.get("terrain_strides", {}).get("lod2", 5)))
        roads_glb, roads_meta = builder.build_roads(seen_roads)
        roads_lod1_glb, roads_lod1_meta = builder.build_roads(
            {"transport_roads": set(), "transport_railways": set()}, far=True)
        collision_boxes = []
        buildings_glb, buildings_meta = builder.build_buildings(
            seen_osm, seen_google, mode="full", collision_boxes=collision_boxes)
        buildings_lod1_glb, buildings_lod1_meta = builder.build_buildings(
            set(), set(), mode="lod1")
        buildings_lod2_glb, buildings_lod2_meta = builder.build_buildings(
            set(), set(), mode="lod2")
        lineage_obj = {
            "chunk_id": cid,
            "schema": "rd-lineage-v1",
            "roads": roads_meta["lineage"],
            "buildings_rendered": buildings_meta["rendered"],
            "google_matched_not_rendered": buildings_meta["google_matched_not_rendered"],
            "osm_matched_not_rendered": buildings_meta["osm_matched_not_rendered"],
        }
        chunk_obj = {
            "chunk_id": cid,
            "chunk_grid": [cx, cy],
            "bounds_projected_m": [bounds[0], bounds[1], bounds[2], bounds[3]],
            "terrain": terrain_meta,
            "counts": {"roads": roads_meta["counts"], "buildings": buildings_meta["counts"]},
        }
        assets = {}
        for name, data in (("terrain", terrain_glb), ("roads", roads_glb), ("buildings", buildings_glb),
                           ("terrain_lod1", terrain_lod1_glb), ("terrain_lod2", terrain_lod2_glb),
                           ("roads_lod1", roads_lod1_glb),
                           ("buildings_lod1", buildings_lod1_glb), ("buildings_lod2", buildings_lod2_glb)):
            rel = f"{chunk_dir_rel}/{name}.glb"
            with open(os.path.join(out_root, rel), "wb") as f:
                f.write(data)
            assets[name] = {"path": rel, "size_bytes": len(data),
                            "sha256": hashlib.sha256(data).hexdigest()}
        by_origin_boxes = {"osm": 0, "google_open_buildings_v3": 0}
        for b in collision_boxes:
            by_origin_boxes["osm" if b[6] == 0 else "google_open_buildings_v3"] += 1
        collision_obj = {
            "chunk_id": cid,
            "schema": "rd-collision-v1",
            "units": ("chunk-local Godot metres: x east 0..1800 from chunk SW corner, "
                      "y elevation, z south-positive (north edge -1800); "
                      "boxes are [x_min,y_base,z_min,x_max,y_top,z_max,origin] "
                      "with origin 0=osm 1=google_open_buildings_v3; "
                      "heights use the synthetic placeholder heights in settings"),
            "bounds_projected_m": [bounds[0], bounds[1], bounds[2], bounds[3]],
            "boxes": collision_boxes,
            "counts": {"boxes": len(collision_boxes), "by_origin": by_origin_boxes},
        }
        collision_bytes = json.dumps(collision_obj, sort_keys=True, separators=(",", ":")).encode()
        rel = f"{chunk_dir_rel}/collision.json"
        with open(os.path.join(out_root, rel), "wb") as f:
            f.write(collision_bytes)
        assets["collision"] = {"path": rel, "size_bytes": len(collision_bytes),
                               "sha256": hashlib.sha256(collision_bytes).hexdigest()}
        lineage_bytes = json.dumps(lineage_obj, sort_keys=True, separators=(",", ":")).encode()
        rel = f"{chunk_dir_rel}/lineage.json"
        with open(os.path.join(out_root, rel), "wb") as f:
            f.write(lineage_bytes)
        assets["lineage"] = {"path": rel, "size_bytes": len(lineage_bytes),
                             "sha256": hashlib.sha256(lineage_bytes).hexdigest()}
        chunk_bytes = json.dumps(chunk_obj, sort_keys=True, separators=(",", ":")).encode()
        rel = f"{chunk_dir_rel}/chunk.json"
        with open(os.path.join(out_root, rel), "wb") as f:
            f.write(chunk_bytes)
        assets["chunk"] = {"path": rel, "size_bytes": len(chunk_bytes),
                           "sha256": hashlib.sha256(chunk_bytes).hexdigest()}
        nb = {}
        for dname, (nx, ny) in rw.neighbours(cx, cy).items():
            nb[dname] = rw.chunk_id(nx, ny) if (nx, ny) in selected_set else None
        entry = {
            "chunk_id": cid,
            "chunk_grid": [cx, cy],
            "bounds_projected_m": {"min_east": bounds[0], "min_north": bounds[1],
                                   "max_east": bounds[2], "max_north": bounds[3]},
            "bounds_godot_world_m": {"x_min": bounds[0] - rw.ORIGIN_EASTING_M,
                                     "x_max": bounds[2] - rw.ORIGIN_EASTING_M,
                                     "z_min_north_edge": -(bounds[3] - rw.ORIGIN_NORTHING_M),
                                     "z_max_south_edge": -(bounds[1] - rw.ORIGIN_NORTHING_M)},
            "neighbours": nb,
            "assets": assets,
            "counts": {
                "terrain": terrain_meta["counts"],
                "roads_source_features": roads_meta["counts"]["source_features_in_chunk"],
                "roads_by_class": roads_meta["counts_by_class"],
                "buildings": buildings_meta["counts"],
            },
            "lods": {
                "terrain": {
                    "lod0": {"asset": "terrain", "step_m": rw.TERRAIN_STEP_M,
                             **dict(zip(("vertices", "triangles", "surfaces"), rw.glb_mesh_stats(terrain_glb)))},
                    "lod1": {"asset": "terrain_lod1", "step_m": terrain_lod1_meta["counts"]["step_m"],
                             **dict(zip(("vertices", "triangles", "surfaces"), rw.glb_mesh_stats(terrain_lod1_glb)))},
                    "lod2": {"asset": "terrain_lod2", "step_m": terrain_lod2_meta["counts"]["step_m"],
                             **dict(zip(("vertices", "triangles", "surfaces"), rw.glb_mesh_stats(terrain_lod2_glb)))},
                },
                "roads": {
                    "lod0": {"asset": "roads",
                             **dict(zip(("vertices", "triangles", "surfaces"), rw.glb_mesh_stats(roads_glb))),
                             "source_features": roads_meta["counts"]["source_features_in_chunk"]},
                    "lod1_far": {"asset": "roads_lod1",
                                 **dict(zip(("vertices", "triangles", "surfaces"), rw.glb_mesh_stats(roads_lod1_glb))),
                                 "source_features": roads_lod1_meta["counts"]["source_features_in_chunk"],
                                 "classes_kept": lod_cfg.get("roads_far_classes", [])},
                },
                "buildings": {
                    "lod0": {"asset": "buildings",
                             **dict(zip(("vertices", "triangles", "surfaces"), rw.glb_mesh_stats(buildings_glb))),
                             "rendered": buildings_meta["counts"]["rendered_buildings"]},
                    "lod1": {"asset": "buildings_lod1",
                             **dict(zip(("vertices", "triangles", "surfaces"), rw.glb_mesh_stats(buildings_lod1_glb))),
                             "rendered": buildings_lod1_meta["counts"]["rendered_buildings"]},
                    "lod2": {"asset": "buildings_lod2",
                             **dict(zip(("vertices", "triangles", "surfaces"), rw.glb_mesh_stats(buildings_lod2_glb))),
                             "rendered": buildings_lod2_meta["counts"]["rendered_buildings"]},
                },
                "collision": {"asset": "collision", "boxes": len(collision_boxes),
                              "by_origin": by_origin_boxes},
            },
        }
        chunk_entries.append(entry)
        inventory.append({"chunk_id": cid, "assets": {k: v["sha256"] for k, v in assets.items()}})
        cache.setdefault("chunk_keys", {})[cid] = key
        if (idx + 1) % 25 == 0 or idx == 0:
            print(f"[{idx+1}/{len(selected)}] chunk {cid} rebuilt "
                  f"bld={buildings_meta['counts']['rendered_buildings']} "
                  f"roads={roads_meta['counts']['source_features_in_chunk']} "
                  f"({time.time()-t_start:.0f}s)", flush=True)

    ds = None
    # no-loss checks against canonical layer counts
    ds2 = ogr.Open(CANONICAL)
    totals = {}
    for layer_name, seen in (("transport_roads", seen_roads["transport_roads"]),
                             ("transport_railways", seen_roads["transport_railways"]),
                             ("buildings", seen_osm),
                             ("buildings_external_google_v3", seen_google)):
        lyr = ds2.GetLayerByName(layer_name)
        totals[layer_name] = {"feature_count": lyr.GetFeatureCount(),
                              "unique_ids_seen_in_export": len(seen)}
    ds2 = None
    missing = {k: v["feature_count"] - v["unique_ids_seen_in_export"] for k, v in totals.items()}
    # buildings seen sets keyed by source ids rendered/skipped; google set
    # holds all google rows (rendered + matched-preserved). OSM matched
    # skipped rows are added above. Differences here are fatal (no loss).
    if any(v != 0 for v in missing.values()):
        json.dump(cache, open(cache_path, "w"), indent=1, sort_keys=True)
        raise SystemExit(f"NO-LOSS CHECK FAILED (feature_count - unique seen): {missing} totals={totals}; "
                         "manifest not written")
    print(f"no-loss check OK: {totals}", flush=True)

    chunk_entries.sort(key=lambda e: (e["chunk_grid"][1], e["chunk_grid"][0]))
    inventory.sort(key=lambda e: e["chunk_id"])
    export_id = rw.compute_export_id(settings, bundles_for_id, inventory)
    total_bytes = sum(a["size_bytes"] for e in chunk_entries for a in e["assets"].values())
    manifest = {
        "schema_version": rw.EXPORT_SCHEMA_VERSION,
        "export_schema_version": rw.EXPORT_SCHEMA_VERSION,
        "export_id": export_id,
        "contract": {
            "contract_version": rw.CONTRACT_VERSION,
            "source_crs": rw.SOURCE_CRS_NAME,
            "source_crs_proj4": rw.SOURCE_CRS_PROJ4,
            "world_origin_projected_m": [rw.ORIGIN_EASTING_M, rw.ORIGIN_NORTHING_M],
            "world_origin_lonlat": [rw.ORIGIN_LON_E, rw.ORIGIN_LAT],
            "godot_axes": {"x": "east (projected easting - origin)", "y": "up (elevation, metres)",
                           "z": "south (-(projected northing - origin)); north is -Z"},
            "unit_m": 1.0,
            "vertical_datum": rw.VERTICAL_DATUM,
            "elevation_units": rw.ELEVATION_UNITS,
            "chunk_size_m": rw.CHUNK_SIZE_M,
            "terrain_step_m": rw.TERRAIN_STEP_M,
            "chunk_local_origin": "projected SW corner of the chunk, expressed in Godot axes",
        },
        "settings": settings,
        "source_bundles": bundles,
        "source_datasets": [
            {"name": "BGS/Zimbabwe Open GIS Data (Zenodo 17425387) SRTM + Sentinel-2",
             "version": "record 10.5281/zenodo.17425387", "licence": "see docs/SOURCES.md (component terms)",
             "role": "terrain elevation source (canonical elevation_srtm_aoi.tif, 30 m)"},
            {"name": "Geofabrik Zimbabwe OSM extract", "version": "zimbabwe-261230 (2026-12-30)",
             "licence": "ODbL-1.0", "role": "roads, railways, OSM buildings and all canonical vectors"},
            {"name": "ESA WorldCover", "version": "10 m 2021 v200", "licence": "CC BY 4.0",
             "role": "evaluated for runtime; elevation/roads/buildings from canonical layers (see report)"},
            {"name": "Google Open Buildings V3", "version": "v3 tile 193 (inference 2023-05)",
             "licence": "CC BY 4.0 elected (dual CC BY 4.0 / ODbL v1.0)", "role": "Google building footprints"},
        ],
        "aoi": {"name": "greater_harare_project_aoi_v1", "area_km2": round(aoi_area_m2 / 1e6, 2),
                "bounds_projected_m": {"min_east": minx, "min_north": miny, "max_east": maxx, "max_north": maxy},
                "chunk_grid": {"size_m": rw.CHUNK_SIZE_M, "origin_projected_m": [rw.ORIGIN_EASTING_M, rw.ORIGIN_NORTHING_M],
                               "chunks_intersecting_aoi": len(selected)}},
        "terrain_global_grid": {"cols": heights.cols, "rows": heights.rows, "step_m": rw.TERRAIN_STEP_M,
                                "southwest_projected_m": [heights.minx, heights.miny],
                                "source_nodata_points": heights.nodata_source_count,
                                "dilation_filled_points": heights.filled_count,
                                "elevation_range_m": [heights.min_elev, heights.max_elev]},
        "spawns": spawns,
        "building_containment_audit": {"summary": audit_summary, "path": "building_containment_audit.json"},
        "building_policy": {
            "mode": settings["building_policy"],
            "description": ("Source-separated records: OSM geometry rendered for OSM buildings; "
                            "Google geometry rendered only without an OSM duplicate. Matched records "
                            "of the non-rendered source are preserved in per-chunk lineage.json "
                            "(*_matched_not_rendered) and re-renderable under other policies."),
            "synthetic_height_note": "height_synthetic_m values in settings are configurable rendering placeholders, not source facts.",
        },
        "lod": {
            "schema_note": ("Ticket 009 schema 2.0.0. v1 (Ticket 008) exports remain "
                            "verifiable: verifier recomputes export_id with "
                            "schema_version 1.0.0 and requires only the v1 assets."),
            "terrain": {"near_step_m": rw.TERRAIN_STEP_M,
                        "source_nominal_resolution_m": 30,
                        "source": "canonical SRTM elevation_srtm_aoi.tif (bilinear sampling onto the global 60 m grid)",
                        "levels": {"lod0": {"asset_suffix": "terrain", "step_m": 60.0, "stride": 1},
                                   "lod1": {"asset_suffix": "terrain_lod1", "step_m": 120.0, "stride": 2},
                                   "lod2": {"asset_suffix": "terrain_lod2", "step_m": 300.0, "stride": 5}},
                        "edge_sharing": "vertices at every stride are a subset of the global 60 m grid samples; adjacent chunks share identical edge heights at every LOD (verified) and edge normals come from the same global grid"},
            "buildings": {
                "lod0": "full triangulated footprints (terrain-following vertices), as in v1",
                "lod1": "same rendered set; outer/hole rings Douglas-Peucker simplified within settings.lod.buildings_lod1_simplify_tolerance_m (dropped vertices lie within tolerance of kept segments)",
                "lod2": "same rendered set; axis-aligned bounding-box prism per clipped footprint part (documented deviation: bbox; holes not represented at this distance)",
                "collision": "precomputed per chunk in collision.json (axis-aligned boxes from grid-run rasterisation of each clipped footprint at settings.lod.collision_cell_m, run-corner terrain heights + synthetic heights); runtime activates boxes only within collision_chunk_radius, independently of visual tier; no trimesh collision from render meshes",
                "synthetic_height_note": "LOD conversions preserve the synthetic placeholder heights in settings; they are never factual attributes"},
            "roads": {
                "lod0": "all classes, full centrelines (as v1)",
                "lod1_far": "major classes only (settings.lod.roads_far_classes incl. railway), centrelines Douglas-Peucker simplified within roads_far_simplify_tolerance_m with endpoints kept; minor classes omitted at distance by explicit policy"},
            "distance_tiers_m": settings.get("lod", {}).get("distance_tiers_m", {}),
            "streaming": {"chunk_load_radius": settings["streaming"]["chunk_load_radius"],
                          "visual_radius_chunks": settings.get("lod", {}).get("visual_radius_chunks", 2),
                          "loads_per_frame_budget": settings["streaming"]["loads_per_frame_budget"],
                          "unload_hysteresis_chunks": 1,
                          "note": "runtime policy in godot/scripts/main.gd: tier from camera distance to chunk centre with hysteresis, nearest/predicted-first load priority; terrain collision loads ahead of visuals within collision radius"},
            "collision_policy": {"chunk_radius": settings.get("lod", {}).get("collision_chunk_radius", 1),
                                 "hysteresis_chunks": settings.get("lod", {}).get("collision_hysteresis_chunks", 1),
                                 "representation": "collision.json axis-aligned boxes (grid-run footprint rasterisation, cell_m in settings.lod), shared unit BoxShape3D scaled per shape in the runtime"},
        },
        "totals": {"chunks": len(chunk_entries), "asset_bytes_total": total_bytes,
                   "unique_source_features_seen": totals},
        "chunks": chunk_entries,
    }
    with open(os.path.join(out_root, "runtime-manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1, sort_keys=True)
        f.write("\n")
    json.dump(cache, open(cache_path, "w"), indent=1, sort_keys=True)
    print(f"export {export_id}: {len(chunk_entries)} chunks, {total_bytes} asset bytes, "
          f"rebuilt={rebuilt} reused={reused}, total {time.time()-t_start:.0f}s", flush=True)
    print(f"manifest: {os.path.join(args.out, 'runtime-manifest.json')}")


if __name__ == "__main__":
    main()
