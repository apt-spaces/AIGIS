"""Vector layer labeling tools."""

from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsPalLayerSettings,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)

from ..tools.core_read import _find_layer
from ..tools.journal import TaskJournal
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec
from .style_utils import restore_style, snapshot_style


def register_labeling_tools(
    registry: ToolRegistry, iface, journal: TaskJournal
) -> None:
    """Register set_labels and remove_labels tools."""

    def set_labels(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsVectorLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a vector layer.")

        field_or_expr = (args.get("field_or_expression") or "").strip()
        if not field_or_expr:
            raise ToolError("Parameter 'field_or_expression' is required.")

        prev_xml = snapshot_style(layer)
        settings = QgsPalLayerSettings()
        settings.fieldName = field_or_expr
        settings.isExpression = layer.fields().indexFromName(field_or_expr) == -1

        placement_key = (args.get("placement") or "auto").strip().lower()
        placement_map = {
            "over_point": QgsPalLayerSettings.Placement.OverPoint,
            "around_point": QgsPalLayerSettings.Placement.AroundPoint,
            "line": QgsPalLayerSettings.Placement.Line,
            "curved": QgsPalLayerSettings.Placement.Curved,
            "horizontal": QgsPalLayerSettings.Placement.Horizontal,
        }
        if placement_key in placement_map:
            settings.placement = placement_map[placement_key]

        fmt = QgsTextFormat()
        fmt.setSize(float(args.get("size", 10)))
        fmt.setColor(QColor(str(args.get("color", "#000000"))))

        if bool(args.get("buffer", True)):
            buf = QgsTextBufferSettings()
            buf.setEnabled(True)
            buf.setSize(1.0)
            buf.setColor(QColor(str(args.get("buffer_color", "#ffffff"))))
            fmt.setBuffer(buf)

        settings.setFormat(fmt)
        layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
        layer.setLabelsEnabled(True)
        layer.triggerRepaint()

        lid = layer.id()
        journal.record(
            f"Restore labels on '{layer.name()}'",
            lambda layer_id=lid, xml=prev_xml: restore_style(layer_id, xml, iface),
        )
        return {"layer": layer.name(), "labels_enabled": True, "field": field_or_expr}

    def remove_labels(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsVectorLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a vector layer.")
        prev_xml = snapshot_style(layer)
        layer.setLabelsEnabled(False)
        layer.triggerRepaint()
        lid = layer.id()
        journal.record(
            f"Restore labels on '{layer.name()}'",
            lambda layer_id=lid, xml=prev_xml: restore_style(layer_id, xml, iface),
        )
        return {"layer": layer.name(), "labels_enabled": False}

    registry.register(
        ToolSpec(
            name="set_labels",
            description="Enable and configure labels (font size, color, white halo buffer, placement) on a vector layer.",
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "field_or_expression": {"type": "string"},
                    "size": {"type": "number"},
                    "color": {"type": "string"},
                    "buffer": {"type": "boolean"},
                    "buffer_color": {"type": "string"},
                    "placement": {"type": "string"},
                },
                "required": ["layer", "field_or_expression"],
            },
            handler=set_labels,
            risk=ToolRisk.REVERSIBLE,
            toolset="cartography",
        )
    )
    registry.register(
        ToolSpec(
            name="remove_labels",
            description="Disable labels on a vector layer.",
            input_schema={
                "type": "object",
                "properties": {"layer": {"type": "string"}},
                "required": ["layer"],
            },
            handler=remove_labels,
            risk=ToolRisk.REVERSIBLE,
            toolset="cartography",
        )
    )
