#!/usr/bin/env python3
"""Build project AOI v1 for Greater Harare from the pinned Geofabrik OSM snapshot.

Method (documented in docs/GEOGRAPHIC_SCOPE.md; the AOI is a *project* AOI,
not an official boundary):
  1. Core = OSM administrative polygons: Harare Province (rel 318467) and
     Norton town (rel 10686840); Epworth local-board polygon (rel 5130399)
     is inside Harare Province and retained as settlement evidence.
  2. Settlement extents: for required settlements without an admin polygon
     in the snapshot (Chitungwiza, Ruwa, Goromonzi, Arcturus, Domboshava),
     a buffer around the OSM place point (4 km for towns, 3 km for
     Arcturus/Domboshava).
  3. Corridors: shortest paths over the OSM motorway/trunk/primary/secondary
     network between the required settlement place points, buffered 5 km.
  4. Union of 1-3, outer buffer 3 km, holes filled, largest part kept,
     simplified 100 m in the metric CRS.

Metric CRS: custom transverse Mercator centred on the AOI
(+proj=tmerc +lat_0=-17.85 +lon_0=31.10 +k=1 +datum=WGS84 +units=m).
EPSG:32736 scale factors over the AOI are computed and recorded for contrast.
Outputs: data/derived/aoi.gpkg (canonical CRS) + data/aoi_project_v1.geojson (EPSG:4326).
"""
import heapq, json, math, os, subprocess, sys
from osgeo import ogr, osr
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from metric_crs import METRIC_WKT1  # noqa: E402  (named custom TM; see metric_crs.py)

ogr.UseExceptions()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data/raw")
DER = os.path.join(ROOT, "data/derived")
PBF = os.path.join(RAW, "zimbabwe-261230.osm.pbf")
WIDE = os.path.join(RAW, "osm_harare_wide_extract.osm.pbf")
WIDE_BBOX = "29.8,-18.6,32.4,-17.1"  # search/extract extent only, NOT the AOI

METRIC_PROJ4 = "+proj=tmerc +lat_0=-17.85 +lon_0=31.10 +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs +type=crs"

REQUIRED = {  # name: (buffer_m or None if admin polygon supplies extent)
    "Harare": None, "Chitungwiza": 4000, "Epworth": None, "Norton": None,
    "Ruwa": 4000, "Domboshava": 3000, "Goromonzi": 4000, "Arcturus": 3000,
}
CORRIDORS = [("Harare", "Norton"), ("Harare", "Chitungwiza"), ("Harare", "Epworth"),
             ("Harare", "Ruwa"), ("Ruwa", "Goromonzi"), ("Harare", "Goromonzi"),
             ("Goromonzi", "Arcturus"), ("Harare", "Domboshava"), ("Epworth", "Ruwa"),
             ("Chitungwiza", "Epworth")]
ADMIN_RELS = {"Harare Province": 318467, "Norton": 10686840, "Epworth": 5130399}
ROAD_CLASSES = {"motorway", "trunk", "primary", "secondary", "motorway_link",
                "trunk_link", "primary_link", "secondary_link"}


def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def srs4326():
    s = osr.SpatialReference(); s.ImportFromEPSG(4326)
    s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER); return s


def srs_metric():
    # Named WKT (Ticket 002): identical TM parameters to METRIC_PROJ4, but the
    # stored SRS carries the name RD_GreaterHarare_TM_v1 instead of "unknown".
    s = osr.SpatialReference(); s.ImportFromWkt(METRIC_WKT1)
    s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER); return s


def to_metric(geom):
    ct = osr.CoordinateTransformation(srs4326(), srs_metric())
    g = geom.Clone(); g.Transform(ct); return g


def gcj(geom, srs):
    g = geom.Clone(); g.AssignSpatialReference(srs); return g


def ensure_wide():
    if not os.path.exists(WIDE):
        run(["osmium", "extract", "-b", WIDE_BBOX, "-o", WIDE, PBF, "--overwrite"])
    bnd = os.path.join(DER, "scratch_boundaries.osm.pbf")
    plc = os.path.join(DER, "scratch_places.osm.pbf")
    if not (os.path.exists(bnd) and os.path.exists(plc)):
        run(["osmium", "tags-filter", "-o", bnd, WIDE, "r/boundary=administrative", "--overwrite"])
        run(["osmium", "tags-filter", "-o", plc, WIDE, "place", "--overwrite"])
    return bnd, plc


def load_geojson(path, layer="multipolygons"):
    out = path.replace(".osm.pbf", ".geojson")
    if not os.path.exists(out):
        run(["ogr2ogr", "-f", "GeoJSON", out, path, layer])
    return json.load(open(out))


def gj_to_geom(gj):
    return ogr.CreateGeometryFromJson(json.dumps(gj))


def gj_point(gj):
    c = gj["coordinates"]; return c[0], c[1]


def build_graph():
    ds = ogr.Open(WIDE)
    adj = {}
    nodes = []
    for lname in ("lines", "multilinestrings"):
        lyr = ds.GetLayerByName(lname)
        if lyr is None: continue
        for f in lyr:
            hw = f.GetField("highway") if lyr.GetLayerDefn().GetFieldIndex("highway") >= 0 else None
            if hw not in ROAD_CLASSES: continue
            g = f.GetGeometryRef()
            parts = [g] if g.GetGeometryName() == "LINESTRING" else [g.GetGeometryRef(i) for i in range(g.GetGeometryCount())]
            for part in parts:
                pts = [(part.GetX(i), part.GetY(i)) for i in range(part.GetPointCount())]
                for i in range(len(pts) - 1):
                    a, b = pts[i], pts[i + 1]
                    if a == b: continue
                    w = haversine(a, b)
                    adj.setdefault(a, []).append((b, w))
                    adj.setdefault(b, []).append((a, w))
    return adj


def haversine(a, b):
    R = 6371008.8
    la1, lo1, la2, lo2 = map(math.radians, [a[1], a[0], b[1], b[0]])
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * R * math.asin(min(1, math.sqrt(h)))


def snap(adj, pt):
    best, bd = None, 1e18
    for n in adj:
        d = (n[0] - pt[0]) ** 2 + (n[1] - pt[1]) ** 2
        if d < bd: bd, best = d, n
    return best


def dijkstra(adj, src, dst):
    dist = {src: 0.0}; prev = {}
    pq = [(0.0, src)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, 1e18): continue
        if u == dst: break
        for v, w in adj.get(u, []):
            nd = d + w
            if nd < dist.get(v, 1e18):
                dist[v] = nd; prev[v] = u; heapq.heappush(pq, (nd, v))
    if dst not in dist: raise RuntimeError(f"no road path {src} -> {dst}")
    path = [dst]
    while path[-1] != src: path.append(prev[path[-1]])
    return list(reversed(path)), dist[dst]


def line_geom(pts):
    ls = ogr.Geometry(ogr.wkbLineString)
    for x, y in pts: ls.AddPoint(x, y)
    return ls


def exterior_only(geom):
    """Return geometry made of exterior rings only (fills holes)."""
    poly = ogr.Geometry(ogr.wkbMultiPolygon)
    def add(p):
        ring = p.GetGeometryRef(0)
        np_ = ogr.Geometry(ogr.wkbPolygon); np_.AddGeometry(ring.Clone()); poly.AddGeometry(np_)
    if geom.GetGeometryName() == "POLYGON": add(geom)
    elif geom.GetGeometryName() == "MULTIPOLYGON":
        for i in range(geom.GetGeometryCount()): add(geom.GetGeometryRef(i))
    return poly


def main():
    os.makedirs(DER, exist_ok=True); os.makedirs(RAW, exist_ok=True)
    bnd_pbf, plc_pbf = ensure_wide()
    bnd = load_geojson(bnd_pbf)["features"]
    plc = load_geojson(plc_pbf, layer="points")["features"]

    # OSM node for the required settlement is named "Domboshawa" (node 5614929209);
    # docs/ticket spelling is "Domboshava". Keep the alias explicit.
    ALIASES = {"Domboshava": "Domboshawa"}
    places = {}
    for f in plc:
        if f["geometry"] and f["geometry"]["type"] == "Point" and f["properties"].get("name"):
            nm = f["properties"]["name"]
            req = nm if nm in REQUIRED else next((k for k, v in ALIASES.items() if v == nm), None)
            if req:
                prio = {"city": 3, "town": 2, "village": 1}.get(f["properties"].get("place"), 0)
                if req not in places or prio > places[req][2]:
                    places[req] = (f["properties"], gj_point(f["geometry"]), prio)
    missing = [n for n in REQUIRED if n not in places]
    if missing: raise RuntimeError(f"required settlement place points not found in OSM snapshot: {missing}")
    print("settlement anchors:", {k: v[1] for k, v in places.items()})

    admin = {}
    for f in bnd:
        oid = f["properties"].get("osm_id")
        for nm, rel in ADMIN_RELS.items():
            if str(oid) == str(rel): admin[nm] = gj_to_geom(f["geometry"])
    if len(admin) != len(ADMIN_RELS): raise RuntimeError(f"admin polygons missing: {set(ADMIN_RELS)-set(admin)}")

    adj = build_graph()
    print(f"road graph nodes: {len(adj)}")
    snapped = {n: snap(adj, v[1]) for n, v in places.items()}
    corridors = {}
    for a, b in CORRIDORS:
        path, dist = dijkstra(adj, snapped[a], snapped[b])
        corridors[f"{a}-{b}"] = (line_geom(path), dist)
        print(f"corridor {a}-{b}: {len(path)} nodes, {dist/1000:.1f} km")

    # Assemble in metric CRS
    parts = []
    for nm, g in admin.items(): parts.append(to_metric(g))
    for nm, buf in REQUIRED.items():
        if buf:
            x, y = places[nm][1]
            pt = ogr.Geometry(ogr.wkbPoint); pt.AddPoint(x, y)
            parts.append(to_metric(pt).Buffer(buf, 32))
    for key, (lg, dist) in corridors.items():
        parts.append(to_metric(lg).Buffer(5000, 32))
    u = parts[0]
    for p in parts[1:]: u = u.Union(p)
    u = u.Buffer(3000, 32)                       # outer buffer
    u = exterior_only(u)                          # fill holes
    u = u.Union(u)                                # dissolve overlaps
    # keep largest part
    if u.GetGeometryName() == "MULTIPOLYGON" and u.GetGeometryCount() > 1:
        best = max(range(u.GetGeometryCount()), key=lambda i: u.GetGeometryRef(i).GetArea())
        one = ogr.Geometry(ogr.wkbPolygon); one.AddGeometry(u.GetGeometryRef(best).GetGeometryRef(0).Clone())
        u = one
    u = u.SimplifyPreserveTopology(100)
    if not u.IsValid(): u = u.Buffer(0)

    # EPSG:32736 scale factor range across AOI corners/centroid (for docs)
    env = u.GetEnvelope()
    def scale36(lon, lat):
        s = osr.SpatialReference(); s.ImportFromEPSG(32736)
        # approximate point scale via finite difference of projected x per metre east
        ct = osr.CoordinateTransformation(srs4326(), s)
        x1, _ = ct.TransformPoint(lon, lat)[:2]
        x2, _ = ct.TransformPoint(lon + 0.001, lat)[:2]
        metres_per_deg = 111319.49 * math.cos(math.radians(lat))
        return abs(x2 - x1) / (0.001 * metres_per_deg)
    scale_vals = [scale36(lon, lat) for lon in (places["Norton"][1][0], places["Arcturus"][1][0], 31.1)
                  for lat in (-17.62, -18.05)]

    # Write GeoPackage (metric) + GeoJSON (4326)
    gpkg = os.path.join(DER, "aoi.gpkg")
    if os.path.exists(gpkg): os.remove(gpkg)
    drv = ogr.GetDriverByName("GPKG")
    ds = drv.CreateDataSource(gpkg)
    lyr = ds.CreateLayer("aoi_project_v1", srs_metric(), ogr.wkbPolygon)
    for fld in ("aoi_id", "name", "version", "method", "source_ref"):
        lyr.CreateField(ogr.FieldDefn(fld, ogr.OFTString))
    f = ogr.Feature(lyr.GetLayerDefn())
    f.SetField("aoi_id", "greater_harare_project_aoi_v1"); f.SetField("name", "Greater Harare project AOI")
    f.SetField("version", "1.0.0")
    f.SetField("method", "OSM admin polygons (Harare Province rel318467, Norton rel10686840, Epworth rel5130399) union settlement point buffers union 5km-buffered shortest-path road corridors, +3km outer buffer, holes filled, 100m simplify")
    f.SetField("source_ref", "Geofabrik Zimbabwe OSM snapshot 2026-12-30 ODbL (data/raw/zimbabwe-261230.osm.pbf)")
    f.SetGeometry(u); lyr.CreateFeature(f); ds = None

    ct = osr.CoordinateTransformation(srs_metric(), srs4326())
    g4326 = u.Clone(); g4326.Transform(ct); g4326.AssignSpatialReference(srs4326())
    gj = {"type": "FeatureCollection", "name": "aoi_project_v1", "features": [{
        "type": "Feature",
        "properties": {"aoi_id": "greater_harare_project_aoi_v1", "version": "1.0.0",
                       "crs_metric": METRIC_PROJ4},
        "geometry": json.loads(g4326.ExportToJson())}]}
    with open(os.path.join(ROOT, "data/aoi_project_v1.geojson"), "w") as fh:
        json.dump(gj, fh)
    env4326 = g4326.GetEnvelope()
    info = {
        "aoi_id": "greater_harare_project_aoi_v1", "version": "1.0.0",
        "metric_crs_proj4": METRIC_PROJ4,
        "epsg32736_point_scale_range": [min(scale_vals), max(scale_vals)],
        "area_km2": u.GetArea() / 1e6,
        "bbox_4326": {"min_lon": env4326[0], "min_lat": env4326[2], "max_lon": env4326[1], "max_lat": env4326[3]},
        "bbox_metric_m": {"min_x": env[0], "min_y": env[2], "max_x": env[1], "max_y": env[3]},
        "valid": bool(u.IsValid()),
        "settlements": {n: {"osm_id": places[n][0].get("osm_id"), "place": places[n][0].get("place"),
                            "lon": places[n][1][0], "lat": places[n][1][1],
                            "inside_aoi": bool(g4326.Contains(gj_to_geom({"type": "Point", "coordinates": list(places[n][1])})))}
                        for n in REQUIRED},
        "corridors": {k: {"length_km": v[1] / 1000.0} for k, v in corridors.items()},
        "geometry_parts": u.GetGeometryCount() if u.GetGeometryName() == "MULTIPOLYGON" else 1,
    }
    with open(os.path.join(DER, "aoi_info.json"), "w") as fh: json.dump(info, fh, indent=1)
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    main()
