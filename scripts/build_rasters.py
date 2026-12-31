#!/usr/bin/env python3
"""Build elevation, hillshade and imagery rasters clipped to the project AOI.

Inputs (BGS Zimbabwe Open GIS Data, Zenodo 17425387, range-extracted entries
verified against ZIP central-directory CRC32):
  - Zimbabwe_SRTM.tif (SRTMGL1, public domain per BGS README)
  - Harare_10m_Bands_2_3_4_8.tif (Sentinel-2 2025-08-21..30, bands B2 B3 B4 B8;
    Copernicus notice required)
Outputs in data/derived/ (metric CRS):
  - elevation_srtm_aoi.tif        30 m, bilinear (documented; no resolution gain implied)
  - hillshade_srtm_aoi.tif        gdaldem hillshade az315 alt45
  - imagery_sentinel2_harare10m_aoi.tif  bands B4,B3,B2,B8 (Red,Green,Blue,NIR) uint16 @10 m native extent clipped to AOI
  - imagery_sentinel2_harare10m_rgb8.tif 8-bit RGB overview @40 m for map exports
Raster coverage/NoData statistics are emitted to data/derived/raster_info.json
and consumed by scripts/validate.py.
"""
import json, os, subprocess, sys
from osgeo import gdal, osr
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from metric_crs import METRIC_WKT1  # noqa: E402  (named custom TM; same parameters as METRIC_PROJ4)

gdal.UseExceptions()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DER = os.path.join(ROOT, "data/derived"); os.makedirs(DER, exist_ok=True)
BGS = os.path.join(ROOT, "data/raw/bgs_extracted/zimbabwe_open_gis_data")
SRTM = os.path.join(BGS, "Digital Elevation Model/Zimbabwe_SRTM.tif")
HARARE = os.path.join(BGS, "Satellite Imagery/Harare_10m_Bands_2_3_4_8.tif")
AOI_GEOJSON = os.path.join(ROOT, "data/aoi_project_v1.geojson")
METRIC_PROJ4 = "+proj=tmerc +lat_0=-17.85 +lon_0=31.10 +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs +type=crs"


def run(cmd):
    print("+", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-2000:]); print(r.stderr[-3000:], file=sys.stderr); raise SystemExit(r.returncode)


def aoi_envelope_4326():
    d = json.load(open(AOI_GEOJSON))
    coords = d["features"][0]["geometry"]["coordinates"]
    ring = coords[0] if d["features"][0]["geometry"]["type"] == "Polygon" else coords[0][0]
    xs = [c[0] for c in ring]; ys = [c[1] for c in ring]
    return min(xs), min(ys), max(xs), max(ys)


def raster_info(path):
    ds = gdal.Open(path)
    gt = ds.GetGeoTransform(); nodata = ds.GetRasterBand(1).GetNoDataValue()
    stats = []
    for i in range(1, ds.RasterCount + 1):
        b = ds.GetRasterBand(i)
        mn, mx, mean, std = b.ComputeStatistics(False)
        stats.append({"band": i, "min": mn, "max": mx, "mean": mean, "std": std,
                      "nodata": b.GetNoDataValue(), "description": b.GetDescription()})
    # nodata fraction (band 1, sampled)
    b = ds.GetRasterBand(1)
    arr = b.ReadAsArray(buf_xsize=min(ds.RasterXSize, 512), buf_ysize=min(ds.RasterYSize, 512))
    import numpy as np
    nd_frac_sample = float(np.mean(arr == nodata)) if nodata is not None else None
    info = {"path": os.path.relpath(path, ROOT), "size_px": [ds.RasterXSize, ds.RasterYSize],
            "bands": ds.RasterCount, "pixel_size_m": [gt[1], abs(gt[5])],
            "crs_wkt": ds.GetProjection(), "nodata_band1": nodata,
            "nodata_fraction_band1_sampled": nd_frac_sample, "band_stats": stats,
            "geotransform": list(gt)}
    ds = None; return info


def main():
    if not os.path.exists(SRTM): raise SystemExit(f"missing SRTM: {SRTM}")
    if not os.path.exists(HARARE): raise SystemExit(f"missing Harare imagery: {HARARE}")
    minx, miny, maxx, maxy = aoi_envelope_4326()
    pad = 0.02  # degrees, warp target padding beyond AOI envelope
    te4326 = [f"{minx-pad:.8f}", f"{miny-pad:.8f}", f"{maxx+pad:.8f}", f"{maxy+pad:.8f}"]

    elev = os.path.join(DER, "elevation_srtm_aoi.tif")
    run(["gdalwarp", "-overwrite", "-t_srs", METRIC_WKT1, "-te", *te4326, "-te_srs", "EPSG:4326",
         "-tr", "30", "30", "-r", "bilinear", "-srcnodata", "-32768", "-dstnodata", "-32768",
         "-co", "COMPRESS=DEFLATE", "-co", "TILED=YES", SRTM, elev])
    hs = os.path.join(DER, "hillshade_srtm_aoi.tif")
    run(["gdaldem", "hillshade", elev, hs, "-az", "315", "-alt", "45", "-compute_edges",
         "-co", "COMPRESS=DEFLATE", "-co", "TILED=YES"])

    src = gdal.Open(HARARE)
    print(f"Harare imagery: {src.RasterXSize}x{src.RasterYSize} bands={src.RasterCount} proj={src.GetProjection()[:120]}")
    print("geotransform:", src.GetGeoTransform())
    desc = [src.GetRasterBand(i + 1).GetDescription() for i in range(src.RasterCount)]
    print("band descriptions:", desc)
    src = None
    # Band order in file is B2,B3,B4,B8 (per .aux.xml); output R=B4,G=B3,B=B2,NIR=B8 => -b 3 -b 2 -b 1 -b 4
    img = os.path.join(DER, "imagery_sentinel2_harare10m_aoi.tif")
    run(["gdalwarp", "-overwrite", "-t_srs", METRIC_WKT1, "-te", *te4326, "-te_srs", "EPSG:4326",
         "-tr", "10", "10", "-r", "near", "-b", "3", "-b", "2", "-b", "1", "-b", "4",
         "-dstnodata", "0", "-co", "COMPRESS=DEFLATE", "-co", "TILED=YES", HARARE, img])
    for p, d in zip([img], [["Red (B4)", "Green (B3)", "Blue (B2)", "NIR (B8)"]]):
        ds = gdal.Open(p, gdal.GA_Update)
        for i, name in enumerate(d, 1): ds.GetRasterBand(i).SetDescription(name)
        ds = None
    rgb16 = os.path.join(DER, "imagery_sentinel2_harare10m_rgb16_40m.tif")
    run(["gdalwarp", "-overwrite", "-t_srs", METRIC_WKT1, "-te", *te4326, "-te_srs", "EPSG:4326",
         "-tr", "40", "40", "-r", "average", "-b", "3", "-b", "2", "-b", "1",
         "-dstnodata", "0", "-co", "COMPRESS=DEFLATE", "-co", "TILED=YES", HARARE, rgb16])
    rgb = os.path.join(DER, "imagery_sentinel2_harare10m_rgb8.tif")
    # Sentinel-2 L2A DN: reflectance*10000; 100..2500 DN (~1%..25%) stretched to 8-bit for display only
    ds = gdal.Open(rgb16)
    gdal.Translate(rgb, ds, format="GTiff", bandList=[1, 2, 3], outputType=gdal.GDT_Byte,
                   scaleParams=[[100, 2500, 0, 255]] * 3, noData=0,
                   creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
    ds = None

    # Optional national 50 m gap-fill (BGS Zimbabwe_50m .img; bands B2,B3,B4,B5,B6,B7,B8A,B11,B12).
    # Present only when the full BGS archive was downloaded/extracted locally; coarse context
    # under the 10 m Harare layer, never presented as 10 m detail.
    nat50 = os.path.join(BGS, "Satellite Imagery/Zimbabwe_50m_Bands_2_3_4_5_6_7_8a_11_12.img")
    nat50_out = None
    if os.path.exists(nat50):
        nat16 = os.path.join(DER, "imagery_sentinel2_zimbabwe50m_rgb16.tif")
        run(["gdalwarp", "-overwrite", "-t_srs", METRIC_WKT1, "-te", *te4326, "-te_srs", "EPSG:4326",
             "-tr", "50", "50", "-r", "average", "-b", "3", "-b", "2", "-b", "1",
             "-dstnodata", "0", "-co", "COMPRESS=DEFLATE", "-co", "TILED=YES", nat50, nat16])
        nat50_out = os.path.join(DER, "imagery_sentinel2_zimbabwe50m_rgb8.tif")
        ds = gdal.Open(nat16)
        gdal.Translate(nat50_out, ds, format="GTiff", bandList=[1, 2, 3], outputType=gdal.GDT_Byte,
                       scaleParams=[[100, 3000, 0, 255]] * 3, noData=0,
                       creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
        ds = None
        print("national 50m gap-fill built:", nat50_out)
    else:
        print("national 50m .img not present locally - skipping gap-fill (documented in acquisition report)")

    info = {"inputs": {"srtm": os.path.relpath(SRTM, ROOT), "harare10m": os.path.relpath(HARARE, ROOT)},
            "harare_band_descriptions_source": desc,
            "outputs": {}}
    pairs = [("elevation", elev), ("hillshade", hs), ("imagery10m", img), ("imagery_rgb8_40m", rgb)]
    if nat50_out: pairs.append(("imagery50m_gapfill", nat50_out))
    for key, p in pairs:
        info["outputs"][key] = raster_info(p)
        print(key, info["outputs"][key]["size_px"], info["outputs"][key]["pixel_size_m"])
    json.dump(info, open(os.path.join(DER, "raster_info.json"), "w"), indent=1)
    print("rasters written")


if __name__ == "__main__":
    main()
