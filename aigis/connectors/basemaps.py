"""Built-in XYZ basemap catalog and bottom-of-tree loader."""

import json
import os

from qgis.core import QgsDataSourceUri, QgsProject, QgsRasterLayer

from ..tools.journal import TaskJournal
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec


def load_basemap_catalog() -> dict:
    path = os.path.join(os.path.dirname(__file__), "basemaps.json")
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def add_xyz_layer(
    url_template: str,
    title: str,
    zmin: int = 0,
    zmax: int = 19,
    at_bottom: bool = True,
) -> QgsRasterLayer:
    """Create and register an XYZ tile layer via QGIS's wms provider."""
    ds_uri = QgsDataSourceUri()
    ds_uri.setParam("type", "xyz")
    ds_uri.setParam("url", url_template)
    ds_uri.setParam("zmin", str(int(zmin)))
    ds_uri.setParam("zmax", str(int(zmax)))
    uri = bytes(ds_uri.encodedUri()).decode("utf-8")
    layer = QgsRasterLayer(uri, title, "wms")
    if not layer.isValid():
        raise ToolError(f"Failed to create XYZ basemap layer '{title}'.")

    project = QgsProject.instance()
    if at_bottom:
        project.addMapLayer(layer, False)
        root = project.layerTreeRoot()
        if root is not None:
            root.insertLayer(len(root.children()), layer)
        else:
            project.addMapLayer(layer, True)
    else:
        project.addMapLayer(layer, True)
    return layer


def register_basemap_tools(registry: ToolRegistry, journal: TaskJournal) -> None:
    """Register list_basemaps and add_basemap tools."""

    def list_basemaps(_args: dict) -> dict:
        cat = load_basemap_catalog()
        return {
            "basemaps": [
                {"name": k, "title": v["title"], "zmin": v["zmin"], "zmax": v["zmax"]}
                for k, v in cat.items()
            ]
        }

    def add_basemap(args: dict) -> dict:
        key = (args.get("name") or "").strip().lower()
        cat = load_basemap_catalog()
        if key not in cat:
            raise ToolError(
                f"Unknown basemap '{key}'. Available: {list(cat.keys())}"
            )
        entry = cat[key]
        layer = add_xyz_layer(
            entry["url"],
            entry["title"],
            zmin=entry.get("zmin", 0),
            zmax=entry.get("zmax", 19),
            at_bottom=True,
        )
        lid = layer.id()
        journal.record(
            f"Remove basemap '{layer.name()}'",
            lambda layer_id=lid: QgsProject.instance().removeMapLayer(layer_id),
        )
        return {"id": lid, "name": layer.name(), "basemap_key": key}

    registry.register(
        ToolSpec(
            name="list_basemaps",
            description="List built-in XYZ basemap presets available for add_basemap.",
            input_schema={"type": "object", "properties": {}},
            handler=list_basemaps,
            risk=ToolRisk.READ,
            toolset="connectors",
        )
    )
    registry.register(
        ToolSpec(
            name="add_basemap",
            description=(
                "Add a built-in XYZ basemap at the bottom of the QGIS layer tree "
                "(osm_standard, esri_world_imagery, esri_world_topo, opentopomap, "
                "carto_positron, carto_dark)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Basemap key."}
                },
                "required": ["name"],
            },
            handler=add_basemap,
            risk=ToolRisk.REVERSIBLE,
            toolset="connectors",
        )
    )
