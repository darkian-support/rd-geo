#!/usr/bin/env python3
"""Coverage-footprint polygons for canonical layout 04 (Ticket 006, MAP-002).

Builds data/derived/coverage_footprints.gpkg (layer coverage_footprints):
the actual valid-data footprint of the Sentinel-2 Harare 10 m tile (derived
raster valid mask, generalised to 100 m cells - the tile quad, NOT the
rectangular AOI-bbox canvas), plus the raster-extent rectangles of the 50 m
context imagery, SRTM elevation and ESA WorldCover rasters. Quantified AOI
valid-data fractions are computed by scripts/validate.py; the polygon valid
fraction of each raster canvas is recorded here for reference.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from osgeo import gdal, ogr, osr  # noqa: E402
import numpy as np  # noqa: E402
from metric_crs import METRIC_WKT1, METRIC_NAME  # noqa: E402

gdal.UseExceptions(); ogr.UseExceptions()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DER = os.path.join(ROOT, "data/derived")
RASTERS = [
    ("Sentinel-2 Harare 10 m (native tile footprint)", "imagery_sentinel2_harare10m_aoi.tif", "valid_mask"),
    ("Sentinel-2 Zimbabwe 50 m context (raster extent)", "imagery_sentinel2_zimbabwe50m_rgb8.tif", "extent"),
    ("SRTM elevation 30 m (raster extent)", "elevation_srtm_aoi.tif", "extent"),
    ("ESA WorldCover 2021 v200 land cover (raster extent)", "landcover_esa_worldcover_2021_v200_aoi.tif", "extent"),
]


def rect_geom(gt, w, h, srs):
    minx, maxx = gt[0], gt[0] + w * gt[1]
    maxy, miny = gt[3] + h * gt[5], gt[3]
    # WKT construction guarantees plain 2D geometry (AddPoint defaults to Z).
    wkt = (f"MULTIPOLYGON ((({minx} {miny},{maxx} {miny},{maxx} {maxy},"
           f"{minx} {maxy},{minx} {miny})))")
    return ogr.CreateGeometryFromWkt(wkt)


def valid_mask_geoms(ds):
    """Valid-data polygons of band 1 at 100 m generalised grid (factor 10
    for the 10 m raster; factor 1 otherwise). Returns (geoms, valid_frac_px)."""
    band = ds.GetRasterBand(1); gt = ds.GetGeoTransform()
    res = abs(gt[1])
    factor = 10 if abs(res - 10.0) < 1e-9 else 1
    bw, bh = max(1, ds.RasterXSize // factor), max(1, ds.RasterYSize // factor)
    arr = band.ReadAsArray(0, 0, ds.RasterXSize, ds.RasterYSize,
                           buf_xsize=bw, buf_ysize=bh)
    nd = band.GetNoDataValue()
    valid = (arr != nd) if nd is not None else np.ones_like(arr, dtype=bool)
    mem = gdal.GetDriverByName("MEM").Create("", bw, bh, 1, gdal.GDT_Byte)
    mem.SetGeoTransform((gt[0], gt[1] * factor, 0, gt[3], 0, gt[5] * factor))
    mem.SetProjection(ds.GetProjection())
    mem.GetRasterBand(1).WriteArray(valid.astype(np.uint8))
    mem.GetRasterBand(1).SetNoDataValue(0)
    srs = ds.GetSpatialRef()
    tmp = ogr.GetDriverByName("MEM").CreateDataSource("fp")
    tlyr = tmp.CreateLayer("p", srs, ogr.wkbPolygon)
    gdal.Polygonize(mem.GetRasterBand(1), mem.GetRasterBand(1), tlyr, -1)
    geoms = []
    for f in tlyr:
        g = f.GetGeometryRef().Clone()
        g = g.Simplify(50.0)  # metres; footprint outline generalisation
        _flat = g.FlattenTo2D()
        if _flat is not None: g = _flat
        mp = ogr.Geometry(ogr.wkbMultiPolygon)
        if g.GetGeometryName().startswith("MULTI"):
            mp = g
        else:
            mp.AddGeometry(g)
        geoms.append(mp)
    return geoms, float(np.count_nonzero(valid) / valid.size)


def main():
    out = os.path.join(DER, "coverage_footprints.gpkg")
    if os.path.exists(out):
        os.remove(out)
    # SRS from an existing derived raster (named metric CRS).
    probe = gdal.Open(os.path.join(DER, "elevation_srtm_aoi.tif"))
    srs = probe.GetSpatialRef(); probe = None
    ods = ogr.GetDriverByName("GPKG").CreateDataSource(out)
    lyr = ods.CreateLayer("coverage_footprints", srs, ogr.wkbMultiPolygon)
    for name, w in (("dataset", 80), ("kind", 20), ("pixel_size_m", 0),
                    ("raster_size_px", 40), ("valid_fraction_of_canvas", 0),
                    ("note", 254)):
        fd = ogr.FieldDefn(name, ogr.OFTReal if name == "valid_fraction_of_canvas"
                           else ogr.OFTInteger if name == "pixel_size_m" else ogr.OFTString)
        if w:
            fd.SetWidth(w)
        lyr.CreateField(fd)
    info_rows = []
    for label, fname, kind in RASTERS:
        path = os.path.join(DER, fname)
        if not os.path.isfile(path):
            print(f"WARNING: missing {fname}, skipping footprint")
            continue
        ds = gdal.Open(path); gt = ds.GetGeoTransform()
        w, h = ds.RasterXSize, ds.RasterYSize
        if kind == "valid_mask":
            geoms, vfrac = valid_mask_geoms(ds)
            note = ("Valid-data footprint of the Harare 10 m tile (nodata outside), "
                    "generalised at 100 m cells; canvas also covers AOI bbox where the tile has no data")
        else:
            geoms = [rect_geom(gt, w, h, srs)]
            nd = ds.GetRasterBand(1).GetNoDataValue()
            sample = ds.GetRasterBand(1).ReadAsArray(0, 0, w, h,
                                                      buf_xsize=min(w, 480), buf_ysize=min(h, 480))
            vfrac = float(np.count_nonzero(sample != nd) / sample.size) if nd is not None else 1.0
            note = "Raster extent rectangle (valid over ~all of the AOI; see VALIDATION_REPORT.md for AOI-sampled fractions)"
        for geom in geoms:
            feat = ogr.Feature(lyr.GetLayerDefn())
            feat.SetGeometry(geom)
            feat.SetField("dataset", label)
            feat.SetField("kind", kind)
            feat.SetField("pixel_size_m", int(round(abs(gt[1]))))
            feat.SetField("raster_size_px", f"{w}x{h}")
            feat.SetField("valid_fraction_of_canvas", round(vfrac, 4))
            feat.SetField("note", note)
            lyr.CreateFeature(feat); feat = None
        info_rows.append({"dataset": label, "file": fname, "kind": kind,
                          "size_px": [w, h], "pixel_size_m": abs(gt[1]),
                          "valid_fraction_of_canvas_generalised": round(vfrac, 4),
                          "features": len(geoms)})
        print(label, "features", len(geoms), "canvas valid", round(vfrac, 4))
        ds = None
    lyr = None; ods = None
    meta = {"crs": METRIC_NAME, "crs_wkt1": METRIC_WKT1, "purpose": "Ticket 006 layout 04 footprints",
            "rasters": info_rows}
    with open(os.path.join(DER, "coverage_footprints.json"), "w") as fh:
        json.dump(meta, fh, indent=1)
    print("wrote", out)


if __name__ == "__main__":
    main()
