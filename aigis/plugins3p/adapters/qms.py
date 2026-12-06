"""QuickMapServices (QMS) data_sources adapter."""

import configparser
import logging
import os
from typing import Optional

from qgis.core import QgsApplication, QgsProject, QgsRasterLayer

from ...connectors.basemaps import add_xyz_layer
from ...tools.journal import TaskJournal
from ...tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec

EXTRA_QMS_DIRS: list[str] = []


def _candidate_qms_dirs(extra_dirs: Optional[list[str]] = None) -> list[str]:
    dirs: list[str] = []
    if extra_dirs:
        dirs.extend(extra_dirs)
    dirs.extend(EXTRA_QMS_DIRS)

    settings_dir = QgsApplication.qgisSettingsDirPath() or ""
    if settings_dir:
        dirs.extend(
            [
                os.path.join(settings_dir, "python", "plugins", "quick_map_services", "data_sources"),
                os.path.join(settings_dir, "QuickMapServices", "data_sources"),
                os.path.join(settings_dir, "QuickMapServices", "Contributed"),
            ]
        )
    return [d for d in dirs if d and os.path.isdir(d)]


def _scan_qms_services(extra_dirs: Optional[list[str]] = None) -> list[dict]:
    services: list[dict] = []
    for base in _candidate_qms_dirs(extra_dirs):
        for root, _subdirs, files in os.walk(base):
            if "metadata.ini" not in files:
                continue
            ini_path = os.path.join(root, "metadata.ini")
            cp = configparser.ConfigParser()
            try:
                cp.read(ini_path, encoding="utf-8")
            except Exception as exc:
                logging.getLogger(__name__).debug("Skipping unreadable QMS file %s: %s", ini_path, exc)
                continue
            if not cp.has_section("general"):
                continue
            sid = cp.get("general", "id", fallback=os.path.basename(root))
            alias = cp.get("general", "alias", fallback=sid)
            if cp.has_section("tms"):
                services.append(
                    {
                        "id": sid,
                        "alias": alias,
                        "type": "tms",
                        "url": cp.get("tms", "url", fallback=""),
                        "zmin": cp.getint("tms", "zmin", fallback=0),
                        "zmax": cp.getint("tms", "zmax", fallback=19),
                    }
                )
            elif cp.has_section("wms"):
                services.append(
                    {
                        "id": sid,
                        "alias": alias,
                        "type": "wms",
                        "url": cp.get("wms", "url", fallback=""),
                        "layers": cp.get("wms", "layers", fallback=""),
                        "format": cp.get("wms", "format", fallback="image/png"),
                        "crs": cp.get("wms", "crs", fallback="EPSG:3857"),
                    }
                )
    return services


def register_qms_tools(registry: ToolRegistry, journal: TaskJournal) -> None:
    """Register qms_search_services and qms_add_service tools."""

    def qms_search_services(args: dict) -> dict:
        query = (args.get("query") or "").strip().lower()
        services = _scan_qms_services()
        if query:
            matches = [
                s
                for s in services
                if query in s["id"].lower() or query in s["alias"].lower()
            ]
        else:
            matches = services
        return {"count": len(matches), "services": matches[:30]}

    def qms_add_service(args: dict) -> dict:
        target_id = (args.get("id") or "").strip()
        if not target_id:
            raise ToolError("Parameter 'id' is required.")
        services = _scan_qms_services()
        if not services:
            raise ToolError(
                "QuickMapServices data_sources not found. Use add_basemap instead."
            )
        match = next(
            (s for s in services if s["id"].lower() == target_id.lower()), None
        )
        if match is None:
            raise ToolError(
                f"QMS service '{target_id}' not found. Run qms_search_services or use add_basemap."
            )

        if match["type"] == "tms":
            layer = add_xyz_layer(
                match["url"],
                match["alias"],
                zmin=match.get("zmin", 0),
                zmax=match.get("zmax", 19),
                at_bottom=True,
            )
        else:
            uri = (
                f"crs={match['crs']}&format={match['format']}"
                f"&layers={match['layers']}&styles=&url={match['url']}"
            )
            layer = QgsRasterLayer(uri, match["alias"], "wms")
            if not layer.isValid():
                raise ToolError(f"Failed to load QMS WMS layer '{match['alias']}'.")
            QgsProject.instance().addMapLayer(layer)

        lid = layer.id()
        journal.record(
            f"Remove QMS layer '{layer.name()}'",
            lambda layer_id=lid: QgsProject.instance().removeMapLayer(layer_id),
        )
        return {"id": lid, "name": layer.name(), "qms_id": match["id"]}

    registry.register(
        ToolSpec(
            name="qms_search_services",
            description="Search QuickMapServices (QMS) basemap catalog installed in QGIS.",
            input_schema={
                "type": "object",
                "properties": {"query": {"type": "string"}},
            },
            handler=qms_search_services,
            risk=ToolRisk.READ,
            toolset="plugins",
        )
    )
    registry.register(
        ToolSpec(
            name="qms_add_service",
            description="Add a QuickMapServices layer by service ID.",
            input_schema={
                "type": "object",
                "properties": {"id": {"type": "string"}},
                "required": ["id"],
            },
            handler=qms_add_service,
            risk=ToolRisk.REVERSIBLE,
            toolset="plugins",
        )
    )
