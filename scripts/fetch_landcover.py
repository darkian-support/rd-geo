#!/usr/bin/env python3
"""Acquire ESA WorldCover 10 m 2021 v200 tiles covering the project AOI.

Publisher bucket (documented in the WorldCover PUM V2.0, section 5.3):
https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/...
Tiles are unauthenticated, resumable (curl -C -) downloads. Original bytes
are preserved unchanged under data/raw/landcover/. HTTP HEAD metadata
(byte size, Last-Modified, ETag), retrieval timestamp and locally computed
SHA-256/MD5 are recorded in data/landcover_acquisition.json, which
scripts/build_landcover_bundle_manifest.py turns into the bundle manifest.
No publisher checksum is published for the individual S3 tiles (only for
Zenodo macrotiles), so ETags/sizes are recorded without pretending they
are checksums; SHA-256 is computed locally.

Idempotent: a local file whose size already equals the HEAD byte size is
not re-downloaded. Usage: python3 scripts/fetch_landcover.py
"""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from landcover import RAW_DIR, TILES, PRODUCT_NAME, DOI  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUCKET = "https://esa-worldcover.s3.eu-central-1.amazonaws.com"
FILES = [
    *[f"v200/2021/map/ESA_WorldCover_10m_2021_v200_{t}_Map.tif" for t in TILES],
    "v200/2021/docs/WorldCover_PUM_V2.0.pdf",
    "v200/2021/esa_worldcover_grid.geojson",
]


def head(url):
    out = subprocess.run(["curl", "-sI", "--max-time", "60", url],
                         capture_output=True, text=True, timeout=90).stdout
    headers = {}
    for line in out.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.lower()] = v.strip()
    if not headers.get("content-length"):
        raise SystemExit(f"HEAD failed for {url}: {out[:300]}")
    return headers


def hash_file(path):
    sha, md5, size = hashlib.sha256(), hashlib.md5(), 0
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            size += len(b); sha.update(b); md5.update(b)
    return size, sha.hexdigest(), md5.hexdigest()


def main():
    out_dir = os.path.join(ROOT, RAW_DIR)
    os.makedirs(out_dir, exist_ok=True)
    acquired = []
    for key in FILES:
        url = f"{BUCKET}/{key}"
        name = os.path.basename(key)
        dest = os.path.join(out_dir, name)
        headers = head(url)
        expected = int(headers["content-length"])
        retrieved = datetime.now(timezone.utc).isoformat()
        action = "present-size-matches"
        if not (os.path.exists(dest) and os.path.getsize(dest) == expected):
            subprocess.run(["curl", "-L", "-C", "-", "--retry", "5", "--retry-delay", "5",
                            "-o", dest, url], check=True)
            action = "downloaded"
        size, sha, md5 = hash_file(dest)
        if size != expected:
            raise SystemExit(f"{name}: size {size} != HTTP Content-Length {expected}")
        entry = {
            "name": name, "url": url, "path": f"{RAW_DIR}/{name}",
            "tile": name.split("_v200_")[1].split("_")[0] if "_Map.tif" in name else None,
            "retrieved_at_utc": retrieved, "download_action": action,
            "http": {"content_length": expected,
                     "last_modified": headers.get("last-modified"),
                     "etag": headers.get("etag"),
                     "date": headers.get("date"),
                     "accept_ranges": headers.get("accept-ranges")},
            "size_bytes": size, "sha256": sha, "md5_local": md5,
            "publisher_checksum": None,
            "publisher_checksum_note": ("none published for individual S3 tiles; "
                                        "ETag is multipart and is NOT a checksum"),
        }
        acquired.append(entry)
        print(f"{name}: {action} size={size} sha256={sha[:16]}...")
    record = {
        "schema_version": "1.0.0",
        "product": PRODUCT_NAME, "doi": DOI,
        "acquired_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": acquired,
        "selection_note": ("Tiles selected by intersecting the publisher tile grid "
                           "(esa_worldcover_grid.geojson, ll_tile 3x3 degree cells) "
                           "with data/aoi_project_v1.geojson bounds."),
    }
    out = os.path.join(ROOT, "data/landcover_acquisition.json")
    with open(out, "w") as f:
        json.dump(record, f, indent=1); f.write("\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
