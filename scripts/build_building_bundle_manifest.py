#!/usr/bin/env python3
"""Build data/building-source-manifest.json from acquired Google tile 193.

Fails closed: every file in data/building_acquisition.json must exist with
the recorded byte size and SHA-256 (recomputed here); the score-threshold
table must contain the cell-193 row with the documented 90%-precision
threshold; tiles.geojson must list tile 193 at (within 1 MB of) the
acquired size; the preserved documentation page must carry the dual
licence statement. bundle_id is deterministic (see buildings.py); it is
not time- or run-derived. An identical existing manifest is kept
(created_at_utc preserved).

Usage: python3 scripts/build_building_bundle_manifest.py
"""
import csv
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from buildings import (SOURCE_ID, PRODUCT_NAME, PUBLISHER, PRODUCT_VERSION,  # noqa: E402
                       INFERENCE_DATE, TILE_ID, TILE_FILENAME,
                       THRESHOLDS_FILENAME, TILES_GEOJSON_FILENAME,
                       DOC_FILENAME, RAW_DIR, LICENCE_DUAL, LICENCE_ELECTED,
                       LICENCE_URL, ATTRIBUTION, compute_bundle_id)
from fetch_buildings import hash_file  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_VERSION = "1.0.0"
ARTIFACT_NAME = "red-dust-building-source-bundle"


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def check_thresholds(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = {r["s2_token"]: r for r in csv.DictReader(f)}
    row = rows.get(TILE_ID)
    if row is None:
        fail(f"{path}: no score-threshold row for S2 cell {TILE_ID}")
    return row


def check_tile_index(path, tile_size):
    with open(path, encoding="utf-8") as f:
        fc = json.load(f)
    for feat in fc.get("features", []):
        props = feat.get("properties") or {}
        if str(props.get("tile_id")) == TILE_ID:
            size_mb = float(props.get("size_mb") or 0)
            if abs(tile_size / 1e6 - size_mb) > 1.0:
                fail(f"{path}: tile {TILE_ID} size_mb {size_mb} disagrees with "
                     f"acquired size {tile_size}")
            return props
    fail(f"{path}: tile {TILE_ID} not present in publisher tile index")


def check_documentation(path):
    with open(path, encoding="utf-8", errors="ignore") as f:
        text = f.read()
    for needle in ("CC BY-4.0", "ODbL", "ZWE Zimbabwe", "confidence"):
        if needle not in text:
            fail(f"{path}: documentation evidence missing {needle!r}")


def main():
    acq_path = os.path.join(ROOT, "data/building_acquisition.json")
    if not os.path.isfile(acq_path):
        fail(f"missing {acq_path} (run scripts/fetch_buildings.py first)")
    acq = json.load(open(acq_path))
    entries, identities = [], []
    by_name = {}
    for f in acq["files"]:
        full = os.path.join(ROOT, f["path"])
        if not os.path.isfile(full):
            fail(f"acquired file missing: {f['path']}")
        size, sha, md5 = hash_file(full)
        if size != f["size_bytes"]:
            fail(f"{f['path']}: size {size} != acquisition record {f['size_bytes']}")
        if sha != f["sha256"]:
            fail(f"{f['path']}: sha256 {sha} != acquisition record {f['sha256']}")
        by_name[f["name"]] = (f, size, sha, md5)
        entry = {"source_id": SOURCE_ID, "path": f["path"], "kind": f["kind"],
                 "size_bytes": size, "sha256": sha, "required": True,
                 "url": f["url"], "retrieved_at_utc": f["retrieved_at_utc"],
                 "http_etag": (f.get("http") or {}).get("etag"),
                 "http_last_modified": (f.get("http") or {}).get("last_modified")}
        if f.get("tile"):
            entry["tile"] = f["tile"]
        if f.get("publisher_checksum"):
            pub = f["publisher_checksum"]
            if pub.get("algorithm") == "md5" and md5 != pub.get("value"):
                fail(f"{f['path']}: local md5 {md5} != publisher md5 {pub.get('value')}")
            entry["publisher_checksum"] = {"algorithm": pub.get("algorithm"),
                                            "value": pub.get("value"),
                                            "source": pub.get("source")}
        entries.append(entry)
        identities.append({"name": f["name"], "size_bytes": size, "sha256": sha})
    for required in (TILE_FILENAME, THRESHOLDS_FILENAME,
                     TILES_GEOJSON_FILENAME, DOC_FILENAME):
        if required not in by_name:
            fail(f"acquisition record missing required file {required}")
    thr_row = check_thresholds(os.path.join(ROOT, RAW_DIR, THRESHOLDS_FILENAME))
    check_tile_index(os.path.join(ROOT, RAW_DIR, TILES_GEOJSON_FILENAME),
                     by_name[TILE_FILENAME][1])
    check_documentation(os.path.join(ROOT, RAW_DIR, DOC_FILENAME))
    thresholds90 = float(thr_row["confidence_threshold_90%_precision"])
    thresholds = {
        "s2_token": TILE_ID,
        "confidence_threshold_80pct_precision": float(thr_row["confidence_threshold_80%_precision"]),
        "confidence_threshold_85pct_precision": float(thr_row["confidence_threshold_85%_precision"]),
        "confidence_threshold_90pct_precision": thresholds90,
        "building_count_80pct_precision": int(thr_row["building_count_80%_precision"]),
        "building_count_85pct_precision": int(thr_row["building_count_85%_precision"]),
        "building_count_90pct_precision": int(thr_row["building_count_90%_precision"]),
        "building_count": int(thr_row["building_count"]),
        "num_samples": int(thr_row["num_samples"]),
        "policy": ("enriched layer keeps Google footprints with confidence >= the "
                   "cell-193 90%-precision threshold from this publisher table; "
                   "excluded counts are retained in building_exclusions and the "
                   "integration report"),
    }
    bundle_id = compute_bundle_id(identities)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "bundle_id": bundle_id,
        "bundle_id_algorithm": ("sha256(canonical JSON {schema_version, product, tile, "
                                "files:[{name,size_bytes,sha256}]}) hex, first 32 chars, "
                                "prefix 'rd-buildings-' (scripts/buildings.py)"),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "artifact": {"name": ARTIFACT_NAME, "retention_days": 90,
                     "note": ("separate from red-dust-source-bundle (BGS/OSM) and "
                              "red-dust-landcover-source-bundle (ESA WorldCover); "
                              "90-day GitHub retention is not permanent archival")},
        "product": {
            "name": PRODUCT_NAME, "publisher": PUBLISHER,
            "version": PRODUCT_VERSION, "tile": TILE_ID,
            "inference_date": INFERENCE_DATE,
            "inference_note": ("version history on the publisher documentation page: "
                               "v3 inference carried out during May 2023; per-feature "
                               "imagery dates are not provided"),
            "licence_dual": LICENCE_DUAL,
            "licence_elected": LICENCE_ELECTED,
            "licence": LICENCE_ELECTED,
            "licence_url": LICENCE_URL,
            "attribution": ATTRIBUTION,
            "native_crs": "EPSG:4326",
            "geometry_format": ("CSV (gzip) per S2 level-4 cell; one row per building: "
                                "latitude, longitude, area_in_meters, confidence "
                                "[0.65,1.0], geometry (WKT POLYGON/MULTIPOLYGON), "
                                "full_plus_code"),
            "confidence_thresholds_cell_193": thresholds,
            "countries_note": ("publisher FAQ country list for V3 explicitly includes "
                               "'ZWE Zimbabwe'; AOI coverage is measured in the "
                               "integration report, not assumed from the list"),
            "tiles": [{"tile": TILE_ID,
                       "path": f"{RAW_DIR}/{TILE_FILENAME}",
                       "url": entries[0]["url"] if entries else None,
                       "size_bytes": by_name[TILE_FILENAME][1],
                       "sha256": by_name[TILE_FILENAME][2]}],
            "known_limitations": [
                "Model-derived roofprints from satellite imagery (May 2023 inference); omission and commission errors per publisher FAQ (imagery completeness, detection errors, contiguous-building delineation, small buildings, natural-material rural buildings, high-rise offset).",
                "Per-feature imagery date is not provided; a footprint may predate later construction or demolition relative to the 2026-12-30 OSM snapshot.",
                "Confidence thresholds are publisher estimates from sampled cells (cell 193: num_samples in the threshold table), not surveyed ground truth for Greater Harare.",
                "Free-text building type/address/use is not provided by this dataset."],
            "selection_rationale": ("Selected as the single accepted external source for "
                                    "Ticket 007 after measuring AOI coverage of Google V3, "
                                    "Microsoft Global ML legacy Zimbabwe and Overture "
                                    "2026-12-16.0 buildings: Google gave the most AOI "
                                    "footprints with per-footprint confidence and a "
                                    "publisher precision threshold, an explicit Zimbabwe "
                                    "listing and a dual CC BY 4.0/ODbL licence (CC BY 4.0 "
                                    "elected here). See "
                                    "docs/reports/BUILDING_FOOTPRINT_INTEGRATION_REPORT.md."),
        },
        "required_source_ids": [SOURCE_ID],
        "sources": [{
            "source_id": SOURCE_ID, "title": PRODUCT_NAME, "publisher": PUBLISHER,
            "licence": f"{LICENCE_ELECTED} (elected; publisher dual licence: {LICENCE_DUAL})",
            "licence_url": LICENCE_URL,
            "attributions": [ATTRIBUTION],
            "pinned_version": {"version": PRODUCT_VERSION, "tile": TILE_ID,
                               "inference_date": INFERENCE_DATE},
            "verification": ("HTTP HEAD sizes; locally computed SHA-256/MD5; tile "
                             "publisher MD5 from GCS JSON API object metadata "
                             "(md5Hash) when recorded in files[]."),
        }],
        "files": entries,
        "notes": [
            "Original downloaded bytes preserved unchanged; derived GeoPackage layers are not part of this bundle.",
            "Verify with: python3 scripts/verify_building_bundle.py --root . --manifest data/building-source-manifest.json",
            "Rebuild enriched layers without re-downloading: python3 scripts/build_buildings_enriched.py",
        ],
    }
    out = os.path.join(ROOT, "data/building-source-manifest.json")
    if os.path.isfile(out):
        existing = json.load(open(out))
        if existing.get("bundle_id") == bundle_id and \
                [f["sha256"] for f in existing.get("files", [])] == [e["sha256"] for e in entries]:
            print(f"building bundle unchanged: bundle_id={bundle_id} (manifest kept)")
            return
    with open(out, "w") as f:
        json.dump(manifest, f, indent=1); f.write("\n")
    print(f"bundle_id: {bundle_id}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
