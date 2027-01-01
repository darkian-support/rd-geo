#!/usr/bin/env python3
"""Eastern-settlement built-up CONTEXT layer from ESA WorldCover (Ticket 006).

MAP-006: the pinned pipelines contain zero OSM building footprints within
3 km of the Goromonzi and Arcturus anchors - in BOTH the Geofabrik snapshot
(2026-12-30, canonical.gpkg) and the BGS OSM GeoPackage inside the pinned
Zenodo archive (counted for Ticket 006; see eastern_builtup_context.json).
No defensible building geometry exists in the pinned inputs, and none is
fabricated or inferred from 10 m pixels here.

What this script does produce, honestly labelled, is settlement-extent
*context*: pixels classified Built-up (code 50) in ESA WorldCover 10 m 2021
v200 (CC BY 4.0) inside a 3 km circle on each anchor, polygonized at their
native 10 m pixel grid. These polygons are 2021 land-cover pixels, NOT
building footprints, and must never be rendered or described as such.

Outputs (gitignored derived store):
  data/derived/eastern_builtup_context.gpkg  layer worldcover2021_builtup_context_east
  data/derived/eastern_builtup_context.json  per-anchor evidence counts
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from osgeo import gdal, ogr, osr  # noqa: E402
import numpy as np  # noqa: E402
from metric_crs import METRIC_WKT1, METRIC_NAME  # noqa: E402
from landcover import LEGEND, OUTPUT_NAME as LC_OUTPUT  # noqa: E402

gdal.UseExceptions(); ogr.UseExceptions()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DER = os.path.join(ROOT, "data/derived")
ANCHORS = ["Goromonzi", "Arcturus"]
RADIUS_M = 3000.0
INTERPRETATION = ("ESA WorldCover 2021 v200 Built-up (code 50) 10 m pixels within 3 km of the "
                 "settlement anchor - land-cover extent context only, NOT building footprints")


def metric_anchors():
    info = json.load(open(os.path.join(DER, "aoi_info.json")))
    ds = ogr.Open(os.path.join(DER, "aoi.gpkg"))
    tgt = ds.GetLayerByName("aoi_project_v1").GetSpatialRef().Clone()
    ds = None
    tgt.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    src = osr.SpatialReference(); src.ImportFromEPSG(4326)
    src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    ct = osr.CoordinateTransformation(src, tgt)
    out = {}
    for nm in ANCHORS:
        s = info["settlements"][nm]
        p = ogr.CreateGeometryFromWkt(f"POINT ({s['lon']} {s['lat']})")
        p.Transform(ct)
        out[nm] = (p.GetX(), p.GetY(), s["lon"], s["lat"])
    return out, tgt


def osm_building_counts(anchors_metric):
    """Centroid counts in canonical.gpkg buildings within 3 km / 10 km."""
    out = {}
    ds = ogr.Open(os.path.join(DER, "canonical.gpkg"))
    lyr = ds.GetLayerByName("buildings")
    for nm, (x, y, _lon, _lat) in anchors_metric.items():
        buf = ogr.CreateGeometryFromWkt(f"POINT ({x} {y})").Buffer(10000)
        lyr.SetSpatialFilter(buf)
        n3 = n10 = 0
        for f in lyr:
            c = f.GetGeometryRef().Centroid()
            d = math.hypot(c.GetX() - x, c.GetY() - y)
            if d <= 3000: n3 += 1
            if d <= 10000: n10 += 1
        lyr.SetSpatialFilter(None)
        out[nm] = {"within_3km": n3, "within_10km": n10}
    ds = None
    return out


def bgs_building_counts(anchors_lonlat):
    """Same counts in the BGS OSM GeoPackage inside the pinned Zenodo zip
    (extracted entries). Returns None values when the file is absent."""
    path = os.path.join(ROOT, "data/raw/bgs_extracted/zimbabwe_open_gis_data/"
                              "OpenStreetMap/Zimbabwe_OSM.gpkg")
    out = {}
    if not os.path.isfile(path):
        return {nm: {"within_3km": None, "within_10km": None,
                     "note": "BGS OSM gpkg not extracted"} for nm in anchors_lonlat}
    ds = ogr.Open(path)
    lyr = ds.GetLayerByName("gis_osm_buildings_a_free_1")
    # Metric transform (BGS layer is EPSG:4326 degrees).
    info = json.load(open(os.path.join(DER, "aoi_info.json")))
    cds = ogr.Open(os.path.join(DER, "aoi.gpkg"))
    tgt = cds.GetLayerByName("aoi_project_v1").GetSpatialRef().Clone(); cds = None
    tgt.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    src = lyr.GetSpatialRef().Clone(); src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    ct = osr.CoordinateTransformation(src, tgt)
    for nm, (lon, lat) in anchors_lonlat.items():
        p = ogr.CreateGeometryFromWkt(f"POINT ({lon} {lat})"); p.Transform(ct)
        ax, ay = p.GetX(), p.GetY()
        box = ogr.CreateGeometryFromWkt(
            f"POLYGON (({lon-0.1} {lat-0.09},{lon+0.1} {lat-0.09},{lon+0.1} {lat+0.09},"
            f"{lon-0.1} {lat+0.09},{lon-0.1} {lat-0.09}))")
        lyr.SetSpatialFilter(box)
        n3 = n10 = 0
        for f in lyr:
            g = f.GetGeometryRef().Clone(); g.Transform(ct)
            c = g.Centroid(); d = math.hypot(c.GetX() - ax, c.GetY() - ay)
            if d <= 3000: n3 += 1
            if d <= 10000: n10 += 1
        lyr.SetSpatialFilter(None)
        out[nm] = {"within_3km": n3, "within_10km": n10}
    ds = None
    return out


def main():
    lc_path = os.path.join(DER, LC_OUTPUT)
    if not os.path.isfile(lc_path):
        raise SystemExit(f"land-cover raster missing ({lc_path}); run build_landcover.py first")
    anchors, srs = metric_anchors()
    ds = gdal.Open(lc_path)
    gt = ds.GetGeoTransform(); band = ds.GetRasterBand(1)
    out_gpkg = os.path.join(DER, "eastern_builtup_context.gpkg")
    if os.path.exists(out_gpkg):
        os.remove(out_gpkg)
    drv = ogr.GetDriverByName("GPKG")
    ods = drv.CreateDataSource(out_gpkg)
    lyr = ods.CreateLayer("worldcover2021_builtup_context_east", srs, ogr.wkbMultiPolygon)
    for field, ftype in (("anchor", ogr.OFTString), ("source_product", ogr.OFTString),
                         ("reference_year", ogr.OFTInteger), ("wc_class_code", ogr.OFTInteger),
                         ("interpretation", ogr.OFTString), ("settlement_lon", ogr.OFTReal),
                         ("settlement_lat", ogr.OFTReal)):
        fd = ogr.FieldDefn(field, ftype)
        if ftype == ogr.OFTString:
            fd.SetWidth(254)
        lyr.CreateField(fd)
    stats = {}
    names = {c["code"]: c["name"] for c in LEGEND}
    for nm in ANCHORS:
        x, y, lon, lat = anchors[nm]
        c0 = int(math.floor((x - RADIUS_M - gt[0]) / gt[1]))
        c1 = int(math.ceil((x + RADIUS_M - gt[0]) / gt[1]))
        r0 = int(math.floor((y + RADIUS_M - gt[3]) / gt[5]))
        r1 = int(math.ceil((y - RADIUS_M - gt[3]) / gt[5]))
        c0, r0 = max(c0, 0), max(r0, 0)
        c1, r1 = min(c1, ds.RasterXSize), min(r1, ds.RasterYSize)
        arr = band.ReadAsArray(c0, r0, c1 - c0, r1 - r0)
        xs = gt[0] + (np.arange(c0, c1) + 0.5) * gt[1]
        ys = gt[3] + (np.arange(r0, r1) + 0.5) * gt[5]
        circle = (xs[None, :] - x) ** 2 + (ys[:, None] - y) ** 2 <= RADIUS_M ** 2
        built = (arr == 50) & circle
        n_built = int(np.count_nonzero(built))
        # Polygonize the built-up mask on a MEM raster (values 50 / 0=nodata).
        mem = gdal.GetDriverByName("MEM").Create("", c1 - c0, r1 - r0, 1, gdal.GDT_Byte)
        mem.SetGeoTransform((gt[0] + c0 * gt[1], gt[1], 0, gt[3] + r0 * gt[5], 0, gt[5]))
        mem.SetProjection(ds.GetProjection())
        mem.GetRasterBand(1).WriteArray(np.where(built, 50, 0).astype(np.uint8))
        mem.GetRasterBand(1).SetNoDataValue(0)
        tmp = ogr.GetDriverByName("MEM").CreateDataSource("poly")
        tlyr = tmp.CreateLayer("p", srs, ogr.wkbPolygon)
        gdal.Polygonize(mem.GetRasterBand(1), mem.GetRasterBand(1), tlyr, -1)
        n_poly = 0
        for f in tlyr:
            g = f.GetGeometryRef()
            feat = ogr.Feature(lyr.GetLayerDefn())
            mp = ogr.Geometry(ogr.wkbMultiPolygon)
            if g.GetGeometryName() == "MULTIPOLYGON":
                geom = g.Clone()
            else:
                geom = ogr.Geometry(ogr.wkbMultiPolygon); geom.AddGeometry(g.Clone())
            _f = geom.FlattenTo2D()
            feat.SetGeometry(_f if _f is not None else geom)
            feat.SetField("anchor", nm)
            feat.SetField("source_product", "ESA WorldCover 10 m 2021 v200")
            feat.SetField("reference_year", 2021)
            feat.SetField("wc_class_code", 50)
            feat.SetField("interpretation", INTERPRETATION)
            feat.SetField("settlement_lon", lon)
            feat.SetField("settlement_lat", lat)
            lyr.CreateFeature(feat); feat = None
            n_poly += 1
        tlyr = None; tmp = None; mem = None
        stats[nm] = {
            "anchor_lon": lon, "anchor_lat": lat,
            "anchor_metric_xy": [round(x, 1), round(y, 1)],
            "window_radius_m": RADIUS_M,
            "window_pixels": int(np.count_nonzero(circle)),
            "worldcover_builtup_pixels_within_3km": n_built,
            "worldcover_builtup_area_km2_est": round(n_built * abs(gt[1] * gt[5]) / 1e6, 4),
            "worldcover_classes_within_3km": {
                str(int(k)): {"name": names.get(int(k), "?"),
                              "pixels": int(v)}
                for k, v in zip(*np.unique(arr[circle], return_counts=True))},
            "context_polygons": n_poly,
        }
        print(nm, "built-up px", n_built, "polygons", n_poly)
    osm_counts = osm_building_counts(anchors)
    bgs_counts = bgs_building_counts({nm: (v[2], v[3]) for nm, v in anchors.items()})
    for nm in ANCHORS:
        stats[nm]["osm_buildings_canonical_geofabrik"] = osm_counts[nm]
        stats[nm]["osm_buildings_bgs_gpkg"] = bgs_counts[nm]
    lyr = None; ods = None; ds = None
    report = {
        "product": "ESA WorldCover 10 m 2021 v200 Built-up (code 50) pixels, 3 km anchor windows",
        "licence": "CC BY 4.0",
        "attribution": ("\u00a9 ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data "
                        "(2021) processed by ESA WorldCover consortium"),
        "interpretation": INTERPRETATION,
        "crs": METRIC_NAME, "crs_wkt1": METRIC_WKT1,
        "method": ("class-50 pixels of data/derived/landcover_esa_worldcover_2021_v200_aoi.tif inside a "
                   "3 km circle on each OSM place anchor, polygonized at native 10 m grid; "
                   "OSM counts are building-centroid counts (same method as Ticket 005 audit)"),
        "anchors": stats,
        "conclusion": ("No defensible building-footprint geometry for Goromonzi/Arcturus exists in the "
                       "pinned inputs (both OSM-derived sources: 0 within 3 km). The WorldCover layer is "
                       "settlement-extent context only and changes nothing in the canonical buildings layer."),
    }
    with open(os.path.join(DER, "eastern_builtup_context.json"), "w") as fh:
        json.dump(report, fh, indent=1)
    print("wrote", out_gpkg, "and eastern_builtup_context.json")


if __name__ == "__main__":
    main()
