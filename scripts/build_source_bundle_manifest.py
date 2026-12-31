#!/usr/bin/env python3
"""Build data/source-bundle-manifest.json from the preserved raw sources.

Fails closed: every recorded size/publisher checksum in data/manifest.json
and the live Zenodo record copy (data/raw/zenodo_17425387_record.json) must
match the files on disk before a manifest is written. Computes SHA-256
(and MD5, in the same pass) for each preserved file. The bundle_id is
deterministic: sha256 over the canonical JSON of the pinned source
identities (source ids, versions, file sizes, MD5 + SHA-256), prefixed
`rd-source-` and truncated to 32 hex chars -- it is NOT derived from the
current time or from any workflow run id.

Usage: python3 scripts/build_source_bundle_manifest.py
"""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_VERSION = "1.0.0"
ARTIFACT_NAME = "red-dust-source-bundle"


def hash_file(path):
    sha, md5, size = hashlib.sha256(), hashlib.md5(), 0
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            size += len(b); sha.update(b); md5.update(b)
    return size, sha.hexdigest(), md5.hexdigest()


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def osmium_sequence(pbf_path):
    try:
        out = subprocess.run(["osmium", "fileinfo", pbf_path],
                             capture_output=True, text=True, timeout=120).stdout
        for line in out.splitlines():
            if "osmosis_replication_sequence_number=" in line:
                return int(line.rsplit("=", 1)[1].strip())
    except Exception:
        pass
    return None


def main():
    manifest = json.load(open(os.path.join(ROOT, "data/manifest.json")))
    by_id = {s["source_id"]: s for s in manifest["sources"]}
    bgs = by_id.get("bgs-zimbabwe-open-gis-data-zenodo-17425387")
    geo = by_id.get("geofabrik-zimbabwe-osm-pbf")
    if not bgs or not geo:
        fail("data/manifest.json lacks the pinned BGS/Geofabrik sources")

    rec_path = os.path.join(ROOT, "data/raw/zenodo_17425387_record.json")
    if not os.path.isfile(rec_path):
        fail(f"missing Zenodo record copy: {rec_path}")
    rec = json.load(open(rec_path))
    rec_file = [f for f in rec.get("files", []) if f.get("key") == "zimbabwe_open_gis_data.zip"]
    if len(rec_file) != 1:
        fail("Zenodo record copy does not contain exactly one zimbabwe_open_gis_data.zip file")
    rec_file = rec_file[0]
    publisher_bgs_md5 = rec_file["checksum"].split(":", 1)[1]
    if rec_file["size"] != bgs["archive_file"]["size_bytes"]:
        fail("Zenodo record size differs from data/manifest.json BGS size")
    if publisher_bgs_md5 != bgs["archive_file"]["checksum"].split(":", 1)[1]:
        fail("Zenodo record MD5 differs from data/manifest.json BGS checksum")
    publisher_pbf_md5 = geo["publisher_md5_sidecar"].split()[0]

    entries = []          # files[] entries (sources + metadata)
    pinned_sources = []   # identity block used for deterministic bundle_id

    def add_file(source_id, relpath, kind, publisher_md5, expected_size):
        full = os.path.join(ROOT, relpath)
        if not os.path.isfile(full):
            fail(f"preserved file missing: {relpath}")
        size, sha, md5 = hash_file(full)
        print(f"{relpath}: size={size} sha256={sha} md5={md5}")
        if expected_size is not None and size != expected_size:
            fail(f"{relpath}: size {size} != expected {expected_size}")
        entry = {"source_id": source_id, "path": relpath, "kind": kind,
                 "size_bytes": size, "sha256": sha, "required": True}
        if publisher_md5:
            entry["publisher_checksum"] = {"algorithm": "md5", "value": publisher_md5}
            if md5 != publisher_md5:
                fail(f"{relpath}: local MD5 {md5} != publisher MD5 {publisher_md5}")
        entries.append(entry)
        return entry

    bgs_entry = add_file(bgs["source_id"], "data/raw/zimbabwe_open_gis_data.zip", "source",
                         publisher_bgs_md5, bgs["archive_file"]["size_bytes"])
    pbf_entry = add_file(geo["source_id"], "data/raw/zimbabwe-261230.osm.pbf", "source",
                         publisher_pbf_md5, geo["size_bytes"])
    # Small metadata files shipped alongside (hashed for integrity, no publisher checksum).
    add_file(bgs["source_id"], "data/raw/zenodo_17425387_record.json", "metadata", None, None)
    add_file(bgs["source_id"], "data/bgs_file_manifest.json", "metadata", None, None)
    add_file(bgs["source_id"], "data/manifest.json", "metadata", None, None)
    add_file(bgs["source_id"], "tool-versions.json", "metadata", None, None)

    seq = osmium_sequence(os.path.join(ROOT, "data/raw/zimbabwe-261230.osm.pbf"))
    pinned_sources = [
        {"source_id": bgs["source_id"],
         "pinned_version": {"zenodo_record_id": 17425387, "doi": rec.get("doi"),
                            "record_version_index": bgs["record_version_index"],
                            "is_last_version": bgs["is_last_version"],
                            "publication_date": bgs["publication_date"]},
         "files": [{"name": "zimbabwe_open_gis_data.zip", "size_bytes": bgs_entry["size_bytes"],
                    "md5": publisher_bgs_md5, "sha256": bgs_entry["sha256"]}]},
        {"source_id": geo["source_id"],
         "pinned_version": {"dated_snapshot": geo["dated_snapshot"],
                            "replication_timestamp": geo["replication_timestamp"],
                            "replication_sequence_number": seq,
                            "http_last_modified": geo["http_last_modified"]},
         "files": [{"name": "zimbabwe-261230.osm.pbf", "size_bytes": pbf_entry["size_bytes"],
                    "md5": publisher_pbf_md5, "sha256": pbf_entry["sha256"]}]},
    ]
    identity = {"schema_version": SCHEMA_VERSION, "sources": pinned_sources}
    bundle_id = "rd-source-" + hashlib.sha256(
        json.dumps(identity, sort_keys=True).encode()).hexdigest()[:32]

    bundle = {
        "schema_version": SCHEMA_VERSION,
        "bundle_id": bundle_id,
        "bundle_id_algorithm": ("sha256(canonical JSON {schema_version, sources:[{source_id, "
                                "pinned_version, files:[{name,size_bytes,md5,sha256}]}]}) "
                                "hex, first 32 chars, prefix 'rd-source-'"),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "acquisition_workflow": {
            "file": ".github/workflows/source-acquisition.yml",
            "artifact_name": ARTIFACT_NAME,
            "retention_days": 90,
            "identity_note": ("run-independent: the artifact name and this manifest identify "
                              "the bundle; downstream runs record the consuming run id "
                              "separately in data/source_bundle_consumption.json"),
        },
        "required_source_ids": [bgs["source_id"], geo["source_id"]],
        "sources": [
            {"source_id": bgs["source_id"], "title": bgs["title"], "publisher": bgs["publisher"],
             "licence": bgs["licence_record"],
             "component_terms": bgs["component_terms"],
             "attributions": [
                 "British Geological Survey / Zimbabwe Geological Survey, Zimbabwe Open GIS Data, Zenodo record 17425387 (CC BY 4.0 record licence)",
                 "Sentinel-2 components: Contains modified Copernicus Sentinel data 2025",
                 "SRTM component: NASA SRTMGL1.003, public domain (cite SRTMGL1.003)",
                 "OSM-derived components in the archive: Contains OpenStreetMap data, openstreetmap.org/copyright (ODbL)"],
             "pinned_version": pinned_sources[0]["pinned_version"],
             "retrieval_url": rec_file["links"]["self"],
             "record_url": bgs["record_url"],
             "publisher_checksum": {"algorithm": "md5", "value": publisher_bgs_md5},
             "verification": "size and publisher MD5 recomputed from preserved file; SHA-256 recorded in files[]"},
            {"source_id": geo["source_id"], "title": geo["title"], "publisher": geo["publisher"],
             "licence": geo["licence"],
             "component_terms": "ODbL 1.0; Geofabrik extracts exclude OSM user IDs/changeset IDs.",
             "attributions": ["© OpenStreetMap contributors, see openstreetmap.org/copyright"],
             "pinned_version": pinned_sources[1]["pinned_version"],
             "retrieval_url": geo["dated_snapshot_url"],
             "publisher_checksum": {"algorithm": "md5", "value": publisher_pbf_md5,
                                    "sidecar_url": geo["dated_snapshot_url"] + ".md5",
                                    "sidecar_recorded_in_manifest": geo["publisher_md5_sidecar"]},
             "verification": "size and publisher MD5 (dated sidecar) recomputed from preserved file; SHA-256 recorded in files[]"},
        ],
        "files": entries,
        "notes": [
            "Original source files are preserved byte-for-byte; no derived GeoPackages, extracted rasters or caches are part of this bundle.",
            "GitHub artifact retention is 90 days and is not permanent archival storage; re-run the source-acquisition workflow before expiry if a fresh bundle is needed.",
            "Verify with: python3 scripts/verify_source_bundle.py --root . --manifest data/source-bundle-manifest.json",
        ],
    }
    out = os.path.join(ROOT, "data/source-bundle-manifest.json")
    with open(out, "w") as f:
        json.dump(bundle, f, indent=1)
        f.write("\n")
    print(f"bundle_id: {bundle_id}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
