#!/usr/bin/env python3
"""Single definition of the project metric CRS (custom Transverse Mercator).

The CRS has no EPSG code. Historically the pipeline passed only the PROJ
string to GDAL, which stored the GeoPackage SRS with the literal name
"unknown" (valid WKT definition, nameless CRS) -- `scripts/validate.py`
then reported every layer CRS as `unknown`. The named WKT below carries
the identical projection parameters with an explicit CRS name
(`RD_GreaterHarare_TM_v1`), so GDAL/QGIS/SQLite all report a real name
while coordinates are unchanged. See docs/reports/SOURCE_BUNDLE_REPORT.md.
"""
METRIC_NAME = "RD_GreaterHarare_TM_v1"
METRIC_PROJ4 = "+proj=tmerc +lat_0=-17.85 +lon_0=31.10 +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs +type=crs"
METRIC_WKT1 = (
    'PROJCS["RD_GreaterHarare_TM_v1",GEOGCS["WGS 84",DATUM["WGS_1984",'
    'SPHEROID["WGS 84",6378137,298.257223563,AUTHORITY["EPSG","7030"]],'
    'AUTHORITY["EPSG","6326"]],PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],'
    'UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]]],'
    'PROJECTION["Transverse_Mercator"],PARAMETER["latitude_of_origin",-17.85],'
    'PARAMETER["central_meridian",31.1],PARAMETER["scale_factor",1],'
    'PARAMETER["false_easting",0],PARAMETER["false_northing",0],'
    'UNIT["metre",1,AUTHORITY["EPSG","9001"]],AXIS["Easting",EAST],AXIS["Northing",NORTH]]'
)
# Expected Transverse Mercator parameters (gpkg_crs.py compares stored WKT against these).
EXPECTED_TM_PARAMS = {
    "latitude_of_origin": -17.85,
    "central_meridian": 31.10,
    "scale_factor": 1.0,
    "false_easting": 0.0,
    "false_northing": 0.0,
}
