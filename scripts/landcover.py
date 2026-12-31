#!/usr/bin/env python3
"""Shared ESA WorldCover land-cover definitions and raster inspection.

Constants are taken from the publisher's Product User Manual V2.0
(Table 3 class coding and RGB colours; section 5.1 licence) and from the
tile files' own embedded metadata (verified by
scripts/build_landcover_bundle_manifest.py). Used by
scripts/build_landcover.py, scripts/validate.py and tests/test_landcover.py.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gpkg_crs import parse_tm, _unit_is_metre, _datum_is_wgs84  # noqa: E402
from metric_crs import EXPECTED_TM_PARAMS  # noqa: E402

SOURCE_ID = "esa-worldcover-10m-2021-v200"
PRODUCT_NAME = "ESA WorldCover 10 m 2021 v200"
PUBLISHER = "European Space Agency (ESA WorldCover consortium)"
REFERENCE_YEAR = 2021
PRODUCT_VERSION = "v200"
DOI = "10.5281/zenodo.7254221"
LICENCE = "CC BY 4.0"
LICENCE_URL = "https://creativecommons.org/licenses/by/4.0/"
ATTRIBUTION = ("© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data "
               "(2021) processed by ESA WorldCover consortium")
CITATION = ("Zanaga, D., et al., 2022. ESA WorldCover 10 m 2021 v200. "
            "doi:10.5281/zenodo.7254221")
NODATA = 0
EXPECTED_PIXEL_SIZE_M = 10.0
OUTPUT_NAME = "landcover_esa_worldcover_2021_v200_aoi.tif"
RAW_DIR = "data/raw/landcover"
TILES = ["S18E030", "S21E030"]  # from esa_worldcover_grid.geojson vs AOI bbox

# PUM V2.0 Table 3 (code, class name, RGB). Code 0 is source NoData.
LEGEND = [
    {"code": 10, "name": "Tree cover", "rgb": [0, 100, 0]},
    {"code": 20, "name": "Shrubland", "rgb": [255, 187, 34]},
    {"code": 30, "name": "Grassland", "rgb": [255, 255, 76]},
    {"code": 40, "name": "Cropland", "rgb": [240, 150, 255]},
    {"code": 50, "name": "Built-up", "rgb": [250, 0, 0]},
    {"code": 60, "name": "Bare / sparse vegetation", "rgb": [180, 180, 180]},
    {"code": 70, "name": "Snow and ice", "rgb": [240, 240, 240]},
    {"code": 80, "name": "Permanent water bodies", "rgb": [0, 100, 200]},
    {"code": 90, "name": "Herbaceous wetland", "rgb": [0, 150, 160]},
    {"code": 95, "name": "Mangroves", "rgb": [0, 207, 117]},
    {"code": 100, "name": "Moss and lichen", "rgb": [250, 230, 160]},
]
LEGEND_CODES = [c["code"] for c in LEGEND]

# Documented completeness thresholds for the canonical land-cover raster:
# geometric footprint must cover the whole AOI; valid (non-NoData) AOI cells
# must be >=99% or the raster is reported as an error, never as complete.
VALID_FRACTION_ERROR = 0.99


def unknown_classes(observed_codes):
    allowed = set(LEGEND_CODES) | {NODATA}
    return sorted(set(int(c) for c in observed_codes) - allowed)


def coverage_status(footprint_fraction, valid_fraction):
    """Return (status, messages). status in ok|warning|error."""
    msgs = []
    if footprint_fraction is None or valid_fraction is None:
        return "error", ["land-cover AOI coverage could not be measured"]
    status = "ok"
    if footprint_fraction < 1.0:
        status = "error"
        msgs.append(f"land-cover raster footprint covers only {footprint_fraction:.3%} "
                    "of the AOI (geometric coverage <100%): incomplete AOI coverage")
    if valid_fraction < VALID_FRACTION_ERROR:
        status = "error"
        msgs.append(f"land-cover valid-data fraction {valid_fraction:.3%} of AOI cells "
                    f"is below the {VALID_FRACTION_ERROR:.0%} completeness threshold")
    elif valid_fraction < 1.0:
        if status == "ok":
            status = "warning"
        msgs.append(f"land-cover valid-data fraction {valid_fraction:.3%} of AOI cells "
                    "is below 100% (source NoData inside AOI)")
    return status, msgs


def _transformed_aoi_geometry(aoi_path, aoi_layer, target_srs):
    from osgeo import ogr, osr
    ds = ogr.Open(aoi_path)
    if ds is None:
        raise ValueError(f"cannot open AOI: {aoi_path}")
    lyr = ds.GetLayerByName(aoi_layer) if aoi_layer else ds.GetLayerByIndex(0)
    if lyr is None:
        raise ValueError(f"AOI layer {aoi_layer!r} not found in {aoi_path}")
    lyr.ResetReading()
    feat = lyr.GetNextFeature()
    if feat is None:
        raise ValueError(f"AOI layer {aoi_layer!r} has no features")
    geom = feat.GetGeometryRef().Clone()
    src_srs = lyr.GetSpatialRef()
    ds = None
    if src_srs is not None and target_srs is not None:
        s = src_srs.Clone(); s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        t = target_srs.Clone(); t.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        geom.Transform(osr.CoordinateTransformation(s, t))
    return geom


def inspect_raster(path, aoi_path=None, aoi_layer=None,
                   expected_pixel_size=EXPECTED_PIXEL_SIZE_M):
    """Inspect a canonical land-cover raster with GDAL. Returns a dict with
    ok/problems/warnings, observed classes and (if aoi_path given) AOI
    footprint/valid coverage measured on a rasterized AOI mask at the
    raster's own resolution."""
    from osgeo import gdal
    gdal.UseExceptions()
    result = {"path": str(path), "ok": True, "problems": [], "warnings": [],
              "observed_classes": [], "class_counts": {},
              "footprint_fraction": None, "valid_fraction": None}
    if not os.path.isfile(path):
        result["ok"] = False
        result["problems"].append(f"land-cover raster missing: {path}")
        return result
    ds = gdal.Open(path)
    if ds is None:
        result["ok"] = False
        result["problems"].append(f"land-cover raster does not open with GDAL: {path}")
        return result
    try:
        result["size_px"] = [ds.RasterXSize, ds.RasterYSize]
        result["bands"] = ds.RasterCount
        result["geotransform"] = list(ds.GetGeoTransform())
        if ds.RasterCount != 1:
            result["problems"].append(f"expected 1 band, got {ds.RasterCount}")
        band = ds.GetRasterBand(1)
        dtype = band.DataType
        result["data_type_gdt"] = dtype
        if dtype != gdal.GDT_Byte:
            result["problems"].append(f"expected Byte (uint8) data type, got GDT_Byte={dtype} (non-uint8)")
        nodata = band.GetNoDataValue()
        result["nodata"] = nodata
        if nodata is None:
            result["problems"].append("missing NoData value (nodata is not declared)")
        elif nodata != NODATA:
            result["problems"].append(f"invalid nodata handling: nodata={nodata} != documented {NODATA}")
        gt = ds.GetGeoTransform()
        result["pixel_size_m"] = [gt[1], abs(gt[5])]
        if gt[1] <= 0 or gt[5] >= 0:
            result["problems"].append(f"geotransform pixel sizes must be positive x / negative y, got {gt}")
        if abs(gt[1] - expected_pixel_size) > 1e-6 or abs(abs(gt[5]) - expected_pixel_size) > 1e-6:
            result["problems"].append(
                f"pixel size {result['pixel_size_m']} != expected {expected_pixel_size} m")
        srs = ds.GetSpatialRef()
        result["crs_name"] = srs.GetName() if srs else None
        result["crs_wkt"] = ds.GetProjection()
        if srs is None or not ds.GetProjection():
            result["problems"].append("missing CRS (no spatial reference on raster)")
        else:
            proj, params = parse_tm(ds.GetProjection())
            if not proj or "transverse" not in proj.lower():
                result["problems"].append(f"CRS is not the project Transverse Mercator (projection={proj!r})")
            for k, want in EXPECTED_TM_PARAMS.items():
                got = params.get(k)
                if got is None or abs(got - want) > 1e-6:
                    result["problems"].append(f"CRS parameter {k}={got} != expected {want}")
            if not _unit_is_metre(ds.GetProjection()):
                result["problems"].append("CRS unit is not metre")
            if not _datum_is_wgs84(ds.GetProjection()):
                result["problems"].append("CRS datum is not WGS 84")
        # Observed classes over the whole raster (block-wise histogram).
        import numpy as np
        counts = np.zeros(256, dtype=np.int64)
        for y in range(0, ds.RasterYSize, 1024):
            h = min(1024, ds.RasterYSize - y)
            arr = band.ReadAsArray(0, y, ds.RasterXSize, h)
            counts += np.bincount(arr.ravel(), minlength=256)
        result["class_counts"] = {int(c): int(n) for c, n in enumerate(counts) if n}
        result["observed_classes"] = sorted(result["class_counts"].keys())
        bad = unknown_classes(result["observed_classes"])
        if bad:
            result["problems"].append(f"unknown class codes present: {bad} "
                                      f"(not in publisher legend {LEGEND_CODES} plus nodata {NODATA})")
        if nodata is None and NODATA in result["class_counts"]:
            result["problems"].append("value 0 present but NoData is undeclared: cannot distinguish nodata from class 0")
        # AOI coverage on a rasterized mask at raster resolution.
        if aoi_path is not None:
            result.update(_aoi_coverage(ds, band, aoi_path, aoi_layer))
            if result.get("coverage_error"):
                result["problems"].append(result["coverage_error"])
            else:
                status, msgs = coverage_status(result["footprint_fraction"], result["valid_fraction"])
                if status == "error":
                    result["problems"].extend(msgs)
                elif status == "warning":
                    result["warnings"].extend(msgs)
                result["coverage_status"] = status
                result["coverage_messages"] = msgs
    finally:
        ds = None
    result["ok"] = not result["problems"]
    return result


def _aoi_coverage(ds, band, aoi_path, aoi_layer):
    """Rasterized-AOI-mask coverage: footprint (inside raster extent) and
    valid-data fractions measured separately at the raster's resolution."""
    from osgeo import gdal, ogr
    import numpy as np
    try:
        gt = ds.GetGeoTransform()
        res_x, res_y = gt[1], abs(gt[5])
        geom = _transformed_aoi_geometry(aoi_path, aoi_layer, ds.GetSpatialRef())
        minx, maxx, miny, maxy = geom.GetEnvelope()  # OGR order: minX, maxX, minY, maxY
        pad = max(res_x, res_y)
        ox, oy = minx - pad, maxy + pad  # canvas top-left
        cols = int(np.ceil((maxx - minx + 2 * pad) / res_x)) + 1
        rows = int(np.ceil((maxy - miny + 2 * pad) / res_y)) + 1
        mem = gdal.GetDriverByName("MEM")
        mds = mem.Create("", cols, rows, 1, gdal.GDT_Byte)
        mds.SetGeoTransform((ox, res_x, 0, oy, 0, -res_y))
        layer_ds = ogr.GetDriverByName("MEM").CreateDataSource("aoi")
        lyr = layer_ds.CreateLayer("aoi", ds.GetSpatialRef(), ogr.wkbPolygon)
        feat = ogr.Feature(lyr.GetLayerDefn()); feat.SetGeometry(geom); lyr.CreateFeature(feat)
        gdal.RasterizeLayer(mds, [1], lyr, burn_values=[1])
        mask = mds.GetRasterBand(1).ReadAsArray()
        mds = None; layer_ds = None
        total = int(np.count_nonzero(mask))
        if total == 0:
            return {"coverage_error": f"rasterized AOI mask is empty for {aoi_path}"}
        cx = ox + res_x / 2 + np.arange(cols) * res_x
        cy = oy - res_y / 2 - np.arange(rows) * res_y
        rx1, rx2 = gt[0], gt[0] + ds.RasterXSize * gt[1]
        ry1, ry2 = gt[3] + ds.RasterYSize * gt[5], gt[3]
        in_x = (cx >= rx1) & (cx < rx2)
        in_y = (cy > ry1) & (cy <= ry2)
        inside = np.outer(in_y, in_x) & (mask != 0)
        footprint_px = int(np.count_nonzero(inside))
        # Valid data: sample raster at cell centres that fall inside it.
        valid_px = 0
        col_idx = np.where(in_x)[0]
        row_idx = np.where(in_y)[0]
        if col_idx.size and row_idx.size:
            x0, x1 = col_idx.min(), col_idx.max() + 1
            y0, y1 = row_idx.min(), row_idx.max() + 1
            sub_mask = inside[y0:y1, x0:x1]
            if np.any(sub_mask):
                c0 = int((cx[x0] - gt[0]) / gt[1])
                r0 = int((gt[3] - cy[y0]) / res_y)
                w, h = x1 - x0, y1 - y0
                arr = band.ReadAsArray(c0, r0, w, h)
                nodata = band.GetNoDataValue()
                valid_arr = (arr != nodata) if nodata is not None else np.ones_like(arr, dtype=bool)
                valid_px = int(np.count_nonzero(sub_mask & valid_arr))
        return {"aoi_pixels_at_raster_resolution": total,
                "footprint_fraction": footprint_px / total,
                "valid_fraction": valid_px / total,
                "footprint_pixels": footprint_px, "valid_pixels": valid_px}
    except Exception as e:  # fail closed: unmeasurable coverage is an error
        return {"coverage_error": f"AOI coverage measurement failed: {e}"}
