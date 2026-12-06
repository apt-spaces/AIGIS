"""Nominatim geocoding connector."""

import json

from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec
from . import http

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


def geocode_place_query(place: str, limit: int = 5) -> list[dict]:
    """Search Nominatim for *place* and return normalized results with WGS84 bbox."""
    q = (place or "").strip()
    if not q:
        raise ToolError("Parameter 'place' is required.")

    raw = http.fetch_with_events(
        NOMINATIM_URL,
        params={"format": "jsonv2", "q": q, "limit": str(max(1, min(10, limit)))},
    )
    items = json.loads(raw.decode("utf-8"))
    results = []
    for item in items:
        bb = item.get("boundingbox") or []
        # Nominatim boundingbox is [south, north, west, east]
        bbox = (
            [float(bb[2]), float(bb[0]), float(bb[3]), float(bb[1])]
            if len(bb) == 4
            else None
        )
        results.append(
            {
                "display_name": item.get("display_name", ""),
                "lat": float(item["lat"]) if "lat" in item else None,
                "lon": float(item["lon"]) if "lon" in item else None,
                "bbox": bbox,
                "type": item.get("type", ""),
            }
        )
    return results


def register_geocode_tools(registry: ToolRegistry) -> None:
    """Register geocode_place tool."""

    def geocode_place(args: dict) -> dict:
        place = (args.get("place") or "").strip()
        limit = int(args.get("limit", 5))
        matches = geocode_place_query(place, limit=limit)
        return {"query": place, "count": len(matches), "matches": matches}

    registry.register(
        ToolSpec(
            name="geocode_place",
            description="Geocode a place name using OpenStreetMap Nominatim to get coordinates and WGS84 bbox.",
            input_schema={
                "type": "object",
                "properties": {
                    "place": {"type": "string", "description": "Place name or address."},
                    "limit": {"type": "integer", "description": "Max results (1-10, default 5)."},
                },
                "required": ["place"],
            },
            handler=geocode_place,
            risk=ToolRisk.READ,
            toolset="connectors",
        )
    )
