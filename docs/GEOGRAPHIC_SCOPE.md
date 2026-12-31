# Geographic Scope

## Objective

Build a geographic dataset for a large, continuous and explorable region centred on Harare, Zimbabwe. The scope must include the metropolitan urban area and meaningful surrounding countryside and transport corridors. It must not be limited to the City of Harare administrative boundary or to the previous Red Dust world-package extent.

## Required coverage

The AOI must cover and connect:

- Harare and its metropolitan urban development;
- Chitungwiza;
- Epworth;
- Norton;
- Ruwa;
- Domboshava and the northern corridor;
- Goromonzi and eastern settlements;
- Arcturus and the eastern corridor;
- the intervening countryside, roads, rivers, dams and natural terrain.

This list is a minimum coverage checklist, not a claim that these places define the full metropolitan boundary.

## AOI construction

Do not invent a rectangular bounding box from place-name coordinates and call it the final AOI.

Construct a versioned polygon using the best available evidence, in this order:

1. Official administrative boundaries where accessible and licensed for the intended use.
2. Mapped settlement and built-up-area extents from documented geographic datasets.
3. Explicitly selected road corridors and natural features needed to connect the required settlements and provide a coherent playable region.
4. A documented outer buffer sufficient to avoid cutting off roads, rivers, terrain features or settlement edges at the map boundary.

The AOI may be multipart if that is the most honest representation, but prefer a contiguous region for the initial map product. If an official boundary is unavailable, document the fallback method and label the result as a project AOI, not an official metropolitan boundary.

## Coordinate reference systems

- Store source data in its native CRS and record that CRS.
- Use EPSG:4326 for interchange and geographic indexing where appropriate.
- Use a suitable metric projected CRS for Harare-area measurements and geometry processing. Evaluate UTM zone 36S (EPSG:32736) against the full AOI before adopting it.
- Record axis order, units, datum and transformation pipeline. Do not mix coordinates from different CRSs without explicit transformation.

## Coverage acceptance

The scope report must include:

- AOI polygon file and area in square kilometres;
- map extent and bounding coordinates;
- included settlements and corridors;
- boundary-source provenance and licence;
- a coverage map showing the AOI over imagery or a suitable basemap;
- a checklist confirming that each required settlement and connecting corridor is inside the AOI;
- known exclusions and reasons.

## Expansion policy

The initial AOI should be broad enough to support future expansion without immediate re-acquisition. Do not expand it arbitrarily to all of Mashonaland or Zimbabwe; any extension must be justified by a Red Dust world requirement and recorded as a scope revision.
