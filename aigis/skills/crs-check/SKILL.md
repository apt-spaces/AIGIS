---
name: crs-check
description: Audit project CRS and layer coordinate reference systems to catch reprojection mismatches early.
---

# CRS Check

Audit coordinate reference systems across the active QGIS project:

1. Read the project CRS and compare it against every loaded vector and raster layer.
2. Flag layers with missing CRS, unknown custom projections, or geographic CRS mixed with projected metric analysis.
3. When distance, area, slope, or hydrological flow calculations are requested, recommend an appropriate projected CRS (such as the local UTM zone) based on the layer extent.
4. Never overwrite source files in place during reprojection unless the user explicitly asks for it; prefer a new temporary or clearly named output layer.
