"""Core mutating QGIS project, layer, and attribute tools with TaskJournal undo."""

import os
import shutil
import tempfile
from typing import Optional
import urllib.parse
import urllib.request

from qgis.PyQt.QtCore import QMetaType, QVariant
from qgis.PyQt.QtXml import QDomDocument
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsProject,
    QgsRasterLayer,
    QgsReadWriteContext,
    QgsRectangle,
    QgsVectorLayer,
    QgsWkbTypes,
)

from .core_read import _find_layer, _to_jsonable
from .journal import TaskJournal
from .registry import ToolError, ToolRegistry, ToolRisk, ToolSpec

RASTER_EXTENSIONS = frozenset(
    {".tif", ".tiff", ".img", ".vrt", ".asc", ".jp2", ".png", ".jpg", ".jpeg"}
)
SHP_SIDECARS = (".shx", ".dbf", ".prj", ".cpg", ".qpj")


def _make_qgs_field(
    name: str, field_type: str, length: int = 0, precision: int = 0
) -> QgsField:
    """Create a QgsField compatible with both Qt5 and Qt6 PyQGIS builds."""
    key = (field_type or "string").strip().lower()
    meta_map = {
        "string": QMetaType.Type.QString,
        "text": QMetaType.Type.QString,
        "str": QMetaType.Type.QString,
        "integer": QMetaType.Type.Int,
        "int": QMetaType.Type.Int,
        "integer64": QMetaType.Type.LongLong,
        "long": QMetaType.Type.LongLong,
        "double": QMetaType.Type.Double,
        "float": QMetaType.Type.Double,
        "real": QMetaType.Type.Double,
        "date": QMetaType.Type.QDate,
        "boolean": QMetaType.Type.Bool,
        "bool": QMetaType.Type.Bool,
    }
    qvar_map = {
        "string": QVariant.String,
        "text": QVariant.String,
        "str": QVariant.String,
        "integer": QVariant.Int,
        "int": QVariant.Int,
        "integer64": QVariant.LongLong,
        "long": QVariant.LongLong,
        "double": QVariant.Double,
        "float": QVariant.Double,
        "real": QVariant.Double,
        "date": QVariant.Date,
        "boolean": QVariant.Bool,
        "bool": QVariant.Bool,
    }
    if key not in meta_map:
        raise ToolError(
            f"Unsupported field_type '{field_type}'. "
            "Use string, integer, double, date, or boolean."
        )
    try:
        return QgsField(name, meta_map[key], "", length, precision)
    except TypeError:
        return QgsField(name, qvar_map[key], "", length, precision)


def _aigis_data_dir() -> str:
    """Return a writable data directory for copied/downloaded files."""
    proj_file = QgsProject.instance().fileName()
    if proj_file:
        proj_dir = os.path.dirname(proj_file)
        if os.path.isdir(proj_dir):
            data_dir = os.path.join(proj_dir, "aigis_data")
            os.makedirs(data_dir, exist_ok=True)
            return data_dir
    return tempfile.mkdtemp(prefix="aigis_data_")


def _copy_to_aigis_data(src_path: str) -> str:
    """Copy a local geospatial file (and shapefile sidecars) to aigis_data."""
    if not os.path.isfile(src_path):
        raise ToolError(f"File not found: {src_path}")

    dest_dir = _aigis_data_dir()
    src_abs = os.path.abspath(src_path)
    if os.path.abspath(os.path.dirname(src_abs)) == os.path.abspath(dest_dir):
        return src_abs

    base = os.path.basename(src_abs)
    stem, ext = os.path.splitext(base)
    dest_path = os.path.join(dest_dir, base)
    counter = 1
    while os.path.exists(dest_path):
        dest_path = os.path.join(dest_dir, f"{stem}_{counter}{ext}")
        counter += 1

    shutil.copy2(src_abs, dest_path)

    if ext.lower() == ".shp":
        src_stem = os.path.splitext(src_abs)[0]
        dest_stem = os.path.splitext(dest_path)[0]
        for sidecar in SHP_SIDECARS:
            sc_src = src_stem + sidecar
            if os.path.isfile(sc_src):
                shutil.copy2(sc_src, dest_stem + sidecar)

    return dest_path


def _load_file_layer(path: str, name: Optional[str] = None):
    """Load a vector or raster file into the active QGIS project."""
    ext = os.path.splitext(path)[1].lower()
    display_name = name or os.path.splitext(os.path.basename(path))[0]

    if ext in RASTER_EXTENSIONS:
        layer = QgsRasterLayer(path, display_name)
    else:
        layer = QgsVectorLayer(path, display_name, "ogr")

    if not layer.isValid():
        raise ToolError(f"Failed to load valid QGIS layer from: {path}")

    QgsProject.instance().addMapLayer(layer)
    return layer


def copy_and_load_file(
    src_path: str, journal: TaskJournal, name: Optional[str] = None
) -> dict:
    """Copy a local file into aigis_data, load it as a layer, and record Undo."""
    dest_path = _copy_to_aigis_data(src_path)
    layer = _load_file_layer(dest_path, name=name)
    layer_id = layer.id()
    layer_name = layer.name()

    journal.record(
        f"Remove loaded layer '{layer_name}'",
        lambda lid=layer_id: QgsProject.instance().removeMapLayer(lid),
    )
    return {
        "id": layer_id,
        "name": layer_name,
        "source": dest_path,
        "crs": layer.crs().authid() if layer.crs().isValid() else "",
    }


def _snapshot_layer_for_undo(layer) -> dict:
    """Capture enough state to restore a removed layer on Undo."""
    project = QgsProject.instance()
    root = project.layerTreeRoot()
    node = root.findLayer(layer.id()) if root is not None else None
    visible = bool(node.isVisible()) if node is not None else True

    style_doc = QDomDocument()
    layer.exportNamedStyle(style_doc)
    qml_style = style_doc.toString()

    snap = {
        "name": layer.name(),
        "visible": visible,
        "qml_style": qml_style,
        "crs_authid": layer.crs().authid() if layer.crs().isValid() else "",
        "provider_type": layer.providerType() if hasattr(layer, "providerType") else "",
        "source": layer.source(),
    }

    if isinstance(layer, QgsVectorLayer) and layer.providerType() == "memory":
        snap["kind"] = "memory_vector"
        snap["wkb_string"] = QgsWkbTypes.displayString(layer.wkbType())
        snap["fields"] = [QgsField(f) for f in layer.fields()]
        feats = []
        for feat in layer.getFeatures():
            geom_bytes = (
                bytes(feat.geometry().asWkb())
                if (feat.hasGeometry() and not feat.geometry().isNull())
                else None
            )
            feats.append((geom_bytes, list(feat.attributes())))
        snap["features"] = feats
    elif isinstance(layer, QgsVectorLayer):
        snap["kind"] = "vector"
        doc = QDomDocument()
        elem = doc.createElement("maplayer")
        layer.writeLayerXml(elem, doc, QgsReadWriteContext())
        doc.appendChild(elem)
        snap["layer_xml"] = doc.toString()
    elif isinstance(layer, QgsRasterLayer):
        snap["kind"] = "raster"
        doc = QDomDocument()
        elem = doc.createElement("maplayer")
        layer.writeLayerXml(elem, doc, QgsReadWriteContext())
        doc.appendChild(elem)
        snap["layer_xml"] = doc.toString()
    else:
        snap["kind"] = "other"

    return snap


def _restore_layer_from_snapshot(snap: dict) -> None:
    """Restore a previously removed layer from its undo snapshot."""
    project = QgsProject.instance()
    kind = snap.get("kind")
    restored = None

    if kind == "memory_vector":
        wkb_str = snap["wkb_string"]
        crs_auth = snap["crs_authid"]
        uri = f"{wkb_str}?crs={crs_auth}" if crs_auth else wkb_str
        restored = QgsVectorLayer(uri, snap["name"], "memory")
        if snap["fields"]:
            restored.dataProvider().addAttributes(snap["fields"])
            restored.updateFields()
        new_feats = []
        for geom_bytes, attrs in snap["features"]:
            feat = QgsFeature(restored.fields())
            if geom_bytes is not None:
                geom = QgsGeometry()
                geom.fromWkb(geom_bytes)
                feat.setGeometry(geom)
            feat.setAttributes(attrs)
            new_feats.append(feat)
        if new_feats:
            restored.dataProvider().addFeatures(new_feats)
        restored.updateExtents()
    elif kind == "vector":
        restored = QgsVectorLayer(
            snap["source"], snap["name"], snap.get("provider_type") or "ogr"
        )
    elif kind == "raster":
        restored = QgsRasterLayer(
            snap["source"], snap["name"], snap.get("provider_type") or "gdal"
        )

    if restored is None or not restored.isValid():
        raise ToolError(f"Failed to restore layer '{snap.get('name')}' on Undo.")

    project.addMapLayer(restored)

    qml_style = snap.get("qml_style", "")
    if qml_style:
        doc = QDomDocument()
        if doc.setContent(qml_style):
            restored.importNamedStyle(doc)

    root = project.layerTreeRoot()
    node = root.findLayer(restored.id()) if root is not None else None
    if node is not None:
        node.setItemVisibilityChecked(bool(snap.get("visible", True)))


def register_core_mutate_tools(
    registry: ToolRegistry, iface, journal: TaskJournal
) -> None:
    """Register the 13 core mutating layer, project, and attribute tools."""

    def create_scratch_layer(args: dict) -> dict:
        name = (args.get("name") or "").strip()
        if not name:
            raise ToolError("Parameter 'name' is required.")
        geom_type = (args.get("geometry_type") or "Point").strip()
        crs_auth = (args.get("crs") or "EPSG:4326").strip()

        crs_obj = QgsCoordinateReferenceSystem(crs_auth)
        if not crs_obj.isValid():
            raise ToolError(f"Invalid CRS: {crs_auth}")

        uri = f"{geom_type}?crs={crs_obj.authid()}"
        layer = QgsVectorLayer(uri, name, "memory")
        if not layer.isValid():
            raise ToolError(
                f"Failed to create memory layer with geometry_type='{geom_type}'."
            )

        fields_arg = args.get("fields") or []
        if fields_arg:
            qgs_fields = [
                _make_qgs_field(
                    f["name"],
                    f.get("type", "string"),
                    int(f.get("length", 0)),
                    int(f.get("precision", 0)),
                )
                for f in fields_arg
            ]
            layer.dataProvider().addAttributes(qgs_fields)
            layer.updateFields()

        QgsProject.instance().addMapLayer(layer)
        layer_id = layer.id()
        journal.record(
            f"Remove scratch layer '{name}'",
            lambda lid=layer_id: QgsProject.instance().removeMapLayer(lid),
        )
        return {
            "id": layer_id,
            "name": layer.name(),
            "geometry_type": QgsWkbTypes.displayString(layer.wkbType()),
            "crs": layer.crs().authid(),
            "fields": [f.name() for f in layer.fields()],
        }

    def load_layer_from_path(args: dict) -> dict:
        path = (args.get("path") or "").strip()
        if not path:
            raise ToolError("Parameter 'path' is required.")
        return copy_and_load_file(path, journal, name=args.get("name"))

    def load_layer_from_url(args: dict) -> dict:
        url = (args.get("url") or "").strip()
        if not url:
            raise ToolError("Parameter 'url' is required.")
        name = args.get("name")
        clean_path = urllib.parse.urlparse(url).path
        ext = os.path.splitext(clean_path)[1].lower()

        if ext in {".tif", ".tiff", ".vrt"}:
            vsicurl = f"/vsicurl/{url}"
            display_name = name or os.path.basename(clean_path) or "remote_raster"
            layer = QgsRasterLayer(vsicurl, display_name)
            if not layer.isValid():
                raise ToolError(f"Failed to load remote raster via /vsicurl/: {url}")
            QgsProject.instance().addMapLayer(layer)
            lid = layer.id()
            journal.record(
                f"Remove remote raster '{layer.name()}'",
                lambda layer_id=lid: QgsProject.instance().removeMapLayer(layer_id),
            )
            return {
                "id": lid,
                "name": layer.name(),
                "source": vsicurl,
                "crs": layer.crs().authid() if layer.crs().isValid() else "",
            }

        filename = os.path.basename(clean_path) or "downloaded_layer.geojson"
        dest_dir = _aigis_data_dir()
        dest_path = os.path.join(dest_dir, filename)
        scheme = urllib.parse.urlparse(url).scheme.lower()
        if scheme not in ("http", "https"):
            raise ToolError(f"Unsupported URL scheme '{scheme}'; only http/https allowed.")
        opener = urllib.request.build_opener(
            urllib.request.HTTPHandler(),
            urllib.request.HTTPSHandler(),
            urllib.request.ProxyHandler(),
        )
        try:
            with opener.open(url, timeout=60) as resp:
                data = resp.read()
        except Exception as exc:
            raise ToolError(f"Failed to download URL '{url}': {exc}") from exc

        with open(dest_path, "wb") as fh:
            fh.write(data)

        layer = _load_file_layer(dest_path, name=name)
        lid = layer.id()
        journal.record(
            f"Remove downloaded layer '{layer.name()}'",
            lambda layer_id=lid: QgsProject.instance().removeMapLayer(layer_id),
        )
        return {
            "id": lid,
            "name": layer.name(),
            "source": dest_path,
            "crs": layer.crs().authid() if layer.crs().isValid() else "",
        }

    def remove_layer(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        snap = _snapshot_layer_for_undo(layer)
        layer_id = layer.id()
        layer_name = layer.name()
        QgsProject.instance().removeMapLayer(layer_id)
        journal.record(
            f"Restore removed layer '{layer_name}'",
            lambda s=snap: _restore_layer_from_snapshot(s),
        )
        return {"removed": layer_name, "id": layer_id}

    def rename_layer(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        new_name = (args.get("new_name") or "").strip()
        if not new_name:
            raise ToolError("Parameter 'new_name' must be non-empty.")
        old_name = layer.name()
        layer_id = layer.id()
        layer.setName(new_name)

        def _undo(lid=layer_id, prev=old_name):
            lyr = QgsProject.instance().mapLayer(lid)
            if lyr is not None:
                lyr.setName(prev)

        journal.record(f"Rename layer back to '{old_name}'", _undo)
        return {"id": layer_id, "old_name": old_name, "new_name": new_name}

    def set_layer_visibility(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        visible = bool(args.get("visible", True))
        root = QgsProject.instance().layerTreeRoot()
        node = root.findLayer(layer.id()) if root is not None else None
        if node is None:
            raise ToolError(f"Layer tree node not found for '{layer.name()}'.")
        old_visible = bool(node.isVisible())
        node.setItemVisibilityChecked(visible)
        layer_id = layer.id()

        def _undo(lid=layer_id, prev=old_visible):
            r = QgsProject.instance().layerTreeRoot()
            n = r.findLayer(lid) if r is not None else None
            if n is not None:
                n.setItemVisibilityChecked(prev)

        journal.record(f"Restore visibility of '{layer.name()}'", _undo)
        return {"layer": layer.name(), "visible": visible, "previous": old_visible}

    def set_project_crs(args: dict) -> dict:
        crs_str = (args.get("crs") or "").strip()
        new_crs = QgsCoordinateReferenceSystem(crs_str)
        if not new_crs.isValid():
            raise ToolError(f"Invalid CRS: {crs_str}")
        project = QgsProject.instance()
        old_crs = project.crs()
        old_auth = old_crs.authid() if old_crs.isValid() else ""
        project.setCrs(new_crs)

        def _undo(prev=old_auth):
            if prev:
                QgsProject.instance().setCrs(QgsCoordinateReferenceSystem(prev))

        journal.record(f"Restore project CRS '{old_auth}'", _undo)
        return {"old_crs": old_auth, "new_crs": new_crs.authid()}

    def zoom_to_layer(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        canvas = iface.mapCanvas() if iface is not None else None
        if canvas is None:
            return {"zoomed": False, "reason": "No map canvas available."}
        old_extent = QgsRectangle(canvas.extent())
        extent = QgsRectangle(layer.extent())
        dest_crs = canvas.mapSettings().destinationCrs()
        if layer.crs().isValid() and dest_crs.isValid() and layer.crs() != dest_crs:
            xform = QgsCoordinateTransform(
                layer.crs(), dest_crs, QgsProject.instance()
            )
            extent = xform.transformBoundingBox(extent)
        canvas.setExtent(extent)
        canvas.refresh()

        def _undo(prev=old_extent):
            c = iface.mapCanvas() if iface is not None else None
            if c is not None:
                c.setExtent(prev)
                c.refresh()

        journal.record(f"Restore map canvas extent before zoom to '{layer.name()}'", _undo)
        return {"zoomed_to": layer.name()}

    def select_features(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsVectorLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a vector layer.")
        old_ids = list(layer.selectedFeatureIds())
        expr_str = (args.get("expression") or "").strip()

        if expr_str:
            expr = QgsExpression(expr_str)
            if expr.hasParserError():
                raise ToolError(f"Invalid expression: {expr.parserErrorString()}")
            layer.selectByExpression(expr_str)
        else:
            layer.removeSelection()

        layer_id = layer.id()

        def _undo(lid=layer_id, prev=old_ids):
            lyr = QgsProject.instance().mapLayer(lid)
            if isinstance(lyr, QgsVectorLayer):
                lyr.selectByIds(prev)

        journal.record(f"Restore selection on '{layer.name()}'", _undo)
        return {
            "layer": layer.name(),
            "selected_count": layer.selectedFeatureCount(),
            "previous_count": len(old_ids),
        }

    def add_field(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsVectorLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a vector layer.")
        field_name = (args.get("field_name") or "").strip()
        if not field_name:
            raise ToolError("Parameter 'field_name' is required.")
        if layer.fields().indexFromName(field_name) != -1:
            raise ToolError(
                f"Field '{field_name}' already exists on '{layer.name()}'."
            )

        qfield = _make_qgs_field(
            field_name,
            args.get("field_type", "string"),
            int(args.get("length", 0)),
            int(args.get("precision", 0)),
        )
        if not layer.dataProvider().addAttributes([qfield]):
            raise ToolError(f"Failed to add field '{field_name}' to '{layer.name()}'.")
        layer.updateFields()
        layer_id = layer.id()

        def _undo(lid=layer_id, fname=field_name):
            lyr = QgsProject.instance().mapLayer(lid)
            if isinstance(lyr, QgsVectorLayer):
                idx = lyr.fields().indexFromName(fname)
                if idx != -1:
                    lyr.dataProvider().deleteAttributes([idx])
                    lyr.updateFields()

        journal.record(f"Remove added field '{field_name}' from '{layer.name()}'", _undo)
        return {
            "layer": layer.name(),
            "added_field": field_name,
            "field_type": args.get("field_type", "string"),
        }

    def delete_field(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsVectorLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a vector layer.")
        field_name = (args.get("field_name") or "").strip()
        idx = layer.fields().indexFromName(field_name)
        if idx == -1:
            raise ToolError(f"Field '{field_name}' not found on '{layer.name()}'.")

        saved_field = QgsField(layer.fields().at(idx))
        saved_values = {feat.id(): feat.attribute(idx) for feat in layer.getFeatures()}

        if not layer.dataProvider().deleteAttributes([idx]):
            raise ToolError(f"Failed to delete field '{field_name}'.")
        layer.updateFields()
        layer_id = layer.id()

        def _undo(lid=layer_id, fld=saved_field, vals=saved_values):
            lyr = QgsProject.instance().mapLayer(lid)
            if isinstance(lyr, QgsVectorLayer):
                lyr.dataProvider().addAttributes([fld])
                lyr.updateFields()
                restored_idx = lyr.fields().indexFromName(fld.name())
                if restored_idx != -1 and vals:
                    lyr.dataProvider().changeAttributeValues(
                        {fid: {restored_idx: val} for fid, val in vals.items()}
                    )

        journal.record(f"Restore deleted field '{field_name}' on '{layer.name()}'", _undo)
        return {"layer": layer.name(), "deleted_field": field_name}

    def calculate_field(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsVectorLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a vector layer.")
        field_name = (args.get("field_name") or "").strip()
        expr_str = (args.get("expression") or "").strip()
        if not field_name or not expr_str:
            raise ToolError("Parameters 'field_name' and 'expression' are required.")

        expr = QgsExpression(expr_str)
        if expr.hasParserError():
            raise ToolError(f"Invalid expression: {expr.parserErrorString()}")

        create_if_missing = bool(args.get("create_if_missing", True))
        only_selected = bool(args.get("only_selected", False))
        idx = layer.fields().indexFromName(field_name)
        created_field = False

        if idx == -1:
            if not create_if_missing:
                raise ToolError(f"Field '{field_name}' does not exist.")
            qfield = _make_qgs_field(
                field_name, args.get("field_type", "double")
            )
            if not layer.dataProvider().addAttributes([qfield]):
                raise ToolError(f"Failed to create field '{field_name}'.")
            layer.updateFields()
            idx = layer.fields().indexFromName(field_name)
            created_field = True

        context = QgsExpressionContext()
        context.appendScopes(QgsExpressionContextUtils.globalProjectLayerScopes(layer))
        if not expr.prepare(context):
            if created_field:
                layer.dataProvider().deleteAttributes([idx])
                layer.updateFields()
            raise ToolError(f"Expression prepare error: {expr.evalErrorString()}")

        old_values: dict[int, object] = {}
        changes: dict[int, dict[int, object]] = {}
        iterator = layer.getSelectedFeatures() if only_selected else layer.getFeatures()

        for feat in iterator:
            context.setFeature(feat)
            val = expr.evaluate(context)
            if expr.hasEvalError():
                if created_field:
                    layer.dataProvider().deleteAttributes([idx])
                    layer.updateFields()
                raise ToolError(f"Expression eval error: {expr.evalErrorString()}")
            old_values[feat.id()] = feat.attribute(idx)
            changes[feat.id()] = {idx: val}

        if changes and not layer.dataProvider().changeAttributeValues(changes):
            raise ToolError(f"Failed to write calculated values to '{field_name}'.")
        layer.triggerRepaint()
        layer_id = layer.id()

        def _undo(
            lid=layer_id,
            fname=field_name,
            was_created=created_field,
            prev_vals=old_values,
        ):
            lyr = QgsProject.instance().mapLayer(lid)
            if not isinstance(lyr, QgsVectorLayer):
                return
            cur_idx = lyr.fields().indexFromName(fname)
            if cur_idx == -1:
                return
            if was_created:
                lyr.dataProvider().deleteAttributes([cur_idx])
                lyr.updateFields()
            elif prev_vals:
                lyr.dataProvider().changeAttributeValues(
                    {fid: {cur_idx: val} for fid, val in prev_vals.items()}
                )
            lyr.triggerRepaint()

        journal.record(
            f"Undo calculate_field '{field_name}' on '{layer.name()}'", _undo
        )
        return {
            "layer": layer.name(),
            "field_name": field_name,
            "created_field": created_field,
            "updated_features": len(changes),
        }

    def update_attributes(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsVectorLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a vector layer.")
        updates = args.get("updates") or []
        if not isinstance(updates, list) or not updates:
            raise ToolError("Parameter 'updates' must be a non-empty list.")

        changes: dict[int, dict[int, object]] = {}
        old_values: dict[int, dict[int, object]] = {}

        for item in updates:
            fid = int(item["feature_id"])
            feat = layer.getFeature(fid)
            if not feat.isValid():
                raise ToolError(f"Feature ID {fid} not found in '{layer.name()}'.")
            attr_map = item.get("attributes") or {}
            changes[fid] = {}
            old_values[fid] = {}
            for fname, new_val in attr_map.items():
                idx = layer.fields().indexFromName(fname)
                if idx == -1:
                    raise ToolError(
                        f"Field '{fname}' not found in '{layer.name()}'."
                    )
                old_values[fid][idx] = feat.attribute(idx)
                changes[fid][idx] = new_val

        if not layer.dataProvider().changeAttributeValues(changes):
            raise ToolError(f"Failed to update attributes on '{layer.name()}'.")
        layer.triggerRepaint()
        layer_id = layer.id()

        def _undo(lid=layer_id, prev=old_values):
            lyr = QgsProject.instance().mapLayer(lid)
            if isinstance(lyr, QgsVectorLayer) and prev:
                lyr.dataProvider().changeAttributeValues(prev)
                lyr.triggerRepaint()

        journal.record(f"Restore updated attributes on '{layer.name()}'", _undo)
        return {
            "layer": layer.name(),
            "updated_features": len(changes),
            "sample_first_id": next(iter(changes.keys())),
            "sample_attrs": _to_jsonable(updates[0].get("attributes")),
        }

    # Register all 13 tools
    registry.register(
        ToolSpec(
            name="create_scratch_layer",
            description=(
                "Create a new temporary in-memory vector scratch layer in the active "
                "QGIS project with a given geometry type, CRS, and optional fields."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Layer name."},
                    "geometry_type": {
                        "type": "string",
                        "description": "Point, LineString, Polygon, MultiPoint, MultiLineString, MultiPolygon, or NoGeometry.",
                    },
                    "crs": {
                        "type": "string",
                        "description": "CRS authid such as EPSG:4326 or EPSG:32650.",
                    },
                    "fields": {
                        "type": "array",
                        "description": "Optional list of {name, type} field definitions.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "type": {"type": "string"},
                            },
                            "required": ["name"],
                        },
                    },
                },
                "required": ["name", "geometry_type"],
            },
            handler=create_scratch_layer,
            risk=ToolRisk.REVERSIBLE,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="load_layer_from_path",
            description="Copy a local geospatial file to aigis_data and load it as a QGIS layer.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "name": {"type": "string"},
                },
                "required": ["path"],
            },
            handler=load_layer_from_path,
            risk=ToolRisk.REVERSIBLE,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="load_layer_from_url",
            description=(
                "Load a geospatial dataset from a URL (streams COG/GeoTIFF via "
                "/vsicurl/ or downloads other formats to aigis_data)."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "name": {"type": "string"},
                },
                "required": ["url"],
            },
            handler=load_layer_from_url,
            risk=ToolRisk.REVERSIBLE,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="remove_layer",
            description="Remove a layer from the active QGIS project (snapshot saved for Undo).",
            input_schema={
                "type": "object",
                "properties": {"layer": {"type": "string"}},
                "required": ["layer"],
            },
            handler=remove_layer,
            risk=ToolRisk.DESTRUCTIVE,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="rename_layer",
            description="Rename an existing layer in the active QGIS project.",
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "new_name": {"type": "string"},
                },
                "required": ["layer", "new_name"],
            },
            handler=rename_layer,
            risk=ToolRisk.REVERSIBLE,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="set_layer_visibility",
            description="Show or hide a layer in the QGIS layer tree.",
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "visible": {"type": "boolean"},
                },
                "required": ["layer", "visible"],
            },
            handler=set_layer_visibility,
            risk=ToolRisk.REVERSIBLE,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="set_project_crs",
            description="Change the active QGIS project's CRS (e.g., EPSG:32650).",
            input_schema={
                "type": "object",
                "properties": {"crs": {"type": "string"}},
                "required": ["crs"],
            },
            handler=set_project_crs,
            risk=ToolRisk.REVERSIBLE,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="zoom_to_layer",
            description="Zoom the QGIS map canvas to the extent of a layer.",
            input_schema={
                "type": "object",
                "properties": {"layer": {"type": "string"}},
                "required": ["layer"],
            },
            handler=zoom_to_layer,
            risk=ToolRisk.REVERSIBLE,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="select_features",
            description=(
                "Select features in a vector layer using a QGIS expression, or clear "
                "the selection when expression is empty."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "expression": {"type": "string"},
                },
                "required": ["layer"],
            },
            handler=select_features,
            risk=ToolRisk.REVERSIBLE,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="add_field",
            description="Add a new attribute field to a vector layer.",
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "field_name": {"type": "string"},
                    "field_type": {
                        "type": "string",
                        "description": "string, integer, double, date, or boolean.",
                    },
                    "length": {"type": "integer"},
                    "precision": {"type": "integer"},
                },
                "required": ["layer", "field_name", "field_type"],
            },
            handler=add_field,
            risk=ToolRisk.REVERSIBLE,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="delete_field",
            description="Delete an attribute field from a vector layer (values backed up for Undo).",
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "field_name": {"type": "string"},
                },
                "required": ["layer", "field_name"],
            },
            handler=delete_field,
            risk=ToolRisk.DESTRUCTIVE,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="calculate_field",
            description=(
                "Evaluate a QGIS expression (e.g., '$area', 'pop * 2') and store "
                "the result in a vector layer field, creating the field if needed."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "field_name": {"type": "string"},
                    "expression": {"type": "string"},
                    "create_if_missing": {"type": "boolean"},
                    "field_type": {"type": "string"},
                    "only_selected": {"type": "boolean"},
                },
                "required": ["layer", "field_name", "expression"],
            },
            handler=calculate_field,
            risk=ToolRisk.DESTRUCTIVE,
            toolset="core",
        )
    )
    registry.register(
        ToolSpec(
            name="update_attributes",
            description="Update specific attribute values by feature ID on a vector layer.",
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "updates": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "feature_id": {"type": "integer"},
                                "attributes": {"type": "object"},
                            },
                            "required": ["feature_id", "attributes"],
                        },
                    },
                },
                "required": ["layer", "updates"],
            },
            handler=update_attributes,
            risk=ToolRisk.DESTRUCTIVE,
            toolset="core",
        )
    )
