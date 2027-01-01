#!/usr/bin/env python3
"""Verify the Google Open Buildings V3 building source bundle (fail closed).

Reuses scripts/verify_source_bundle.py for the generic manifest checks
(schema, required sources, safe paths, byte sizes, SHA-256, publisher
checksums when recorded) and adds building-specific requirements:
product/version/tile identity, the elected CC BY 4.0 licence with Google
attribution, the cell-193 90%-precision threshold, an independently
recomputed deterministic bundle_id, the exact expected file set under
data/raw/buildings/, and rejection of any unexpected file in that
directory.

Usage:
    python3 scripts/verify_building_bundle.py [--root DIR] [--manifest PATH]
Defaults: --root = repository root,
--manifest = <root>/data/building-source-manifest.json.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_source_bundle import verify_bundle  # noqa: E402
from buildings import (SOURCE_ID, PRODUCT_NAME, PRODUCT_VERSION, TILE_ID,  # noqa: E402
                       TILE_FILENAME, BUNDLE_FILES, RAW_DIR, ATTRIBUTION,
                       CELL193_THRESHOLDS, compute_bundle_id,
                       bundle_file_identities)


def verify_buildings(root, manifest_path):
    """Return (errors, manifest_or_None)."""
    errors, man = verify_bundle(root, manifest_path)
    if man is None:
        return errors, man
    product = man.get("product")
    if not isinstance(product, dict) or not product:
        errors.append("manifest missing 'product' block")
        return errors, man
    if product.get("name") != PRODUCT_NAME:
        errors.append(f"product name != {PRODUCT_NAME!r}: {product.get('name')!r}")
    if product.get("version") != PRODUCT_VERSION:
        errors.append(f"product version != {PRODUCT_VERSION!r}: {product.get('version')!r}")
    if str(product.get("tile")) != TILE_ID:
        errors.append(f"product tile != {TILE_ID!r}: {product.get('tile')!r}")
    if product.get("licence_elected") != "CC BY 4.0":
        errors.append(f"product licence_elected != 'CC BY 4.0': {product.get('licence_elected')!r}")
    if "CC BY 4.0" not in str(product.get("licence") or ""):
        errors.append("product licence not recorded as CC BY 4.0 (elected)")
    if "CC BY 4.0" not in str(product.get("licence_dual") or "") or "ODbL" not in str(product.get("licence_dual") or ""):
        errors.append("product licence_dual must record both CC BY 4.0 and ODbL options")
    if ATTRIBUTION not in str(product.get("attribution") or ""):
        errors.append("product attribution text missing/incorrect (Google Open Buildings V3)")
    thr = product.get("confidence_thresholds_cell_193") or {}
    if str(thr.get("s2_token")) != TILE_ID:
        errors.append("confidence threshold block s2_token != tile 193")
    expected90 = CELL193_THRESHOLDS["confidence_threshold_90pct_precision"]
    if thr.get("confidence_threshold_90pct_precision") != expected90:
        errors.append(f"cell-193 90% precision threshold != {expected90}: "
                      f"{thr.get('confidence_threshold_90pct_precision')!r}")
    tiles = product.get("tiles") or []
    if [str(t.get("tile")) for t in tiles if isinstance(t, dict)] != [TILE_ID]:
        errors.append("product tiles must list exactly tile 193")
    for src in man.get("sources") or []:
        if isinstance(src, dict) and "CC BY 4.0" not in str(src.get("licence") or ""):
            errors.append(f"source {src.get('source_id')!r} licence not recorded as CC BY 4.0 (elected)")
    if SOURCE_ID not in (man.get("required_source_ids") or []):
        errors.append(f"required_source_ids does not contain {SOURCE_ID!r}")
    # Exact expected file set, all under data/raw/buildings/.
    file_names = []
    for e in man.get("files") or []:
        if not isinstance(e, dict):
            continue
        rel = str(e.get("path") or "")
        if not rel.startswith(RAW_DIR + "/"):
            errors.append(f"bundle file {rel!r} is not under {RAW_DIR}/")
        file_names.append(os.path.basename(rel))
    if sorted(file_names) != sorted(BUNDLE_FILES):
        errors.append(f"bundle files {sorted(file_names)} != expected {sorted(BUNDLE_FILES)}")
    tile_entries = [e for e in (man.get("files") or [])
                    if isinstance(e, dict) and os.path.basename(str(e.get("path") or "")) == TILE_FILENAME]
    if not tile_entries or str(tile_entries[0].get("tile")) != TILE_ID:
        errors.append(f"tile file {TILE_FILENAME} entry must carry tile {TILE_ID!r}")
    # Deterministic bundle_id, independently recomputed from manifest content.
    try:
        recomputed = compute_bundle_id(bundle_file_identities(man))
    except Exception as e:
        errors.append(f"bundle_id recomputation failed: {e}")
    else:
        if recomputed != man.get("bundle_id"):
            errors.append(f"bundle_id mismatch (manifest {man.get('bundle_id')!r} != "
                          f"recomputed {recomputed!r})")
    # Unexpected files under data/raw/buildings/ fail closed.
    raw_dir = os.path.join(root, RAW_DIR)
    if os.path.isdir(raw_dir):
        expected = set(BUNDLE_FILES)
        for dirpath, _dirs, fnames in os.walk(raw_dir):
            for fn in fnames:
                if fn not in expected:
                    rel = os.path.relpath(os.path.join(dirpath, fn), root)
                    errors.append(f"unexpected file in building bundle directory: {rel}")
    return errors, man


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=None)
    ap.add_argument("--manifest", default=None)
    args = ap.parse_args(argv)
    root = args.root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    manifest = args.manifest or os.path.join(root, "data", "building-source-manifest.json")
    errors, man = verify_buildings(root, manifest)
    if man is not None:
        print(f"bundle_id: {man.get('bundle_id')}")
        print(f"schema_version: {man.get('schema_version')}")
        print(f"files checked: {len(man.get('files', []) or [])}")
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        print(f"building bundle verification FAILED ({len(errors)} error(s))", file=sys.stderr)
        return 1
    print("building bundle verification OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
