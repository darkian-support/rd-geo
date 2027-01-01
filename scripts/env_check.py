#!/usr/bin/env python3
"""Record environment/tool versions and disk capacity to tool-versions.json."""
import json, os, platform, shutil, subprocess, sys
from datetime import datetime, timezone

def sh(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout.strip().splitlines()[0]
    except Exception as e:
        return f"unavailable: {e}"

def main(argv=None):
    # --stdout-only: print versions/disk without writing tool-versions.json.
    # Bundle mode must never rewrite that bundle-pinned file (MAP-013).
    argv = list(sys.argv[1:] if argv is None else argv)
    stdout_only = "--stdout-only" in argv
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    du = shutil.disk_usage(root)
    info = {
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "gdal": sh(["gdalinfo", "--version"]),
        "ogr": sh(["ogrinfo", "--version"]),
        "osmium_tool": sh(["osmium", "--version"]),
        "qgis": sh(["qgis", "--version"]),
        "sqlite": sh(["sqlite3", "--version"]),
        "memory_total_bytes": None, "disk": {"total_bytes": du.total, "free_bytes": du.free, "used_bytes": du.used},
    }
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemTotal:"): info["memory_total_bytes"] = int(line.split()[1]) * 1024
    except OSError: pass
    if stdout_only:
        print(json.dumps(info, indent=1))
        return
    out = os.path.join(root, "tool-versions.json")
    json.dump(info, open(out, "w"), indent=1)
    print(json.dumps(info, indent=1))

if __name__ == "__main__":
    main()
