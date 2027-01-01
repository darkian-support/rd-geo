#!/usr/bin/env python3
"""Automated validation of canonical outputs -> data/derived/validation.json
and docs/reports/VALIDATION_REPORT.md. Fails (exit 1) only on hard errors:
missing required settlement in AOI, empty required layer, missing CRS.
Warnings (invalid geometry counts, nodata coverage, duplicates) are reported."""
import json, os, re, sys
from osgeo import ogr, osr, gdal
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gpkg_crs  # noqa: E402  (stdlib SQLite GeoPackage CRS metadata checker)
import landcover as lcmod  # noqa: E402  (ESA WorldCover legend/inspection, Ticket 003)
import buildings as bmod  # noqa: E402  (Google Open Buildings V3, Ticket 007)
from verify_landcover_bundle import verify_landcover  # noqa: E402
from verify_building_bundle import verify_buildings  # noqa: E402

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


def landcover_section():
    """Ticket 003: verify the land-cover source bundle (when its manifest is
    present) and inspect the canonical categorical raster independently:
    type/bands/CRS/geotransform/nodata, observed classes vs the publisher
    legend, and AOI footprint vs valid-data coverage on a rasterized AOI
    mask. Thresholds are documented in scripts/landcover.py."""
    man_path = os.path.join(ROOT, "data/landcover-source-manifest.json")
    ras_rel = os.path.join("data/derived", lcmod.OUTPUT_NAME)
    ras_path = os.path.join(ROOT, ras_rel)
    info_path = os.path.join(DER, "landcover_info.json")
    out = {"manifest_present": os.path.exists(man_path), "raster_present": os.path.exists(ras_path),
           "raster_path": ras_rel}
    man = None
    if out["manifest_present"]:
        errs, man = verify_landcover(ROOT, man_path)
        for e in errs:
            errors.append(f"landcover source bundle: {e}")
        if man is not None:
            out["bundle_id"] = man.get("bundle_id")
            out["product"] = (man.get("product") or {}).get("name")
            out["licence"] = (man.get("product") or {}).get("licence")
    if out["manifest_present"] and not out["raster_present"]:
        errors.append("landcover source manifest present but canonical raster is missing")
    if out["raster_present"]:
        aoi_gpkg = os.path.join(DER, "aoi.gpkg")
        if os.path.exists(aoi_gpkg):
            aoi_path, aoi_layer = aoi_gpkg, "aoi_project_v1"
        else:
            aoi_path, aoi_layer = os.path.join(ROOT, "data/aoi_project_v1.geojson"), None
        insp = lcmod.inspect_raster(ras_path, aoi_path=aoi_path, aoi_layer=aoi_layer)
        out["inspection"] = {k: insp.get(k) for k in
                             ("size_px", "bands", "data_type_gdt", "nodata", "pixel_size_m",
                              "crs_name", "observed_classes", "class_counts",
                              "footprint_fraction", "valid_fraction", "coverage_status",
                              "aoi_pixels_at_raster_resolution")}
        out["inspection"]["class_counts"] = {str(k): v for k, v in insp.get("class_counts", {}).items()}
        for p in insp["problems"]:
            errors.append(f"landcover raster: {p}")
        for w in insp["warnings"]:
            warnings.append(f"landcover raster: {w}")
        if not os.path.exists(info_path):
            warnings.append("landcover raster present but data/derived/landcover_info.json is missing "
                            "(run scripts/build_landcover.py)")
        else:
            info = json.load(open(info_path))
            out["info_coverage"] = info.get("coverage")
            out["aoi_class_counts"] = info.get("class_counts_aoi")
            if info.get("output", {}).get("size_px") != insp.get("size_px"):
                errors.append("landcover_info.json size_px does not match raster dimensions")
            iv = (info.get("coverage") or {}).get("valid_fraction")
            if iv is not None and insp.get("valid_fraction") is not None and abs(iv - insp["valid_fraction"]) > 2e-3:
                errors.append(f"landcover_info.json valid_fraction {iv} != independently measured {insp['valid_fraction']}")
    return out


def buildings_section(stats):
    """Ticket 007: verify the building source bundle (when its manifest is
    present) and cross-check the enriched GeoPackage layers against
    data/derived/building_integration_info.json. Preservation guarantee:
    the enriched layer must contain every canonical OSM building exactly
    once (origin=osm, by source_feature_id), with unique feature ids and
    a recorded licence on every row."""
    man_path = os.path.join(ROOT, "data/building-source-manifest.json")
    info_path = os.path.join(DER, "building_integration_info.json")
    out = {"manifest_present": os.path.exists(man_path),
           "info_present": os.path.exists(info_path)}
    required_new = [bmod.EXTERNAL_LAYER, bmod.ENRICHED_LAYER, bmod.EXCLUSIONS_LAYER]
    if out["manifest_present"]:
        errs, man = verify_buildings(ROOT, man_path)
        for e in errs:
            errors.append(f"building source bundle: {e}")
        if man is not None:
            out["bundle_id"] = man.get("bundle_id")
            out["product"] = (man.get("product") or {}).get("name")
            out["licence_elected"] = (man.get("product") or {}).get("licence_elected")
        for rl in required_new:
            if rl not in stats:
                errors.append(f"building bundle present but canonical layer {rl} missing "
                              "(run scripts/build_buildings_enriched.py)")
    if out["info_present"]:
        info = json.load(open(info_path))
        out["counts"] = info.get("counts")
        out["dedup"] = info.get("dedup_policy")
        out["anchor_3km_centroid_counts"] = info.get("anchor_3km_centroid_counts")
        for layer_name, expected in (info.get("layers") or {}).items():
            actual = (stats.get(layer_name) or {}).get("feature_count")
            if actual is not None and actual != expected:
                errors.append(f"layer {layer_name}: feature_count {actual} != "
                              f"building_integration_info {expected}")
        gpkg = os.path.join(DER, "canonical.gpkg")
        if os.path.exists(gpkg) and bmod.ENRICHED_LAYER in stats:
            ds = ogr.Open(gpkg)
            lyr = ds.GetLayerByName(bmod.ENRICHED_LAYER)
            origins = {}; seen_ids = set(); dup_ids = 0; no_licence = 0
            osm_refs = set()
            fi_fid = lyr.GetLayerDefn().GetFieldIndex("feature_id")
            fi_origin = lyr.GetLayerDefn().GetFieldIndex("origin")
            fi_lic = lyr.GetLayerDefn().GetFieldIndex("source_licence")
            fi_sfid = lyr.GetLayerDefn().GetFieldIndex("source_feature_id")
            lyr.ResetReading()
            for f in lyr:
                fid = f.GetField(fi_fid) if fi_fid >= 0 else None
                if fid in seen_ids:
                    dup_ids += 1
                elif fid:
                    seen_ids.add(fid)
                origin = f.GetField(fi_origin) if fi_origin >= 0 else None
                origins[origin] = origins.get(origin, 0) + 1
                if origin == bmod.ORIGIN_OSM:
                    osm_refs.add(f.GetField(fi_sfid) if fi_sfid >= 0 else None)
                if not (f.GetField(fi_lic) if fi_lic >= 0 else None):
                    no_licence += 1
            out["enriched_origins"] = origins
            if dup_ids:
                errors.append(f"enriched layer: {dup_ids} duplicate feature_id values")
            if no_licence:
                errors.append(f"enriched layer: {no_licence} rows without source_licence")
            unknown = set(origins) - {bmod.ORIGIN_OSM, bmod.ORIGIN_GOOGLE}
            if unknown:
                errors.append(f"enriched layer: unexpected origin values {sorted(unknown, key=str)}")
            blyr = ds.GetLayerByName("buildings")
            if blyr is not None:
                brefs = set(); blyr.ResetReading()
                fi_oid = blyr.GetLayerDefn().GetFieldIndex("osm_id")
                for f in blyr:
                    brefs.add(str(f.GetField(fi_oid)) if fi_oid >= 0 else None)
                osm_refs_str = {str(r) for r in osm_refs}
                out["osm_preservation"] = {
                    "canonical_buildings": len(brefs),
                    "enriched_osm_origin": len(osm_refs_str),
                    "sets_equal": brefs == osm_refs_str,
                }
                if brefs != osm_refs_str:
                    errors.append("enriched osm-origin source_feature_id set != "
                                  "canonical buildings osm_id set (OSM layer not preserved 1:1)")
            ds = None
        a3 = (info.get("anchor_3km_centroid_counts") or {}).get("enriched") or {}
        for anchor in ("Goromonzi", "Arcturus"):
            if a3.get(anchor, 0) == 0:
                errors.append(f"enriched buildings still zero within 3 km of {anchor} "
                              "(Ticket 007 acceptance not met)")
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
        "landcover": landcover_section(),
        "buildings": buildings_section(stats),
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
    lc = report.get("landcover") or {}
    lines += ["", "## Land cover (ESA WorldCover 10 m 2021 v200)", ""]
    if lc.get("inspection"):
        ins = lc["inspection"]
        lines += [f"- Source bundle: `{lc.get('bundle_id')}` ({lc.get('product')}, licence {lc.get('licence')}); "
                  f"manifest present: {lc.get('manifest_present')}",
                  f"- Raster: `{lc.get('raster_path')}` size {ins.get('size_px')}, bands {ins.get('bands')}, "
                  f"Byte={ins.get('data_type_gdt') == 1}, nodata {ins.get('nodata')}, pixel {ins.get('pixel_size_m')} m, "
                  f"CRS {ins.get('crs_name')}",
                  f"- AOI coverage (rasterized AOI mask @10 m): footprint {ins.get('footprint_fraction')}, "
                  f"valid-data {ins.get('valid_fraction')} (status {ins.get('coverage_status')}); "
                  "nodata (source outside coverage) is reported separately from footprint coverage",
                  f"- Observed class codes (whole raster): {ins.get('observed_classes')}",
                  "", "Per-class pixel counts / area estimates inside the AOI "
                     "(raster-derived estimates from pixel counts, not surveyed ground truth):", "",
                  "| Code | Class | Pixels in AOI | Area km² (est.) |", "|---|---|---|---|"]
        for row in lc.get("aoi_class_counts") or []:
            lines.append(f"| {row['code']} | {row['name']} | {row['pixels']} | {row['area_km2_est']} |")
    else:
        lines.append("- no canonical land-cover raster present (see landcover_section in scripts/validate.py)")
    bd = report.get("buildings") or {}
    lines += ["", "## Buildings (Ticket 007: OSM + Google Open Buildings V3 enriched)", ""]
    if bd.get("manifest_present"):
        lines += [f"- Building source bundle: `{bd.get('bundle_id')}` ({bd.get('product')}, "
                  f"licence elected {bd.get('licence_elected')})",
                  f"- Enriched origins: {bd.get('enriched_origins')}; OSM preservation: "
                  f"`{bd.get('osm_preservation')}`",
                  f"- Dedup: `{bd.get('dedup')}`", ""]
        a3 = bd.get("anchor_3km_centroid_counts") or {}
        lines += ["Centroid-within-3 km counts (overlapping anchor circles):", "",
                  "| Anchor | OSM | Google raw | Google kept | Enriched |",
                  "|---|---|---|---|---|"]
        for nm in ("Harare", "Chitungwiza", "Epworth", "Norton", "Ruwa",
                   "Domboshava", "Goromonzi", "Arcturus"):
            lines.append(f"| {nm} | {(a3.get('osm') or {}).get(nm)} | "
                         f"{(a3.get('google_raw') or {}).get(nm)} | "
                         f"{(a3.get('google_kept') or {}).get(nm)} | "
                         f"{(a3.get('enriched') or {}).get(nm)} |")
        lines.append("")
    else:
        lines.append("- no building source manifest present (see buildings_section in scripts/validate.py)")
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
