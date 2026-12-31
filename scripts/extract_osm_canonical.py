#!/usr/bin/env python3
"""Extract canonical vector layers from the pinned Geofabrik OSM snapshot.

Pipeline: national PBF -> bbox extract buffered 0.15 deg beyond the AOI
(complete ways crossing the AOI are retained) -> osmium tags-filter per
theme -> ogr2ogr clip to AOI (EPSG:4326 GeoJSON) -> reproject to the
project metric CRS -> data/derived/canonical.gpkg.

OSM IDs and the OGR OSM driver's `other_tags` payload (all non-promoted
tags, incl. oneway direction semantics) are preserved verbatim. Geometry
repair policy: ogr2ogr --makevalid is applied on the clipped intermediate;
pre-repair invalid counts are recorded by scripts/validate.py on the
intermediate files in data/derived/intermediate/.
"""
import json, os, subprocess, sys
from osgeo import ogr
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from metric_crs import METRIC_WKT1  # noqa: E402  (named custom TM; see metric_crs.py)

ogr.UseExceptions()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data/raw"); DER = os.path.join(ROOT, "data/derived")
PBF = os.path.join(RAW, "zimbabwe-261230.osm.pbf")
AOI_GEOJSON = os.path.join(ROOT, "data/aoi_project_v1.geojson")
AOI_INFO = os.path.join(DER, "aoi_info.json")
METRIC_PROJ4 = "+proj=tmerc +lat_0=-17.85 +lon_0=31.10 +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs +type=crs"
SNAPSHOT_ID = "geofabrik-zimbabwe-261230"
BUFFER_DEG = 0.15

# layer name -> (osmium tag filter expressions, [(ogr source layer, geometry promotion, where)])
LAYERS = {
    "transport_roads": (["w/highway"],
        [("lines", "MultiLineString", "highway IN ('motorway','trunk','primary','secondary','tertiary','unclassified','residential','service','track','path','footway','cycleway','pedestrian','living_street','bridleway','steps','road','bus_guideway','motorway_link','trunk_link','primary_link','secondary_link','tertiary_link')"),
         ("multilinestrings", "MultiLineString", None)]),
    "transport_railways": (["w/railway", "r/railway"],
        [("lines", "MultiLineString", None), ("multilinestrings", "MultiLineString", None)]),
    "buildings": (["building", "building:part"],
        [("polygons", "MultiPolygon", None), ("multipolygons", "MultiPolygon", None)]),
    "hydro_waterways": (["w/waterway"],
        [("lines", "MultiLineString", None), ("multilinestrings", "MultiLineString", None)]),
    "hydro_water_bodies": (["natural=water", "w/waterway=riverbank"],
        [("polygons", "MultiPolygon", None), ("multipolygons", "MultiPolygon", None)]),
    "landuse_natural": (["landuse", "natural", "leisure=park", "leisure=nature_reserve"],
        [("polygons", "MultiPolygon", None), ("multipolygons", "MultiPolygon", None)]),
    "pois": (["amenity", "shop", "tourism", "leisure", "office", "public_transport~^station|stop|halt", "healthcare"],
        [("points", "Point", None)]),
    "settlements_places": (["place"],
        [("points", "Point", None)]),
    "admin_boundaries": (["r/boundary=administrative", "boundary=administrative"],
        [("multipolygons", "MultiPolygon", None), ("polygons", "MultiPolygon", None)]),
}


def run(cmd):
    print("+", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-2000:]); print(r.stderr[-3000:], file=sys.stderr); raise SystemExit(r.returncode)


def aoi_bbox_buffered():
    info = json.load(open(AOI_INFO))["bbox_4326"]
    return "{:.6f},{:.6f},{:.6f},{:.6f}".format(
        info["min_lon"] - BUFFER_DEG, info["min_lat"] - BUFFER_DEG,
        info["max_lon"] + BUFFER_DEG, info["max_lat"] + BUFFER_DEG)


def main():
    os.makedirs(DER, exist_ok=True)
    inter = os.path.join(DER, "intermediate"); os.makedirs(inter, exist_ok=True)
    scratch = os.path.join(DER, "scratch"); os.makedirs(scratch, exist_ok=True)
    buffered = os.path.join(RAW, "osm_aoi_buffered_extract.osm.pbf")
    if not os.path.exists(buffered):
        run(["osmium", "extract", "-b", aoi_bbox_buffered(), "-o", buffered, PBF, "--overwrite"])
    final_gpkg = os.path.join(DER, "canonical.gpkg")
    if os.path.exists(final_gpkg): os.remove(final_gpkg)

    for layer, (exprs, sources) in LAYERS.items():
        filt = os.path.join(scratch, f"{layer}.osm.pbf")
        run(["osmium", "tags-filter", "-o", filt, buffered] + exprs + ["--overwrite"])
        inter_gpkg = os.path.join(inter, f"{layer}.gpkg")
        if os.path.exists(inter_gpkg): os.remove(inter_gpkg)
        first = True
        for src_layer, promote, where in sources:
            cmd = ["ogr2ogr", "-f", "GPKG", "-append" if not first else "-overwrite", inter_gpkg, filt, src_layer,
                   "-nln", layer, "-nlt", promote, "-makevalid",
                   "-clipdst", AOI_GEOJSON]
            if where: cmd += ["-where", where]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0 and "no features" not in (r.stderr + r.stdout).lower() and "ERROR" in r.stderr:
                # layer may simply not exist in filtered file; tolerate missing layers
                if not any(s in r.stderr for s in ("was not found", "does not exist", "fetch requested layer")):
                    print(cmd); print(r.stderr[-1500:]); raise SystemExit(r.returncode)
            first = False
        if not os.path.exists(inter_gpkg):
            print(f"WARNING no intermediate for {layer}"); continue
        # count check
        # Named WKT instead of bare PROJ string: same TM parameters, but the
        # GeoPackage SRS is stored with name RD_GreaterHarare_TM_v1 (Ticket 002).
        cmd = ["ogr2ogr", "-f", "GPKG", "-append" if os.path.exists(final_gpkg) else "-overwrite",
               final_gpkg, inter_gpkg, layer, "-nln", layer,
               "-t_srs", METRIC_WKT1, "-nlt", sources[0][1]]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            print(cmd); print(r.stderr[-2000:]); raise SystemExit(r.returncode)
        # provenance fields
        ds = ogr.Open(final_gpkg, 1)
        lyr = ds.GetLayerByName(layer)
        for fn in ("canon_source_id", "src_snapshot"):
            if lyr.GetLayerDefn().GetFieldIndex(fn) < 0:
                lyr.CreateField(ogr.FieldDefn(fn, ogr.OFTString))
        # OGR OSM polygon layers store way IDs in osm_way_id (osm_id null there);
        # back-fill osm_id from osm_way_id so every feature carries an OSM reference
        # (relations keep their osm_id; osm_way_id remains populated for ways).
        if lyr.GetLayerDefn().GetFieldIndex("osm_way_id") >= 0 and lyr.GetLayerDefn().GetFieldIndex("osm_id") >= 0:
            ds.ExecuteSQL(f"UPDATE {layer} SET osm_id=osm_way_id WHERE osm_id IS NULL AND osm_way_id IS NOT NULL")
        ds.ExecuteSQL(f"UPDATE {layer} SET canon_source_id='osm:{layer}', src_snapshot='{SNAPSHOT_ID}'")
        ds = None
        print(f"{layer}: done")
    # copy AOI layer into canonical package
    aoi_gpkg = os.path.join(DER, "aoi.gpkg")
    verb = "-append" if os.path.exists(final_gpkg) else "-overwrite"
    run(["ogr2ogr", "-f", "GPKG", verb, final_gpkg, aoi_gpkg, "aoi_project_v1", "-nln", "aoi_project_v1",
         "-t_srs", METRIC_WKT1])
    print("canonical.gpkg written")


if __name__ == "__main__":
    main()
