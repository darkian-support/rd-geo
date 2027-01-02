#!/usr/bin/env python3
"""Fail-closed verification of a Ticket 008 runtime-world export.

Usage: python3 scripts/verify_runtime_export.py --root . \
         --manifest artifacts/runtime_world/runtime-manifest.json

Checks (stdlib only): manifest schema/contract fields, deterministic
export_id recomputation from settings + pinned bundle ids + chunk
asset inventory, every chunk asset's existence/size/SHA-256, chunk
grid determinism and neighbour references, per-chunk bounds against
the grid, terrain sidecar dimensions/heights counts, and totals
recomputation. The exporter build cache (.build-cache.json) is the one
documented file allowed beside the manifest-listed assets.
"""
import argparse
import hashlib
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runtime_world as rw  # noqa: E402

REQUIRED_TOP = ["schema_version", "export_id", "contract", "settings",
                "source_bundles", "aoi", "chunks", "totals", "lod"]
REQUIRED_CHUNK_ASSETS = ["terrain", "roads", "buildings", "lineage", "chunk"]
# Ticket 009 schema 2.0.0 additional per-chunk assets (LOD + collision).
V2_CHUNK_ASSETS = ["terrain_lod1", "terrain_lod2", "roads_lod1",
                   "buildings_lod1", "buildings_lod2", "collision"]
SUPPORTED_SCHEMAS = ("1.0.0", "2.0.0")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify(root, manifest_rel):
    errors = []
    mpath = os.path.join(root, manifest_rel)
    if not os.path.exists(mpath):
        return [f"manifest missing: {manifest_rel}"], None
    try:
        man = json.load(open(mpath))
    except Exception as e:
        return [f"manifest unreadable: {e}"], None
    mdir = os.path.dirname(mpath)
    for k in REQUIRED_TOP:
        if k not in man:
            errors.append(f"manifest missing required field {k}")
    if errors:
        return errors, man
    schema = man.get("schema_version")
    if schema not in SUPPORTED_SCHEMAS:
        errors.append(f"unsupported schema_version {schema!r} (supported: {SUPPORTED_SCHEMAS})")
        return errors, man
    is_v2 = schema == "2.0.0"
    contract = man.get("contract") or {}
    if contract.get("contract_version") != rw.CONTRACT_VERSION:
        errors.append(f"contract_version {contract.get('contract_version')} != {rw.CONTRACT_VERSION}")
    if contract.get("chunk_size_m") != rw.CHUNK_SIZE_M:
        errors.append("contract chunk_size_m mismatch")
    if contract.get("terrain_step_m") != rw.TERRAIN_STEP_M:
        errors.append("contract terrain_step_m mismatch")
    settings = man.get("settings") or {}
    if settings.get("building_height_is_synthetic_placeholder") is not True:
        errors.append("settings.building_height_is_synthetic_placeholder must be true")
    lod_settings = settings.get("lod") or {}
    if is_v2:
        for k in ("terrain_strides", "buildings_lod1_simplify_tolerance_m",
                  "roads_far_classes", "distance_tiers_m",
                  "visual_radius_chunks", "collision_chunk_radius"):
            if k not in lod_settings:
                errors.append(f"v2 settings.lod missing {k}")
    bundles = man.get("source_bundles") or {}
    for key in ("source", "landcover", "buildings"):
        b = bundles.get(key) or {}
        if not b.get("bundle_id"):
            errors.append(f"source_bundles.{key}.bundle_id missing")
    chunks = man.get("chunks")
    if not isinstance(chunks, list) or not chunks:
        errors.append("manifest chunks empty/missing")
        return errors, man
    seen_ids = set()
    grid_set = set()
    inventory = []
    total_bytes = 0
    heights_by_cid = {}
    lod_heights_by_cid = {}   # cid -> {lod_name: heights}
    for ch in chunks:
        cid = ch.get("chunk_id")
        if cid in seen_ids:
            errors.append(f"duplicate chunk_id {cid}")
        seen_ids.add(cid)
        try:
            cx, cy = rw.parse_chunk_id(cid)
        except Exception:
            errors.append(f"unparseable chunk_id {cid}")
            continue
        if ch.get("chunk_grid") != [cx, cy]:
            errors.append(f"{cid}: chunk_grid {ch.get('chunk_grid')} != parsed {[cx, cy]}")
        grid_set.add((cx, cy))
        b = rw.chunk_bounds(cx, cy)
        bounds = ch.get("bounds_projected_m") or {}
        got = [bounds.get("min_east"), bounds.get("min_north"), bounds.get("max_east"), bounds.get("max_north")]
        if got != list(b):
            errors.append(f"{cid}: bounds_projected_m {got} != grid bounds {list(b)}")
        assets = ch.get("assets") or {}
        for name in REQUIRED_CHUNK_ASSETS:
            if name not in assets:
                errors.append(f"{cid}: missing asset {name}")
        if is_v2:
            for name in V2_CHUNK_ASSETS:
                if name not in assets:
                    errors.append(f"{cid}: missing v2 asset {name}")
        for name, asset in assets.items():
            rel = asset.get("path", "")
            if not rel or os.path.isabs(rel) or ".." in rel.split("/"):
                errors.append(f"{cid}/{name}: bad asset path {rel!r}")
                continue
            p = os.path.join(mdir, rel)
            if not os.path.exists(p):
                errors.append(f"{cid}/{name}: asset missing {rel}")
                continue
            if os.path.getsize(p) != asset.get("size_bytes"):
                errors.append(f"{cid}/{name}: size {os.path.getsize(p)} != manifest {asset.get('size_bytes')}")
            digest = sha256_file(p)
            if digest != asset.get("sha256"):
                errors.append(f"{cid}/{name}: sha256 mismatch (file {digest} != manifest {asset.get('sha256')})")
            total_bytes += int(asset.get("size_bytes") or 0)
        inventory.append({"chunk_id": cid,
                          "assets": {k: v.get("sha256") for k, v in sorted(assets.items())}})
        if "chunk" in assets:
            cpath = os.path.join(mdir, assets["chunk"]["path"])
            if os.path.exists(cpath):
                try:
                    side = json.load(open(cpath))
                    terr = side.get("terrain") or {}
                    heights = terr.get("heights_m") or []
                    want = rw.TERRAIN_VERTS_PER_SIDE
                    if len(heights) != want or any(len(r) != want for r in heights):
                        errors.append(f"{cid}: chunk.json heights dimensions != {want}x{want} "
                                      f"(got {len(heights)} rows)")
                    flat = [v for row in heights for v in row]
                    if flat and any(v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) for v in flat):
                        errors.append(f"{cid}: chunk.json heights contain null/nan/inf")
                    if len(heights) == want and all(len(r) == want for r in heights):
                        heights_by_cid[cid] = heights
                        if is_v2:
                            strides = (lod_settings.get("terrain_strides") or {})
                            lods_side = terr.get("lod_heights") or {}
                            per_lod = {}
                            for lod_name in ("lod1", "lod2"):
                                entry = lods_side.get(lod_name) or {}
                                stride = strides.get(lod_name)
                                got = entry.get("heights_m")
                                if stride is None or got is None:
                                    errors.append(f"{cid}: chunk.json missing lod_heights.{lod_name}")
                                    continue
                                want_sub, _ = rw.subsample_heights(heights, int(stride))
                                if got != want_sub:
                                    errors.append(f"{cid}: chunk.json lod_heights.{lod_name} "
                                                  f"!= subsample(heights, stride={stride})")
                                else:
                                    per_lod[lod_name] = got
                            if per_lod:
                                lod_heights_by_cid[cid] = per_lod
                except Exception as e:
                    errors.append(f"{cid}: chunk.json unreadable: {e}")
    # neighbours recomputed from grid
    for ch in chunks:
        cid = ch.get("chunk_id")
        try:
            cx, cy = rw.parse_chunk_id(cid)
        except Exception:
            continue
        nb = ch.get("neighbours") or {}
        for dname, (nx, ny) in rw.neighbours(cx, cy).items():
            want = rw.chunk_id(nx, ny) if (nx, ny) in grid_set else None
            if nb.get(dname) != want:
                errors.append(f"{cid}: neighbour {dname} = {nb.get(dname)!r} != expected {want!r}")
        for dname in nb:
            if dname not in rw.neighbours(cx, cy):
                errors.append(f"{cid}: unknown neighbour direction {dname}")
    # Seam continuity: adjacent chunks must share identical edge heights
    # (rows run south->north, columns west->east in chunk.json).
    for ch in chunks:
        cid = ch.get("chunk_id")
        if cid not in heights_by_cid:
            continue
        nb = ch.get("neighbours") or {}
        a = heights_by_cid[cid]
        east = nb.get("e")
        if east in heights_by_cid:
            ea = [row[-1] for row in a]; eb = [row[0] for row in heights_by_cid[east]]
            if ea != eb:
                errors.append(f"{cid}: seam mismatch with east neighbour {east} "
                              f"(max edge diff {max(abs(x-y) for x, y in zip(ea, eb))})")
        north = nb.get("n")
        if north in heights_by_cid:
            if a[-1] != heights_by_cid[north][0]:
                errors.append(f"{cid}: seam mismatch with north neighbour {north} "
                              f"(max edge diff {max(abs(x-y) for x, y in zip(a[-1], heights_by_cid[north][0]))})")
    if is_v2:
        # Terrain edge continuity at every LOD (east/north neighbours,
        # using lod_heights subsamples validated above).
        for ch in chunks:
            cid = ch.get("chunk_id")
            if cid not in lod_heights_by_cid:
                continue
            nb = ch.get("neighbours") or {}
            for lod_name in ("lod1", "lod2"):
                a = lod_heights_by_cid[cid].get(lod_name)
                if a is None:
                    continue
                east = nb.get("e")
                if east in lod_heights_by_cid and lod_name in lod_heights_by_cid[east]:
                    eb = lod_heights_by_cid[east][lod_name]
                    if [row[-1] for row in a] != [row[0] for row in eb]:
                        errors.append(f"{cid}: {lod_name} seam mismatch with east neighbour {east}")
                north = nb.get("n")
                if north in lod_heights_by_cid and lod_name in lod_heights_by_cid[north]:
                    if a[-1] != lod_heights_by_cid[north][lod_name][0]:
                        errors.append(f"{cid}: {lod_name} seam mismatch with north neighbour {north}")
        # Per-chunk LOD metadata vs GLB accessors + collision sanity.
        for ch in chunks:
            cid = ch.get("chunk_id")
            assets = ch.get("assets") or {}
            lods = ch.get("lods") or {}
            if not lods:
                errors.append(f"{cid}: missing per-chunk lods metadata")
                continue
            checks = []
            for cat, names in (("terrain", ("lod0", "lod1", "lod2")),
                               ("buildings", ("lod0", "lod1", "lod2")),
                               ("roads", ("lod0", "lod1_far"))):
                for nm, entry in ((n, (lods.get(cat) or {}).get(n)) for n in names):
                    if entry is None:
                        errors.append(f"{cid}: lods.{cat}.{nm} missing")
                        continue
                    checks.append((f"lods.{cat}.{nm}", entry))
            for label, entry in checks:
                aname = entry.get("asset")
                asset = assets.get(aname or "")
                if asset is None:
                    errors.append(f"{cid}: {label} references unknown asset {aname!r}")
                    continue
                p = os.path.join(mdir, asset.get("path", ""))
                if not os.path.exists(p):
                    continue  # already reported as missing asset
                try:
                    v, t, s = rw.glb_mesh_stats(open(p, "rb").read())
                except Exception as e:
                    errors.append(f"{cid}: {label} GLB unreadable: {e}")
                    continue
                for k2, got2 in (("vertices", v), ("triangles", t), ("surfaces", s)):
                    if entry.get(k2) != got2:
                        errors.append(f"{cid}: {label}.{k2} {entry.get(k2)} != GLB {got2}")
            b_rendered = {nm: (lods.get("buildings") or {}).get(nm, {}).get("rendered")
                          for nm in ("lod0", "lod1", "lod2")}
            if len(set(b_rendered.values())) > 1:
                errors.append(f"{cid}: building rendered counts differ across LODs {b_rendered}")
            # collision.json sanity
            centry = assets.get("collision") or {}
            cpath = os.path.join(mdir, centry.get("path", ""))
            if os.path.exists(cpath):
                try:
                    col = json.load(open(cpath))
                    boxes = col.get("boxes") or []
                    cmeta = (lods.get("collision") or {})
                    if cmeta.get("boxes") != len(boxes) or (col.get("counts") or {}).get("boxes") != len(boxes):
                        errors.append(f"{cid}: collision box count mismatch manifest={cmeta.get('boxes')} file={(col.get('counts') or {}).get('boxes')} actual={len(boxes)}")
                    for bi, b in enumerate(boxes[:5]):
                        if len(b) != 7 or not (b[0] < b[3] and b[1] < b[4] and b[2] < b[5]):
                            errors.append(f"{cid}: collision box {bi} malformed {b}")
                            break
                        if not (-1800.0 - 1e-6 <= b[2] and b[3] <= 1800.0 + 1e-6 and b[0] >= -1e-6):
                            errors.append(f"{cid}: collision box {bi} outside chunk-local bounds {b}")
                            break
                except Exception as e:
                    errors.append(f"{cid}: collision.json unreadable: {e}")
    # export_id recomputation (schema-aware: v1 ids recompute exactly)
    bundles_for_id = {k: (bundles.get(k) or {}).get("bundle_id") for k in ("source", "landcover", "buildings")}
    inventory_sorted = sorted(inventory, key=lambda e: e["chunk_id"])
    recomputed = rw.compute_export_id(settings, bundles_for_id, inventory_sorted, schema_version=schema)
    if recomputed != man.get("export_id"):
        errors.append(f"export_id mismatch: manifest {man.get('export_id')} != recomputed {recomputed}")
    totals = man.get("totals") or {}
    if totals.get("chunks") != len(chunks):
        errors.append(f"totals.chunks {totals.get('chunks')} != {len(chunks)}")
    if totals.get("asset_bytes_total") != total_bytes:
        errors.append(f"totals.asset_bytes_total {totals.get('asset_bytes_total')} != recomputed {total_bytes}")
    return errors, man


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--manifest", default="artifacts/runtime_world/runtime-manifest.json")
    args = ap.parse_args()
    errors, man = verify(os.path.abspath(args.root), args.manifest)
    if errors:
        for e in errors[:100]:
            print(f"ERROR: {e}", file=sys.stderr)
        print(f"runtime export verification FAILED ({len(errors)} errors)", file=sys.stderr)
        return 1
    print(f"runtime export verification OK: export_id={man['export_id']} "
          f"chunks={len(man['chunks'])} asset_bytes={man['totals']['asset_bytes_total']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
