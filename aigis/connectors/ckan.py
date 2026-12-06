"""CKAN open-data portal search connector (e.g., HDX, InaSAFE/regional portals)."""

import json

from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec
from . import http

DEFAULT_CKAN_PORTAL = "https://data.humdata.org"


def register_ckan_tools(registry: ToolRegistry) -> None:
    """Register open_data_search tool."""

    def open_data_search(args: dict) -> dict:
        portal = (args.get("portal") or DEFAULT_CKAN_PORTAL).rstrip("/")
        query = (args.get("query") or "").strip()
        rows = max(1, min(30, int(args.get("rows", 10))))
        if not query:
            raise ToolError("Parameter 'query' is required.")

        raw = http.fetch_with_events(
            f"{portal}/api/3/action/package_search",
            params={"q": query, "rows": str(rows)},
            timeout=45,
        )
        payload = json.loads(raw.decode("utf-8"))
        if not payload.get("success"):
            raise ToolError(f"CKAN API returned success=false from {portal}.")

        results = []
        for pkg in (payload.get("result") or {}).get("results") or []:
            org = (pkg.get("organization") or {}).get("title", "")
            resources = [
                {
                    "name": r.get("name", ""),
                    "format": r.get("format", ""),
                    "url": r.get("url", ""),
                }
                for r in (pkg.get("resources") or [])
                if r.get("url")
            ]
            results.append(
                {
                    "title": pkg.get("title", ""),
                    "organization": org,
                    "resources": resources[:10],
                }
            )
        return {"portal": portal, "query": query, "count": len(results), "packages": results}

    registry.register(
        ToolSpec(
            name="open_data_search",
            description="Search a CKAN open-data portal (default HDX) for geospatial datasets and download URLs.",
            input_schema={
                "type": "object",
                "properties": {
                    "portal": {"type": "string"},
                    "query": {"type": "string"},
                    "rows": {"type": "integer"},
                },
                "required": ["query"],
            },
            handler=open_data_search,
            risk=ToolRisk.READ,
            toolset="connectors",
        )
    )
