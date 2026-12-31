#!/usr/bin/env python3
"""Create the QGIS project + genuine map exports from canonical layers.

Uses PyQGIS headless (QT_QPA_PLATFORM=offscreen). Project:
  qgis/greater_harare.qgs  (datasources rewritten to paths relative to ../data/derived)
Exports (PNG, A3 landscape @200dpi) in qgis/exports/:
  01_regional_overview.png  - whole AOI: imagery, elevation hillshade underlay off,
                              roads, water, buildings off (too dense), settlements, AOI
  02_central_greater_harare.png - Harare Province extent: imagery + roads + buildings + POIs
  03_corridor_map.png       - whole AOI, road hierarchy emphasis on hillshade base
  04_coverage_data_quality.png - AOI + imagery footprint + SRTM valid-area + settlement anchors
  05_landcover_overview.png   - ESA WorldCover 2021 v200 land cover (categorical) + settlements/roads/AOI
                               (Ticket 003; only when the land-cover raster exists)
Every layout carries title, legend, scale bar, north indicator, CRS and attribution
(OSM ODbL; BGS CC BY 4.0 record; SRTM public domain; Sentinel-2 Copernicus notice).
"""
import json, os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/usr/lib/python3/dist-packages")
from qgis.core import (QgsApplication, QgsProject, QgsVectorLayer, QgsRasterLayer, QgsPalettedRasterRenderer,
                       QgsCategorizedSymbolRenderer, QgsRendererCategory, QgsSymbol, QgsLineSymbol, QgsFillSymbol,
                       QgsLayout, QgsPrintLayout, QgsLayoutItemPage, QgsLayoutItemMap, QgsLayoutItemLabel, QgsLayoutItemScaleBar,
                       QgsLayoutItemLegend, QgsLayoutItemPicture,
                       QgsLayoutSize, QgsUnitTypes, QgsPalLayerSettings, QgsTextFormat,
                       QgsVectorLayerSimpleLabeling, QgsLayoutExporter,
                       QgsCoordinateReferenceSystem, Qgis)
from qgis.PyQt.QtCore import Qt, QRectF
from qgis.PyQt.QtGui import QFont, QColor
from qgis.PyQt.QtXml import QDomDocument

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from metric_crs import METRIC_WKT1  # noqa: E402  (named custom TM, Ticket 002)
DER = os.path.join(ROOT, "data/derived")
GPKG = os.path.join(DER, "canonical.gpkg")
ELEV = os.path.join(DER, "elevation_srtm_aoi.tif")
HILL = os.path.join(DER, "hillshade_srtm_aoi.tif")
IMG = os.path.join(DER, "imagery_sentinel2_harare10m_rgb8.tif")
IMG50 = os.path.join(DER, "imagery_sentinel2_zimbabwe50m_rgb8.tif")
from landcover import LEGEND as LC_LEGEND, OUTPUT_NAME as LC_OUTPUT  # noqa: E402 (Ticket 003)
LC = os.path.join(DER, LC_OUTPUT)
ATTR_LC = ("Land cover: © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel "
           "data (2021) processed by ESA WorldCover consortium (ESA WorldCover 10 m 2021 v200, CC BY 4.0)")
EXPORTS = os.path.join(ROOT, "qgis/exports"); os.makedirs(EXPORTS, exist_ok=True)
ATTR = ("Data: © OpenStreetMap contributors (ODbL 1.0), Geofabrik snapshot 2026-12-30 • "
        "Elevation: SRTM (public domain, NASA) via BGS Zimbabwe Open GIS Data (Zenodo 10.5281/zenodo.17425387, CC BY 4.0) • "
        "Contains modified Copernicus Sentinel data 2025 (Sentinel-2, 2025-08-21–2025-08-30)")
CRS_LABEL = "CRS: RD_GreaterHarare_TM_v1 — project transverse Mercator, lat_0=-17.85, lon_0=31.10, k=1, WGS84 (custom TM centred on AOI); units: metres"

app = QgsApplication([], False)
app.initQgis()
proj = QgsProject.instance()
proj.setTitle("Greater Harare regional geographic map (Ticket 001)")
proj.setCrs(QgsCoordinateReferenceSystem.fromWkt(METRIC_WKT1))

LAYERS = {}
def add_vec(layer, name, title=None):
    l = QgsVectorLayer(f"{GPKG}|layername={layer}", title or layer, "ogr")
    proj.addMapLayer(l); LAYERS[layer] = l; return l

def add_ras(path, key, title):
    l = QgsRasterLayer(path, title); proj.addMapLayer(l); LAYERS[key] = l; return l

add_ras(ELEV, "elevation", "Elevation SRTM 30 m")
add_ras(HILL, "hillshade", "Hillshade SRTM")
add_ras(IMG, "imagery", "Sentinel-2 Harare 10 m RGB (40 m overview)")
if os.path.exists(IMG50): add_ras(IMG50, "imagery50", "Sentinel-2 Zimbabwe 50 m RGB (gap-fill context)")
if os.path.exists(LC): add_ras(LC, "landcover", "Land cover ESA WorldCover 2021")
add_vec("landuse_natural", "landuse_natural")
add_vec("hydro_water_bodies", "hydro_water_bodies")
add_vec("hydro_waterways", "hydro_waterways")
add_vec("transport_railways", "transport_railways")
add_vec("transport_roads", "transport_roads")
add_vec("buildings", "buildings")
add_vec("pois", "pois")
add_vec("settlements_places", "settlements_places")
add_vec("admin_boundaries", "admin_boundaries")
add_vec("aoi_project_v1", "aoi_project_v1")

def sym_line(color, width):
    return QgsLineSymbol.createSimple({"color": ",".join(map(str, color)), "width": str(width), "line_style": "solid"})

def sym_fill(fill, edge, ew=0.1):
    return QgsFillSymbol.createSimple({"color": ",".join(map(str, fill)),
                                       "outline_color": ",".join(map(str, edge)),
                                       "outline_width": str(ew), "style": "solid"})

# road hierarchy by highway class
roads = LAYERS["transport_roads"]
cats = []
road_styles = {"motorway": ((228, 26, 28), 0.55), "trunk": ((253, 141, 60), 0.45),
               "primary": ((255, 204, 0), 0.4), "secondary": ((255, 255, 191), 0.3),
               "tertiary": ((240, 240, 240), 0.22), "unclassified": ((210, 210, 210), 0.18),
               "residential": ((190, 190, 190), 0.14), "service": ((170, 170, 170), 0.12),
               "track": ((200, 180, 150), 0.12), "path": ((200, 180, 150), 0.1),
               "footway": ((200, 180, 150), 0.1), "cycleway": ((200, 180, 150), 0.1),
               "pedestrian": ((200, 180, 150), 0.1), "living_street": ((190, 190, 190), 0.14)}
for cls, (col, w) in road_styles.items():
    cats.append(QgsRendererCategory(cls, sym_line(col, w), cls))
rend = QgsCategorizedSymbolRenderer("highway", cats)
roads.setRenderer(rend)
LAYERS["transport_railways"].setRenderer(QgsCategorizedSymbolRenderer("railway", [QgsRendererCategory("", sym_line((60, 60, 60), 0.3), "railway")]))
LAYERS["buildings"].setRenderer(QgsCategorizedSymbolRenderer("building", [QgsRendererCategory("", sym_fill((160, 130, 110), (90, 70, 60), 0.05), "buildings")]))
LAYERS["hydro_water_bodies"].setRenderer(QgsCategorizedSymbolRenderer("natural", [QgsRendererCategory("", sym_fill((120, 180, 230), (60, 110, 170), 0.15), "water bodies")]))
LAYERS["hydro_waterways"].setRenderer(QgsCategorizedSymbolRenderer("waterway", [QgsRendererCategory("", sym_line((80, 140, 210), 0.2), "waterways")]))
LAYERS["landuse_natural"].setOpacity(0.55)
# Ticket 003: categorical land cover, paletted by publisher legend (PUM V2.0 Table 3
# RGBs), NoData transparent. Toggleable independently via the layer tree.
if "landcover" in LAYERS:
    lc_layer = LAYERS["landcover"]
    lc_classes = [QgsPalettedRasterRenderer.Class(c["code"], QColor(c["rgb"][0], c["rgb"][1], c["rgb"][2], 255),
                                                  f'{c["code"]} {c["name"]}') for c in LC_LEGEND]
    lc_renderer = QgsPalettedRasterRenderer(lc_layer.dataProvider(), 1, lc_classes)
    lc_renderer.setNodataColor(QColor(0, 0, 0, 0))
    lc_layer.setRenderer(lc_renderer)
    styles_dir = os.path.join(ROOT, "qgis/styles"); os.makedirs(styles_dir, exist_ok=True)
    lc_layer.saveNamedStyle(os.path.join(styles_dir, "landcover_esa_worldcover_2021_v200.qml"))
    print("landcover style saved to qgis/styles/landcover_esa_worldcover_2021_v200.qml")
LAYERS["admin_boundaries"].setRenderer(QgsCategorizedSymbolRenderer("name", [QgsRendererCategory("", sym_fill((0, 0, 0, 10), (80, 80, 80), 0.35), "administrative boundaries")]))
LAYERS["aoi_project_v1"].setRenderer(QgsCategorizedSymbolRenderer("aoi_id", [QgsRendererCategory("", sym_fill((0, 0, 0, 0), (220, 20, 20), 0.6), "Project AOI v1")]))

# labels on settlements (city/town/village with names)
try:
    lvl = LAYERS["settlements_places"]
    ls = QgsPalLayerSettings(); ls.fieldName = "name"; ls.enabled = True
    tf = QgsTextFormat(); tf.setSize(7); tf.setColor(QColor(20, 20, 20))
    ls.format = tf
    try:
        from qgis.core import QgsProperty
        ls.dataDefinedProperties().setProperty(
            QgsPalLayerSettings.Property.Show,
            QgsProperty.fromExpression("CASE WHEN \"place\" IN ('city','town','village','suburb','neighbourhood') THEN 1 ELSE 0 END"))
    except Exception as e:
        print("label filter unavailable:", e)
    lvl.setLabeling(QgsVectorLayerSimpleLabeling(ls)); lvl.setLabelsEnabled(True)
except Exception as e:
    print("label setup:", e)

info = json.load(open(os.path.join(DER, "aoi_info.json")))
bb = info["bbox_4326"]
# central extent: Harare Province admin bbox padded (from canonical admin layer feature)
central_rect = None
al = LAYERS["admin_boundaries"]
for f in al.getFeatures():
    if f["name"] == "Harare Province": central_rect = f.geometry().boundingBox(); break
if central_rect: central_rect.scale(1.25)

def aoi_rect():
    g = None
    for f in LAYERS["aoi_project_v1"].getFeatures(): g = f.geometry(); break
    return g.boundingBox()

_layout_refs = []
def make_layout(name, title, subtitle, extent, layer_keys, legend_keys, attr_text=None):
    lay = QgsPrintLayout(proj)
    _layout_refs.append(lay)  # prevent GC deletion after manager ownership transfer
    lay.setObjectName(name); lay.setName(name)
    page = QgsLayoutItemPage(lay)
    lay.pageCollection().addPage(page)
    page.setPageSize(QgsLayoutSize(420, 297, QgsUnitTypes.LayoutMillimeters))
    m = QgsLayoutItemMap(lay)
    m.setRect(8, 28, 404, 238)
    lay.addLayoutItem(m)
    m.setExtent(extent)
    roots = [x for x in proj.layerTreeRoot().children()]
    # visibility: set layer tree visibility per layout via map layerset
    m.setLayers([LAYERS[k] for k in layer_keys if k in LAYERS])
    m.setBackgroundColor(QColor(245, 245, 240))
    # title/labels
    def label(text, x, y, size, bold=False):
        it = QgsLayoutItemLabel(lay); it.setText(text)
        f = QFont("Sans", size); f.setBold(bold); it.setFont(f)
        it.adjustSizeToText(); it.setPos(x, y); lay.addLayoutItem(it); return it
    label(title, 8, 4, 16, True)
    label(subtitle, 8, 14, 9)
    label(attr_text or ATTR, 8, 270, 6)
    label(CRS_LABEL, 8, 286, 6)
    # north arrow (text fallback if svg missing)
    arrow_path = "/usr/share/qgis/svg/arrows/NorthArrow_02.svg"
    if os.path.exists(arrow_path):
        na = QgsLayoutItemPicture(lay); na.setPicturePath(arrow_path)
        na.setRect(0, 0, 14, 14); na.setPos(398, 32); lay.addLayoutItem(na)
    else:
        label("N ↑", 402, 34, 14, True)
    sb = QgsLayoutItemScaleBar(lay)
    sb.setStyle("Single Box"); sb.setUnits(QgsUnitTypes.DistanceMeters)
    sb.setNumberOfSegments(2); sb.setUnitsPerSegment(10000)
    sb.setLinkedMap(m); sb.setPos(8, 258); lay.addLayoutItem(sb)
    leg = QgsLayoutItemLegend(lay)
    leg.setLinkedMap(m)
    leg.setLegendFilterByMapEnabled(True)
    leg.setFilterByMapItems([m])
    leg.updateLegend()
    lay.addLayoutItem(leg)
    leg.attemptSetSceneRect(QRectF(315, 105, 100, 115))
    proj.layoutManager().addLayout(lay)
    exp = QgsLayoutExporter(lay)
    settings = QgsLayoutExporter.ImageExportSettings()
    settings.dpi = 200
    out = os.path.join(EXPORTS, name + ".png")
    res = exp.exportToImage(out, settings)
    print(name, res)
    return out

proj.readLayerActions() if False else None
aoi_ext = aoi_rect()
central = central_rect if central_rect else aoi_ext
over = make_layout("01_regional_overview", "Greater Harare — regional overview (project AOI v1)",
    "Imagery base • road hierarchy • water • settlements • AOI boundary",
    aoi_ext, ["aoi_project_v1", "settlements_places", "transport_roads", "transport_railways", "hydro_waterways", "hydro_water_bodies", "imagery", "imagery50"],
    ["imagery", "transport_roads", "transport_railways", "hydro_waterways", "hydro_water_bodies", "settlements_places", "aoi_project_v1"])
cen = make_layout("02_central_greater_harare", "Central Greater Harare",
    "Harare Province extent • imagery + roads + buildings + POIs",
    central, ["aoi_project_v1", "settlements_places", "pois", "buildings", "hydro_waterways", "transport_railways", "transport_roads", "imagery", "imagery50"],
    ["imagery", "transport_roads", "buildings", "hydro_waterways", "pois", "settlements_places", "aoi_project_v1"])
cor = make_layout("03_corridor_map", "Wider region — transport corridors",
    "Hillshade base • road hierarchy • railways • settlements • AOI",
    aoi_ext, ["aoi_project_v1", "settlements_places", "transport_roads", "transport_railways", "hydro_waterways", "admin_boundaries", "hillshade"],
    ["hillshade", "transport_roads", "transport_railways", "hydro_waterways", "settlements_places", "admin_boundaries", "aoi_project_v1"])
cov = make_layout("04_coverage_data_quality", "Coverage / data quality",
    "AOI vs Sentinel-2 Harare tile (40 m overview raster extent) • SRTM elevation extent • settlement anchors — see VALIDATION_REPORT.md for valid-pixel sampling",
    aoi_ext, ["aoi_project_v1", "settlements_places", "imagery", "imagery50", "elevation"],
    ["elevation", "imagery", "settlements_places", "aoi_project_v1"])
if "landcover" in LAYERS:
    lcover = make_layout("05_landcover_overview", "Greater Harare — land cover overview",
        "ESA WorldCover 10 m 2021 v200 categorical classes • settlements • project AOI",
        aoi_ext, ["aoi_project_v1", "settlements_places", "landcover"],
        ["landcover", "settlements_places", "aoi_project_v1"],
        attr_text=("Land cover: © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed\n"
                   "by ESA WorldCover consortium (ESA WorldCover 10 m 2021 v200, CC BY 4.0) • Settlements: © OpenStreetMap contributors (ODbL 1.0)"))
else:
    print("landcover raster absent - skipping 05_landcover_overview layout")

# layer tree order/groups in main project
root = proj.layerTreeRoot()
for key in ["aoi_project_v1", "settlements_places", "pois", "buildings", "transport_roads", "transport_railways",
            "hydro_waterways", "hydro_water_bodies", "landuse_natural", "admin_boundaries", "imagery", "hillshade", "elevation",
            "landcover"]:
    if key not in LAYERS: continue
    node = root.findLayer(LAYERS[key].id())
    if node: root.insertChildNode(0, node.clone()) if False else None
os.makedirs(os.path.join(ROOT, "qgis"), exist_ok=True)
qgs_path = os.path.join(ROOT, "qgis/greater_harare.qgs")
proj.write(qgs_path)
# rewrite absolute data paths to project-relative (../data/derived/...)
txt = open(qgs_path).read()
txt = txt.replace(ROOT.rstrip("/") + "/", "../")
open(qgs_path, "w").write(txt)
print("project written:", qgs_path)
app.exitQgis()
