---
name: inspect-layers
description: Inspect loaded QGIS layers, CRS, geometry types, feature counts, and attribute fields before editing.
---

# Inspect Layers

Check every relevant layer in the active QGIS project before running edits or spatial analysis:

1. Call `get_project_context` to list loaded layers, active layer selection, and project CRS.
2. For each target vector or raster layer, inspect schema, geometry type, field types, extent, and null or invalid geometry counts.
3. Report CRS mismatches, empty layers, or missing fields up front with exact layer names and EPSG codes.
4. Confirm read-only findings before proposing destructive changes or field edits.
