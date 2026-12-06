"""OpenStreetMap Overpass API connector and GeoJSON/GPKG converter."""

import json
import os
from typing import Optional

from qgis.core import (
    QgsCoordinateTransformContext,
    QgsProject,
    QgsVectorFileWriter,
    QgsVectorLayer,
)

from ..tools.core_mutate import _aigis_data_dir
from ..tools.journal import TaskJournal
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec
from . import geocode, http

OVERPASS_URL = "https://overpass-api.de/api/interpreter"

AREA_TAG_KEYS = frozenset(
    {
        "building",
        "landuse",
        "natural",
        "amenity",
        "leisure",
        "tourism",
        "shop",
        "historic",
        "boundary",
        "place",
        "water",
    }
)


def build_overpass_ql(
    tags: dict,
    bbox: list[float],
    element_types: tuple[str, ...] = ("node", "way", "relation"),
    timeout: int = 60,
) -> str:
    """Build an Overpass QL query for *tags* inside WGS84 [minx, miny, maxx, maxy]."""
    if len(bbox) != 4:
        raise ToolError("bbox must be [minx, miny, maxx, maxy] in EPSG:4326.")
    minx, miny, maxx, maxy = bbox
    bbox_str = f"{miny},{minx},{maxy},{maxx}"

    filters = []
    for k, v in (tags or {}).items():
        key = str(k).replace('"', '\\"')
        if v is None or str(v) == "*":
            filters.append(f'["{key}"]')
        else:
            val = str(v).replace('"', '\\"')
            filters.append(f'["{key}"="{val}"]')
    filter_expr = "".join(filters)

    clauses = [f"  {etype}{filter_expr}({bbox_str});" for etype in element_types]
    body = "\n".join(clauses)
    return f"[out:json][timeout:{int(timeout)}];\n(\n{body}\n);\nout geom;"


def _is_area_way(tags: dict, coords: list[list[float]]) -> bool:
    if len(coords) < 4 or coords[0] != coords[-1]:
        return False
    if tags.get("area") == "yes":
        return True
    if tags.get("area") == "no":
        return False
    return any(k in AREA_TAG_KEYS for k in tags.keys())


def overpass_json_to_geojson(data: dict) -> dict[str, dict]:
    """Convert Overpass JSON (`out geom;` or `out body; out skel qt;`) into GeoJSON."""
    elements = data.get("elements") or []
    node_coords: dict[object, list[float]] = {}
    referenced_nodes: set[object] = set()
    for el in elements:
        etype = el.get("type")
        if etype == "node" and "lat" in el and "lon" in el and el.get("id") is not None:
            node_coords[el["id"]] = [float(el["lon"]), float(el["lat"])]
        elif etype == "way" and el.get("nodes"):
            for nid in el["nodes"]:
                referenced_nodes.add(nid)

    points: list[dict] = []
    lines: list[dict] = []
    polygons: list[dict] = []

    for el in elements:
        etype = el.get("type")
        tags = el.get("tags") or {}
        props = {"osm_id": el.get("id"), "osm_type": etype}
        for k, v in tags.items():
            props[str(k)] = v

        if etype == "node" and "lat" in el and "lon" in el:
            if not tags and el.get("id") in referenced_nodes:
                continue
            points.append(
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [float(el["lon"]), float(el["lat"])],
                    },
                    "properties": props,
                }
            )
        elif etype == "way":
            if el.get("geometry"):
                coords = [
                    [float(pt["lon"]), float(pt["lat"])]
                    for pt in el["geometry"]
                    if "lon" in pt and "lat" in pt
                ]
            elif el.get("nodes"):
                coords = [
                    node_coords[nid]
                    for nid in el["nodes"]
                    if nid in node_coords
                ]
            else:
                coords = []
            if len(coords) < 2:
                continue
            if _is_area_way(tags, coords):
                polygons.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "Polygon", "coordinates": [coords]},
                        "properties": props,
                    }
                )
            else:
                lines.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "LineString", "coordinates": coords},
                        "properties": props,
                    }
                )
        elif etype == "relation" and el.get("members"):
            outer_rings = []
            for mem in el["members"]:
                if mem.get("role") == "outer" and mem.get("geometry"):
                    ring = [
                        [float(pt["lon"]), float(pt["lat"])]
                        for pt in mem["geometry"]
                        if "lon" in pt and "lat" in pt
                    ]
                    if len(ring) >= 4 and ring[0] == ring[-1]:
                        outer_rings.append([ring])
            if outer_rings:
                polygons.append(
                    {
                        "type": "Feature",
                        "geometry": {
                            "type": "MultiPolygon",
                            "coordinates": outer_rings,
                        },
                        "properties": props,
                    }
                )

    return {
        "points": {"type": "FeatureCollection", "features": points},
        "lines": {"type": "FeatureCollection", "features": lines},
        "polygons": {"type": "FeatureCollection", "features": polygons},
    }


def _save_geojson_as_gpkg(
    fc: dict, gpkg_path: str, layer_name: str
) -> QgsVectorLayer:
    tmp_json = gpkg_path + f"._{layer_name}.geojson"
    with open(tmp_json, "w", encoding="utf-8") as fh:
        json.dump(fc, fh, ensure_ascii=False)

    mem_src = QgsVectorLayer(tmp_json, layer_name, "ogr")
    if not mem_src.isValid():
        raise ToolError(f"Failed to parse Overpass GeoJSON for '{layer_name}'.")

    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GPKG"
    options.layerName = layer_name
    if os.path.isfile(gpkg_path):
        options.actionOnExistingFile = (
            QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
        )
    else:
        options.actionOnExistingFile = (
            QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile
        )

    err, err_msg, _new_fn, _new_lyr = QgsVectorFileWriter.writeAsVectorFormatV3(
        mem_src, gpkg_path, QgsCoordinateTransformContext(), options
    )
    try:
        os.remove(tmp_json)
    except OSError:
        pass

    if err != QgsVectorFileWriter.WriterError.NoError:
        raise ToolError(f"Failed to write GPKG '{gpkg_path}': {err_msg}")

    uri = f"{gpkg_path}|layername={layer_name}"
    layer = QgsVectorLayer(uri, layer_name, "ogr")
    if not layer.isValid():
        raise ToolError(f"Failed to load GPKG layer '{uri}'.")
    return layer


def register_overpass_tools(
    registry: ToolRegistry, iface, journal: TaskJournal
) -> None:
    """Register osm_download tool."""

    def osm_download(args: dict) -> dict:
        raw_ql = (args.get("overpass_ql") or "").strip()
        tags = args.get("tags") or {}
        place = (args.get("place") or "").strip()
        area = args.get("area", "canvas")
        base_name = (args.get("layer_name") or "osm_data").strip()

        if raw_ql:
            ql = raw_ql
        else:
            if not tags or not isinstance(tags, dict):
                raise ToolError("Provide 'tags' (e.g. {'amenity': 'school'}) or 'overpass_ql'.")
            if place:
                matches = geocode.geocode_place_query(place, limit=1)
                if not matches or not matches[0].get("bbox"):
                    raise ToolError(f"Could not find bounding box for place '{place}'.")
                bbox = matches[0]["bbox"]
            elif isinstance(area, (list, tuple)) and len(area) == 4:
                bbox = [float(x) for x in area]
            else:
                bbox = http.canvas_bbox_wgs84(iface)
            ql = build_overpass_ql(tags, bbox)

        raw = http.fetch_with_events(
            OVERPASS_URL,
            data=f"data={ql}".encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=90,
        )
        data = json.loads(raw.decode("utf-8"))
        collections = overpass_json_to_geojson(data)

        data_dir = _aigis_data_dir()
        gpkg_path = os.path.join(data_dir, f"{base_name}.gpkg")
        loaded = []
        added_ids = []

        for geom_kind in ("points", "lines", "polygons"):
            fc = collections[geom_kind]
            if not fc["features"]:
                continue
            lyr_name = f"{base_name}_{geom_kind}"
            layer = _save_geojson_as_gpkg(fc, gpkg_path, lyr_name)
            QgsProject.instance().addMapLayer(layer)
            added_ids.append(layer.id())
            loaded.append(
                {
                    "id": layer.id(),
                    "name": layer.name(),
                    "geometry_group": geom_kind,
                    "feature_count": layer.featureCount(),
                    "source": gpkg_path,
                }
            )

        if added_ids:
            def _undo(ids=list(added_ids)):
                proj = QgsProject.instance()
                for lid in ids:
                    proj.removeMapLayer(lid)

            journal.record(f"Remove OSM layers '{base_name}'", _undo)

        total = sum(x["feature_count"] for x in loaded)
        out = {
            "gpkg_path": gpkg_path if loaded else None,
            "loaded_layers": loaded,
            "total_features": total,
        }
        if total == 0:
            out["note"] = (
                "No matching OpenStreetMap features were found in this bounding box."
            )
        return out

    registry.register(
        ToolSpec(
            name="osm_download",
            description=(
                "Download OpenStreetMap features via Overpass API by tags and area "
                "(current canvas, [minx,miny,maxx,maxy], or place name), save to "
                "GeoPackage, and load into QGIS."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "tags": {
                        "type": "object",
                        "description": "OSM key/value tags, e.g. {'amenity': 'school'}.",
                    },
                    "area": {
                        "description": "'canvas' (default) or [minx, miny, maxx, maxy] in EPSG:4326."
                    },
                    "place": {
                        "type": "string",
                        "description": "Optional place name to geocode instead of canvas extent.",
                    },
                    "overpass_ql": {
                        "type": "string",
                        "description": "Optional raw Overpass QL query (use 'out geom;' for way/relation geometries).",
                    },
                    "layer_name": {
                        "type": "string",
                        "description": "Base name for the output GeoPackage and layers.",
                    },
                },
            },
            handler=osm_download,
            risk=ToolRisk.REVERSIBLE,
            toolset="connectors",
        )
    )
