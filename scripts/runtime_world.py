#!/usr/bin/env python3
"""Versioned world-coordinate contract and pure chunk-grid math (Ticket 008).

Stdlib-only so exporter, verifier and unit tests share exactly one
definition without importing GDAL. See docs/RUNTIME_EXPORT_FORMAT.md.

Coordinate contract (rd-world-contract-v1):
- Source projected CRS: RD_GreaterHarare_TM_v1 (scripts/metric_crs.py),
  metres, +x east, +y northing in projected space.
- Godot world: +X east, +Y up (elevation, metres), +Z south
  (so north is -Z, Godot's conventional forward). Godot X = projected
  easting minus origin easting; Godot Z = -(projected northing minus
  origin northing).
- World origin: projected (0, 0), i.e. lon 31.10E / lat -17.85 of the
  metric CRS. Deterministic, not machine-local.
- 1 game unit = 1 metre.
- Chunk grid: globally aligned squares of CHUNK_SIZE_M anchored at the
  origin (chunk (cx, cy) covers [cx*S, (cx+1)*S) x [cy*S, (cy+1)*S) in
  projected easting/northing). Chunk-local mesh coordinates subtract the
  chunk south-west corner, keeping float32 precision local.
- Terrain mesh sampling: every TERRAIN_STEP_M on a global grid anchored
  at multiples of the step from the origin, so adjacent chunks share
  identical edge vertex positions and normals are computed from the
  global grid (seam-free edges).
"""
import hashlib
import json
import math

SCHEMA_VERSION = "2.0.0"
CONTRACT_VERSION = "rd-world-contract-v1"
EXPORT_SCHEMA_VERSION = "2.0.0"
# Ticket 009 schema 2.0.0 adds deterministic multi-resolution (LOD)
# assets and precomputed building-collision boxes. Schema 1.0.0
# exports (Ticket 008) remain verifiable: the verifier recomputes
# their export_id with schema_version="1.0.0" and applies the v1
# asset requirements (see scripts/verify_runtime_export.py).
SOURCE_CRS_NAME = "RD_GreaterHarare_TM_v1"
SOURCE_CRS_PROJ4 = ("+proj=tmerc +lat_0=-17.85 +lon_0=31.10 +k=1 +x_0=0 +y_0=0 "
                    "+datum=WGS84 +units=m +no_defs +type=crs")
ORIGIN_EASTING_M = 0.0
ORIGIN_NORTHING_M = 0.0
ORIGIN_LON_E = 31.10
ORIGIN_LAT = -17.85
UNIT_EQUALS_METRE = True
CHUNK_SIZE_M = 1800.0
TERRAIN_STEP_M = 60.0
TERRAIN_STEPS_PER_CHUNK = int(CHUNK_SIZE_M // TERRAIN_STEP_M)  # 30 intervals, 31 vertices
TERRAIN_VERTS_PER_SIDE = TERRAIN_STEPS_PER_CHUNK + 1
VERTICAL_DATUM = ("SRTM elevation values as stored in canonical "
                  "elevation_srtm_aoi.tif (metres; publisher vertical datum "
                  "unchanged, no conversion applied)")
ELEVATION_UNITS = "m"

# Rendering parameters (NOT source facts): widths/heights below are
# configurable presentation choices of the first runtime world.
ROAD_WIDTHS_M = {
    "motorway": 14.0, "motorway_link": 7.0,
    "trunk": 12.0, "trunk_link": 6.0,
    "primary": 10.0, "primary_link": 5.0,
    "secondary": 8.0, "secondary_link": 4.0,
    "tertiary": 7.0, "tertiary_link": 3.5,
    "unclassified": 6.0, "residential": 6.0, "residential_link": 3.0,
    "living_street": 4.0, "service": 4.0, "track": 3.0, "path": 2.0,
    "footway": 2.0, "cycleway": 2.0, "steps": 2.5, "pedestrian": 3.0,
    "construction": 5.0, "proposed": 5.0,
}
DEFAULT_ROAD_WIDTH_M = 5.0
RAIL_WIDTH_M = 3.0
ROAD_LIFT_M = 0.25            # ribbon lift above terrain surface (rendering)
BUILDING_HEIGHT_OSM_M = 4.0   # SYNTHETIC placeholder, not a source attribute
BUILDING_HEIGHT_GOOGLE_M = 3.5  # SYNTHETIC placeholder, not a source attribute
BUILDING_BASE_DROP_M = 0.6    # sink base below sampled corner terrain (rendering)

DEFAULT_SETTINGS = {
    "contract_version": CONTRACT_VERSION,
    "schema_version": EXPORT_SCHEMA_VERSION,
    "chunk_size_m": CHUNK_SIZE_M,
    "terrain_step_m": TERRAIN_STEP_M,
    "terrain_source": "data/derived/elevation_srtm_aoi.tif",
    "terrain_source_nominal_resolution_m": 30,
    "road_widths_m": dict(ROAD_WIDTHS_M),
    "default_road_width_m": DEFAULT_ROAD_WIDTH_M,
    "rail_width_m": RAIL_WIDTH_M,
    "road_lift_m": ROAD_LIFT_M,
    "building_policy": "osm_preferred_source_separated",
    "building_height_synthetic_m": {"osm": BUILDING_HEIGHT_OSM_M,
                                    "google_open_buildings_v3": BUILDING_HEIGHT_GOOGLE_M},
    "building_height_is_synthetic_placeholder": True,
    "building_base_drop_m": BUILDING_BASE_DROP_M,
    "streaming": {"chunk_load_radius": 1, "loads_per_frame_budget": 2},
    # Ticket 009 multi-resolution policy (rendering parameters, NOT
    # source facts). Terrain LODs subsample the same global 60 m
    # height grid, so chunk edges remain identical at every stride.
    "lod": {
        "terrain_strides": {"lod0": 1, "lod1": 2, "lod2": 5},
        "terrain_step_m": {"lod0": 60.0, "lod1": 120.0, "lod2": 300.0},
        "buildings_lod1_simplify_tolerance_m": 1.5,
        "buildings_lod2": "axis_aligned_bbox_prism",
        "roads_far_classes": ["motorway", "motorway_link", "trunk",
                              "trunk_link", "primary", "primary_link",
                              "secondary", "secondary_link", "_railway"],
        "roads_far_simplify_tolerance_m": 4.0,
        "distance_tiers_m": {"lod0_max_m": 1800.0, "lod1_max_m": 3600.0,
                             "hysteresis_m": 250.0},
        "visual_radius_chunks": 2,
        "collision_chunk_radius": 1,
        "collision_hysteresis_chunks": 1,
        "collision_cell_m": 3.0,
        "collision_activation_distance_m": 300.0,
        "collision_deactivation_distance_m": 375.0,
        "note": ("Runtime selects a tier from camera distance to the chunk "
                 "centre with hysteresis; only the selected tier's assets "
                 "are resident per chunk (a tier switch loads the new tier "
                 "before freeing the old one, so no hole opens)."),
    },
}


def chunk_id(cx, cy):
    return f"chunk_x{int(cx)}_y{int(cy)}"


def parse_chunk_id(cid):
    # chunk_x<cx>_y<cy>
    rest = cid[len("chunk_x"):]
    xs, ys = rest.split("_y")
    return int(xs), int(ys)


def chunk_bounds(cx, cy, size=CHUNK_SIZE_M):
    minx = cx * size + ORIGIN_EASTING_M
    miny = cy * size + ORIGIN_NORTHING_M
    return (minx, miny, minx + size, miny + size)


def chunk_of_point(x, y, size=CHUNK_SIZE_M):
    return (math.floor((x - ORIGIN_EASTING_M) / size),
            math.floor((y - ORIGIN_NORTHING_M) / size))


def chunks_for_envelope(minx, miny, maxx, maxy, size=CHUNK_SIZE_M):
    cx0, cy0 = chunk_of_point(minx, miny, size)
    # max edge is exclusive-ish: a point exactly on a boundary belongs to
    # the chunk east/north of it, matching chunk_of_point.
    cx1, cy1 = chunk_of_point(maxx, maxy, size)
    if maxx == math.floor((maxx - ORIGIN_EASTING_M) / size) * size + ORIGIN_EASTING_M and maxx > minx:
        cx1 -= 1
    if maxy == math.floor((maxy - ORIGIN_NORTHING_M) / size) * size + ORIGIN_NORTHING_M and maxy > miny:
        cy1 -= 1
    return [(cx, cy) for cx in range(cx0, cx1 + 1) for cy in range(cy0, cy1 + 1)]


def neighbours(cx, cy):
    """8-neighbour grid offsets: N, NE, E, SE, S, SW, W, NW (projected north = +y)."""
    return {"n": (cx, cy + 1), "ne": (cx + 1, cy + 1), "e": (cx + 1, cy),
            "se": (cx + 1, cy - 1), "s": (cx, cy - 1), "sw": (cx - 1, cy - 1),
            "w": (cx - 1, cy), "nw": (cx - 1, cy + 1)}


def projected_to_godot_world(x, y_northing, elevation):
    """Projected (east, north) -> Godot world (X east, Y up, Z south)."""
    return (x - ORIGIN_EASTING_M, float(elevation), -(y_northing - ORIGIN_NORTHING_M))


def godot_world_to_projected(gx, gy, gz):
    return (gx + ORIGIN_EASTING_M, -gz + ORIGIN_NORTHING_M, gy)


def projected_to_chunk_local_godot(x, y_northing, elevation, cx, cy):
    """Chunk-local glTF/Godot coordinates: origin at chunk SW corner in
    projected space, expressed as Godot (east, up, south-positive)."""
    minx, miny, _, _ = chunk_bounds(cx, cy)
    return (x - minx, float(elevation), -(y_northing - miny))


def chunk_local_to_projected(lx, ly, lz, cx, cy):
    minx, miny, _, _ = chunk_bounds(cx, cy)
    return (minx + lx, miny - lz, ly)


def node_origin_godot(cx, cy):
    """Godot world position of a chunk node (its SW projected corner)."""
    minx, miny, _, _ = chunk_bounds(cx, cy)
    return (minx - ORIGIN_EASTING_M, 0.0, -(miny - ORIGIN_NORTHING_M))


def clip_segment_to_rect(p, q, rect):
    """Liang-Barsky clip of segment p->q to rect (minx,miny,maxx,maxy).
    Returns (p', q') or None. Boundary points are kept."""
    minx, miny, maxx, maxy = rect
    x0, y0 = p; x1, y1 = q
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for pp, qq in ((-dx, x0 - minx), (dx, maxx - x0), (-dy, y0 - miny), (dy, maxy - y0)):
        if pp == 0:
            if qq < 0:
                return None
        else:
            r = qq / pp
            if pp < 0:
                t0 = max(t0, r)
            else:
                t1 = min(t1, r)
            if t0 > t1:
                return None
    def at(t):
        return (x0 + dx * t, y0 + dy * t)
    a, b = at(t0), at(t1)
    if math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-9:
        return None
    return a, b


def clip_polyline_to_rect(points, rect):
    """Split a polyline into the sub-polylines inside rect. Consecutive
    clipped segments that share an endpoint stay joined; excursions
    outside start a new polyline. No part is duplicated across chunks:
    each chunk clips its own copy and shared boundary segments have
    zero length in exactly one of them (kept only where length > 0)."""
    parts = []
    current = []
    for i in range(len(points) - 1):
        seg = clip_segment_to_rect(points[i], points[i + 1], rect)
        if seg is None:
            if len(current) >= 2:
                parts.append(current)
            current = []
            continue
        a, b = seg
        if current and math.hypot(current[-1][0] - a[0], current[-1][1] - a[1]) < 1e-7:
            current.append(b)
        else:
            if len(current) >= 2:
                parts.append(current)
            current = [a, b]
    if len(current) >= 2:
        parts.append(current)
    return parts


def clip_ring_to_rect(ring, rect):
    """Sutherland-Hodgman clip of a simple polygon ring (list of (x,y),
    closed or open) to rect. Returns clipped ring without duplicate
    closing point, or [] when nothing remains."""
    pts = [(float(x), float(y)) for x, y in ring]
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-9:
        pts = pts[:-1]
    if len(pts) < 3:
        return []
    minx, miny, maxx, maxy = rect

    def clip_edge(pts, inside, intersect):
        if not pts:
            return pts
        out = []
        prev = pts[-1]; prev_in = inside(prev)
        for cur in pts:
            cur_in = inside(cur)
            if cur_in:
                if not prev_in:
                    out.append(intersect(prev, cur))
                out.append(cur)
            elif prev_in:
                out.append(intersect(prev, cur))
            prev, prev_in = cur, cur_in
        return out

    def ix(c):
        def f(a, b):
            t = (c - a[0]) / (b[0] - a[0]) if b[0] != a[0] else 0.0
            return (c, a[1] + (b[1] - a[1]) * t)
        return f

    def iy(c):
        def f(a, b):
            t = (c - a[1]) / (b[1] - a[1]) if b[1] != a[1] else 0.0
            return (a[0] + (b[0] - a[0]) * t, c)
        return f

    pts = clip_edge(pts, lambda p: p[0] >= minx - 1e-9, ix(minx))
    pts = clip_edge(pts, lambda p: p[0] <= maxx + 1e-9, ix(maxx))
    pts = clip_edge(pts, lambda p: p[1] >= miny - 1e-9, iy(miny))
    pts = clip_edge(pts, lambda p: p[1] <= maxy + 1e-9, iy(maxy))
    # drop consecutive duplicates
    cleaned = []
    for p in pts:
        if not cleaned or math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) > 1e-9:
            cleaned.append(p)
    if len(cleaned) >= 2 and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) <= 1e-9:
        cleaned = cleaned[:-1]
    return cleaned


def signed_area(ring):
    s = 0.0
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]; x1, y1 = ring[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return s / 2.0


def _ear_clip(ring):
    """Ear clipping for a simple polygon. Ring is normalised CCW.
    Returns list of index triples into ring."""
    n = len(ring)
    if n < 3:
        return []
    if n == 3:
        return [(0, 1, 2)]
    idx = list(range(n))

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def inside_tri(p, a, b, c):
        # barycentric-sign test, boundary counts as inside (conservative)
        d1 = cross(a, b, p); d2 = cross(b, c, p); d3 = cross(c, a, p)
        return d1 >= -1e-12 and d2 >= -1e-12 and d3 >= -1e-12

    tris = []
    guard = 0
    while len(idx) > 3:
        guard += 1
        if guard > 100 * n * n + 100:
            break
        ear_found = False
        m = len(idx)
        for pos in range(m):
            iprev, icur, inext = idx[pos - 1], idx[pos], idx[(pos + 1) % m]
            a, b, c = ring[iprev], ring[icur], ring[inext]
            if cross(a, b, c) <= 1e-12:
                continue  # reflex or collinear: not an ear tip
            blocked = False
            for j in idx:
                if j in (iprev, icur, inext):
                    continue
                if inside_tri(ring[j], a, b, c):
                    blocked = True
                    break
            if blocked:
                continue
            tris.append((iprev, icur, inext))
            del idx[pos]
            ear_found = True
            break
        if not ear_found:
            break
    if len(idx) == 3:
        tris.append((idx[0], idx[1], idx[2]))
    elif len(idx) > 3:
        # Degenerate fallback: centroid fan (documented; only reachable
        # for self-touching rings that survived canonical --makevalid).
        cx = sum(ring[i][0] for i in idx) / len(idx)
        cy = sum(ring[i][1] for i in idx) / len(idx)
        base = len(ring)
        # Caller handles fan by using ring + centroid; signal via special
        # marker is avoided: return fan over original ring order instead.
        tris = [(0, i, i + 1) for i in range(1, n - 1)]
    return tris


def triangulate_ring(ring):
    """Triangulate a simple ring (projected x/y). Returns (points, tris)
    where points is the cleaned CCW ring and tris index into it."""
    pts = [(float(x), float(y)) for x, y in ring]
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-9:
        pts = pts[:-1]
    # remove consecutive duplicates / collinear interior points iteratively
    cleaned = []
    for p in pts:
        if not cleaned or math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) > 1e-9:
            cleaned.append(p)
    pts = cleaned
    if len(pts) < 3:
        return pts, []
    if signed_area(pts) < 0:
        pts = list(reversed(pts))
    if abs(signed_area(pts)) < 1e-12:
        return pts, []
    return pts, _ear_clip(pts)


def road_width_for_class(highway, settings=None):
    widths = (settings or DEFAULT_SETTINGS)["road_widths_m"]
    return float(widths.get(highway, DEFAULT_SETTINGS["default_road_width_m"]))


def _point_seg_distance(p, a, b):
    ax, ay = a; bx, by = b; px, py = p
    dx, dy = bx - ax, by - ay
    seg2 = dx * dx + dy * dy
    if seg2 <= 0.0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
    return math.hypot(px - (ax + dx * t), py - (ay + dy * t))


def _dp_keep(points, tolerance):
    """Indices kept by Douglas-Peucker on an open polyline. Kept points
    are original points; every dropped point lies within `tolerance`
    of the kept polyline (segments between kept points)."""
    n = len(points)
    if n <= 2:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[n - 1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        dmax = -1.0; imax = -1
        for i in range(a + 1, b):
            d = _point_seg_distance(points[i], points[a], points[b])
            if d > dmax:
                dmax = d; imax = i
        if imax >= 0 and dmax > tolerance:
            keep[imax] = True
            stack.append((a, imax)); stack.append((imax, b))
    return [i for i in range(n) if keep[i]]


def simplify_ring(ring, tolerance):
    """Douglas-Peucker simplification of a closed ring within tolerance.

    Returns a subset of the original (non-duplicated) ring vertices in
    original order; the closing vertex is not repeated. Falls back to
    the cleaned original ring when simplification would degenerate.
    Every deviation between original and simplified edge is
    <= tolerance by construction (dropped vertices lie within
    tolerance of kept segments)."""
    pts = [(float(x), float(y)) for x, y in ring]
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-9:
        pts = pts[:-1]
    cleaned = []
    for p in pts:
        if not cleaned or math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) > 1e-9:
            cleaned.append(p)
    pts = cleaned
    if len(pts) < 5 or tolerance <= 0:
        return pts
    # anchor pair: vertex 0 and the vertex farthest from it; simplify
    # the two arcs independently.
    d2 = [(p[0] - pts[0][0]) ** 2 + (p[1] - pts[0][1]) ** 2 for p in pts]
    far = max(range(len(pts)), key=lambda i: d2[i])
    if far == 0:
        return pts
    arc_a = pts[:far + 1]
    arc_b = pts[far:] + [pts[0]]
    kept_a = [arc_a[i] for i in _dp_keep(arc_a, tolerance)]
    kept_b = [arc_b[i] for i in _dp_keep(arc_b, tolerance)]
    out = kept_a[:-1] + kept_b[:-1]
    if len(out) < 3 or abs(signed_area(out)) < 1e-9:
        return pts
    return out


def simplify_polyline(points, tolerance):
    """Douglas-Peucker on an open polyline; endpoints always kept."""
    pts = [(float(x), float(y)) for x, y in points]
    if len(pts) <= 2 or tolerance <= 0:
        return pts
    return [pts[i] for i in _dp_keep(pts, tolerance)]


def subsample_heights(rows, stride):
    """Subsample a square height grid (south->north rows) every
    `stride` rows/cols, always including the last row/col so chunk
    edges stay aligned with the full-resolution grid."""
    n = len(rows)
    idx = list(range(0, n, stride))
    if idx[-1] != n - 1:
        idx.append(n - 1)
    return [[rows[r][c] for c in idx] for r in idx], idx


def point_in_ring(px, py, ring):
    """Even-odd point-in-polygon test (ring may be closed or open)."""
    pts = [(float(x), float(y)) for x, y in ring]
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-9:
        pts = pts[:-1]
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]; xj, yj = pts[j]
        if (yi > py) != (yj > py):
            x_int = xi + (xj - xi) * (py - yi) / ((yj - yi) or 1e-12)
            if px < x_int:
                inside = not inside
        j = i
    return inside


def ring_bbox(ring):
    xs = [p[0] for p in ring]; ys = [p[1] for p in ring]
    return (min(xs), min(ys), max(xs), max(ys))


def glb_mesh_stats(data):
    """(vertices, triangles, surfaces) parsed from GLB bytes."""
    import struct as _struct
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError("not a GLB payload")
    clen, ctype = _struct.unpack_from("<I4s", data, 12)
    if ctype != b"JSON":
        raise ValueError("first GLB chunk is not JSON")
    doc = json.loads(data[20:20 + clen])
    verts = tris = surfaces = 0
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            surfaces += 1
            pos = prim["attributes"]["POSITION"]
            verts += int(doc["accessors"][pos]["count"])
            idx = prim.get("indices")
            if idx is not None:
                tris += int(doc["accessors"][idx]["count"]) // 3
            else:
                tris += int(doc["accessors"][pos]["count"]) // 3
    return verts, tris, surfaces


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def sha256_hex(data):
    if isinstance(data, (str,)):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def compute_export_id(settings, bundle_ids, chunk_inventory, schema_version=None):
    """Deterministic export id from settings + pinned bundles + the
    deterministic chunk/asset inventory (chunk ids and asset hashes).
    `schema_version` lets the verifier recompute v1 (Ticket 008)
    export ids exactly instead of failing them."""
    identity = {
        "schema_version": schema_version or EXPORT_SCHEMA_VERSION,
        "contract_version": CONTRACT_VERSION,
        "settings": settings,
        "source_bundle_ids": bundle_ids,
        "chunks": chunk_inventory,
    }
    return "rd-runtime-" + sha256_hex(canonical_json(identity))[:32]


def asset_cache_key(kind, settings_subset, source_hashes, cid):
    identity = {"kind": kind, "settings": settings_subset,
                "sources": source_hashes, "chunk": cid,
                "contract": CONTRACT_VERSION}
    return sha256_hex(canonical_json(identity))


def settings_subset(settings, keys):
    return {k: settings.get(k) for k in keys}


def write_glb(meshes, materials):
    """Minimal deterministic binary glTF writer (stdlib only).

    meshes: list of dicts {name, primitives: [{positions: [(x,y,z),...],
    normals: [(x,y,z),...]|None, indices: [int,...], material: int|None}]}
    materials: list of dicts passed through as glTF materials (plus
    doubleSided forced True). Returns GLB bytes. Vertex order is the
    caller's order; no timestamps or random ids are emitted."""
    import struct as _struct
    from array import array

    buffer = bytearray()
    buffer_views = []
    accessors = []
    gltf_meshes = []

    def add_buffer(data, target):
        offset = len(buffer)
        buffer.extend(data)
        pad = (-len(buffer)) % 4
        buffer.extend(b"\x00" * pad)
        buffer_views.append({"buffer": 0, "byteOffset": offset,
                             "byteLength": len(data), "target": target})
        return len(buffer_views) - 1

    def add_accessor(bv, component_type, count, item_type, minimum=None, maximum=None):
        acc = {"bufferView": bv, "componentType": component_type,
               "count": int(count), "type": item_type}
        if minimum is not None:
            acc["min"] = [float(v) for v in minimum]
            acc["max"] = [float(v) for v in maximum]
        accessors.append(acc)
        return len(accessors) - 1

    for mesh in meshes:
        prims = []
        for prim in mesh["primitives"]:
            positions = prim["positions"]
            indices = prim["indices"]
            if not positions or not indices:
                continue
            pos_arr = array("f")
            mins = [float("inf")] * 3; maxs = [float("-inf")] * 3
            for p in positions:
                pos_arr.extend((float(p[0]), float(p[1]), float(p[2])))
                for i in range(3):
                    mins[i] = min(mins[i], float(p[i])); maxs[i] = max(maxs[i], float(p[i]))
            bv = add_buffer(pos_arr.tobytes(), 34962)
            pos_acc = add_accessor(bv, 5126, len(positions), "VEC3", mins, maxs)
            attrs = {"POSITION": pos_acc}
            if prim.get("normals"):
                n_arr = array("f")
                for p in prim["normals"]:
                    n_arr.extend((float(p[0]), float(p[1]), float(p[2])))
                bv = add_buffer(n_arr.tobytes(), 34962)
                attrs["NORMAL"] = add_accessor(bv, 5126, len(prim["normals"]), "VEC3")
            idx_arr = array("I", [int(i) for i in indices])
            bv = add_buffer(idx_arr.tobytes(), 34963)
            idx_acc = add_accessor(bv, 5125, len(indices), "SCALAR")
            gp = {"attributes": attrs, "indices": idx_acc, "mode": 4}
            if prim.get("material") is not None:
                gp["material"] = int(prim["material"])
            prims.append(gp)
        if prims:
            gltf_meshes.append({"name": mesh.get("name", "mesh"), "primitives": prims})

    gltf_materials = []
    for mat in materials:
        m = dict(mat)
        m["doubleSided"] = True
        gltf_materials.append(m)

    gltf = {
        "asset": {"version": "2.0", "generator": "red-dust runtime exporter (scripts/export_runtime_world.py)"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": "chunk"}] if gltf_meshes else [{"name": "chunk"}],
        "meshes": gltf_meshes,
        "materials": gltf_materials,
        "buffers": [{"byteLength": len(buffer)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }
    json_bytes = canonical_json(gltf).encode("utf-8")
    json_bytes += b" " * ((-len(json_bytes)) % 4)
    bin_pad = (-len(buffer)) % 4
    buffer.extend(b"\x00" * bin_pad)
    total = 12 + 8 + len(json_bytes) + 8 + len(buffer)
    out = bytearray()
    out.extend(_struct.pack("<III", 0x46546C67, 2, total))
    out.extend(_struct.pack("<I4s", len(json_bytes), b"JSON"))
    out.extend(json_bytes)
    out.extend(_struct.pack("<I4s", len(buffer), b"BIN\x00"))
    out.extend(buffer)
    return bytes(out)
