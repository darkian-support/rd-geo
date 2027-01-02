#!/usr/bin/env python3
"""Copy a bounded, adjacent test region of a verified runtime-world
export into the Godot project (godot/runtime_world/) for desktop
testing and Android debug APK builds.

The full-AOI export stays in artifacts/runtime_world/ (workflow
artifact). The Godot project must contain imported resources to ship
in an APK, so only the selected chunks are copied here; the copied
manifest is the full manifest filtered to those chunks with identical
export_id-relevant settings/bundles (the runtime treats absent chunks
as unloaded space; verify_runtime_export.py is run by this script
against the *full* export before copying, fail-closed).

Usage:
  python3 scripts/prepare_godot_world.py --centre-spawn central_harare --radius 2
  python3 scripts/prepare_godot_world.py --centre-chunk chunk_x-3_y-2 --radius 3
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runtime_world as rw  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--export-root", default="artifacts/runtime_world")
    ap.add_argument("--dest", default="godot/runtime_world")
    ap.add_argument("--centre-spawn", default="central_harare")
    ap.add_argument("--centre-chunk", default=None)
    ap.add_argument("--radius", type=int, default=2, help="Chebyshev chunk radius (2 -> 5x5)")
    ap.add_argument("--extra-spawn", action="append", default=[],
                    help="also copy a radius neighbourhood around this spawn (repeatable)")
    ap.add_argument("--extra-radius", type=int, default=1)
    args = ap.parse_args()
    root = os.path.abspath(args.root)
    src_root = os.path.join(root, args.export_root)
    manifest_rel = os.path.join(args.export_root, "runtime-manifest.json")
    print("verifying full export before copying ...", flush=True)
    r = subprocess.run([sys.executable, os.path.join(root, "scripts/verify_runtime_export.py"),
                        "--root", root, "--manifest", manifest_rel],
                       capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode != 0:
        print(r.stderr[-3000:], file=sys.stderr)
        raise SystemExit("full export verification failed; refusing to copy a subset")
    man = json.load(open(os.path.join(src_root, "runtime-manifest.json")))
    if args.centre_chunk:
        ccx, ccy = rw.parse_chunk_id(args.centre_chunk)
    else:
        spawn = next((s for s in man.get("spawns", []) if s["name"] == args.centre_spawn), None)
        if spawn is None:
            raise SystemExit(f"spawn {args.centre_spawn!r} not in manifest spawns "
                             f"{[s['name'] for s in man.get('spawns', [])]}")
        ccx, ccy = rw.parse_chunk_id(spawn["chunk_id"])
    centres = [(ccx, ccy, args.radius)]
    for extra in args.extra_spawn:
        esp = next((s for s in man.get("spawns", []) if s["name"] == extra), None)
        if esp is None:
            raise SystemExit(f"extra spawn {extra!r} not in manifest spawns")
        ex, ey = rw.parse_chunk_id(esp["chunk_id"])
        centres.append((ex, ey, args.extra_radius))
    wanted = {}
    for ch in man["chunks"]:
        cx, cy = ch["chunk_grid"]
        for (mx, my, rad) in centres:
            if abs(cx - mx) <= rad and abs(cy - my) <= rad:
                wanted[ch["chunk_id"]] = ch
                break
    if not wanted:
        raise SystemExit("no chunks selected")
    dest = os.path.join(root, args.dest)
    if os.path.exists(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    for cid, ch in wanted.items():
        for asset in ch["assets"].values():
            src = os.path.join(src_root, asset["path"])
            dst = os.path.join(dest, asset["path"])
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
    shutil.copy2(os.path.join(src_root, "building_containment_audit.json"),
                 os.path.join(dest, "building_containment_audit.json"))
    subset = dict(man)
    subset["chunks"] = [wanted[k] for k in sorted(wanted)]
    subset["subset_note"] = (f"Godot test-region subset copied by scripts/prepare_godot_world.py: "
                             f"chunk neighbourhoods (centre,radius)={centres} "
                             f"({len(wanted)} of {len(man['chunks'])} full-export chunks); "
                             f"schema {man.get('schema_version')} assets copied per chunk include "
                             f"all LOD tiers and collision.json when present (Ticket 009 v2); "
                             f"this subset is NOT the complete AOI export - the full AOI export "
                             f"remains authoritative in artifacts/runtime_world/. "
                             f"APKs built from this subset contain only these {len(wanted)} chunks.")
    subset["totals"] = {"chunks": len(wanted),
                        "asset_bytes_total": sum(a["size_bytes"] for ch in wanted.values() for a in ch["assets"].values()),
                        "unique_source_features_seen": man["totals"]["unique_source_features_seen"],
                        "full_export_chunks": len(man["chunks"])}
    with open(os.path.join(dest, "runtime-manifest.json"), "w") as f:
        json.dump(subset, f, indent=1, sort_keys=True); f.write("\n")
    print(f"copied {len(wanted)} chunks (radius {args.radius} around chunk_x{ccx}_y{ccy}) "
          f"to {args.dest}; subset asset bytes = {subset['totals']['asset_bytes_total']}")


if __name__ == "__main__":
    main()
