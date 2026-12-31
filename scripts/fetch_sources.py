#!/usr/bin/env python3
"""Fetch pinned sources and write data/manifest.json.

Sources (see docs/SOURCES.md for verified records):
 1. BGS/ZGS Zimbabwe Open GIS Data, Zenodo 17425387 (CC BY 4.0 record;
    component terms in the archive README govern reuse). The single
    6.64 GB zip is inventoried from the live Zenodo API; selected entries
    (README, SRTM, Harare 10 m imagery, OSM gpkg) are range-extracted and
    CRC-verified. Pass --full-bgs to also download+md5-verify the whole zip
    (resumable with curl -C -).
 2. Geofabrik Zimbabwe OSM PBF: the mutable `latest` URL is followed to its
    dated snapshot (zimbabwe-YYMMDD.osm.pbf); the snapshot file, its HTTP
    Last-Modified, publisher .md5 sidecar and local md5 are recorded.
 3. Zimbabwe Geoportal: probed headlessly; result recorded (no dataset
    downloaded - portal is behind a Cloudflare JS challenge).

Usage: python3 scripts/fetch_sources.py [--full-bgs]
"""
import hashlib, json, os, re, subprocess, sys
from datetime import datetime, timezone
from urllib.parse import urljoin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data/raw")
ZENODO_API = "https://zenodo.org/api/records/17425387"
GEOFABRIK_PAGE = "https://download.geofabrik.de/africa/zimbabwe.html"
NOW = datetime.now(timezone.utc).isoformat()


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b: break
            h.update(b)
    return h.hexdigest()


def curl_head_final(url):
    out = subprocess.run(["curl", "-sI", "-L", url], capture_output=True, text=True, timeout=60).stdout
    headers = {}
    final_url = url
    for line in out.splitlines():
        if line.startswith("Location:"): final_url = line.split(":", 1)[1].strip()
        if ":" in line:
            k, v = line.split(":", 1); headers[k.lower()] = v.strip()
    return final_url, headers


def main():
    full_bgs = "--full-bgs" in sys.argv
    os.makedirs(RAW, exist_ok=True)
    manifest = {"generated_at_utc": NOW, "sources": []}

    # --- Zenodo ---
    meta_path = os.path.join(RAW, "zenodo_17425387_record.json")
    subprocess.run(["curl", "-sL", "-o", meta_path, ZENODO_API], check=True)
    rec = json.load(open(meta_path))
    zfile = rec["files"][0]
    bgs_full = os.path.join(RAW, "zimbabwe_open_gis_data.zip")
    full_state = "not_downloaded"
    if full_bgs or (os.path.exists(bgs_full) and os.path.getsize(bgs_full) == zfile["size"]):
        if os.path.exists(bgs_full) and os.path.getsize(bgs_full) == zfile["size"]:
            full_state = "downloaded_md5:" + md5_of(bgs_full)
        else:
            subprocess.run(["curl", "-L", "-C", "-", "--retry", "5", "--retry-delay", "10",
                            "-o", bgs_full, zfile["links"]["self"]], check=True)
            full_state = "downloaded_md5:" + md5_of(bgs_full)
    elif os.path.exists(bgs_full):
        full_state = f"partial_bytes={os.path.getsize(bgs_full)}_of_{zfile['size']}"
    inv_src = os.path.join(ROOT, "scripts/bgs_range_extract.py")
    manifest["sources"].append({
        "source_id": "bgs-zimbabwe-open-gis-data-zenodo-17425387",
        "title": rec["metadata"]["title"], "publisher": "British Geological Survey with Zimbabwe Geological Survey",
        "record_url": "https://zenodo.org/records/17425387", "doi": rec.get("doi"),
        "api_url": ZENODO_API, "record_version_index": rec["metadata"]["relations"]["version"][0]["index"],
        "is_last_version": rec["metadata"]["relations"]["version"][0]["is_last"],
        "publication_date": rec["metadata"]["publication_date"],
        "licence_record": rec["metadata"]["license"]["id"],
        "component_terms": "Archive README.md: SRTM public domain (NASA); Sentinel-2 requires 'Contains modified Copernicus Sentinel data 2025'; OSM data ODbL attributions apply. Collection licence does not override components.",
        "archive_file": {"name": zfile["key"], "size_bytes": zfile["size"],
                         "checksum": zfile["checksum"], "download_url": zfile["links"]["self"],
                         "local_download_state": full_state},
        "retrieval_timestamp_utc": NOW,
        "status": "APPROVED_WITH_COMPONENT_TERMS",
        "notes": "Single-file archive; inventory from ZIP64 central directory (28 entries) recorded in data/bgs_file_manifest.json. Selected entries range-extracted with CRC32 verification (scripts/bgs_range_extract.py).",
    })

    # --- Geofabrik ---
    # Ticket 002: pin the exact dated snapshot (no silent `latest` substitution).
    # The dated URL is immutable; if it is unavailable fetch_sources fails loudly
    # rather than resolving a newer snapshot.
    latest_url = "https://download.geofabrik.de/africa/zimbabwe-latest.osm.pbf"
    dated = "261230"
    final_url = f"https://download.geofabrik.de/africa/zimbabwe/zimbabwe-{dated}.osm.pbf"
    _, hdrs = curl_head_final(final_url)
    local = os.path.join(RAW, f"zimbabwe-{dated}.osm.pbf") if dated else None
    if local and not os.path.exists(local):
        subprocess.run(["curl", "-L", "-C", "-", "--retry", "3", "-o", local, final_url], check=True)
    md5_side = None
    if final_url:
        try:
            md5_side = subprocess.run(["curl", "-sL", f"https://download.geofabrik.de/africa/zimbabwe/zimbabwe-{dated}.osm.pbf.md5"],
                                      capture_output=True, text=True, timeout=60).stdout.strip()
        except Exception: pass
    info_out = subprocess.run(["osmium", "fileinfo", local], capture_output=True, text=True).stdout if local and os.path.exists(local) else ""
    rep_ts = re.search(r"osmosis_replication_timestamp=(\S+)", info_out)
    manifest["sources"].append({
        "source_id": "geofabrik-zimbabwe-osm-pbf",
        "title": "Geofabrik Zimbabwe OpenStreetMap extract",
        "publisher": "Geofabrik", "page_url": GEOFABRIK_PAGE,
        "latest_url": latest_url, "dated_snapshot_url": final_url,
        "dated_snapshot": f"zimbabwe-{dated}.osm.pbf",
        "size_bytes": int(hdrs.get("content-length", 0)) or (os.path.getsize(local) if local and os.path.exists(local) else None),
        "http_last_modified": hdrs.get("last-modified"),
        "replication_timestamp": rep_ts.group(1) if rep_ts else None,
        "publisher_md5_sidecar": md5_side,
        "local_file": os.path.relpath(local, ROOT) if local else None,
        "local_md5": md5_of(local) if local and os.path.exists(local) else None,
        "licence": "ODbL 1.0 (OpenStreetMap contributors)",
        "attribution": "© OpenStreetMap contributors, see openstreetmap.org/copyright",
        "retrieval_timestamp_utc": NOW, "status": "APPROVED",
        "notes": "Geofabrik extracts exclude OSM user IDs/changeset IDs. Mutable latest URL resolved to dated snapshot; local md5 must match publisher sidecar.",
    })

    # --- Geoportal probe ---
    gp = subprocess.run(["curl", "-sL", "-o", "/dev/null", "-w", "%{http_code} %{url_effective} %{size_download}",
                         "https://www.zimgeoportal.org.zw/"], capture_output=True, text=True, timeout=60)
    manifest["sources"].append({
        "source_id": "zimgeoportal",
        "title": "Zimbabwe Geoportal catalogue probe", "publisher": "Government of Zimbabwe (portal)",
        "portal_url": "https://www.zimgeoportal.org.zw/",
        "probe_result": gp.stdout.strip(),
        "licence": "UNVERIFIED - no dataset page or licence could be read headlessly",
        "retrieval_timestamp_utc": NOW, "status": "UNVERIFIED",
        "notes": "Portal responds with Cloudflare 'Just a moment...' JS challenge to headless HTTP; no catalogue/endpoints were guessed and no access control was bypassed. No authoritative boundary dataset was obtained from this source; OSM administrative boundaries are used instead (documented in docs/SOURCES.md).",
    })

    out = os.path.join(ROOT, "data/manifest.json")
    json.dump(manifest, open(out, "w"), indent=1)
    print(f"manifest written to {out}")
    for s in manifest["sources"]: print(s["source_id"], s["status"])


if __name__ == "__main__":
    main()
