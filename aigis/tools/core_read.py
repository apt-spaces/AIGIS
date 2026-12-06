"""Core read-only QGIS project inspection tools."""

import logging

from qgis.PyQt.QtCore import QByteArray, QDate, QDateTime, QTime, Qt
from qgis.core import (
    QgsExpression,
    QgsFeatureRequest,
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
    QgsWkbTypes,
)

from .registry import ToolError, ToolRegistry, ToolRisk, ToolSpec


def _to_jsonable(value):
    """Convert QGIS/Qt values into JSON-serializable Python types."""
    if value is None:
        return None
    if hasattr(value, "isNull") and callable(value.isNull):
        try:
            if value.isNull():
                return None
        except Exception as exc:
            logging.getLogger(__name__).debug("isNull() check failed: %s", exc)
    if isinstance(value, (QDateTime, QDate, QTime)):
        return value.toString(Qt.DateFormat.ISODate)
    if isinstance(value, QByteArray):
        return bytes(value).decode("utf-8", errors="replace")[:200]
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")[:200]
    if isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, list):
        return [_to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _to_jsonable(v) for k, v in value.items()}
    return str(value)


def _find_layer(layer_ref: str):
    """Find a layer in the active QGIS project by ID or name."""
    if not layer_ref or not isinstance(layer_ref, str):
        raise ToolError("Parameter 'layer' must be a non-empty string.")

    layers = QgsProject.instance().mapLayers()
    if layer_ref in layers:
        return layers[layer_ref]

    for layer in layers.values():
        if layer.name() == layer_ref:
            return layer

    ref_lower = layer_ref.lower()
    for layer in layers.values():
        if layer.name().lower() == ref_lower:
            return layer

    available = [layer.name() for layer in layers.values()]
    raise ToolError(
        f"Layer '{layer_ref}' not found. Available layers: {available}"
    )


def _rect_to_dict(rect) -> dict:
    """Serialize a QgsRectangle into a plain dictionary."""
    return {
        "xmin": rect.xMinimum(),
        "ymin": rect.yMinimum(),
        "xmax": rect.xMaximum(),
        "ymax": rect.yMaximum(),
    }


def register_core_read_tools(registry: ToolRegistry, iface) -> None:
    """Register the core read-only QGIS inspection tools."""

    def get_canvas_extent(_args: dict) -> dict:
        canvas = iface.mapCanvas() if iface is not None else None
        if canvas is None:
            return {"available": False}
        ext = canvas.extent()
        crs = canvas.mapSettings().destinationCrs()
        return {
            "available": True,
            "xmin": ext.xMinimum(),
            "ymin": ext.yMinimum(),
            "xmax": ext.xMaximum(),
            "ymax": ext.yMaximum(),
            "crs": crs.authid() if crs.isValid() else "",
            "scale": canvas.scale(),
        }

    def get_project_context(args: dict) -> dict:
        detail = str((args or {}).get("detail") or "summary").strip().lower()
        project = QgsProject.instance()
        root = project.layerTreeRoot()
        crs = project.crs()

        all_layers = list(project.mapLayers().values())
        truncated = detail != "full" and len(all_layers) > 50
        target_layers = all_layers[:50] if detail != "full" else all_layers

        layer_items = []
        for layer in target_layers:
            tree_node = root.findLayer(layer.id()) if root is not None else None
            visible = bool(tree_node.isVisible()) if tree_node is not None else True
            item = {
                "id": layer.id(),
                "name": layer.name(),
                "crs": layer.crs().authid() if layer.crs().isValid() else "",
                "visible": visible,
            }
            if isinstance(layer, QgsVectorLayer):
                item["type"] = "vector"
                item["geometry_type"] = QgsWkbTypes.displayString(layer.wkbType())
                item["feature_count"] = layer.featureCount()
                item["selected_count"] = layer.selectedFeatureCount()
            elif isinstance(layer, QgsRasterLayer):
                item["type"] = "raster"
            else:
                item["type"] = "other"
            layer_items.append(item)

        layouts = []
        manager = project.layoutManager()
        if manager is not None:
            layouts = [layout.name() for layout in manager.printLayouts()]

        return {
            "title": project.title(),
            "file_path": project.fileName(),
            "crs": {
                "authid": crs.authid() if crs.isValid() else "",
                "description": crs.description() if crs.isValid() else "",
            },
            "canvas_extent": get_canvas_extent({}),
            "layer_count": len(all_layers),
            "truncated": truncated,
            "layers": layer_items,
            "layouts": layouts,
        }

    def get_layer_schema(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        crs = layer.crs()
        info = {
            "id": layer.id(),
            "name": layer.name(),
            "crs": crs.authid() if crs.isValid() else "",
            "extent": _rect_to_dict(layer.extent()),
            "source": layer.source(),
        }
        if isinstance(layer, QgsVectorLayer):
            info["type"] = "vector"
            info["geometry_type"] = QgsWkbTypes.displayString(layer.wkbType())
            info["feature_count"] = layer.featureCount()
            info["fields"] = [
                {
                    "name": field.name(),
                    "type_name": field.typeName(),
                    "length": field.length(),
                    "precision": field.precision(),
                    "comment": field.comment(),
                }
                for field in layer.fields()
            ]
        elif isinstance(layer, QgsRasterLayer):
            info["type"] = "raster"
            info["width"] = layer.width()
            info["height"] = layer.height()
            info["band_count"] = layer.bandCount()
            info["data_provider"] = layer.dataProvider().name() if layer.dataProvider() else ""
        else:
            info["type"] = "other"
        return info

    def get_layer_features(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsVectorLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a vector layer.")

        raw_limit = args.get("limit", 20)
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError) as exc:
            raise ToolError(f"Invalid 'limit': {raw_limit}") from exc
        limit = max(1, min(100, limit))

        only_selected = bool(args.get("only_selected", False))
        filter_expr = args.get("filter_expression")

        request = QgsFeatureRequest()
        request.setLimit(limit)
        if filter_expr:
            expr = QgsExpression(str(filter_expr))
            if expr.hasParserError():
                raise ToolError(
                    f"Invalid filter_expression: {expr.parserErrorString()}"
                )
            request.setFilterExpression(str(filter_expr))

        field_names = [f.name() for f in layer.fields()]
        iterator = (
            layer.getSelectedFeatures(request)
            if only_selected
            else layer.getFeatures(request)
        )

        features = []
        for feat in iterator:
            attrs = {
                name: _to_jsonable(feat[name])
                for name in field_names
            }
            bbox = None
            if feat.hasGeometry() and not feat.geometry().isNull():
                bbox = _rect_to_dict(feat.geometry().boundingBox())
            features.append(
                {
                    "id": feat.id(),
                    "attributes": attrs,
                    "bbox": bbox,
                }
            )

        return {
            "layer": layer.name(),
            "total_count": layer.featureCount(),
            "returned_count": len(features),
            "features": features,
        }

    registry.register(
        ToolSpec(
            name="get_project_context",
            description=(
                "Read active QGIS project metadata: title, file path, CRS, "
                "canvas extent, layers (id, name, type, geometry, CRS, "
                "feature count, visibility), and print layouts. Use detail='full' "
                "if there are more than 50 layers."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "detail": {
                        "type": "string",
                        "description": "'summary' (default, max 50 layers) or 'full'.",
                    }
                },
            },
            handler=get_project_context,
            risk=ToolRisk.READ,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="get_canvas_extent",
            description="Get the current QGIS map canvas extent, CRS, and scale.",
            input_schema={"type": "object", "properties": {}},
            handler=get_canvas_extent,
            risk=ToolRisk.READ,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="get_layer_schema",
            description=(
                "Inspect a layer's schema and metadata: CRS, extent, source, "
                "vector fields/geometry type, or raster dimensions/bands."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {
                        "type": "string",
                        "description": "Layer ID or layer name.",
                    }
                },
                "required": ["layer"],
            },
            handler=get_layer_schema,
            risk=ToolRisk.READ,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="get_layer_features",
            description=(
                "Sample features and attributes from a vector layer, optionally "
                "filtered by a QGIS expression or restricted to selected features."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {
                        "type": "string",
                        "description": "Vector layer ID or layer name.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of features to return (1-100, default 20).",
                    },
                    "only_selected": {
                        "type": "boolean",
                        "description": "If true, return only currently selected features.",
                    },
                    "filter_expression": {
                        "type": "string",
                        "description": "Optional QGIS expression to filter features.",
                    },
                },
                "required": ["layer"],
            },
            handler=get_layer_features,
            risk=ToolRisk.READ,
            toolset="core",
        )
    )
