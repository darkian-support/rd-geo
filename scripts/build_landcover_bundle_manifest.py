#!/usr/bin/env python3
"""Build data/landcover-source-manifest.json from acquired ESA WorldCover tiles.

Fails closed: every file in data/landcover_acquisition.json must exist with
the recorded byte size and SHA-256 (recomputed here), and each Map tile's
embedded GDAL metadata must agree with the documented product facts
(CC BY 4.0 licence string, 2021 copyright/attribution, nodata 0, EPSG:4326,
1/12000 degree grid, legend codes). bundle_id is deterministic
(rd-landcover- + first 32 hex chars of SHA-256 over canonical JSON of the
pinned file identities); it is not time- or run-derived. If an identical
manifest already exists it is left untouched (created_at_utc preserved).

Usage: python3 scripts/build_landcover_bundle_manifest.py
"""
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from landcover import (LEGEND, LEGEND_CODES, NODATA, SOURCE_ID, PRODUCT_NAME,  # noqa: E402
                        PUBLISHER, REFERENCE_YEAR, PRODUCT_VERSION, DOI, LICENCE,
                        LICENCE_URL, ATTRIBUTION, CITATION)
from fetch_landcover import hash_file  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_VERSION = "1.0.0"
ARTIFACT_NAME = "red-dust-landcover-source-bundle"


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def check_tile_metadata(path):
    try:
        from osgeo import gdal
    except ImportError:
        fail("GDAL (osgeo) required to verify embedded tile metadata")
    gdal.UseExceptions()
    ds = gdal.Open(os.path.join(ROOT, path))
    if ds is None:
        fail(f"{path}: cannot open with GDAL")
    md = ds.GetMetadata()
    band = ds.GetRasterBand(1)
    checks = [
        ("license contains CC-BY 4.0", "CC-BY 4.0" in (md.get("license") or "")),
        ("copyright attribution", ATTRIBUTION.split(" / ")[1] in (md.get("copyright") or "")),
        ("product_version V2.0.0", md.get("product_version") == "V2.0.0"),
        ("product_crs EPSG:4326", md.get("product_crs") == "EPSG:4326"),
        ("reference year 2021", (md.get("time_start") or "").startswith("2021-01-01")),
        ("legend codes", [int(x) for x in __import__("re").findall(r"(?m)^\s*(\d+)\s+", md.get("legend") or "")]
         == LEGEND_CODES if md.get("legend") else False),
        ("nodata 0", band.GetNoDataValue() == NODATA),
        ("36000x36000", (ds.RasterXSize, ds.RasterYSize) == (36000, 36000)),
    ]
    gt = ds.GetGeoTransform()
    checks.append(("grid 1/12000 degree", abs(gt[1] - 1 / 12000) < 1e-12))
    ds = None
    for label, ok in checks:
        if not ok:
            fail(f"{path}: embedded metadata check failed: {label}")
    return md


def main():
    acq_path = os.path.join(ROOT, "data/landcover_acquisition.json")
    if not os.path.isfile(acq_path):
        fail(f"missing {acq_path} (run scripts/fetch_landcover.py first)")
    acq = json.load(open(acq_path))
    entries, tile_identities = [], []
    for f in acq["files"]:
        full = os.path.join(ROOT, f["path"])
        if not os.path.isfile(full):
            fail(f"acquired file missing: {f['path']}")
        size, sha, md5 = hash_file(full)
        if size != f["size_bytes"]:
            fail(f"{f['path']}: size {size} != acquisition record {f['size_bytes']}")
        if sha != f["sha256"]:
            fail(f"{f['path']}: sha256 {sha} != acquisition record {f['sha256']}")
        kind = "source" if f["name"].endswith("_Map.tif") else "metadata"
        entry = {"source_id": SOURCE_ID, "path": f["path"], "kind": kind,
                 "size_bytes": size, "sha256": sha, "required": True,
                 "url": f["url"], "retrieved_at_utc": f["retrieved_at_utc"],
                 "http_etag": f["http"]["etag"], "http_last_modified": f["http"]["last_modified"]}
        if f.get("tile"):
            entry["tile"] = f["tile"]
            check_tile_metadata(f["path"])
        entries.append(entry)
        tile_identities.append({"name": f["name"], "size_bytes": size, "sha256": sha})
    identity = {"schema_version": SCHEMA_VERSION, "product": PRODUCT_NAME,
                "doi": DOI, "files": tile_identities}
    bundle_id = "rd-landcover-" + hashlib.sha256(
        json.dumps(identity, sort_keys=True).encode()).hexdigest()[:32]
    tiles = [e for e in entries if e["kind"] == "source"]
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "bundle_id": bundle_id,
        "bundle_id_algorithm": ("sha256(canonical JSON {schema_version, product, doi, "
                                "files:[{name,size_bytes,sha256}]}) hex, first 32 chars, "
                                "prefix 'rd-landcover-'"),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "artifact": {"name": ARTIFACT_NAME, "retention_days": 90,
                     "note": ("separate from red-dust-source-bundle (BGS/OSM) and from "
                              "derived map products; 90-day GitHub retention is not "
                              "permanent archival storage")},
        "product": {
            "name": PRODUCT_NAME, "publisher": PUBLISHER,
            "version": PRODUCT_VERSION, "reference_year": REFERENCE_YEAR,
            "reference_period": "2021-01-01 to 2021-12-31 (tile metadata time_start/time_end)",
            "doi": DOI, "zenodo_record_url": "https://zenodo.org/records/7254221",
            "licence": LICENCE, "licence_url": LICENCE_URL,
            "attribution": ATTRIBUTION, "citation": CITATION,
            "native_crs": "EPSG:4326", "native_resolution_degrees": 1 / 12000,
            "native_resolution_note": ("~10 m at equator (PUM V2.0 section 3.4.1); "
                                       "about 9.3 m (lat) x 8.8 m (lon) at AOI latitude"),
            "data_type": "uint8 (Byte, palette COG)", "nodata": NODATA,
            "tile_grid": "3x3 degree ll_tile cells, 36000x36000 px per tile",
            "legend": LEGEND,
            "tiles": [{"tile": e["tile"], "path": e["path"], "url": e["url"],
                       "size_bytes": e["size_bytes"], "sha256": e["sha256"]} for e in tiles],
            "known_limitations": [
                "Reference year 2021: earlier than the 2025 Sentinel-2 imagery and 2026 OSM snapshot; class at a pixel may since have changed (temporal mismatch).",
                "Global 10 m classification: known confusion e.g. agriculture vs herbaceous wetland, cloud artefacts and hard orbit/block borders (PUM V2.0 section 4).",
                "Snow/ice (70) and mangroves (95) classes are not expected in inland Harare; moss/lichen (100) unlikely - absence is observed, not assumed.",
                "Product constrained to Sentinel-2-observed land in 2021; NoData (0) is explicit and measured separately from footprint coverage."],
            "selection_rationale": ("Selected over Dynamic World (canonical access needs authenticated Google "
                                    "Earth Engine; per-scene product), Copernicus CGLS land cover (no verified "
                                    "unauthenticated headless tile access in this run; nominal 100 m LC100 class) "
                                    "and Zimbabwe Geoportal (403/Cloudflare headless, UNVERIFIED): WorldCover "
                                    "2021 v200 is CC BY 4.0 (PUM V2.0 s.5.1, Zenodo 7254221, embedded tile "
                                    "metadata), native ~10 m, complete for the AOI via two publisher 3x3-degree "
                                    "tiles on unauthenticated S3. See docs/reports/LANDCOVER_REPORT.md."),
        },
        "required_source_ids": [SOURCE_ID],
        "sources": [{
            "source_id": SOURCE_ID, "title": PRODUCT_NAME, "publisher": PUBLISHER,
            "licence": LICENCE, "licence_url": LICENCE_URL,
            "attributions": [ATTRIBUTION, CITATION],
            "pinned_version": {"reference_year": REFERENCE_YEAR, "version": PRODUCT_VERSION,
                               "doi": DOI, "zenodo_record_id": 7254221,
                               "publication_date": "2022-10-28"},
            "verification": ("embedded tile metadata cross-checked (licence/copyright/legend/nodata/grid); "
                             "sizes vs HTTP Content-Length; SHA-256 computed locally. No publisher checksum "
                             "is published for individual S3 tiles (only Zenodo macrotiles); S3 ETags are "
                             "multipart and are recorded as HTTP metadata, not checksums."),
        }],
        "files": entries,
        "consumed_existing_bundles_note": ("Processing runs using this bundle must also record the BGS/OSM "
                                           "source bundle consumption (source_bundle_run_id 53010516666 for "
                                           "Ticket 003) from data/source_bundle_consumption.json."),
        "notes": [
            "Original downloaded bytes preserved unchanged; derived rasters are not part of this bundle.",
            "Verify with: python3 scripts/verify_landcover_bundle.py --root . --manifest data/landcover-source-manifest.json",
            "Process without re-downloading: python3 scripts/build_landcover.py",
        ],
    }
    out = os.path.join(ROOT, "data/landcover-source-manifest.json")
    if os.path.isfile(out):
        existing = json.load(open(out))
        if existing.get("bundle_id") == bundle_id and \
                [f["sha256"] for f in existing.get("files", [])] == [e["sha256"] for e in entries]:
            print(f"landcover bundle unchanged: bundle_id={bundle_id} (manifest kept)")
            return
    with open(out, "w") as f:
        json.dump(manifest, f, indent=1); f.write("\n")
    print(f"bundle_id: {bundle_id}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
