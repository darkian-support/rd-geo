#!/usr/bin/env python3
"""Deterministic asset-level benchmark for a runtime-world export.

Parses the manifest and per-chunk GLBs (stdlib only) and reports, per
asset/LOD: bytes, vertex count, triangle count and surface (primitive)
count derived directly from GLB accessors. These are exact asset
statistics, NOT GPU draw-call or frame-time measurements; the report
must not label them as such. Used identically for the Ticket 008 (v1)
baseline and the Ticket 009 (v2 LOD) export so numbers are comparable.

Usage:
  python3 scripts/benchmark_runtime_assets.py \
      --manifest artifacts/runtime_world/runtime-manifest.json \
      --out artifacts/benchmarks/<label>.json
"""
import argparse
import json
import os
import statistics
import struct
import sys


def glb_mesh_stats(path):
    """(vertices, triangles, surfaces) from GLB JSON/accessors."""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError(f"not a GLB: {path}")
    clen, ctype = struct.unpack_from("<I4s", data, 12)
    if ctype != b"JSON":
        raise ValueError(f"first GLB chunk is not JSON: {path}")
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


def analyse(manifest_path, root):
    man = json.load(open(manifest_path))
    mdir = os.path.dirname(os.path.abspath(manifest_path))
    per_asset = {}
    per_chunk_bytes = []
    for ch in man["chunks"]:
        chunk_bytes = 0
        for name, asset in (ch.get("assets") or {}).items():
            rel = asset["path"]
            p = os.path.join(mdir, rel)
            size = os.path.getsize(p)
            chunk_bytes += size
            rec = per_asset.setdefault(name, {
                "files": 0, "bytes": 0, "vertices": 0, "triangles": 0,
                "surfaces": 0})
            rec["files"] += 1
            rec["bytes"] += size
            if rel.endswith(".glb"):
                v, t, s = glb_mesh_stats(p)
                rec["vertices"] += v
                rec["triangles"] += t
                rec["surfaces"] += s
        per_chunk_bytes.append(chunk_bytes)
    result = {
        "export_id": man.get("export_id"),
        "schema_version": man.get("schema_version"),
        "chunks": len(man["chunks"]),
        "total_asset_bytes": sum(per_chunk_bytes),
        "per_chunk_bytes": {
            "min": min(per_chunk_bytes) if per_chunk_bytes else 0,
            "max": max(per_chunk_bytes) if per_chunk_bytes else 0,
            "mean": round(statistics.mean(per_chunk_bytes), 1) if per_chunk_bytes else 0,
            "median": statistics.median(per_chunk_bytes) if per_chunk_bytes else 0,
        },
        "assets": dict(sorted(per_asset.items())),
        "method": ("vertices/triangles/surfaces parsed from GLB accessors "
                   "(exact asset counts, not GPU counters)"),
    }
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--manifest", default="artifacts/runtime_world/runtime-manifest.json")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    mpath = os.path.join(os.path.abspath(args.root), args.manifest)
    result = analyse(mpath, args.root)
    text = json.dumps(result, indent=1, sort_keys=True)
    if args.out:
        out = os.path.join(os.path.abspath(args.root), args.out)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w") as f:
            f.write(text + "\n")
        print(f"wrote {args.out}: chunks={result['chunks']} "
              f"bytes={result['total_asset_bytes']}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
