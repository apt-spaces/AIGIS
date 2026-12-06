"""STAC API search and COG asset loading via /vsicurl/."""

import json

from qgis.core import QgsProject, QgsRasterLayer

from ..tools.journal import TaskJournal
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec
from . import http

DEFAULT_STAC_ENDPOINT = "https://earth-search.aws.element84.com/v1"


def register_stac_tools(
    registry: ToolRegistry, iface, journal: TaskJournal
) -> None:
    """Register stac_search and stac_load_asset tools."""
    item_cache: dict[str, dict] = {}

    def stac_search(args: dict) -> dict:
        endpoint = (args.get("endpoint") or DEFAULT_STAC_ENDPOINT).rstrip("/")
        collections = args.get("collections") or ["sentinel-2-l2a"]
        bbox = args.get("bbox")
        if not bbox:
            bbox = http.canvas_bbox_wgs84(iface)
        limit = max(1, min(50, int(args.get("limit", 10))))

        body: dict = {
            "collections": collections,
            "bbox": [float(x) for x in bbox],
            "limit": limit,
            "sortby": [{"field": "properties.datetime", "direction": "desc"}],
        }
        if args.get("datetime"):
            body["datetime"] = str(args["datetime"])
        if args.get("max_cloud") is not None:
            body["query"] = {
                "eo:cloud_cover": {"lt": float(args["max_cloud"])}
            }

        raw = http.fetch_with_events(
            f"{endpoint}/search",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/geo+json"},
            timeout=60,
        )
        fc = json.loads(raw.decode("utf-8"))
        items = []
        for feat in fc.get("features") or []:
            fid = str(feat.get("id", ""))
            if fid:
                item_cache[fid] = feat
            props = feat.get("properties") or {}
            assets = feat.get("assets") or {}
            self_href = ""
            for link in feat.get("links") or []:
                if link.get("rel") == "self":
                    self_href = str(link.get("href", ""))
                    break
            items.append(
                {
                    "id": fid,
                    "datetime": props.get("datetime", ""),
                    "cloud_cover": props.get("eo:cloud_cover"),
                    "assets": {
                        k: str(v.get("href", ""))
                        for k, v in assets.items()
                        if isinstance(v, dict) and v.get("href")
                    },
                    "self_link": self_href,
                }
            )

        return {"endpoint": endpoint, "count": len(items), "items": items}

    def stac_load_asset(args: dict) -> dict:
        item_id = (args.get("item_id") or "").strip()
        item_url = (args.get("item_url") or "").strip()
        asset_key = (args.get("asset") or "visual").strip()
        layer_name = (args.get("layer_name") or "").strip()

        feat = item_cache.get(item_id) if item_id else None
        if feat is None and item_url:
            raw = http.fetch_with_events(
                item_url, headers={"Accept": "application/json"}, timeout=60
            )
            feat = json.loads(raw.decode("utf-8"))

        if feat is None:
            raise ToolError(
                "STAC item not found in cache; run stac_search first or pass item_url."
            )

        assets = feat.get("assets") or {}
        chosen_key = None
        for cand in (asset_key, "visual", "red", "B04", "B02"):
            if cand in assets and isinstance(assets[cand], dict) and assets[cand].get("href"):
                chosen_key = cand
                break
        if chosen_key is None:
            raise ToolError(
                f"Asset '{asset_key}' not found. Available: {list(assets.keys())}"
            )

        href = str(assets[chosen_key]["href"])
        vsicurl = href if href.startswith("/vsicurl/") else f"/vsicurl/{href}"
        display_name = layer_name or f"{feat.get('id', 'stac')}_{chosen_key}"

        layer = QgsRasterLayer(vsicurl, display_name)
        if not layer.isValid():
            raise ToolError(
                f"Failed to load STAC raster asset via {vsicurl}."
            )

        QgsProject.instance().addMapLayer(layer)
        lid = layer.id()
        journal.record(
            f"Remove STAC layer '{display_name}'",
            lambda layer_id=lid: QgsProject.instance().removeMapLayer(layer_id),
        )
        return {
            "id": lid,
            "name": layer.name(),
            "asset": chosen_key,
            "source": vsicurl,
            "crs": layer.crs().authid() if layer.crs().isValid() else "",
        }

    registry.register(
        ToolSpec(
            name="stac_search",
            description="Search a STAC catalog (default Earth Search Sentinel-2 L2A) by bbox, date range, and cloud cover.",
            input_schema={
                "type": "object",
                "properties": {
                    "endpoint": {"type": "string"},
                    "collections": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "bbox": {
                        "type": "array",
                        "items": {"type": "number"},
                    },
                    "datetime": {"type": "string"},
                    "max_cloud": {"type": "number"},
                    "limit": {"type": "integer"},
                },
            },
            handler=stac_search,
            risk=ToolRisk.READ,
            toolset="connectors",
        )
    )
    registry.register(
        ToolSpec(
            name="stac_load_asset",
            description="Stream a COG asset from a STAC item into QGIS via /vsicurl/.",
            input_schema={
                "type": "object",
                "properties": {
                    "item_id": {"type": "string"},
                    "item_url": {"type": "string"},
                    "asset": {"type": "string"},
                    "layer_name": {"type": "string"},
                },
            },
            handler=stac_load_asset,
            risk=ToolRisk.REVERSIBLE,
            toolset="connectors",
        )
    )
