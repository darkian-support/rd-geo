#!/usr/bin/env python3
"""Build the canonical Greater Harare land-cover raster from the verified
ESA WorldCover 2021 v200 source bundle (no re-download).

Output: data/derived/landcover_esa_worldcover_2021_v200_aoi.tif
  - project metric CRS (named RD_GreaterHarare_TM_v1, scripts/metric_crs.py)
  - 10 m pixels, nearest-neighbour resampling only (categorical data)
  - publisher class codes preserved losslessly (uint8, NoData 0)
  - extent: AOI EPSG:4326 envelope padded 0.02 degrees (same convention as
    scripts/build_rasters.py), COG layout, nearest overviews
Metadata (tiles, options, GDAL version, AOI footprint vs valid-data
coverage measured on a rasterized AOI mask, per-class counts/areas) is
written to data/derived/landcover_info.json and merged into
data/derived/raster_info.json under key "landcover".
Per-class areas are raster-derived estimates, not surveyed ground truth.
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from osgeo import gdal  # noqa: E402
import numpy as np  # noqa: E402
from metric_crs import METRIC_WKT1, METRIC_NAME  # noqa: E402
from landcover import LEGEND, NODATA, OUTPUT_NAME  # noqa: E402
from verify_landcover_bundle import verify_landcover  # noqa: E402

gdal.UseExceptions()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DER = os.path.join(ROOT, "data/derived")
MANIFEST = os.path.join(ROOT, "data/landcover-source-manifest.json")
AOI_GEOJSON = os.path.join(ROOT, "data/aoi_project_v1.geojson")
AOI_GPKG = os.path.join(DER, "aoi.gpkg")


def run(cmd):
    print("+", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-2000:]); print(r.stderr[-3000:], file=sys.stderr)
        raise SystemExit(r.returncode)


def aoi_envelope_4326():
    d = json.load(open(AOI_GEOJSON))
    coords = d["features"][0]["geometry"]["coordinates"]
    ring = coords[0] if d["features"][0]["geometry"]["type"] == "Polygon" else coords[0][0]
    xs = [c[0] for c in ring]; ys = [c[1] for c in ring]
    return min(xs), min(ys), max(xs), max(ys)


def main():
    errors, man = verify_landcover(ROOT, MANIFEST)
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        raise SystemExit("landcover source bundle verification failed; refusing to build")
    tiles = man["product"]["tiles"]
    tile_paths = [os.path.join(ROOT, t["path"]) for t in tiles]
    for p in tile_paths:
        if not os.path.exists(p):
            raise SystemExit(f"missing source tile: {p}")
    os.makedirs(DER, exist_ok=True)
    minx, miny, maxx, maxy = aoi_envelope_4326()
    pad = 0.02
    te4326 = [f"{minx-pad:.8f}", f"{miny-pad:.8f}", f"{maxx+pad:.8f}", f"{maxy+pad:.8f}"]
    out = os.path.join(DER, OUTPUT_NAME)
    cmd = ["gdalwarp", "-overwrite", "-of", "COG", "-t_srs", METRIC_WKT1,
           "-te", *te4326, "-te_srs", "EPSG:4326", "-tr", "10", "10",
           "-r", "near", "-srcnodata", str(NODATA), "-dstnodata", str(NODATA),
           "-co", "COMPRESS=DEFLATE", "-co", "BLOCKSIZE=512",
           "-co", "OVERVIEWS=AUTO", "-co", "OVERVIEW_RESAMPLING=NEAREST",
           "-co", "NUM_THREADS=ALL_CPUS", *tile_paths, out]
    # Warp via the Python API to MEM, tag dataset/band, then translate to COG
    # (a COG cannot be updated in place without losing its layout).
    print("+", " ".join(cmd), flush=True)
    warped = gdal.Warp("", tile_paths, options=gdal.WarpOptions(
        format="MEM", dstSRS=METRIC_WKT1, srcSRS="EPSG:4326",
        outputBounds=[float(te4326[0]), float(te4326[1]), float(te4326[2]), float(te4326[3])],
        outputBoundsSRS="EPSG:4326",
        xRes=10, yRes=10, resampleAlg="near", srcNodata=NODATA, dstNodata=NODATA))
    warped.GetRasterBand(1).SetDescription("ESA WorldCover 10m 2021 v200 land cover code (uint8)")
    warped.SetMetadataItem("landcover_product", man["product"]["name"])
    warped.SetMetadataItem("landcover_licence", man["product"]["licence"])
    warped.SetMetadataItem("landcover_attribution", man["product"]["attribution"])
    warped.SetMetadataItem("landcover_source_tiles", ",".join(t["tile"] for t in tiles))
    warped.SetMetadataItem("landcover_bundle_id", man["bundle_id"])
    warped.SetMetadataItem("landcover_resampling", "nearest (categorical)")
    gdal.Translate(out, warped, format="COG", noData=NODATA,
                   creationOptions=["COMPRESS=DEFLATE", "BLOCKSIZE=512", "OVERVIEWS=AUTO",
                                    "OVERVIEW_RESAMPLING=NEAREST", "NUM_THREADS=ALL_CPUS"])
    warped = None

    # Statistics: global class counts and AOI-mask class counts at output resolution.
    from landcover import inspect_raster, coverage_status
    aoi_path = AOI_GPKG if os.path.exists(AOI_GPKG) else AOI_GEOJSON
    aoi_layer = "aoi_project_v1" if aoi_path == AOI_GPKG else None
    insp = inspect_raster(out, aoi_path=aoi_path, aoi_layer=aoi_layer)
    if insp["problems"]:
        for p in insp["problems"]:
            print(f"ERROR: {p}", file=sys.stderr)
        raise SystemExit("built land-cover raster failed self-inspection")
    # AOI per-class counts via rasterized mask (same grid).
    ds = gdal.Open(out)
    gt = ds.GetGeoTransform()
    mem = gdal.GetDriverByName("MEM").Create("", ds.RasterXSize, ds.RasterYSize, 1, gdal.GDT_Byte)
    mem.SetGeoTransform(gt); mem.SetProjection(ds.GetProjection())
    from osgeo import ogr
    from landcover import _transformed_aoi_geometry
    geom = _transformed_aoi_geometry(aoi_path, aoi_layer, ds.GetSpatialRef())
    mds = ogr.GetDriverByName("MEM").CreateDataSource("aoi")
    lyr = mds.CreateLayer("aoi", ds.GetSpatialRef(), ogr.wkbPolygon)
    feat = ogr.Feature(lyr.GetLayerDefn()); feat.SetGeometry(geom); lyr.CreateFeature(feat)
    gdal.RasterizeLayer(mem, [1], lyr, options=["ALL_TOUCHED=FALSE"], burn_values=[1])
    band = ds.GetRasterBand(1)
    aoi_counts = np.zeros(256, dtype=np.int64)
    for y in range(0, ds.RasterYSize, 1024):
        h = min(1024, ds.RasterYSize - y)
        arr = band.ReadAsArray(0, y, ds.RasterXSize, h)
        mask = mem.GetRasterBand(1).ReadAsArray(0, y, ds.RasterXSize, h)
        aoi_counts += np.bincount(arr[mask == 1].ravel(), minlength=256)
    ds = None; mem = None; mds = None
    px_area_km2 = abs(gt[1] * gt[5]) / 1e6
    def class_rows(counts):
        rows = []
        names = {c["code"]: c["name"] for c in LEGEND}
        for code in sorted(int(c) for c in np.nonzero(counts)[0]):
            rows.append({"code": code, "name": names.get(code, "NoData (source outside coverage)" if code == NODATA else "UNKNOWN"),
                         "pixels": int(counts[code]), "area_km2_est": round(int(counts[code]) * px_area_km2, 4)})
        return rows
    status, msgs = coverage_status(insp["footprint_fraction"], insp["valid_fraction"])
    info = {
        "product": man["product"]["name"], "bundle_id": man["bundle_id"],
        "licence": man["product"]["licence"], "attribution": man["product"]["attribution"],
        "source_tiles": tiles,
        "processing": {"crs": METRIC_NAME, "crs_wkt1": METRIC_WKT1,
                       "resampling": "nearest", "output_resolution_m": 10,
                       "native_resolution": "1/12000 degree EPSG:4326 (~10 m nominal)",
                       "target_extent_epsg4326_padded": te4326,
                       "gdal_version": gdal.VersionInfo(),
                       "warp_command": " ".join(cmd),
                       "layout": "COG, DEFLATE, BLOCKSIZE=512, overviews AUTO/NEAREST"},
        "output": {"path": f"data/derived/{OUTPUT_NAME}", "size_px": insp["size_px"],
                   "bands": insp["bands"], "data_type_gdt": insp["data_type_gdt"],
                   "nodata": insp["nodata"], "geotransform": insp["geotransform"],
                   "pixel_size_m": insp["pixel_size_m"], "crs_name": insp["crs_name"]},
        "legend": LEGEND,
        "coverage": {"method": "rasterized AOI mask at output resolution (AOI_ALL_TOUCHED=FALSE)",
                     "aoi_pixels": insp.get("aoi_pixels_at_raster_resolution"),
                     "footprint_fraction": insp["footprint_fraction"],
                     "valid_fraction": insp["valid_fraction"],
                     "status": status, "messages": msgs},
        "observed_classes_global": insp["observed_classes"],
        "class_counts_global": class_rows(np.array([insp["class_counts"].get(c, 0) for c in range(256)])),
        "class_counts_aoi": class_rows(aoi_counts),
        "observed_classes_aoi": [r["code"] for r in class_rows(aoi_counts)],
        "notes": ("Per-class areas are raster-derived estimates from pixel counts at 10 m, "
                  "not surveyed ground truth. Source class codes preserved; nodata 0 is "
                  "source outside-coverage, distinguished from all legend classes."),
    }
    json.dump(info, open(os.path.join(DER, "landcover_info.json"), "w"), indent=1)
    # Merge into raster_info.json (consumed by scripts/validate.py sampling).
    rinfo_path = os.path.join(DER, "raster_info.json")
    rinfo = json.load(open(rinfo_path)) if os.path.exists(rinfo_path) else {"inputs": {}, "outputs": {}}
    rinfo.setdefault("outputs", {})["landcover"] = {
        "path": info["output"]["path"], "size_px": insp["size_px"], "bands": insp["bands"],
        "pixel_size_m": insp["pixel_size_m"], "crs_wkt": insp["crs_wkt"],
        "nodata_band1": insp["nodata"], "band_stats": [],
        "geotransform": insp["geotransform"], "landcover_info": "data/derived/landcover_info.json"}
    json.dump(rinfo, open(rinfo_path, "w"), indent=1)
    print(f"landcover built: {out} size={insp['size_px']} footprint={insp['footprint_fraction']:.4f} "
          f"valid={insp['valid_fraction']:.4f} status={status}")
    print("AOI classes:", info["class_counts_aoi"])


if __name__ == "__main__":
    main()
