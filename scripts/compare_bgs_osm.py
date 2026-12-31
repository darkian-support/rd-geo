#!/usr/bin/env python3
"""Compare BGS-bundled OSM GeoPackage (Oct 2025 Geofabrik download per archive
README) with the canonical layers from the 2026-12-30 Geofabrik snapshot.
Counts features overall and within the AOI bbox; writes
data/derived/bgs_osm_comparison.json. No merging: canonical choice remains
the dated 2026 snapshot (newer, pinned, md5-verified)."""
import json, os
from osgeo import ogr, osr
ogr.UseExceptions()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BGS_GPKG = os.path.join(ROOT, "data/raw/bgs_extracted/zimbabwe_open_gis_data/OpenStreetMap/Zimbabwe_OSM.gpkg")
CANON = os.path.join(ROOT, "data/derived/canonical.gpkg")
info = json.load(open(os.path.join(ROOT, "data/derived/aoi_info.json")))
bb = info["bbox_4326"]

def rect4326():
    r = ogr.Geometry(ogr.wkbPolygon)
    ring = ogr.Geometry(ogr.wkbLinearRing)
    for x, y in [(bb["min_lon"], bb["min_lat"]), (bb["max_lon"], bb["min_lat"]),
                 (bb["max_lon"], bb["max_lat"]), (bb["min_lon"], bb["max_lat"]), (bb["min_lon"], bb["min_lat"])]:
        ring.AddPoint(x, y)
    r.AddGeometry(ring); return r

def count_in(ds_path, layer_names=None):
    ds = ogr.Open(ds_path)
    srs4326 = osr.SpatialReference(); srs4326.ImportFromEPSG(4326)
    srs4326.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    rect = rect4326()
    out = {}
    for i in range(ds.GetLayerCount()):
        lyr = ds.GetLayerByIndex(i); nm = lyr.GetName()
        total = lyr.GetFeatureCount()
        # spatial filter needs matching SRS: transform rect to layer SRS
        lsrs = lyr.GetSpatialRef()
        r = rect.Clone()
        if lsrs:
            ls2 = lsrs.Clone(); ls2.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
            ct = osr.CoordinateTransformation(srs4326, ls2); r.Transform(ct)
        if lyr.GetGeomType() == ogr.wkbNone:
            inside = None
        else:
            lyr.SetSpatialFilter(r)
            inside = lyr.GetFeatureCount()
            lyr.SetSpatialFilter(None)
        fields = [lyr.GetLayerDefn().GetFieldDefn(j).GetName() for j in range(lyr.GetLayerDefn().GetFieldCount())]
        out[nm] = {"total_features": total, "features_in_aoi_bbox": inside,
                   "geometry_type": ogr.GeometryTypeToName(lyr.GetGeomType()), "fields_sample": fields[:15]}
    ds = None; return out

result = {"bgs_osm_gpkg": {}, "canonical_2026_snapshot": {}}
if os.path.exists(BGS_GPKG):
    result["bgs_osm_gpkg"] = count_in(BGS_GPKG)
result["canonical_2026_snapshot"] = count_in(CANON)
json.dump(result, open(os.path.join(ROOT, "data/derived/bgs_osm_comparison.json"), "w"), indent=1)
print(json.dumps(result, indent=1)[:4000])
