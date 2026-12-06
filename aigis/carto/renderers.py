"""Vector symbology tools (single, categorized, graduated, rule-based, opacity)."""

import logging

from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsClassificationEqualInterval,
    QgsClassificationJenks,
    QgsClassificationPrettyBreaks,
    QgsClassificationQuantile,
    QgsClassificationStandardDeviation,
    QgsGraduatedSymbolRenderer,
    QgsProject,
    QgsRendererCategory,
    QgsRuleBasedRenderer,
    QgsSingleSymbolRenderer,
    QgsStyle,
    QgsSymbol,
    QgsVectorLayer,
)

from ..tools.core_read import _find_layer
from ..tools.journal import TaskJournal
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec
from .style_utils import restore_style, snapshot_style


def _get_color_ramp(name: str, invert: bool = False):
    style = QgsStyle.defaultStyle()
    ramp = style.colorRamp(name)
    if ramp is None:
        names = style.colorRampNames()[:12]
        raise ToolError(f"Color ramp '{name}' not found. Examples: {names}")
    if invert and hasattr(ramp, "invert"):
        ramp.invert()
    return ramp


def _apply_and_record(
    layer: QgsVectorLayer,
    renderer,
    description: str,
    iface,
    journal: TaskJournal,
) -> None:
    prev_xml = snapshot_style(layer)
    layer.setRenderer(renderer)
    layer.triggerRepaint()
    if iface is not None:
        try:
            ltv = iface.layerTreeView()
            if ltv is not None:
                ltv.refreshLayerSymbology(layer.id())
        except Exception as exc:
            logging.getLogger(__name__).debug("Failed to refresh vector layer symbology: %s", exc)
    lid = layer.id()
    journal.record(
        description,
        lambda layer_id=lid, xml=prev_xml: restore_style(layer_id, xml, iface),
    )


def register_renderer_tools(
    registry: ToolRegistry, iface, journal: TaskJournal
) -> None:
    """Register vector symbology and opacity tools."""

    def set_single_symbol(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsVectorLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a vector layer.")

        sym = QgsSymbol.defaultSymbol(layer.geometryType())
        if sym is None:
            raise ToolError("Layer has no geometry symbol.")
        if args.get("color"):
            sym.setColor(QColor(str(args["color"])))
        if args.get("outline_color") and sym.symbolLayerCount() > 0:
            sl = sym.symbolLayer(0)
            if hasattr(sl, "setStrokeColor"):
                sl.setStrokeColor(QColor(str(args["outline_color"])))
        if args.get("size_or_width") is not None:
            val = float(args["size_or_width"])
            if hasattr(sym, "setSize"):
                sym.setSize(val)
            elif hasattr(sym, "setWidth"):
                sym.setWidth(val)
        if args.get("opacity") is not None:
            sym.setOpacity(max(0.0, min(1.0, float(args["opacity"]))))

        _apply_and_record(
            layer,
            QgsSingleSymbolRenderer(sym),
            f"Restore style of '{layer.name()}'",
            iface,
            journal,
        )
        return {"layer": layer.name(), "renderer": "singleSymbol"}

    def set_categorized_style(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsVectorLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a vector layer.")
        field = (args.get("field") or "").strip()
        ramp_name = (args.get("ramp") or "Spectral").strip()
        if not field:
            raise ToolError("Parameter 'field' is required.")

        idx = layer.fields().indexFromName(field)
        if idx == -1:
            raise ToolError(f"Field '{field}' not found on '{layer.name()}'.")

        unique_vals = sorted(
            layer.uniqueValues(idx), key=lambda v: (v is None, str(v))
        )[:50]
        ramp = _get_color_ramp(ramp_name)
        categories = []
        n = max(1, len(unique_vals) - 1)
        for i, val in enumerate(unique_vals):
            sym = QgsSymbol.defaultSymbol(layer.geometryType())
            sym.setColor(ramp.color(i / n if len(unique_vals) > 1 else 0.5))
            categories.append(QgsRendererCategory(val, sym, str(val)))

        renderer = QgsCategorizedSymbolRenderer(field, categories)
        _apply_and_record(
            layer,
            renderer,
            f"Restore style of '{layer.name()}'",
            iface,
            journal,
        )
        return {
            "layer": layer.name(),
            "renderer": "categorizedSymbol",
            "field": field,
            "categories": len(categories),
        }

    def set_graduated_style(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsVectorLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a vector layer.")
        expr = (args.get("field_or_expression") or "").strip()
        if not expr:
            raise ToolError("Parameter 'field_or_expression' is required.")
        classes = max(2, min(20, int(args.get("classes", 5))))
        method_key = (args.get("method") or "jenks").strip().lower()
        ramp_name = (args.get("ramp") or "YlOrRd").strip()
        invert = bool(args.get("invert", False))

        methods = {
            "jenks": QgsClassificationJenks,
            "quantile": QgsClassificationQuantile,
            "equal": QgsClassificationEqualInterval,
            "pretty": QgsClassificationPrettyBreaks,
            "stddev": QgsClassificationStandardDeviation,
        }
        if method_key not in methods:
            raise ToolError(
                f"Unknown classification method '{method_key}'. Use: {list(methods.keys())}"
            )

        ramp = _get_color_ramp(ramp_name, invert=invert)
        renderer = QgsGraduatedSymbolRenderer(expr)
        renderer.setSourceSymbol(QgsSymbol.defaultSymbol(layer.geometryType()))
        renderer.setClassificationMethod(methods[method_key]())
        renderer.updateClasses(layer, classes)
        renderer.updateColorRamp(ramp)

        _apply_and_record(
            layer,
            renderer,
            f"Restore style of '{layer.name()}'",
            iface,
            journal,
        )
        return {
            "layer": layer.name(),
            "renderer": "graduatedSymbol",
            "method": method_key,
            "classes": len(renderer.ranges()),
        }

    def set_rule_based_style(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsVectorLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a vector layer.")
        rules = args.get("rules") or []
        if not rules:
            raise ToolError("Parameter 'rules' must be a non-empty list.")

        root_rule = QgsRuleBasedRenderer.Rule(None)
        for item in rules:
            sym = QgsSymbol.defaultSymbol(layer.geometryType())
            if item.get("color"):
                sym.setColor(QColor(str(item["color"])))
            rule = QgsRuleBasedRenderer.Rule(sym)
            rule.setLabel(str(item.get("label") or item.get("expression") or "Rule"))
            rule.setFilterExpression(str(item.get("expression") or ""))
            root_rule.appendChild(rule)

        renderer = QgsRuleBasedRenderer(root_rule)
        _apply_and_record(
            layer,
            renderer,
            f"Restore style of '{layer.name()}'",
            iface,
            journal,
        )
        return {
            "layer": layer.name(),
            "renderer": "RuleRenderer",
            "rule_count": len(rules),
        }

    def set_layer_opacity(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        opacity = max(0.0, min(1.0, float(args.get("opacity", 1.0))))
        prev_opacity = float(layer.opacity())
        layer.setOpacity(opacity)
        layer.triggerRepaint()
        lid = layer.id()

        def _undo(layer_id=lid, prev=prev_opacity):
            lyr = QgsProject.instance().mapLayer(layer_id)
            if lyr is not None:
                lyr.setOpacity(prev)
                lyr.triggerRepaint()

        journal.record(f"Restore opacity of '{layer.name()}'", _undo)
        return {"layer": layer.name(), "opacity": opacity, "previous": prev_opacity}

    registry.register(
        ToolSpec(
            name="set_single_symbol",
            description="Style a vector layer with a uniform single symbol (color, outline, size/width, opacity).",
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "color": {"type": "string"},
                    "outline_color": {"type": "string"},
                    "size_or_width": {"type": "number"},
                    "opacity": {"type": "number"},
                },
                "required": ["layer"],
            },
            handler=set_single_symbol,
            risk=ToolRisk.REVERSIBLE,
            toolset="cartography",
        )
    )
    registry.register(
        ToolSpec(
            name="set_categorized_style",
            description="Style a vector layer using categorized unique values from a field.",
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "field": {"type": "string"},
                    "ramp": {"type": "string"},
                },
                "required": ["layer", "field"],
            },
            handler=set_categorized_style,
            risk=ToolRisk.REVERSIBLE,
            toolset="cartography",
        )
    )
    registry.register(
        ToolSpec(
            name="set_graduated_style",
            description="Style a vector layer using graduated numeric classes (jenks, quantile, equal, pretty, stddev).",
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "field_or_expression": {"type": "string"},
                    "classes": {"type": "integer"},
                    "method": {"type": "string"},
                    "ramp": {"type": "string"},
                    "invert": {"type": "boolean"},
                },
                "required": ["layer", "field_or_expression"],
            },
            handler=set_graduated_style,
            risk=ToolRisk.REVERSIBLE,
            toolset="cartography",
        )
    )
    registry.register(
        ToolSpec(
            name="set_rule_based_style",
            description="Style a vector layer with custom rule-based filter expressions and colors.",
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "rules": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "label": {"type": "string"},
                                "expression": {"type": "string"},
                                "color": {"type": "string"},
                            },
                            "required": ["expression", "color"],
                        },
                    },
                },
                "required": ["layer", "rules"],
            },
            handler=set_rule_based_style,
            risk=ToolRisk.REVERSIBLE,
            toolset="cartography",
        )
    )
    registry.register(
        ToolSpec(
            name="set_layer_opacity",
            description="Set a layer's opacity (0.0 to 1.0).",
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "opacity": {"type": "number"},
                },
                "required": ["layer", "opacity"],
            },
            handler=set_layer_opacity,
            risk=ToolRisk.REVERSIBLE,
            toolset="cartography",
        )
    )
