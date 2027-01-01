#!/usr/bin/env python3
"""Acquire Google Open Buildings V3 tile 193 covering the project AOI.

Publisher documentation (https://sites.research.google/gr/open-buildings/):
polygon data are spatially sharded CSVs, one per S2 level-4 cell, in
gs://open-buildings-data/v3/polygons_s2_level_4_gzip/; the tile index
(tiles.geojson, linked as "Tile geometry and URLs") gives each tile's URL
and size. Exactly one tile (193) intersects the project AOI, so only that
~1.0 GB publisher file is acquired - no worldwide download. The tile,
score-threshold table, tile index and documentation page are preserved
unchanged under data/raw/buildings/. HTTP HEAD metadata, retrieval
timestamps, locally computed SHA-256/MD5 and (for GCS objects) the
publisher MD5 from the GCS JSON API object metadata are recorded in
data/building_acquisition.json, which
scripts/build_building_bundle_manifest.py turns into the bundle manifest.

Integrity-checked and resumable (curl -C -): with a tracked bundle
manifest present, a pre-existing file is accepted only at the HEAD size
with the pinned SHA-256; a same-size corrupt file is deleted and
re-downloaded, and changed publisher bytes fail closed. Disk space is
checked against the summed HEAD sizes before downloading.
Usage: python3 scripts/fetch_buildings.py
"""
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from buildings import (RAW_DIR, TILE_URL, TILE_FILENAME, THRESHOLDS_URL,  # noqa: E402
                       THRESHOLDS_FILENAME, TILES_GEOJSON_URL,
                       TILES_GEOJSON_FILENAME, DOC_URL, DOC_FILENAME,
                       TILE_ID)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = [
    {"url": TILE_URL, "name": TILE_FILENAME, "kind": "source", "tile": TILE_ID},
    {"url": THRESHOLDS_URL, "name": THRESHOLDS_FILENAME, "kind": "metadata", "tile": None},
    {"url": TILES_GEOJSON_URL, "name": TILES_GEOJSON_FILENAME, "kind": "metadata", "tile": None},
    {"url": DOC_URL, "name": DOC_FILENAME, "kind": "documentation", "tile": None},
]
GCS_PREFIX = "https://storage.googleapis.com/open-buildings-data/"


def head(url):
    """HTTP HEAD following redirects; returns headers of the final response."""
    out = subprocess.run(["curl", "-sIL", "--max-time", "60", url],
                         capture_output=True, text=True, timeout=90).stdout
    blocks = [b for b in out.split("\r\n\r\n") if b.strip()]
    headers = {}
    if blocks:
        for line in blocks[-1].splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.lower()] = v.strip()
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


def load_pinned_hashes():
    path = os.path.join(ROOT, "data/building-source-manifest.json")
    if not os.path.isfile(path):
        return {}
    try:
        with open(path) as f:
            man = json.load(f)
    except (OSError, ValueError) as e:
        raise SystemExit(f"pinned manifest {path} does not parse: {e}")
    pinned = {}
    for entry in man.get("files", []) or []:
        if isinstance(entry, dict) and entry.get("path") and entry.get("sha256"):
            pinned[os.path.basename(entry["path"])] = entry["sha256"]
    return pinned


def existing_file_verified(dest, expected_size, pinned_sha256):
    """True only if dest exists with HEAD size and, when a pin is known,
    a matching SHA-256. A same-size file with wrong bytes returns False.
    expected_size None (no HEAD Content-Length) requires a pin match."""
    if not os.path.isfile(dest):
        return False
    if expected_size is not None and os.path.getsize(dest) != expected_size:
        return False
    if not pinned_sha256:
        return expected_size is not None
    _, sha, _ = hash_file(dest)
    return sha == pinned_sha256


def gcs_publisher_checksum(url):
    """Publisher MD5 for a GCS object from the JSON API object metadata
    (md5Hash is base64-encoded MD5). Returns dict or None."""
    if not url.startswith(GCS_PREFIX):
        return None
    obj = urllib.parse.quote(url[len(GCS_PREFIX):], safe="")
    api = f"https://storage.googleapis.com/storage/v1/b/open-buildings-data/o/{obj}"
    try:
        with urllib.request.urlopen(api, timeout=60) as r:
            meta = json.load(r)
    except Exception as e:
        print(f"WARNING: GCS metadata lookup failed for {url}: {e}")
        return None
    md5_b64 = meta.get("md5Hash")
    if not md5_b64:
        return None
    return {"algorithm": "md5",
            "value": base64.b64decode(md5_b64).hex(),
            "source": "GCS JSON API object metadata md5Hash (base64) decoded to hex",
            "gcs_size_bytes": meta.get("size"),
            "gcs_updated": meta.get("updated")}


def main():
    out_dir = os.path.join(ROOT, RAW_DIR)
    os.makedirs(out_dir, exist_ok=True)
    pinned = load_pinned_hashes()
    plan = []
    total_expected = 0
    for spec in FILES:
        headers = head(spec["url"])
        cl = headers.get("content-length")
        expected = int(cl) if cl and cl.isdigit() else None
        plan.append((spec, headers, expected))
        if expected:
            total_expected += expected
    free = shutil.disk_usage(ROOT).free
    if total_expected and free < total_expected + 2 * 1024 ** 3:
        raise SystemExit(
            f"insufficient disk: need ~{total_expected} B downloads + 2 GiB margin, "
            f"only {free} B free")
    print(f"disk free {free} B; expected downloads total {total_expected} B")
    acquired = []
    for spec, headers, expected in plan:
        url, name = spec["url"], spec["name"]
        dest = os.path.join(out_dir, name)
        retrieved = datetime.now(timezone.utc).isoformat()
        pinned_sha = pinned.get(name)
        if existing_file_verified(dest, expected, pinned_sha):
            action = "present-verified" if pinned_sha else "present-size-matches"
        else:
            corrupt = bool(pinned_sha and os.path.isfile(dest)
                           and expected is not None
                           and os.path.getsize(dest) == expected)
            if corrupt:
                os.remove(dest)  # curl -C - would treat full-size corrupt file as done
            subprocess.run(["curl", "-L", "-C", "-", "--retry", "5", "--retry-delay", "5",
                            "-o", dest, url], check=True)
            action = "redownloaded-corrupt" if corrupt else "downloaded"
        size, sha, md5 = hash_file(dest)
        if expected is not None and size != expected:
            raise SystemExit(f"{name}: size {size} != HTTP Content-Length {expected}")
        if pinned_sha and sha != pinned_sha:
            raise SystemExit(f"{name}: sha256 {sha} != pinned {pinned_sha} "
                             "(from data/building-source-manifest.json); refusing to "
                             "silently re-pin changed publisher bytes")
        pub = gcs_publisher_checksum(url)
        if pub and pub["algorithm"] == "md5" and md5 != pub["value"]:
            raise SystemExit(f"{name}: local md5 {md5} != publisher md5 {pub['value']}")
        entry = {
            "name": name, "url": url, "path": f"{RAW_DIR}/{name}",
            "kind": spec["kind"], "tile": spec["tile"],
            "retrieved_at_utc": retrieved, "download_action": action,
            "http": {"content_length": expected,
                     "last_modified": headers.get("last-modified"),
                     "etag": headers.get("etag")},
            "size_bytes": size, "sha256": sha, "md5_local": md5,
            "pinned_sha256": pinned_sha, "pinned_sha256_verified": bool(pinned_sha),
            "publisher_checksum": pub,
        }
        acquired.append(entry)
        print(f"{name}: {action} size={size} sha256={sha[:16]}...")
    record = {
        "schema_version": "1.0.0",
        "product": "Google Open Buildings V3",
        "tile": TILE_ID,
        "acquired_at_utc": datetime.now(timezone.utc).isoformat(),
        "files": acquired,
        "selection_note": ("Tile 193 selected by intersecting the publisher tile "
                           "index (tiles.geojson) with data/aoi_project_v1.geojson "
                           "bounds; exactly one S2 level-4 tile intersects the AOI."),
    }
    out = os.path.join(ROOT, "data/building_acquisition.json")
    with open(out, "w") as f:
        json.dump(record, f, indent=1); f.write("\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
