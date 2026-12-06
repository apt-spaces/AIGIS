"""SQL queries over active QGIS project layers via Virtual Layers."""

import urllib.parse

from qgis.core import QgsProject, QgsVectorLayer

from ..tools.journal import TaskJournal
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec


def register_virtual_tools(registry: ToolRegistry, journal: TaskJournal) -> None:
    """Register virtual_layer_query tool."""

    def virtual_layer_query(args: dict) -> dict:
        sql = (args.get("sql") or "").strip()
        layer_name = (args.get("layer_name") or "virtual_query").strip()
        if not sql:
            raise ToolError("Parameter 'sql' is required.")

        uri = "?query=" + urllib.parse.quote(sql)
        layer = QgsVectorLayer(uri, layer_name, "virtual")
        if not layer.isValid():
            raise ToolError(f"Virtual layer SQL is invalid: {sql}")

        QgsProject.instance().addMapLayer(layer)
        lid = layer.id()
        journal.record(
            f"Remove virtual layer '{layer.name()}'",
            lambda layer_id=lid: QgsProject.instance().removeMapLayer(layer_id),
        )
        return {
            "id": lid,
            "name": layer.name(),
            "feature_count": layer.featureCount(),
            "fields": [f.name() for f in layer.fields()],
        }

    registry.register(
        ToolSpec(
            name="virtual_layer_query",
            description="Run an SQL query over currently loaded QGIS project layers as a Virtual Layer.",
            input_schema={
                "type": "object",
                "properties": {
                    "sql": {"type": "string"},
                    "layer_name": {"type": "string"},
                },
                "required": ["sql"],
            },
            handler=virtual_layer_query,
            risk=ToolRisk.REVERSIBLE,
            toolset="database",
        )
    )
