#!/usr/bin/env python3
"""Inspect GeoPackage CRS metadata directly from SQLite tables (stdlib only).

Checks, per feature layer, that:
  - gpkg_geometry_columns and gpkg_contents agree on srs_id,
  - the srs_id is neither 0 nor -1 (GeoPackage "undefined" placeholders),
  - a gpkg_spatial_ref_sys row exists with a non-empty, defined definition,
  - the definition is the expected custom Transverse Mercator CRS
    (projection name, parameters, metre unit, WGS 84 datum).

A stored srs_name of "unknown"/empty is a warning (metadata quality), not
by itself a failure, when the definition is present and correct; the
descriptive label is derived from the definition parameters. Missing or
mismatched definitions are hard failures. This is the checker used by
scripts/validate.py and by tests/test_gpkg_crs.py.

CLI: python3 scripts/gpkg_crs.py <file.gpkg> [<file.gpkg> ...]
Exit 1 if any layer/file fails.
"""
import json
import re
import sqlite3
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from metric_crs import EXPECTED_TM_PARAMS, METRIC_NAME, METRIC_PROJ4  # noqa: E402

_PARAM_ALIASES = {
    "latitude_of_origin": "latitude_of_origin",
    "latitude of origin": "latitude_of_origin",
    "latitude of natural origin": "latitude_of_origin",
    "central_meridian": "central_meridian",
    "longitude of origin": "central_meridian",
    "longitude of natural origin": "central_meridian",
    "central meridian": "central_meridian",
    "scale_factor": "scale_factor",
    "scale factor": "scale_factor",
    "scale factor at natural origin": "scale_factor",
    "false_easting": "false_easting",
    "false easting": "false_easting",
    "false_northing": "false_northing",
    "false northing": "false_northing",
}
_PARAM_RE = re.compile(r'PARAMETER\[\s*"([^"]+)"\s*,\s*([-\d.+eE]+)', re.IGNORECASE)
_TOL = 1e-6


def parse_tm(wkt):
    """Return (projection_name, params) parsed from a WKT definition, tolerantly."""
    if not wkt:
        return None, {}
    m = re.search(r'PROJECTION\[\s*"([^"]+)"\s*\]', wkt, re.IGNORECASE)
    if not m:
        m = re.search(r'METHOD\[\s*"([^"]+)"', wkt, re.IGNORECASE)
    proj = m.group(1) if m else None
    params = {}
    for name, val in _PARAM_RE.findall(wkt):
        key = _PARAM_ALIASES.get(name.strip().lower())
        if key:
            try:
                params[key] = float(val)
            except ValueError:
                pass
    return proj, params


def _unit_is_metre(wkt):
    if not wkt:
        return False
    # WKT1: UNIT["metre",1,...] / UNIT["meter",1]; WKT2: LENGTHUNIT["metre",1]
    m = re.findall(r'(?:UNIT|LENGTHUNIT)\[\s*"(metre|meter)"\s*,\s*([-\d.+eE]+)', wkt, re.IGNORECASE)
    return any(abs(float(f) - 1.0) <= _TOL for _, f in m)


def _datum_is_wgs84(wkt):
    if not wkt:
        return False
    return bool(re.search(r'WGS_1984|WGS 84|World Geodetic System 1984', wkt, re.IGNORECASE))


def descriptive_label(name, params):
    if name and name.lower() not in ("unknown", "unnamed"):
        return name
    p = params or {}
    return ("{n} (lat_0={lat}, lon_0={lon}, k={k}, x_0={x}, y_0={y})".format(
        n=METRIC_NAME, lat=p.get("latitude_of_origin"), lon=p.get("central_meridian"),
        k=p.get("scale_factor"), x=p.get("false_easting"), y=p.get("false_northing")))


def inspect_gpkg(path):
    """Inspect one GeoPackage. Returns dict with layers, ok, problems, warnings."""
    result = {"path": str(path), "layers": {}, "ok": True, "problems": [], "warnings": []}
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as e:
        result["ok"] = False
        result["problems"].append(f"{path}: cannot open as SQLite: {e}")
        return result
    try:
        tables = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for req in ("gpkg_spatial_ref_sys", "gpkg_contents", "gpkg_geometry_columns"):
            if req not in tables:
                result["ok"] = False
                result["problems"].append(f"{path}: missing GeoPackage table {req}")
        if not result["ok"]:
            return result
        srsys = {r[0]: {"srs_name": r[1], "organization": r[2],
                        "organization_coordsys_id": r[3], "definition": r[4]}
                 for r in con.execute(
                     "SELECT srs_id, srs_name, organization, organization_coordsys_id, definition "
                     "FROM gpkg_spatial_ref_sys")}
        contents = {r[0]: r[1] for r in con.execute(
            "SELECT table_name, srs_id FROM gpkg_contents")}
        geomcols = list(con.execute(
            "SELECT table_name, column_name, geometry_type_name, srs_id "
            "FROM gpkg_geometry_columns"))
        if not geomcols:
            result["ok"] = False
            result["problems"].append(f"{path}: no feature layers in gpkg_geometry_columns")
            return result
        for table, col, gtype, gsrs in geomcols:
            csrs = contents.get(table)
            info = {"geometry_column": col, "geometry_type": gtype,
                    "contents_srs_id": csrs, "geometry_srs_id": gsrs,
                    "problems": [], "warnings": []}
            row = srsys.get(gsrs) if gsrs is not None else None
            if gsrs in (None, 0, -1):
                info["problems"].append("geometry_columns srs_id is undefined (0/-1/null)")
            if csrs in (None, 0, -1):
                info["problems"].append("gpkg_contents srs_id is undefined (0/-1/null)")
            if csrs != gsrs:
                info["problems"].append(
                    f"srs_id mismatch: contents={csrs} geometry_columns={gsrs}")
            if row is None:
                if gsrs not in (None, 0, -1):
                    info["problems"].append(f"no gpkg_spatial_ref_sys row for srs_id={gsrs}")
            else:
                info.update({"srs_name": row["srs_name"], "organization": row["organization"],
                             "organization_coordsys_id": row["organization_coordsys_id"]})
                definition = (row["definition"] or "").strip()
                if not definition or definition.lower() == "undefined":
                    info["problems"].append("SRS definition is empty/undefined")
                else:
                    proj, params = parse_tm(definition)
                    info["projection"] = proj
                    info["tm_params"] = params
                    info["unit_is_metre"] = _unit_is_metre(definition)
                    info["datum_is_wgs84"] = _datum_is_wgs84(definition)
                    if not proj or "transverse" not in proj.lower():
                        info["problems"].append(f"SRS is not Transverse Mercator (projection={proj!r})")
                    for k, want in EXPECTED_TM_PARAMS.items():
                        got = params.get(k)
                        if got is None:
                            info["problems"].append(f"missing TM parameter {k}")
                        elif abs(got - want) > _TOL:
                            info["problems"].append(
                                f"TM parameter {k}={got} != expected {want}")
                    if not info["unit_is_metre"]:
                        info["problems"].append("SRS unit is not metre (factor 1)")
                    if not info["datum_is_wgs84"]:
                        info["problems"].append("SRS datum is not WGS 84")
                    if not row["srs_name"] or row["srs_name"].lower() == "unknown":
                        info["warnings"].append(
                            "srs_name is 'unknown'/empty (definition present and checked)")
            info["crs_label"] = descriptive_label(info.get("srs_name"), info.get("tm_params"))
            info["ok"] = not info["problems"]
            result["layers"][table] = info
            result["problems"] += [f"{table}: {p}" for p in info["problems"]]
            result["warnings"] += [f"{table}: {w}" for w in info["warnings"]]
            if info["problems"]:
                result["ok"] = False
    except sqlite3.Error as e:
        result["ok"] = False
        result["problems"].append(f"{path}: SQLite error: {e}")
    finally:
        con.close()
    return result


def main(argv):
    if not argv:
        print("usage: gpkg_crs.py <file.gpkg> [...]", file=sys.stderr)
        return 2
    all_ok = True
    out = []
    for path in argv:
        r = inspect_gpkg(path)
        all_ok = all_ok and r["ok"]
        out.append(r)
        print(f"{path}: ok={r['ok']} layers={len(r['layers'])}")
        for name, info in r["layers"].items():
            print(f"  {name}: srs_id={info.get('geometry_srs_id')} "
                  f"name={info.get('srs_name')!r} label={info.get('crs_label')!r} ok={info['ok']}")
            for w in info["warnings"]:
                print(f"    WARN: {w}")
            for p in info["problems"]:
                print(f"    ERROR: {p}")
    print(f"expected CRS: {METRIC_NAME} {METRIC_PROJ4}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
