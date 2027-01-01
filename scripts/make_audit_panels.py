#!/usr/bin/env python3
"""Ticket 005 audit-only map panels -> qgis/audit/*.png.

Loads the committed QGIS project in memory (never writes it back),
adds the native 10 m Sentinel-2 raster as a temporary layer for the
central-Harare street-scale panel, builds print layouts whose legend
sits OUTSIDE the map frame, and exports PNGs. Canonical exports in
qgis/exports/ and qgis/greater_harare.qgs are not modified.
"""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, "/usr/lib/python3/dist-packages")
from qgis.core import (  # noqa: E402
    QgsApplication, QgsProject, QgsRasterLayer, QgsRectangle,
    QgsPrintLayout, QgsLayoutItemPage, QgsLayoutItemMap, QgsLayoutItemLabel,
    QgsLayoutItemScaleBar, QgsLayoutItemLegend, QgsLayoutItemPicture,
    QgsLayoutSize, QgsUnitTypes, QgsLayoutExporter, QgsMultiBandColorRenderer, QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import QRectF
from qgis.PyQt.QtGui import QFont, QColor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DER = os.path.join(ROOT, "data/derived")
AUDIT_DIR = os.path.join(ROOT, "qgis/audit")
os.makedirs(AUDIT_DIR, exist_ok=True)
ATTR_OSM = "OSM: (c) OpenStreetMap contributors (ODbL 1.0), Geofabrik snapshot 2026-12-30"
ATTR_S2 = "Imagery: Contains modified Copernicus Sentinel data 2025 (acquired 2025-08-21 to 2025-08-30)"
ATTR_SRTM = "Elevation/hillshade: SRTM (NASA, public domain) via BGS Zimbabwe Open GIS Data, Zenodo 10.5281/zenodo.17425387 (CC BY 4.0 record)"
ATTR_LC = "Land cover: ESA WorldCover 10 m 2021 v200 (CC BY 4.0) - reference year 2021, not current land cover"
CRS_LABEL = "CRS: RD_GreaterHarare_TM_v1 custom transverse Mercator (lat_0=-17.85, lon_0=31.10, k=1, WGS84); units metres. AUDIT PANEL - not a canonical export."

app = QgsApplication([], False)
app.initQgis()
proj = QgsProject.instance()
assert proj.read(os.path.join(ROOT, "qgis/greater_harare.qgs"))
by_name = {l.name(): l for l in proj.mapLayers().values()}

# temporary native-10m layer (in-memory only; project file is never written)
img10_path = os.path.join(DER, "imagery_sentinel2_harare10m_aoi.tif")
img10 = QgsRasterLayer(img10_path, "AUDIT Sentinel-2 Harare native 10 m (B4/B3/B2)")
if img10.isValid() and img10.bandCount() >= 3:
    rend = QgsMultiBandColorRenderer(img10.dataProvider(), 1, 2, 3)
    from qgis.core import QgsContrastEnhancement
    for band in range(1, 4):
        ce = QgsContrastEnhancement(img10.dataProvider().dataType(band))
        ce.setContrastEnhancementAlgorithm(QgsContrastEnhancement.StretchToMinimumMaximum)
        ce.setMinimumValue(50); ce.setMaximumValue(3000)
        rend.setRedContrastEnhancement(ce) if band == 1 else None
        rend.setGreenContrastEnhancement(ce) if band == 2 else None
        rend.setBlueContrastEnhancement(ce) if band == 3 else None
    img10.setRenderer(rend)
    proj.addMapLayer(img10)
    by_name[img10.name()] = img10

try:
    # Mutate the committed labeling in memory (project file is never written):
    # larger black labels with a white halo for legibility over imagery.
    _lvl = by_name["settlements_places"]
    _st = _lvl.labeling().settings()
    _fmt = _st.format() if callable(getattr(_st, "format", None)) else _st.format
    _fnt = _fmt.font(); _fnt.setPointSize(11); _fmt.setFont(_fnt)
    _fmt.setColor(QColor(10, 10, 10))
    _buf = _fmt.buffer(); _buf.setEnabled(True); _buf.setSize(1.6)
    _buf.setColor(QColor(255, 255, 255, 215)); _fmt.setBuffer(_buf)
    _st.setFormat(_fmt)
    _lvl.setLabeling(QgsVectorLayerSimpleLabeling(_st)); _lvl.setLabelsEnabled(True)
    print("audit label halo applied")
except Exception as _e:
    print("label halo unavailable:", _e)

info = json.load(open(os.path.join(DER, "aoi_info.json")))
AOI_BB = info["bbox_4326"]  # not used for extents (metric extents below are hand-set)
# metric extents [xmin, ymin, xmax, ymax] in RD_GreaterHarare_TM_v1 metres,
# centred on the OSM anchor points measured by scripts/audit_map.py
PANELS = [
    ("A01_regional_overview_audit", "A01 - Full AOI regional overview (audit)",
     "Project AOI v1 with imagery stack, roads, rail, water, settlements. Legend outside map frame.",
     [-56000, -29500, 39000, 35000], "A3", 10000.0,
     ["Sentinel-2 Zimbabwe 50 m RGB (gap-fill context)", "Sentinel-2 Harare 10 m RGB (40 m overview)",
      "transport_roads", "transport_railways", "hydro_waterways", "hydro_water_bodies",
      "settlements_places", "aoi_project_v1"],
     ATTR_S2.replace("(acquired", "(Harare 10 m tile acquired") + "\n50 m national image = coarse fringe context only, not 10 m detail.\n" + ATTR_OSM + " - " + ATTR_SRTM),
    ("A02_central_harare_streets_buildings", "A02 - Central Harare streets/buildings (audit)",
     "Native 10 m Sentinel-2 (B4/B3/B2) + OSM roads/buildings/POIs.",
     [-11757, -2983, 2257, 7016], "A3", 1000.0,
     ["AUDIT Sentinel-2 Harare native 10 m (B4/B3/B2)", "buildings", "pois", "transport_roads",
      "transport_railways", "hydro_waterways", "settlements_places"],
     ATTR_S2 + "\nOSM snapshot 2026-12-30. Buildings/POIs are OSM features, not verified against imagery."),
    ("A03_chitungwiza_epworth", "A03 - Chitungwiza / Epworth (audit)",
     "Southern towns: 40 m display imagery + roads + buildings.",
     [-13500, -22000, 16500, 2000], "A3", 2000.0,
     ["Sentinel-2 Harare 10 m RGB (40 m overview)", "buildings", "transport_roads",
      "transport_railways", "hydro_waterways", "settlements_places", "aoi_project_v1"],
     ATTR_S2.replace("2025 (acquired", "2025 (40 m display overview of 10 m tile; acquired") + "\n" + ATTR_OSM),
    ("A04_norton_western_corridor", "A04 - Norton / western corridor (audit)",
     "Norton + western corridor. 50 m imagery (outside 10 m tile).",
     [-55000, -13000, -29000, 7000], "A3", 2000.0,
     ["Sentinel-2 Zimbabwe 50 m RGB (gap-fill context)", "buildings", "transport_roads",
      "hydro_waterways", "hydro_water_bodies", "settlements_places", "aoi_project_v1"],
     ATTR_S2.replace("Sentinel data 2025 (acquired", "Sentinel data 2025, Zimbabwe 50 m product (acquired") +
     "\nNorton lies OUTSIDE the Harare 10 m tile: shown at 50 m context resolution.\n" + ATTR_OSM),
    ("A05_ruwa_goromonzi_arcturus_eastern", "A05 - Ruwa / Goromonzi / Arcturus (audit)",
     "Eastern corridor at 50 m context. Note building coverage at Goromonzi.",
     [3000, -12000, 41000, 14000], "A3", 5000.0,
     ["Sentinel-2 Zimbabwe 50 m RGB (gap-fill context)", "buildings", "transport_roads",
      "transport_railways", "hydro_waterways", "settlements_places", "aoi_project_v1"],
     ATTR_S2.replace("Sentinel data 2025 (acquired", "Sentinel data 2025, Zimbabwe 50 m product (acquired") +
     "\nGoromonzi/Arcturus lie OUTSIDE the Harare 10 m tile: 50 m context.\n" + ATTR_OSM),
    ("A06_domboshawa_northern_corridor", "A06 - Domboshawa / northern corridor (audit)",
     "Northern lobe + Bindura-road corridor. North at 50 m context.",
     [-9500, 11000, 20500, 33000], "A3", 2000.0,
     ["Sentinel-2 Zimbabwe 50 m RGB (gap-fill context)", "Sentinel-2 Harare 10 m RGB (40 m overview)",
      "buildings", "transport_roads", "hydro_waterways", "settlements_places", "aoi_project_v1"],
     ATTR_S2 + "\n" + ATTR_OSM),
    ("A07_lakes_rural_west_south", "A07 - Lakes Manyame/Chivero, rural west (audit)",
     "Lakes, waterways and hillshade terrain.",
     [-56000, -20000, -14000, 8000], "A3", 5000.0,
     ["Hillshade SRTM", "hydro_water_bodies", "hydro_waterways", "transport_roads",
      "settlements_places", "aoi_project_v1"],
     ATTR_SRTM + "\n" + ATTR_OSM),
    ("A08_terrain_hillshade_major_roads", "A08 - Hillshade terrain + road skeleton (audit)",
     "SRTM hillshade (30 m) + transport network over full AOI.",
     [-56000, -29500, 39000, 35000], "A3", 10000.0,
     ["Hillshade SRTM", "transport_roads", "transport_railways", "hydro_waterways",
      "settlements_places", "aoi_project_v1"],
     ATTR_SRTM + "\n" + ATTR_OSM),
    ("A09_landcover_central_2021", "A09 - WorldCover 2021 land cover, centre (audit)",
     "ESA WorldCover 10 m 2021 v200 categorical classes + settlements.",
     [-18000, -18000, 18000, 8000], "A3", 5000.0,
     ["Land cover ESA WorldCover 2021", "settlements_places", "aoi_project_v1"],
     ATTR_LC + "\n" + ATTR_OSM),
]

SIZES = {"A3": (420, 297), "A4": (297, 210)}
_layout_refs = []


def make_panel(name, title, subtitle, extent, page_kind, seg_m, layer_names, attribution):
    lay = QgsPrintLayout(proj)
    _layout_refs.append(lay)
    lay.setObjectName(name); lay.setName(name)
    pw, ph = SIZES[page_kind]
    page = QgsLayoutItemPage(lay)
    lay.pageCollection().addPage(page)
    page.setPageSize(QgsLayoutSize(pw, ph, QgsUnitTypes.LayoutMillimeters))
    # map occupies left ~68% of page; legend column sits outside the map frame
    map_w = pw * 0.68
    m = QgsLayoutItemMap(lay)
    lay.addLayoutItem(m)
    m.attemptResize(QgsLayoutSize(map_w - 12, ph - 78, QgsUnitTypes.LayoutMillimeters))
    m.setPos(8, 40)
    m.setExtent(QgsRectangle(*extent))
    _prio = {"aoi_project_v1": 0, "settlements_places": 1, "hydro_water_bodies": 2,
             "hydro_waterways": 2, "transport_roads": 3, "transport_railways": 3,
             "buildings": 4, "pois": 5, "admin_boundaries": 2}
    layer_names = sorted(layer_names, key=lambda n: _prio.get(n, 9))
    m.setLayers([by_name[n] for n in layer_names if n in by_name])
    m.setBackgroundColor(QColor(245, 245, 240))

    def label(text, x, y, size, bold=False):
        it = QgsLayoutItemLabel(lay); it.setText(text)
        f = QFont("Sans", int(size)); f.setBold(bold); it.setFont(f)
        it.adjustSizeToText(); it.setPos(x, y); lay.addLayoutItem(it); return it

    label(title, 8, 4, 15, True)
    label(subtitle, 8, 15, 9)
    label(attribution, 8, ph - 27, 7)
    label(CRS_LABEL, 8, ph - 13, 7)
    arrow_path = "/usr/share/qgis/svg/arrows/NorthArrow_02.svg"
    if os.path.exists(arrow_path):
        na = QgsLayoutItemPicture(lay); na.setPicturePath(arrow_path)
        na.setRect(0, 0, 12, 12); na.setPos(map_w - 22, 44); lay.addLayoutItem(na)
    else:
        label("N ^", map_w - 24, 46, 14, True)
    sb = QgsLayoutItemScaleBar(lay)
    sb.setStyle("Single Box"); sb.setUnits(QgsUnitTypes.DistanceMeters)
    sb.setNumberOfSegments(2); sb.setUnitsPerSegment(seg_m)
    sb.setLinkedMap(m); sb.setPos(8, ph - 40); lay.addLayoutItem(sb)
    leg = QgsLayoutItemLegend(lay)
    leg.setLinkedMap(m)
    leg.setLegendFilterByMapEnabled(True)
    leg.setFilterByMapItems([m])
    leg.updateLegend()
    try:
        from qgis.core import QgsTextFormat as _LTF
        _ltf = _LTF(); _ltf.setFont(QFont('Sans', 8)); leg.setStyleFont(_ltf)
    except Exception:
        pass
    lay.addLayoutItem(leg)
    leg.attemptSetSceneRect(QRectF(map_w + 4, 42, pw - map_w - 12, ph - 84))
    proj.layoutManager().addLayout(lay)
    exp = QgsLayoutExporter(lay)
    settings = QgsLayoutExporter.ImageExportSettings()
    settings.dpi = 200
    out = os.path.join(AUDIT_DIR, name + ".png")
    res = exp.exportToImage(out, settings)
    print(name, res, out)
    return out


for args in PANELS:
    make_panel(*args)
print("audit panels written to", AUDIT_DIR)
app.exitQgis()
