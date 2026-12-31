#!/usr/bin/env python3
"""Verify the ESA WorldCover land-cover source bundle (fail closed).

Reuses scripts/verify_source_bundle.py for the generic manifest checks
(schema, required sources, safe paths, byte sizes, SHA-256, publisher
checksums when recorded) and adds land-cover-specific requirements:
product/version/reference year, CC BY 4.0 licence and ESA attribution
explicitly recorded, nodata 0, publisher legend codes, and product tile
identifiers matching the source files in files[].

Usage:
    python3 scripts/verify_landcover_bundle.py [--root DIR] [--manifest PATH]
Defaults: --root = repository root,
--manifest = <root>/data/landcover-source-manifest.json.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_source_bundle import verify_bundle  # noqa: E402
from landcover import LEGEND_CODES, NODATA, ATTRIBUTION  # noqa: E402


def verify_landcover(root, manifest_path):
    """Return (errors, manifest_or_None)."""
    errors, man = verify_bundle(root, manifest_path)
    if man is None:
        return errors, man
    product = man.get("product") or {}
    if not isinstance(product, dict) or not product:
        errors.append("manifest missing 'product' block")
        return errors, man
    if "CC BY 4.0" not in str(product.get("licence") or ""):
        errors.append(f"product licence not recorded as CC BY 4.0: {product.get('licence')!r}")
    if ATTRIBUTION not in str(product.get("attribution") or ""):
        errors.append("product attribution text missing/incorrect (ESA WorldCover project 2021)")
    if product.get("reference_year") != 2021:
        errors.append(f"product reference_year != 2021: {product.get('reference_year')!r}")
    if product.get("version") != "v200":
        errors.append(f"product version != v200: {product.get('version')!r}")
    if product.get("nodata") != NODATA:
        errors.append(f"product nodata != {NODATA}: {product.get('nodata')!r}")
    legend = product.get("legend") or []
    codes = [c.get("code") for c in legend if isinstance(c, dict)]
    if codes != LEGEND_CODES:
        errors.append(f"product legend codes {codes} != publisher codes {LEGEND_CODES}")
    tiles = product.get("tiles") or []
    tile_ids = [t.get("tile") for t in tiles if isinstance(t, dict)]
    if not tile_ids:
        errors.append("product block lists no tiles")
    file_tiles = {e.get("tile") for e in (man.get("files") or []) if isinstance(e, dict) and e.get("tile")}
    for t in tile_ids:
        if t not in file_tiles:
            errors.append(f"product tile {t!r} has no matching source file in files[]")
    for src in man.get("sources") or []:
        if isinstance(src, dict) and "CC BY 4.0" not in str(src.get("licence") or ""):
            errors.append(f"source {src.get('source_id')!r} licence not recorded as CC BY 4.0")
    return errors, man


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=None)
    ap.add_argument("--manifest", default=None)
    args = ap.parse_args(argv)
    root = args.root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    manifest = args.manifest or os.path.join(root, "data", "landcover-source-manifest.json")
    errors, man = verify_landcover(root, manifest)
    if man is not None:
        print(f"bundle_id: {man.get('bundle_id')}")
        print(f"schema_version: {man.get('schema_version')}")
        print(f"files checked: {len(man.get('files', []) or [])}")
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        print(f"landcover bundle verification FAILED ({len(errors)} error(s))", file=sys.stderr)
        return 1
    print("landcover bundle verification OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
