"""OGC WMS/WMTS/WFS, XYZ, and ArcGIS REST service connectors."""

from qgis.PyQt.QtXml import QDomDocument
from qgis.core import QgsProject, QgsRasterLayer, QgsVectorLayer

from ..tools.journal import TaskJournal
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec
from . import http
from .basemaps import add_xyz_layer


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[-1]
    if ":" in tag:
        return tag.split(":", 1)[-1]
    return tag


def _elem_local_name(elem) -> str:
    return elem.localName() or _local_tag(elem.tagName())


def _iter_elements(root):
    """Yield root and all descendant QDomElements in document order."""
    stack = [root]
    while stack:
        elem = stack.pop()
        if elem.isNull():
            continue
        yield elem
        children = []
        node = elem.firstChildElement()
        while not node.isNull():
            children.append(node)
            node = node.nextSiblingElement()
        stack.extend(reversed(children))


def parse_ows_capabilities(xml_bytes: bytes, service: str) -> list[dict]:
    """Parse WMS or WFS GetCapabilities XML into a list of layer descriptors."""
    doc = QDomDocument()
    parsed = doc.setContent(xml_bytes, True)
    ok = parsed[0] if isinstance(parsed, tuple) else bool(parsed)
    if not ok:
        err = parsed[1] if isinstance(parsed, tuple) and len(parsed) > 1 else "malformed XML"
        raise ToolError(f"Invalid {service} GetCapabilities XML: {err}")

    root = doc.documentElement()
    if root.isNull():
        raise ToolError(f"Invalid {service} GetCapabilities XML: empty document")

    svc = (service or "WMS").strip().upper()
    layers: list[dict] = []

    if svc in ("WMS", "WMTS"):
        target_tag = "Layer"
        crs_tags = ("CRS", "SRS")
    elif svc == "WFS":
        target_tag = "FeatureType"
        crs_tags = ("DefaultCRS", "DefaultSRS", "SRS", "OtherCRS")
    else:
        raise ToolError(f"Unsupported OWS service '{service}'. Use WMS or WFS.")

    for elem in _iter_elements(root):
        if _elem_local_name(elem) != target_tag:
            continue
        name = ""
        title = ""
        crs_list: list[str] = []
        child = elem.firstChildElement()
        while not child.isNull():
            ctag = _elem_local_name(child)
            text = (child.text() or "").strip()
            if ctag == "Name" and text:
                name = text
            elif ctag == "Title" and text:
                title = text
            elif ctag in crs_tags and text:
                crs_list.append(text)
            child = child.nextSiblingElement()
        if name:
            layers.append({"name": name, "title": title or name, "crs": crs_list[:5]})

    return layers


def register_ows_tools(registry: ToolRegistry, journal: TaskJournal) -> None:
    """Register list_ows_layers and add_ows_layer tools."""

    def list_ows_layers(args: dict) -> dict:
        url = (args.get("url") or "").strip()
        service = (args.get("service") or "WMS").strip().upper()
        if not url:
            raise ToolError("Parameter 'url' is required.")

        raw = http.fetch_with_events(
            url,
            params={"SERVICE": service, "REQUEST": "GetCapabilities"},
            timeout=45,
        )
        layers = parse_ows_capabilities(raw, service)
        return {"service": service, "url": url, "count": len(layers), "layers": layers[:100]}

    def add_ows_layer(args: dict) -> dict:
        service = (args.get("service") or "").strip().upper()
        url = (args.get("url") or "").strip()
        layer_name = (args.get("layer") or "").strip()
        crs = (args.get("crs") or "EPSG:3857").strip()
        fmt = (args.get("format") or "image/png").strip()
        display_name = (args.get("title") or layer_name or service).strip()

        if not url or not service:
            raise ToolError("Parameters 'service' and 'url' are required.")

        if service == "XYZ":
            lyr = add_xyz_layer(url, display_name, at_bottom=False)
        elif service in ("WMS", "WMTS"):
            if not layer_name:
                raise ToolError("Parameter 'layer' is required for WMS/WMTS.")
            uri = f"crs={crs}&format={fmt}&layers={layer_name}&styles=&url={url}"
            lyr = QgsRasterLayer(uri, display_name, "wms")
        elif service == "WFS":
            if not layer_name:
                raise ToolError("Parameter 'layer' (typename) is required for WFS.")
            uri = f"url='{url}' typename='{layer_name}' version='auto'"
            lyr = QgsVectorLayer(uri, display_name, "WFS")
        elif service == "ARCGIS_FEATURE":
            lyr = QgsVectorLayer(f"url='{url}'", display_name, "arcgisfeatureserver")
        elif service == "ARCGIS_MAP":
            lyr = QgsRasterLayer(f"url='{url}'", display_name, "arcgismapserver")
        else:
            raise ToolError(
                f"Unsupported service '{service}'. Use WMS, WMTS, WFS, XYZ, ARCGIS_FEATURE, or ARCGIS_MAP."
            )

        if not lyr.isValid():
            raise ToolError(
                f"Failed to load {service} layer '{display_name}' from {url}."
            )

        if service != "XYZ":
            QgsProject.instance().addMapLayer(lyr)

        lid = lyr.id()
        journal.record(
            f"Remove {service} layer '{lyr.name()}'",
            lambda layer_id=lid: QgsProject.instance().removeMapLayer(layer_id),
        )
        return {"id": lid, "name": lyr.name(), "service": service}

    registry.register(
        ToolSpec(
            name="list_ows_layers",
            description="Fetch and parse WMS or WFS GetCapabilities to list available remote layers.",
            input_schema={
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "service": {"type": "string", "description": "WMS or WFS."},
                },
                "required": ["url", "service"],
            },
            handler=list_ows_layers,
            risk=ToolRisk.READ,
            toolset="connectors",
        )
    )
    registry.register(
        ToolSpec(
            name="add_ows_layer",
            description="Add a WMS, WMTS, WFS, XYZ, ArcGIS FeatureServer, or ArcGIS MapServer layer to QGIS.",
            input_schema={
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                    "url": {"type": "string"},
                    "layer": {"type": "string"},
                    "crs": {"type": "string"},
                    "format": {"type": "string"},
                    "title": {"type": "string"},
                },
                "required": ["service", "url"],
            },
            handler=add_ows_layer,
            risk=ToolRisk.REVERSIBLE,
            toolset="connectors",
        )
    )
