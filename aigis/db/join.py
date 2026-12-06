"""Attribute table join and unjoin tools."""

from qgis.core import QgsProject, QgsVectorLayer, QgsVectorLayerJoinInfo

from ..tools.core_read import _find_layer
from ..tools.journal import TaskJournal
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec


def register_join_tools(registry: ToolRegistry, journal: TaskJournal) -> None:
    """Register join_attributes and remove_join tools."""

    def join_attributes(args: dict) -> dict:
        target = _find_layer(args.get("target_layer", ""))
        join_lyr = _find_layer(args.get("join_layer", ""))
        if not isinstance(target, QgsVectorLayer) or not isinstance(join_lyr, QgsVectorLayer):
            raise ToolError("Both 'target_layer' and 'join_layer' must be vector layers.")

        target_field = (args.get("target_field") or "").strip()
        join_field = (args.get("join_field") or "").strip()
        if not target_field or not join_field:
            raise ToolError("Parameters 'target_field' and 'join_field' are required.")

        prefix = args.get("prefix")
        if prefix is None:
            prefix = f"{join_lyr.name()}_"

        info = QgsVectorLayerJoinInfo()
        info.setJoinLayer(join_lyr)
        info.setTargetFieldName(target_field)
        info.setJoinFieldName(join_field)
        info.setUsingMemoryCache(True)
        info.setPrefix(str(prefix))

        fields = args.get("fields")
        if isinstance(fields, list) and fields:
            info.setJoinFieldNamesSubset([str(f) for f in fields])

        if not target.addJoin(info):
            raise ToolError(
                f"Failed to join '{join_lyr.name()}' onto '{target.name()}'."
            )

        target_id = target.id()
        join_id = join_lyr.id()
        journal.record(
            f"Remove join '{join_lyr.name()}' from '{target.name()}'",
            lambda tid=target_id, jid=join_id: (
                QgsProject.instance().mapLayer(tid).removeJoin(jid)
                if isinstance(QgsProject.instance().mapLayer(tid), QgsVectorLayer)
                else None
            ),
        )
        return {
            "target_layer": target.name(),
            "join_layer": join_lyr.name(),
            "joined_fields": [f.name() for f in target.fields()],
        }

    def remove_join(args: dict) -> dict:
        target = _find_layer(args.get("target_layer", ""))
        join_lyr = _find_layer(args.get("join_layer", ""))
        if not isinstance(target, QgsVectorLayer):
            raise ToolError("'target_layer' must be a vector layer.")

        existing = [j for j in target.vectorJoins() if j.joinLayerId() == join_lyr.id()]
        if not existing:
            raise ToolError(
                f"No join from '{join_lyr.name()}' found on '{target.name()}'."
            )
        saved = existing[0]
        target.removeJoin(join_lyr.id())
        target_id = target.id()
        journal.record(
            f"Restore join '{join_lyr.name()}' on '{target.name()}'",
            lambda tid=target_id, jinfo=saved: (
                QgsProject.instance().mapLayer(tid).addJoin(jinfo)
                if isinstance(QgsProject.instance().mapLayer(tid), QgsVectorLayer)
                else None
            ),
        )
        return {"target_layer": target.name(), "removed_join": join_lyr.name()}

    registry.register(
        ToolSpec(
            name="join_attributes",
            description="Join attributes from a table/vector layer onto a target vector layer by matching key fields.",
            input_schema={
                "type": "object",
                "properties": {
                    "target_layer": {"type": "string"},
                    "join_layer": {"type": "string"},
                    "target_field": {"type": "string"},
                    "join_field": {"type": "string"},
                    "fields": {"type": "array", "items": {"type": "string"}},
                    "prefix": {"type": "string"},
                },
                "required": ["target_layer", "join_layer", "target_field", "join_field"],
            },
            handler=join_attributes,
            risk=ToolRisk.REVERSIBLE,
            toolset="database",
        )
    )
    registry.register(
        ToolSpec(
            name="remove_join",
            description="Remove an existing attribute join from a vector layer.",
            input_schema={
                "type": "object",
                "properties": {
                    "target_layer": {"type": "string"},
                    "join_layer": {"type": "string"},
                },
                "required": ["target_layer", "join_layer"],
            },
            handler=remove_join,
            risk=ToolRisk.REVERSIBLE,
            toolset="database",
        )
    )
