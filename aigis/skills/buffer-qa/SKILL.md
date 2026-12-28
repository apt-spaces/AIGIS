---
name: buffer-qa
description: Validate CRS units, geometry validity, and output layer naming before and after buffer operations.
---

# Buffer QA

Run these checks for any buffer or proximity workflow in QGIS:

1. Verify the input layer CRS uses linear units (meters or feet) rather than geographic degrees (EPSG:4326) before buffering. Reproject or warn the user if the layer is unprojected.
2. Check input geometries for validity (`native:checkvalidity` or geometry inspection) so self-intersections do not break buffer polygons.
3. Confirm whether dissolve, end cap style, and segment count are needed, and place temporary results in scratch layers unless the user requested a saved file.
4. After generating the buffer layer, verify feature count, bounding extent, and non-zero area.
