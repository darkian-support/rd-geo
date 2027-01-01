#!/usr/bin/env python3
"""Ticket 005: headless integrity inspection of qgis/greater_harare.qgs.

Read-only w.r.t. the repository: loads the committed project, records
layer/layout validity, and re-exports each layout into a temp directory
(default /tmp/opencode/reexport) to compare dimensions with the committed
PNGs in qgis/exports/. Canonical exports are never overwritten.
"""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/usr/lib/python3/dist-packages")
from qgis.core import (  # noqa: E402
    QgsApplication, QgsProject, QgsPrintLayout, QgsLayoutItemMap,
    QgsLayoutItemLegend, QgsLayoutItemScaleBar, QgsLayoutItemPicture,
    QgsLayoutItemLabel, QgsLayoutExporter,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QGS = os.path.join(ROOT, "qgis/greater_harare.qgs")
OUT = os.path.join(ROOT, "data/derived/audit_qgis.json")
REEXPORT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/opencode/reexport"


def png_size(path):
    from osgeo import gdal
    ds = gdal.Open(path)
    if ds is None:
        return None
    return [ds.RasterXSize, ds.RasterYSize]


def main():
    app = QgsApplication([], False)
    app.initQgis()
    proj = QgsProject.instance()
    ok = proj.read(QGS)
    result = {"project_read_ok": bool(ok), "project_file": "qgis/greater_harare.qgs",
              "project_crs": proj.crs().authid() or proj.crs().description(),
              "project_title": proj.title()}
    layers = []
    root = proj.layerTreeRoot()
    for lyr in proj.mapLayers().values():
        src = lyr.source()
        resolved = src
        exists = None
        # vector sources look like path|layername=...; raster are plain paths
        cand = src.split("|")[0]
        if cand and not os.path.isabs(cand):
            cand = os.path.normpath(os.path.join(os.path.dirname(QGS), cand))
        if cand:
            exists = os.path.exists(cand)
        fea = None
        try:
            fea = lyr.featureCount()
        except Exception:
            fea = None
        node = root.findLayer(lyr.id())
        layers.append({
            "name": lyr.name(), "type": lyr.type(), "valid": bool(lyr.isValid()),
            "source": src, "source_file_exists_after_relative_resolve": exists,
            "crs": lyr.crs().authid() or lyr.crs().description(),
            "feature_count": fea,
            "renderer_type": lyr.renderer().type() if lyr.renderer() else None,
            "visible_in_tree": bool(node.isVisible()) if node else None,
            "is_valid_geometry_hint": None,
        })
    result["layers"] = layers
    result["n_layers"] = len(layers)
    result["n_invalid_layers"] = sum(1 for l in layers if not l["valid"])

    os.makedirs(REEXPORT, exist_ok=True)
    layouts = []
    manager = proj.layoutManager()
    for lay in manager.layouts():
        entry = {"name": lay.name(), "items": {}, "map_extents": [],
                 "reexport": None, "committed_png_size": None}
        for item in lay.items():
            tname = type(item).__name__
            entry["items"][tname] = entry["items"].get(tname, 0) + 1
            if isinstance(item, QgsLayoutItemMap):
                ext = item.extent()
                entry["map_extents"].append(
                    [round(ext.xMinimum(), 1), round(ext.yMinimum(), 1),
                     round(ext.xMaximum(), 1), round(ext.yMaximum(), 1)])
                entry["map_layer_names"] = [l.name() for l in item.layers()]
        committed = os.path.join(ROOT, "qgis/exports", lay.name() + ".png")
        if os.path.exists(committed):
            entry["committed_png_size"] = png_size(committed)
        settings = QgsLayoutExporter.ImageExportSettings()
        settings.dpi = 200
        out_png = os.path.join(REEXPORT, lay.name() + ".png")
        exp = QgsLayoutExporter(lay)
        res = exp.exportToImage(out_png, settings)
        entry["reexport"] = {"result": str(res), "size_px": png_size(out_png),
                             "path": out_png}
        layouts.append(entry)
    result["layouts"] = layouts

    with open(OUT, "w") as fh:
        json.dump(result, fh, indent=1, default=str)
    print(f"project read ok={ok} layers={result['n_layers']} "
          f"invalid={result['n_invalid_layers']} layouts={len(layouts)}")
    for l in layers:
        print(f"  {l['name']}: valid={l['valid']} exists={l['source_file_exists_after_relative_resolve']} "
              f"vis={l['visible_in_tree']} renderer={l['renderer_type']}")
    for lay in layouts:
        print(f"  layout {lay['name']}: reexport={lay['reexport']['size_px']} committed={lay['committed_png_size']}")
    app.exitQgis()


if __name__ == "__main__":
    main()
