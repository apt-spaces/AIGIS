"""Style snapshot and restore helpers for cartography Undo."""

import logging

from qgis.PyQt.QtXml import QDomDocument
from qgis.core import QgsProject


def snapshot_style(layer) -> str:
    """Export a layer's current symbology and labeling as QML XML."""
    doc = QDomDocument()
    layer.exportNamedStyle(doc)
    return doc.toString()


def restore_style(layer_id: str, qml_xml: str, iface=None) -> None:
    """Restore a layer's QML style and refresh canvas/legend."""
    layer = QgsProject.instance().mapLayer(layer_id)
    if layer is None:
        return
    if qml_xml:
        doc = QDomDocument()
        if doc.setContent(qml_xml):
            layer.importNamedStyle(doc)
    layer.triggerRepaint()
    if iface is not None:
        try:
            ltv = iface.layerTreeView()
            if ltv is not None:
                ltv.refreshLayerSymbology(layer_id)
        except Exception as exc:
            logging.getLogger(__name__).debug("Failed to refresh restored layer symbology: %s", exc)
