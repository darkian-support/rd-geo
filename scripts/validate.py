#!/usr/bin/env python3
"""Automated validation of canonical outputs -> data/derived/validation.json
and docs/reports/VALIDATION_REPORT.md. Fails (exit 1) only on hard errors:
missing required settlement in AOI, empty required layer, missing CRS.
Warnings (invalid geometry counts, nodata coverage, duplicates) are reported."""
import json, os, re, sys
from osgeo import ogr, osr, gdal
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gpkg_crs  # noqa: E402  (stdlib SQLite GeoPackage CRS metadata checker)

ogr.UseExceptions(); gdal.UseExceptions()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DER = os.path.join(ROOT, "data/derived")
AOI_INFO = os.path.join(DER, "aoi_info.json")
REQUIRED_SETTLEMENTS = ["Harare", "Chitungwiza", "Epworth", "Norton", "Ruwa", "Domboshava", "Goromonzi", "Arcturus"]
OSM_NAME_ALIASES = {"Domboshava": "Domboshawa"}
REQUIRED_LAYERS = ["transport_roads", "buildings", "hydro_waterways", "hydro_water_bodies",
                   "landuse_natural", "settlements_places", "aoi_project_v1"]
warnings = []; errors = []


def layer_stats(gpkg, expected_crs_info=None):
    ds = ogr.Open(gpkg)
    out = {}
    for i in range(ds.GetLayerCount()):
        lyr = ds.GetLayerByIndex(i); name = lyr.GetName()
        defn = lyr.GetLayerDefn()
        srs = lyr.GetSpatialRef()
        fields = [defn.GetFieldDefn(j).GetName() for j in range(defn.GetFieldCount())]
        total = invalid = no_geom = 0; ids = set(); dup = 0; src_ok = 0; missing_ref = 0
        has_osm_id = "osm_id" in fields; has_way_id = "osm_way_id" in fields
        has_src = "canon_source_id" in [f.lower() for f in fields]
        lyr.ResetReading()
        for f in lyr:
            total += 1
            g = f.GetGeometryRef()
            if g is None: no_geom += 1; continue
            if not g.IsValid(): invalid += 1
            # OGR OSM driver: way polygons carry the way id in osm_way_id (osm_id null);
            # relations carry it in osm_id. Count duplicates on whichever is present.
            oid = None
            if has_way_id: oid = f.GetField("osm_way_id")
            if not oid and has_osm_id: oid = f.GetField("osm_id")
            if not oid: missing_ref += 1
            elif oid in ids: dup += 1
            else: ids.add(oid)
            if has_src and f.GetField("canon_source_id"): src_ok += 1
        # CRS reporting: prefer the SQLite metadata tables (Ticket 002). OGR
        # GetName() returns 'unknown' for a nameless-but-valid custom CRS, so
        # a bare GetName() must never be the whole story.
        crs_label = srs.GetName() if srs else None
        crs_detail = None
        if expected_crs_info is not None:
            crs_detail = expected_crs_info["layers"].get(name)
            if crs_detail is not None:
                crs_label = crs_detail.get("crs_label") or crs_label
        out[name] = {"feature_count": total, "invalid_geometries": invalid, "missing_geometry": no_geom,
                     "missing_osm_reference": missing_ref,
                     "duplicate_osm_ids": dup, "has_crs": srs is not None,
                     "crs_name": srs.GetName() if srs else None,
                     "crs_label": crs_label,
                     "crs_srs_id": crs_detail.get("geometry_srs_id") if crs_detail else None,
                     "crs_srs_name": crs_detail.get("srs_name") if crs_detail else None,
                     "crs_ok": crs_detail.get("ok") if crs_detail else None,
                     "fields": fields, "features_with_source_id": src_ok}
        if total == 0: warnings.append(f"layer {name} is EMPTY")
        if invalid: warnings.append(f"layer {name}: {invalid} invalid geometries after --makevalid repair")
        if dup: warnings.append(f"layer {name}: {dup} duplicate osm_id occurrences (not silently removed)")
    ds = None; return out


def settlement_checks(aoi_gpkg):
    ds = ogr.Open(aoi_gpkg); lyr = ds.GetLayerByName("aoi_project_v1")
    lyr.ResetReading(); _f = lyr.GetNextFeature(); aoi = _f.GetGeometryRef().Clone(); aoi_srs = lyr.GetSpatialRef()
    info = json.load(open(AOI_INFO))
    results = {}
    for nm in REQUIRED_SETTLEMENTS:
        s = info["settlements"][nm]
        ct = None
        src = osr.SpatialReference(); src.ImportFromEPSG(4326); src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        aoi_srs2 = aoi_srs.Clone(); aoi_srs2.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        ct = osr.CoordinateTransformation(src, aoi_srs2)
        pt = ogr.Geometry(ogr.wkbPoint); pt.AddPoint(s["lon"], s["lat"])
        pt2 = pt.Clone(); pt2.Transform(ct)
        inside = bool(aoi.Contains(pt2))
        results[nm] = {"osm_id": s["osm_id"], "osm_name": s.get("osm_name", OSM_NAME_ALIASES.get(nm, nm)),
                       "lon": s["lon"], "lat": s["lat"], "inside_aoi": inside}
        if not inside: errors.append(f"required settlement {nm} point is OUTSIDE AOI")
    ds = None; return results


def raster_aoi_coverage():
    rinfo_path = os.path.join(DER, "raster_info.json")
    if not os.path.exists(rinfo_path): return {}
    info = json.load(open(rinfo_path))
    # deterministic 500 m grid sample of AOI points in metric CRS
    ds = ogr.Open(os.path.join(DER, "aoi.gpkg")); lyr = ds.GetLayerByName("aoi_project_v1")
    lyr.ResetReading(); _f = lyr.GetNextFeature(); aoi = _f.GetGeometryRef().Clone(); ds = None
    minx, maxx, miny, maxy = aoi.GetEnvelope()
    pts = []
    y = miny
    while y <= maxy:
        x = minx
        while x <= maxx:
            p = ogr.Geometry(ogr.wkbPoint); p.AddPoint(x, y)
            if aoi.Contains(p): pts.append((x, y))
            x += 500
        y += 500
    out = {}
    for key, ri in info.get("outputs", {}).items():
        path = os.path.join(ROOT, ri["path"])
        d = gdal.Open(path)
        gt = d.GetGeoTransform()
        # solve [gt1 gt2; gt4 gt5] * (col,row) = (x-gt0, y-gt3)
        det = gt[1] * gt[5] - gt[2] * gt[4]
        b = d.GetRasterBand(1); nd = b.GetNoDataValue()
        valid = 0
        for x, y in pts:
            dx, dy = x - gt[0], y - gt[3]
            col = int((gt[5] * dx - gt[2] * dy) / det)
            row = int((-gt[4] * dx + gt[1] * dy) / det)
            if 0 <= col < d.RasterXSize and 0 <= row < d.RasterYSize:
                v = b.ReadAsArray(col, row, 1, 1)[0, 0]
                if nd is None or v != nd: valid += 1
        frac = valid / len(pts) if pts else 0
        out[key] = {"size_px": ri["size_px"], "pixel_size_m": ri["pixel_size_m"],
                    "nodata_band1": nd, "aoi_sample_points": len(pts),
                    "valid_fraction_of_aoi_samples_band1": frac,
                    "band_stats": ri["band_stats"]}
        if frac < 0.99: warnings.append(f"raster {key}: only {frac:.1%} of AOI sample points have valid band-1 data")
        d = None
    return out


def intermediate_invalid():
    inter = os.path.join(DER, "intermediate"); out = {}
    if not os.path.isdir(inter): return out
    for fn in sorted(os.listdir(inter)):
        if fn.endswith(".gpkg"):
            st = layer_stats(os.path.join(inter, fn))
            out[fn] = st
    return out


def main():
    gpkg = os.path.join(DER, "canonical.gpkg")
    # Ticket 002: inspect GeoPackage CRS metadata tables directly and compare
    # with the expected custom TM CRS. Missing/inconsistent metadata is a hard
    # error; a merely unnamed ('unknown') but correct definition is a warning.
    crs_info = gpkg_crs.inspect_gpkg(gpkg) if os.path.exists(gpkg) else None
    if crs_info is not None:
        for p in crs_info["problems"]:
            errors.append(f"canonical.gpkg CRS metadata: {p}")
        for w in crs_info["warnings"]:
            warnings.append(f"canonical.gpkg CRS metadata: {w}")
    stats = layer_stats(gpkg, crs_info) if os.path.exists(gpkg) else {}
    for rl in REQUIRED_LAYERS:
        if rl not in stats: errors.append(f"required layer {rl} missing from canonical.gpkg")
        elif stats[rl]["feature_count"] == 0: errors.append(f"required layer {rl} is empty")
    settle = settlement_checks(os.path.join(DER, "aoi.gpkg")) if os.path.exists(AOI_INFO) else {}

    # road oneway/semantics preserved?
    roads = stats.get("transport_roads", {})
    road_oneway = None
    if roads:
        ds = ogr.Open(gpkg); lyr = ds.GetLayerByName("transport_roads")
        ot_idx = lyr.GetLayerDefn().GetFieldIndex("other_tags")
        n = with_oneway = 0; lyr.ResetReading()
        for f in lyr:
            n += 1
            if ot_idx >= 0 and f.GetField(ot_idx) and '"oneway"' in f.GetField(ot_idx): with_oneway += 1
            if n >= 200000: break
        road_oneway = {"checked": n, "with_oneway_tag_in_other_tags": with_oneway}
        ds = None

    aoi_info = json.load(open(AOI_INFO)) if os.path.exists(AOI_INFO) else {}
    report = {
        "aoi": {"area_km2": aoi_info.get("area_km2"), "bbox_4326": aoi_info.get("bbox_4326"),
                "metric_crs": aoi_info.get("metric_crs_proj4"),
                "epsg32736_point_scale_range": aoi_info.get("epsg32736_point_scale_range"),
                "valid": aoi_info.get("valid")},
        "settlements_required": settle,
        "corridors": aoi_info.get("corridors", {}),
        "layers": stats,
        "gpkg_crs_metadata": ({"ok": crs_info["ok"], "problems": crs_info["problems"],
                               "warnings": crs_info["warnings"]} if crs_info else None),
        "intermediate_prepair_layers": intermediate_invalid(),
        "rasters": raster_aoi_coverage(),
        "roads_oneway_preservation_sample": road_oneway,
        "warnings": warnings, "errors": errors,
    }
    report["warnings"] = list(dict.fromkeys(report["warnings"]))
    json.dump(report, open(os.path.join(DER, "validation.json"), "w"), indent=1)
    # markdown
    lines = ["# Validation Report", "",
             "Generated by `scripts/validate.py`. Machine-readable sibling: `data/derived/validation.json` (gitignored derived store).", ""]
    lines += [f"- AOI area: {report['aoi']['area_km2']} km2; valid: {report['aoi']['valid']}",
              f"- AOI bbox (EPSG:4326): {report['aoi']['bbox_4326']}",
              f"- Metric CRS: `{report['aoi']['metric_crs']}`",
              f"- EPSG:32736 point scale range across AOI settlements: {report['aoi']['epsg32736_point_scale_range']}", "",
              "## Required settlements", "",
              "| Settlement | OSM id | Inside AOI |", "|---|---|---|"]
    for nm, s in settle.items(): lines.append(f"| {nm} | {s['osm_id']} | {s['inside_aoi']} |")
    lines += ["", "## Layers (canonical.gpkg)", "",
              "| Layer | Features | Invalid | Duplicate osm_ids | CRS | With source id |", "|---|---|---|---|---|---|"]
    for nm, s in stats.items():
        lines.append(f"| {nm} | {s['feature_count']} | {s['invalid_geometries']} | {s['duplicate_osm_ids']} | {s.get('crs_label') or s['crs_name']} | {s['features_with_source_id']} |")
    if crs_info is not None:
        lines += ["", "## GeoPackage CRS metadata (SQLite tables)", "",
                  "Checked directly in `gpkg_spatial_ref_sys` / `gpkg_contents` / "
                  "`gpkg_geometry_columns` against the expected custom TM CRS "
                  f"`{gpkg_crs.METRIC_NAME}` (`{gpkg_crs.METRIC_PROJ4}`).", "",
                  "| Layer | srs_id | Stored srs_name | CRS ok |", "|---|---|---|---|"]
        for nm, info in crs_info["layers"].items():
            lines.append(f"| {nm} | {info.get('geometry_srs_id')} | {info.get('srs_name')} | {info['ok']} |")
    lines += ["", "## Rasters", "",
              "| Output | Size px | Pixel size m | AOI valid fraction (band 1, 500 m samples) |", "|---|---|---|---|"]
    for k, r in report["rasters"].items():
        lines.append(f"| {k} | {r['size_px']} | {r['pixel_size_m']} | {r['valid_fraction_of_aoi_samples_band1']:.3f} |")
    lines += ["", "## Roads oneway preservation (sample)", "", f"`{road_oneway}`", "",
              "## Warnings", ""] + ([f"- {w}" for w in report["warnings"]] or ["- none"])
    lines += ["", "## Errors", ""] + ([f"- {e}" for e in errors] or ["- none"])
    rdir = os.path.join(ROOT, "docs/reports"); os.makedirs(rdir, exist_ok=True)
    open(os.path.join(rdir, "VALIDATION_REPORT.md"), "w").write("\n".join(lines) + "\n")
    print(f"errors={len(errors)} warnings={len(report['warnings'])}")
    for e in errors: print("ERROR:", e)
    for w in report["warnings"]: print("WARN:", w)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
