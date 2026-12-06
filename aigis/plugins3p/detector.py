"""Third-party QGIS plugin discovery and recommendation."""

import logging

from qgis.core import QgsApplication

from ..tools.registry import ToolRegistry, ToolRisk, ToolSpec

PLUGIN_RECOMMENDATIONS = {
    "routing": ("ORS Tools", "ORS Tools", "Isochrones, routing, and distance matrices via OpenRouteService."),
    "isochrone": ("ORS Tools", "ORS Tools", "Isochrones and travel-time polygons via OpenRouteService."),
    "plot": ("DataPlotly", "Data Plotly", "Interactive D3 charts and scatter/bar/box plots inside QGIS."),
    "chart": ("DataPlotly", "Data Plotly", "Interactive charts inside QGIS."),
    "web map": ("qgis2web", "qgis2web", "Export QGIS projects to Leaflet/OpenLayers/MapLibre web maps."),
    "webmap": ("qgis2web", "qgis2web", "Export QGIS projects to Leaflet/OpenLayers/MapLibre web maps."),
    "basemap": ("QuickMapServices", "QuickMapServices", "Curated catalog of XYZ/WMS basemaps."),
    "3d": ("Qgis2threejs", "Qgis2threejs", "3D terrain and vector visualization in browser."),
    "profile": ("profiletool", "Profile tool", "Interactive elevation profile plotting along lines."),
    "elevasi": ("profiletool", "Profile tool", "Interactive elevation profile plotting along lines."),
    "dem": ("OpenTopography-DEM-Downloader", "OpenTopography DEM Downloader", "Download global DEM datasets directly."),
}


def register_detector_tools(registry: ToolRegistry) -> None:
    """Register list_plugins and suggest_plugin tools."""

    def list_plugins(_args: dict) -> dict:
        try:
            import qgis.utils as qutils

            avail = list(getattr(qutils, "available_plugins", []) or [])
            active = set(getattr(qutils, "active_plugins", []) or [])
        except Exception:
            qutils = None
            avail = []
            active = set()

        reg = QgsApplication.processingRegistry()
        providers = []
        if reg is not None:
            for p in reg.providers():
                providers.append(
                    {
                        "id": p.id(),
                        "name": p.name(),
                        "algorithm_count": len(p.algorithms()),
                    }
                )

        prov_names_lower = {p["name"].lower() for p in providers}
        prov_ids_lower = {p["id"].lower() for p in providers}

        plugins_out = []
        for mod_name in sorted(avail):
            meta_name = mod_name
            version = ""
            desc = ""
            category = ""
            if qutils is not None and hasattr(qutils, "pluginMetadata"):
                try:
                    meta_name = qutils.pluginMetadata(mod_name, "name") or mod_name
                    version = qutils.pluginMetadata(mod_name, "version") or ""
                    desc = qutils.pluginMetadata(mod_name, "description") or ""
                    category = qutils.pluginMetadata(mod_name, "category") or ""
                except Exception as exc:
                    logging.getLogger(__name__).debug("Failed reading metadata for plugin %s: %s", mod_name, exc)
            has_proc = (
                mod_name.lower() in prov_ids_lower
                or meta_name.lower() in prov_names_lower
                or any(mod_name.lower() in pn for pn in prov_names_lower)
            )
            plugins_out.append(
                {
                    "module": mod_name,
                    "name": meta_name,
                    "version": version,
                    "category": category,
                    "active": mod_name in active,
                    "has_processing_provider": has_proc,
                    "description": desc[:200],
                }
            )

        return {
            "plugin_count": len(plugins_out),
            "plugins": plugins_out,
            "processing_providers": providers,
        }

    def suggest_plugin(args: dict) -> dict:
        need = (args.get("need") or "").strip().lower()
        try:
            import qgis.utils as qutils

            avail = {str(p).lower() for p in (getattr(qutils, "available_plugins", []) or [])}
        except Exception:
            avail = set()

        matches = []
        seen = set()
        for kw, (mod_id, display, summary) in PLUGIN_RECOMMENDATIONS.items():
            if not need or kw in need or mod_id.lower() in need:
                if mod_id in seen:
                    continue
                seen.add(mod_id)
                installed = mod_id.lower() in avail or any(
                    mod_id.lower().replace(" ", "_") in a for a in avail
                )
                matches.append(
                    {
                        "plugin": display,
                        "module_hint": mod_id,
                        "installed": installed,
                        "summary": summary,
                        "install_instruction": (
                            "Already installed."
                            if installed
                            else f"Open Plugins -> Manage and Install Plugins -> search '{display}' and click Install."
                        ),
                    }
                )
        return {"need": need, "suggestions": matches}

    registry.register(
        ToolSpec(
            name="list_plugins",
            description="List installed/active QGIS third-party plugins and Processing providers.",
            input_schema={"type": "object", "properties": {}},
            handler=list_plugins,
            risk=ToolRisk.READ,
            toolset="plugins",
        )
    )
    registry.register(
        ToolSpec(
            name="suggest_plugin",
            description="Recommend a QGIS plugin for a given GIS capability and check if it is installed.",
            input_schema={
                "type": "object",
                "properties": {"need": {"type": "string"}},
                "required": ["need"],
            },
            handler=suggest_plugin,
            risk=ToolRisk.READ,
            toolset="plugins",
        )
    )
