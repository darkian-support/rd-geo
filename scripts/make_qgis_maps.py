#!/usr/bin/env python3
"""Create the canonical QGIS project + map exports (Ticket 006 cartography).

Definitions (road styles incl. *_link with casings, hierarchical settlement
labels, legend-outside-frame page geometry, the 10 canonical layouts) live in
scripts/cartography.py; this script renders them with PyQGIS headless.

Findings fixed here (see docs/reports/MAP_AUDIT_FINDINGS.json):
  MAP-001 legend covers Goromonzi/Arcturus -> legend in a reserved side
          panel outside the map frame on every layout (cartography geometry).
  MAP-002 coverage layout showed nothing -> layout 04 draws the explicit
          footprint layer from scripts/build_coverage_footprints.py.
  MAP-003 *_link/steps invisible -> renderer categories for every highway
          class present in the pinned data, links styled as thinner versions
          of their parent class; phantom motorway categories are not listed.
  MAP-004 minor roads wash out -> dark casing under every paved class.
  MAP-005 labels -> hierarchical, haloed settlement labels persisted in the
          saved project; grouped settlement point symbols.
  MAP-006 eastern gap -> layout 06 adds the honestly-labelled WorldCover
          2021 built-up CONTEXT layer (10 m pixels, NOT footprints) plus an
          explicit MAP-006 note; no building geometry is fabricated.
  Ticket 007 -> layouts 02/06/07/08/09 draw buildings_enriched (OSM origin
          warm, Google-only external teal) instead of the OSM-only layer, so
          no duplicate polygons are drawn twice; new detail layouts 11-12
          show Goromonzi/Arcturus enriched coverage. The unchanged OSM
          `buildings` layer and the external Google layer remain in the
          project tree for separate querying. If the enriched layer is
          absent (bundle-less run), layouts fall back to `buildings`.
Project: qgis/greater_harare.qgs (relative ../data/derived datasources).
Exports (PNG, A3 landscape @200 dpi = 3307x2338) in qgis/exports/01..10.
"""
import json
import os
import sys
import textwrap

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/usr/lib/python3/dist-packages")
from qgis.core import (  # noqa: E402
    QgsApplication, QgsProject, QgsVectorLayer, QgsRasterLayer, QgsRectangle,
    QgsPalettedRasterRenderer, QgsCategorizedSymbolRenderer, QgsRendererCategory,
    QgsSingleSymbolRenderer, QgsRuleBasedRenderer, QgsSymbol, QgsLineSymbol,
    QgsFillSymbol, QgsMarkerSymbol, QgsPrintLayout, QgsLayoutItemPage,
    QgsLayoutItemMap, QgsLayoutItemLabel, QgsLayoutItemScaleBar,
    QgsLayoutItemLegend, QgsLayoutItemPicture, QgsLayoutSize, QgsUnitTypes,
    QgsTextFormat, QgsVectorLayerSimpleLabeling, QgsLayoutExporter,
    QgsCoordinateReferenceSystem, QgsMultiBandColorRenderer, QgsContrastEnhancement,
    QgsProperty, QgsPalLayerSettings,
)
from qgis.PyQt.QtCore import QRectF  # noqa: E402
from qgis.PyQt.QtGui import QFont, QColor  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from metric_crs import METRIC_WKT1  # noqa: E402
import cartography as C  # noqa: E402
from landcover import OUTPUT_NAME as LC_OUTPUT  # noqa: E402

DER = os.path.join(ROOT, "data/derived")
GPKG = os.path.join(DER, "canonical.gpkg")
EXPORTS = os.path.join(ROOT, "qgis/exports")
os.makedirs(EXPORTS, exist_ok=True)
os.makedirs(os.path.join(ROOT, "qgis/styles"), exist_ok=True)

app = QgsApplication([], False)
app.initQgis()
proj = QgsProject.instance()
proj.setTitle("Greater Harare regional geographic map (Ticket 007)")
proj.setCrs(QgsCoordinateReferenceSystem.fromWkt(METRIC_WKT1))

LAYERS = {}


def add_vec(layer, name, title=None):
    l = QgsVectorLayer(f"{GPKG}|layername={layer}", title or layer, "ogr")
    proj.addMapLayer(l); LAYERS[name] = l; return l


def add_vec_file(path, layer, key, title):
    l = QgsVectorLayer(f"{path}|layername={layer}", title, "ogr")
    proj.addMapLayer(l); LAYERS[key] = l; return l


def add_ras(path, key, title):
    l = QgsRasterLayer(path, title); proj.addMapLayer(l); LAYERS[key] = l; return l


def _rgb(c):
    return ",".join(map(str, c))


def sym_line_cased(rgb, width, casing_rgb, casing_width, style="solid"):
    """Line symbol: optional wide casing underneath + centre line on top."""
    sym = QgsLineSymbol()
    if casing_rgb is not None:
        casing = QgsLineSymbol.createSimple({
            "color": _rgb(casing_rgb), "width": str(casing_width),
            "line_style": "solid", "capstyle": "round", "joinstyle": "round"})
        sym.appendSymbolLayer(casing.symbolLayer(0).clone())
    main = QgsLineSymbol.createSimple({
        "color": _rgb(rgb), "width": str(width), "line_style": style,
        "capstyle": "round", "joinstyle": "round"})
    sym.appendSymbolLayer(main.symbolLayer(0).clone())
    return sym


def sym_fill(fill_rgba, edge_rgb, ew=0.1, outline_style="solid"):
    return QgsFillSymbol.createSimple({
        "color": ",".join(map(str, fill_rgba)), "outline_color": _rgb(edge_rgb),
        "outline_width": str(ew), "outline_style": outline_style, "style": "solid"})


def sym_marker(size_mm, rgb):
    return QgsMarkerSymbol.createSimple({
        "name": "circle", "color": _rgb(rgb), "outline_color": "255,255,255",
        "outline_width": "0.35", "size": str(size_mm)})


# --- Layers -------------------------------------------------------------------
add_ras(os.path.join(DER, "elevation_srtm_aoi.tif"), "elevation", "Elevation SRTM 30 m")
add_ras(os.path.join(DER, "hillshade_srtm_aoi.tif"), "hillshade", "Hillshade SRTM")
add_ras(os.path.join(DER, "imagery_sentinel2_harare10m_rgb8.tif"), "imagery",
        "Sentinel-2 Harare 10 m RGB (40 m overview)")
if os.path.exists(os.path.join(DER, "imagery_sentinel2_harare10m_aoi.tif")):
    nat = add_ras(os.path.join(DER, "imagery_sentinel2_harare10m_aoi.tif"), "imagery10native",
                  "Sentinel-2 Harare native 10 m RGB (B4/B3/B2)")
    if nat.isValid() and nat.bandCount() >= 3:
        rend = QgsMultiBandColorRenderer(nat.dataProvider(), 1, 2, 3)
        for band_no, setter in ((1, rend.setRedContrastEnhancement),
                                (2, rend.setGreenContrastEnhancement),
                                (3, rend.setBlueContrastEnhancement)):
            ce = QgsContrastEnhancement(nat.dataProvider().dataType(band_no))
            ce.setContrastEnhancementAlgorithm(QgsContrastEnhancement.StretchToMinimumMaximum)
            ce.setMinimumValue(50); ce.setMaximumValue(3000)
            setter(ce)
        nat.setRenderer(rend)
if os.path.exists(os.path.join(DER, "imagery_sentinel2_zimbabwe50m_rgb8.tif")):
    add_ras(os.path.join(DER, "imagery_sentinel2_zimbabwe50m_rgb8.tif"), "imagery50",
            "Sentinel-2 Zimbabwe 50 m RGB (gap-fill context)")
if os.path.exists(os.path.join(DER, LC_OUTPUT)):
    add_ras(os.path.join(DER, LC_OUTPUT), "landcover", "Land cover ESA WorldCover 2021")
if os.path.exists(os.path.join(DER, "coverage_footprints.gpkg")):
    add_vec_file(os.path.join(DER, "coverage_footprints.gpkg"), "coverage_footprints",
                 "coverage_footprints", "Raster coverage footprints")
if os.path.exists(os.path.join(DER, "eastern_builtup_context.gpkg")):
    add_vec_file(os.path.join(DER, "eastern_builtup_context.gpkg"),
                 "worldcover2021_builtup_context_east", "eastern_builtup",
                 "WorldCover 2021 built-up context - NOT buildings")
add_vec("landuse_natural", "landuse_natural")
add_vec("hydro_water_bodies", "hydro_water_bodies")
add_vec("hydro_waterways", "hydro_waterways")
add_vec("transport_railways", "transport_railways")
add_vec("transport_roads", "transport_roads")
add_vec("buildings", "buildings",
        "Buildings - OSM pinned snapshot 2026-12-30 (ODbL)")
# Ticket 007 enriched layers live in the same GeoPackage; probe by name so a
# bundle-less run (no enriched layers built) still produces the OSM layouts.
try:
    from osgeo import ogr as _ogr
    _ds_probe = _ogr.Open(GPKG)
    _gpkg_layers = {_ds_probe.GetLayerByIndex(i).GetName()
                    for i in range(_ds_probe.GetLayerCount())}
    _ds_probe = None
except Exception as _e:
    print("GPKG layer probe failed:", _e)
    _gpkg_layers = set()
if "buildings_enriched" in _gpkg_layers:
    add_vec("buildings_enriched", "buildings_enriched",
            "Buildings enriched - OSM + Google Open Buildings V3 deduplicated")
if "buildings_external_google_v3" in _gpkg_layers:
    add_vec("buildings_external_google_v3", "buildings_external_google_v3",
            "Buildings external - Google Open Buildings V3 (CC BY 4.0, 2023-05)")
if "building_exclusions" in _gpkg_layers:
    add_vec("building_exclusions", "building_exclusions",
            "Building exclusions - Google rows below confidence/geometry policy")
add_vec("pois", "pois")
add_vec("settlements_places", "settlements_places")
add_vec("admin_boundaries", "admin_boundaries")
add_vec("aoi_project_v1", "aoi_project_v1")

# --- Symbology ----------------------------------------------------------------
# Roads: every class present in the pinned data, links included (MAP-003),
# with casings so minor classes survive bright bases (MAP-004).
road_cats = []
for cls in C.RENDERED_ROAD_CLASSES:
    rgb, casing, w, cw, style = C.ROAD_STYLES[cls]
    road_cats.append(QgsRendererCategory(
        cls, sym_line_cased(rgb, w, casing, cw, style), C.ROAD_LABELS[cls]))
LAYERS["transport_roads"].setRenderer(QgsCategorizedSymbolRenderer("highway", road_cats))

# Railways: pale casing + dark centre (legible on imagery and hillshade).
LAYERS["transport_railways"].setRenderer(QgsSingleSymbolRenderer(
    sym_line_cased((45, 45, 45), 0.26, (235, 235, 235), 0.48)))
# Buildings: light warm fill + thin outline = urban texture, not a dark mass.
LAYERS["buildings"].setRenderer(QgsSingleSymbolRenderer(
    sym_fill(C.BUILDING_OSM_FILL, C.BUILDING_OSM_EDGE, 0.08)))
# Enriched: origin categories - OSM warm (as above), Google-only external teal.
# The enriched layer already contains each OSM geometry once, so layouts draw
# it INSTEAD of `buildings` (never both) to avoid duplicate polygons.
if "buildings_enriched" in LAYERS:
    _enr_cats = [
        QgsRendererCategory(
            "osm", sym_fill(C.BUILDING_OSM_FILL, C.BUILDING_OSM_EDGE, 0.08),
            C.BUILDING_ORIGIN_LABELS["osm"]),
        QgsRendererCategory(
            "google_open_buildings_v3",
            sym_fill(C.BUILDING_GOOGLE_FILL, C.BUILDING_GOOGLE_EDGE, 0.08),
            C.BUILDING_ORIGIN_LABELS["google_open_buildings_v3"]),
    ]
    LAYERS["buildings_enriched"].setRenderer(
        QgsCategorizedSymbolRenderer("origin", _enr_cats))
if "buildings_external_google_v3" in LAYERS:
    LAYERS["buildings_external_google_v3"].setRenderer(QgsSingleSymbolRenderer(
        sym_fill(C.BUILDING_GOOGLE_FILL, C.BUILDING_GOOGLE_EDGE, 0.08)))
if "building_exclusions" in LAYERS:
    LAYERS["building_exclusions"].setRenderer(QgsSingleSymbolRenderer(
        sym_marker(1.2, (140, 140, 140))))
LAYERS["hydro_water_bodies"].setRenderer(QgsSingleSymbolRenderer(
    sym_fill((110, 175, 235, 210), (45, 95, 165), 0.18)))
LAYERS["hydro_waterways"].setRenderer(QgsSingleSymbolRenderer(
    sym_line_cased((35, 105, 200), 0.30, (190, 220, 250), 0.52)))
LAYERS["pois"].setRenderer(QgsSingleSymbolRenderer(sym_marker(1.5, (125, 60, 160))))
LAYERS["landuse_natural"].setRenderer(
    QgsSingleSymbolRenderer(sym_fill((150, 200, 140, 120), (90, 130, 80), 0.1)))
LAYERS["landuse_natural"].setOpacity(0.55)
LAYERS["admin_boundaries"].setRenderer(QgsSingleSymbolRenderer(
    sym_fill((0, 0, 0, 0), (70, 70, 70), 0.35, outline_style="dash")))
LAYERS["aoi_project_v1"].setRenderer(QgsSingleSymbolRenderer(
    sym_fill((0, 0, 0, 0), (215, 25, 25), 0.7)))

# Settlements: grouped point rules (city/town/village/suburb/other) so the
# legend is curated and every place value renders (MAP-005 hierarchy).
def _settlement_renderer():
    # QGIS 3.40: QgsRuleBasedRenderer takes a root Rule. Use the root itself
    # as the ELSE rule ("Other place") with grouped children on top; this is
    # the structure the GUI produces and it yields proper legend nodes.
    _sz, _rgb = C.SETTLEMENT_POINT_DEFAULT
    root = QgsRuleBasedRenderer.Rule(sym_marker(_sz, _rgb))
    root.setLabel("Other place")
    root.setIsElse(True)
    rend = QgsRuleBasedRenderer(root)
    groups = [
        ("\"place\" = 'city'", "City", C.SETTLEMENT_POINT_STYLES["city"]),
        ("\"place\" = 'town'", "Town", C.SETTLEMENT_POINT_STYLES["town"]),
        ("\"place\" = 'village'", "Village", C.SETTLEMENT_POINT_STYLES["village"]),
        ("\"place\" IN ('suburb','neighbourhood','quarter','locality')",
         "Suburb / neighbourhood", C.SETTLEMENT_POINT_STYLES["suburb"]),
    ]
    for expr, label, (size, rgb) in groups:
        rule = QgsRuleBasedRenderer.Rule(sym_marker(size, rgb))
        rule.setFilterExpression(expr)
        rule.setLabel(label)
        try:
            root.appendChild(rule)
        except AttributeError:
            root.appendChildRule(rule)
    return rend


LAYERS["settlements_places"].setRenderer(_settlement_renderer())

# Settlement labels: hierarchical size by place class + white halo, persisted
# in the saved project (MAP-005). Filtered to meaningful place classes so
# Goromonzi/Arcturus (towns) and every required settlement are labelled.
try:
    lvl = LAYERS["settlements_places"]
    ls = QgsPalLayerSettings()
    ls.fieldName = "name"; ls.enabled = True
    tf = QgsTextFormat()
    _font = QFont("Sans", 10); tf.setFont(_font)
    tf.setColor(QColor(15, 15, 15))
    buf = tf.buffer(); buf.setEnabled(True); buf.setSize(C.SETTLEMENT_LABEL_BUFFER_MM)
    buf.setColor(QColor(255, 255, 255, 220)); tf.setBuffer(buf)
    try:
        ls.setFormat(tf)
    except Exception:
        ls.format = tf
    props = ls.dataDefinedProperties()
    props.setProperty(QgsPalLayerSettings.Property.Show,
                      QgsProperty.fromExpression(C.SETTLEMENT_LABEL_SHOW_EXPR))
    props.setProperty(QgsPalLayerSettings.Property.Size,
                      QgsProperty.fromExpression(C.SETTLEMENT_LABEL_SIZE_EXPR))
    try:
        props.setProperty(QgsPalLayerSettings.Property.Priority,
                          QgsProperty.fromExpression(C.SETTLEMENT_LABEL_PRIORITY_EXPR))
    except Exception as e:
        print("label priority unavailable:", e)
    lvl.setLabeling(QgsVectorLayerSimpleLabeling(ls)); lvl.setLabelsEnabled(True)
except Exception as e:
    print("label setup:", e)

# Land cover: categorical paletted renderer, publisher class names/RGBs for
# the classes present in the AOI; values in the raster are never recoded.
if "landcover" in LAYERS:
    lc_layer = LAYERS["landcover"]
    lc_classes = [QgsPalettedRasterRenderer.Class(
        c["code"], QColor(c["rgb"][0], c["rgb"][1], c["rgb"][2], 255),
        f'{c["code"]} {c["name"]}') for c in C.WC_RENDERER_LEGEND]
    lc_renderer = QgsPalettedRasterRenderer(lc_layer.dataProvider(), 1, lc_classes)
    lc_renderer.setNodataColor(QColor(0, 0, 0, 0))
    lc_layer.setRenderer(lc_renderer)
    lc_layer.saveNamedStyle(os.path.join(ROOT, "qgis/styles/landcover_esa_worldcover_2021_v200.qml"))
    print("landcover style saved")

# Coverage footprints: one symbol per dataset (outline-led over hillshade).
if "coverage_footprints" in LAYERS:
    fp_styles = {
        "Sentinel-2 Harare 10 m (native tile footprint)": ((200, 30, 30, 28), (200, 30, 30), 0.7, "solid"),
        "Sentinel-2 Zimbabwe 50 m context (raster extent)": ((0, 0, 0, 0), (35, 85, 200), 0.55, "dash"),
        "SRTM elevation 30 m (raster extent)": ((0, 0, 0, 0), (110, 110, 110), 0.55, "solid"),
        "ESA WorldCover 2021 v200 land cover (raster extent)": ((0, 0, 0, 0), (0, 125, 60), 0.55, "dash dot"),
    }
    fp_cats = []
    for ds_name, (fill, edge, ew, ostyle) in fp_styles.items():
        try:
            sym = sym_fill(fill, edge, ew, outline_style=ostyle)
        except Exception:
            sym = sym_fill(fill, edge, ew)
        fp_cats.append(QgsRendererCategory(ds_name, sym, ds_name))
    LAYERS["coverage_footprints"].setRenderer(QgsCategorizedSymbolRenderer("dataset", fp_cats))

# Eastern built-up context: translucent rust fill - context only (MAP-006).
if "eastern_builtup" in LAYERS:
    LAYERS["eastern_builtup"].setRenderer(QgsSingleSymbolRenderer(
        sym_fill((214, 62, 40, 165), (160, 32, 22, 255), 0.15)))

# --- Layouts ------------------------------------------------------------------
_layout_refs = []


def make_layout(spec):
    name = spec["name"]
    lay = QgsPrintLayout(proj)
    _layout_refs.append(lay)
    lay.setObjectName(name); lay.setName(name)
    page = QgsLayoutItemPage(lay)
    lay.pageCollection().addPage(page)
    page.setPageSize(QgsLayoutSize(C.PAGE_W_MM, C.PAGE_H_MM, QgsUnitTypes.LayoutMillimeters))
    m = QgsLayoutItemMap(lay)
    lay.addLayoutItem(m)
    m.attemptResize(QgsLayoutSize(C.MAP_W_MM, C.MAP_H_MM, QgsUnitTypes.LayoutMillimeters))
    m.setPos(C.MAP_X_MM, C.MAP_Y_MM)
    m.setExtent(QgsRectangle(*spec["extent"]))
    # spec["layers"] is bottom->top draw order; QgsLayoutItemMap.setLayers
    # expects top-first (layer-tree order), so reverse it. (Getting this
    # wrong puts base imagery on top and hides every vector layer.)
    def _resolve(k):
        if k in LAYERS:
            return k
        if k == "buildings_enriched" and "buildings" in LAYERS:
            return "buildings"  # bundle-less fallback: OSM-only buildings
        return None
    m.setLayers([LAYERS[_resolve(k)] for k in reversed(spec["layers"]) if _resolve(k)])
    m.setBackgroundColor(QColor(245, 245, 240))

    def label(text, x, y, size, bold=False):
        it = QgsLayoutItemLabel(lay); it.setText(text)
        f = QFont("Sans"); f.setPointSizeF(float(size)); f.setBold(bold); it.setFont(f)
        it.adjustSizeToText(); it.setPos(x, y); lay.addLayoutItem(it); return it

    label(spec["title"], C.MAP_X_MM, 3, 16, True)
    label(spec["subtitle"], C.MAP_X_MM, 14, 9)
    _attr = "\n".join("\n".join(textwrap.wrap(ln, 175)) for ln in spec["attribution"].split("\n"))
    label(_attr, C.MAP_X_MM, C.ATTRIBUTION_Y_MM, 6.5)
    label(C.CRS_LABEL, C.MAP_X_MM, C.CRS_Y_MM, 6.5)
    arrow_path = "/usr/share/qgis/svg/arrows/NorthArrow_02.svg"
    if os.path.exists(arrow_path):
        na = QgsLayoutItemPicture(lay); na.setPicturePath(arrow_path)
        na.setRect(0, 0, 12, 12); na.setPos(C.NORTH_ARROW_X_MM, C.NORTH_ARROW_Y_MM)
        lay.addLayoutItem(na)
    else:
        label("N \u2191", C.NORTH_ARROW_X_MM, C.NORTH_ARROW_Y_MM + 2, 14, True)
    sb = QgsLayoutItemScaleBar(lay)
    sb.setStyle("Single Box"); sb.setUnits(QgsUnitTypes.DistanceMeters)
    sb.setNumberOfSegments(2); sb.setUnitsPerSegment(spec["scale_seg_m"])
    sb.setLinkedMap(m); sb.setPos(C.MAP_X_MM, C.SCALE_BAR_Y_MM); lay.addLayoutItem(sb)
    leg = QgsLayoutItemLegend(lay)
    leg.setLinkedMap(m)
    leg.setLegendFilterByMapEnabled(True)
    leg.setFilterByMapItems([m])
    leg.updateLegend()
    try:
        tf2 = QgsTextFormat(); tf2.setFont(QFont("Sans", 8)); leg.setStyleFont(tf2)
    except Exception:
        pass
    try:
        leg.setSymbolHeight(3.2); leg.setSymbolWidth(10.0)
    except Exception:
        pass
    lay.addLayoutItem(leg)
    leg.attemptSetSceneRect(QRectF(C.LEGEND_X_MM, C.LEGEND_Y_MM, C.LEGEND_W_MM, C.LEGEND_H_MM))
    if spec.get("note"):
        note_text = "\n".join(textwrap.wrap(spec["note"], 58))
        label(note_text, C.LEGEND_X_MM, C.NOTE_Y_MM, 7.0)
    proj.layoutManager().addLayout(lay)
    exp = QgsLayoutExporter(lay)
    settings = QgsLayoutExporter.ImageExportSettings()
    settings.dpi = C.EXPORT_DPI
    out = os.path.join(EXPORTS, name + ".png")
    res = exp.exportToImage(out, settings)
    print(name, res, out)
    return out


for spec in C.LAYOUTS:
    def _missing(k):
        if k in LAYERS:
            return False
        return not (k == "buildings_enriched" and "buildings" in LAYERS)
    missing = [k for k in spec["layers"] if _missing(k)]
    if missing:
        print(f"WARNING: layout {spec['name']} missing layers {missing} - skipping")
        continue
    make_layout(spec)

# Sensible default layer-tree visibility in the canvas (layouts unaffected):
# base imagery + transport/water/settlements/AOI on, detail layers off.
_root = proj.layerTreeRoot()
_default_on = {"imagery", "imagery50", "transport_roads", "transport_railways",
               "hydro_waterways", "hydro_water_bodies", "settlements_places", "aoi_project_v1"}
for key, layer in LAYERS.items():
    node = _root.findLayer(layer.id())
    if node:
        node.setItemVisibilityChecked(key in _default_on)

os.makedirs(os.path.join(ROOT, "qgis"), exist_ok=True)
qgs_path = os.path.join(ROOT, "qgis/greater_harare.qgs")
proj.write(qgs_path)
txt = open(qgs_path).read()
txt = txt.replace(ROOT.rstrip("/") + "/", "../")
open(qgs_path, "w").write(txt)
print("project written:", qgs_path)
app.exitQgis()
