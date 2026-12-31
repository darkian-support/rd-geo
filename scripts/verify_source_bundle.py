#!/usr/bin/env python3
"""Verify a preserved Red Dust source bundle against its manifest (stdlib only).

Usage:
    python3 scripts/verify_source_bundle.py [--root DIR] [--manifest PATH]

Defaults: --root = repository root (parent of this script's directory),
--manifest = <root>/data/source-bundle-manifest.json.

Checks (fail closed, exit 1 on any error):
  - manifest exists, parses, and uses a supported schema_version (major 1);
  - bundle_id, sources and files are present; every required source id is
    listed in `sources` and every `required: true` file is listed;
  - each file entry has a safe repository-relative path, byte size and
    SHA-256; the file exists under --root with exactly that size and hash;
  - when a publisher checksum is recorded (algorithm/value), it is checked
    too (md5 computed in the same streaming pass as sha256).

Runnable locally and in CI (processing workflows run this before the agent
starts). See docs/SOURCE_BUNDLE.md.
"""
import argparse
import hashlib
import json
import os
import re
import sys

SUPPORTED_SCHEMA_MAJORS = {1}
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _hash_file(path):
    sha = hashlib.sha256()
    md5 = hashlib.md5()
    size = 0
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            size += len(b)
            sha.update(b)
            md5.update(b)
    return size, sha.hexdigest(), md5.hexdigest()


def verify_bundle(root, manifest_path):
    """Return (errors, manifest_or_None). Errors is a list of strings."""
    errors = []
    root = os.path.abspath(root)
    if not os.path.isfile(manifest_path):
        return [f"manifest not found: {manifest_path}"], None
    try:
        with open(manifest_path, encoding="utf-8") as f:
            man = json.load(f)
    except (OSError, ValueError) as e:
        return [f"manifest does not parse as JSON: {e}"], None

    schema = str(man.get("schema_version", ""))
    m = re.match(r"^(\d+)", schema)
    if not m or int(m.group(1)) not in SUPPORTED_SCHEMA_MAJORS:
        errors.append(f"unsupported manifest schema_version: {schema!r} "
                      f"(supported majors: {sorted(SUPPORTED_SCHEMA_MAJORS)})")
    if not man.get("bundle_id"):
        errors.append("manifest missing bundle_id")
    sources = man.get("sources")
    if not isinstance(sources, list) or not sources:
        errors.append("manifest missing non-empty 'sources' list")
        sources = []
    source_ids = {s.get("source_id") for s in sources if isinstance(s, dict)}
    for sid in man.get("required_source_ids", []) or []:
        if sid not in source_ids:
            errors.append(f"required source_id {sid!r} not present in sources[]")
    files = man.get("files")
    if not isinstance(files, list) or not files:
        errors.append("manifest missing non-empty 'files' list")
        return errors, man

    seen = set()
    for entry in files:
        if not isinstance(entry, dict):
            errors.append(f"files[] entry is not an object: {entry!r}")
            continue
        rel = entry.get("path", "")
        label = rel or "<no path>"
        if not rel or os.path.isabs(rel) or ".." in rel.split("/"):
            errors.append(f"{label}: unsafe or missing path {rel!r}")
            continue
        if rel in seen:
            errors.append(f"{label}: duplicate files[] path")
        seen.add(rel)
        size = entry.get("size_bytes")
        sha = entry.get("sha256", "")
        if not isinstance(size, int) or size <= 0:
            errors.append(f"{label}: size_bytes missing/invalid: {size!r}")
        if not _SHA256_RE.match(str(sha or "")):
            errors.append(f"{label}: sha256 missing/malformed: {sha!r}")
        required = entry.get("required", True)
        full = os.path.join(root, rel)
        if not os.path.isfile(full):
            if required:
                errors.append(f"{label}: required file missing")
            else:
                errors.append(f"{label}: optional file listed in manifest is missing")
            continue
        if errors and (not isinstance(size, int) or not _SHA256_RE.match(str(sha or ""))):
            continue
        actual_size, actual_sha, actual_md5 = _hash_file(full)
        if isinstance(size, int) and actual_size != size:
            errors.append(f"{label}: size mismatch (actual {actual_size} != manifest {size})")
        if _SHA256_RE.match(str(sha or "")) and actual_sha != sha:
            errors.append(f"{label}: sha256 mismatch (actual {actual_sha} != manifest {sha})")
        pub = entry.get("publisher_checksum") or {}
        algo = str(pub.get("algorithm", "")).lower()
        val = str(pub.get("value", "")).lower()
        if algo == "md5" and val:
            if actual_md5 != val:
                errors.append(f"{label}: publisher md5 mismatch (actual {actual_md5} != {val})")
        elif algo not in ("", "sha256"):
            errors.append(f"{label}: unsupported publisher checksum algorithm {algo!r}")
    return errors, man


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=None,
                    help="bundle root (default: repository root)")
    ap.add_argument("--manifest", default=None,
                    help="manifest path (default: <root>/data/source-bundle-manifest.json)")
    args = ap.parse_args(argv)
    root = args.root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    manifest = args.manifest or os.path.join(root, "data", "source-bundle-manifest.json")
    errors, man = verify_bundle(root, manifest)
    if man is not None:
        print(f"bundle_id: {man.get('bundle_id')}")
        print(f"schema_version: {man.get('schema_version')}")
        print(f"files checked: {len(man.get('files', []) or [])}")
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        print(f"source bundle verification FAILED ({len(errors)} error(s))", file=sys.stderr)
        return 1
    print("source bundle verification OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
