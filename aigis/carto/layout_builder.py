"""Print Layout builder and PDF/PNG exporter."""

import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QFont
from qgis.core import (
    QgsLayoutExporter,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemPicture,
    QgsLayoutItemScaleBar,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsPrintLayout,
    QgsProject,
    QgsRectangle,
    QgsUnitTypes,
)

from ..tools.core_mutate import _aigis_data_dir
from ..tools.core_read import _find_layer
from ..tools.journal import TaskJournal
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec

PAPER_MM = {
    "A4": (210.0, 297.0),
    "A3": (297.0, 420.0),
    "A2": (420.0, 594.0),
    "LETTER": (215.9, 279.4),
}


def register_layout_tools(
    registry: ToolRegistry, iface, journal: TaskJournal
) -> None:
    """Register list_layouts, create_print_layout, and export_layout tools."""

    def list_layouts(_args: dict) -> dict:
        manager = QgsProject.instance().layoutManager()
        items = []
        if manager is not None:
            for lyt in manager.printLayouts():
                pages = lyt.pageCollection()
                w, h = 0.0, 0.0
                if pages.pageCount() > 0:
                    sz = pages.page(0).pageSize()
                    w, h = float(sz.width()), float(sz.height())
                items.append(
                    {
                        "name": lyt.name(),
                        "width_mm": w,
                        "height_mm": h,
                        "item_count": len(lyt.items()),
                    }
                )
        return {"count": len(items), "layouts": items}

    def create_print_layout(args: dict) -> dict:
        project = QgsProject.instance()
        manager = project.layoutManager()
        if manager is None:
            raise ToolError("Layout manager is not available.")

        name = (args.get("name") or "AIGIS_Layout").strip()
        overwrite = bool(args.get("overwrite", False))
        existing = manager.layoutByName(name)
        if existing is not None:
            if overwrite:
                manager.removeLayout(existing)
            else:
                raise ToolError(
                    f"Layout '{name}' already exists (pass overwrite=true to replace)."
                )

        paper_key = (args.get("paper") or "A4").strip().upper()
        if paper_key not in PAPER_MM:
            raise ToolError(f"Unsupported paper '{paper_key}'. Use: {list(PAPER_MM.keys())}")
        pw, ph = PAPER_MM[paper_key]
        orientation = (args.get("orientation") or "landscape").strip().lower()
        if orientation == "landscape":
            width_mm, height_mm = max(pw, ph), min(pw, ph)
        else:
            width_mm, height_mm = min(pw, ph), max(pw, ph)

        mm = QgsUnitTypes.LayoutUnit.LayoutMillimeters
        layout = QgsPrintLayout(project)
        layout.initializeDefaults()
        layout.setName(name)

        page = layout.pageCollection().page(0)
        page.setPageSize(QgsLayoutSize(width_mm, height_mm, mm))

        margin = 10.0
        title_text = (args.get("title") or name).strip()
        subtitle_text = (args.get("subtitle") or "").strip()
        header_h = 24.0 if subtitle_text else 16.0
        footer_h = 12.0 if args.get("source_text") else 0.0

        # Title
        title_item = QgsLayoutItemLabel(layout)
        title_item.setText(title_text)
        title_item.setFont(QFont("Sans Serif", 18, QFont.Weight.Bold))
        title_item.attemptMove(QgsLayoutPoint(margin, margin, mm))
        title_item.attemptResize(QgsLayoutSize(width_mm - 2 * margin, 12.0, mm))
        layout.addLayoutItem(title_item)

        if subtitle_text:
            sub_item = QgsLayoutItemLabel(layout)
            sub_item.setText(subtitle_text)
            sub_item.setFont(QFont("Sans Serif", 11))
            sub_item.attemptMove(QgsLayoutPoint(margin, margin + 11.0, mm))
            sub_item.attemptResize(QgsLayoutSize(width_mm - 2 * margin, 8.0, mm))
            layout.addLayoutItem(sub_item)

        # Target layers
        layer_refs = args.get("layers")
        if isinstance(layer_refs, list) and layer_refs:
            target_layers = [_find_layer(ref) for ref in layer_refs]
        else:
            root = project.layerTreeRoot()
            target_layers = [
                node.layer()
                for node in root.findLayers()
                if node.isVisible() and node.layer() is not None
            ]
            if not target_layers:
                target_layers = list(project.mapLayers().values())

        # Determine extent
        extent_arg = (args.get("extent") or "canvas").strip()
        extent = None
        if extent_arg.lower() == "canvas" and iface is not None and iface.mapCanvas() is not None:
            cand = iface.mapCanvas().extent()
            if not cand.isEmpty():
                extent = QgsRectangle(cand)
        elif extent_arg.lower() != "canvas":
            ext_layer = _find_layer(extent_arg)
            extent = QgsRectangle(ext_layer.extent())

        if extent is None or extent.isEmpty():
            for lyr in target_layers:
                if lyr.extent() and not lyr.extent().isEmpty():
                    extent = QgsRectangle(lyr.extent())
                    break
        if extent is None or extent.isEmpty():
            extent = QgsRectangle(-180, -90, 180, 90)
        extent.scale(1.05)

        has_sidebar = bool(args.get("legend", True))
        sidebar_w = min(75.0, width_mm * 0.22) if has_sidebar else 0.0
        map_x = margin
        map_y = margin + header_h
        map_w = width_mm - 2 * margin - (sidebar_w + 6.0 if has_sidebar else 0.0)
        map_h = height_mm - map_y - margin - footer_h

        map_item = QgsLayoutItemMap(layout)
        map_item.setFrameEnabled(True)
        map_item.attemptMove(QgsLayoutPoint(map_x, map_y, mm))
        map_item.attemptResize(QgsLayoutSize(map_w, map_h, mm))
        if target_layers:
            map_item.setLayers(target_layers)
        if project.crs().isValid():
            map_item.setCrs(project.crs())
        map_item.setExtent(extent)
        layout.addLayoutItem(map_item)

        if bool(args.get("north_arrow", True)):
            na = QgsLayoutItemPicture(layout)
            na.setPicturePath(":/images/north_arrows/layout_default_north_arrow.svg")
            na.setLinkedMap(map_item)
            na_size = 14.0
            na.attemptMove(
                QgsLayoutPoint(map_x + map_w - na_size - 4.0, map_y + 4.0, mm)
            )
            na.attemptResize(QgsLayoutSize(na_size, na_size, mm))
            layout.addLayoutItem(na)

        if bool(args.get("scalebar", True)):
            sb = QgsLayoutItemScaleBar(layout)
            sb.setLinkedMap(map_item)
            sb.setStyle("Single Box")
            sb.setUnits(QgsUnitTypes.DistanceUnit.DistanceKilometers)
            sb.setUnitLabel("km")
            sb.setBackgroundEnabled(True)
            sb.applyDefaultSize()
            sb_h = max(14.0, float(sb.sizeWithUnits().height()))
            sb.attemptMove(
                QgsLayoutPoint(map_x + 5.0, map_y + map_h - sb_h - 4.0, mm)
            )
            layout.addLayoutItem(sb)

        if has_sidebar:
            legend = QgsLayoutItemLegend(layout)
            legend.setTitle("Legend")
            legend.setLinkedMap(map_item)
            legend.attemptMove(QgsLayoutPoint(map_x + map_w + 6.0, map_y, mm))
            legend.attemptResize(QgsLayoutSize(sidebar_w, map_h, mm))
            layout.addLayoutItem(legend)

        if args.get("source_text"):
            src_item = QgsLayoutItemLabel(layout)
            src_item.setText(str(args["source_text"]))
            src_item.setFont(QFont("Sans Serif", 8))
            src_item.attemptMove(QgsLayoutPoint(margin, height_mm - margin - 8.0, mm))
            src_item.attemptResize(QgsLayoutSize(width_mm - 2 * margin, 8.0, mm))
            layout.addLayoutItem(src_item)

        if not manager.addLayout(layout):
            raise ToolError(f"Failed to register layout '{name}' in project.")

        def _undo(lname=name):
            mgr = QgsProject.instance().layoutManager()
            if mgr is not None:
                lyt = mgr.layoutByName(lname)
                if lyt is not None:
                    mgr.removeLayout(lyt)

        journal.record(f"Remove print layout '{name}'", _undo)
        return {
            "name": name,
            "paper": paper_key,
            "orientation": orientation,
            "width_mm": width_mm,
            "height_mm": height_mm,
            "item_count": len(layout.items()),
        }

    def export_layout(args: dict) -> dict:
        name = (args.get("name") or "").strip()
        fmt = (args.get("format") or "pdf").strip().lower()
        dpi = max(72, min(600, int(args.get("dpi", 300))))
        if not name:
            raise ToolError("Parameter 'name' is required.")

        manager = QgsProject.instance().layoutManager()
        layout = manager.layoutByName(name) if manager is not None else None
        if layout is None:
            raise ToolError(f"Layout '{name}' not found.")

        out_path = (args.get("path") or "").strip()
        if not out_path:
            exports_dir = os.path.join(_aigis_data_dir(), "exports")
            os.makedirs(exports_dir, exist_ok=True)
            out_path = os.path.join(exports_dir, f"{name}.{fmt}")
        else:
            os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)

        existed_before = os.path.exists(out_path)
        exporter = QgsLayoutExporter(layout)

        if fmt == "pdf":
            settings = QgsLayoutExporter.PdfExportSettings()
            settings.dpi = dpi
            res = exporter.exportToPdf(out_path, settings)
        elif fmt == "png":
            settings = QgsLayoutExporter.ImageExportSettings()
            settings.dpi = dpi
            res = exporter.exportToImage(out_path, settings)
        else:
            raise ToolError(f"Unsupported format '{fmt}'. Use 'pdf' or 'png'.")

        if res != QgsLayoutExporter.ExportResult.Success:
            raise ToolError(f"Layout export failed with code {res}.")

        if not existed_before:
            def _undo(p=out_path):
                if os.path.isfile(p):
                    os.remove(p)

            journal.record(f"Delete exported file '{os.path.basename(out_path)}'", _undo)

        return {
            "name": name,
            "format": fmt,
            "path": out_path,
            "size_bytes": os.path.getsize(out_path) if os.path.isfile(out_path) else 0,
        }

    registry.register(
        ToolSpec(
            name="list_layouts",
            description="List all Print Layouts in the active QGIS project.",
            input_schema={"type": "object", "properties": {}},
            handler=list_layouts,
            risk=ToolRisk.READ,
            toolset="cartography",
        )
    )
    registry.register(
        ToolSpec(
            name="create_print_layout",
            description=(
                "Create a complete QGIS Print Layout with map, title, legend, scale bar, "
                "north arrow, and optional source note."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "title": {"type": "string"},
                    "subtitle": {"type": "string"},
                    "paper": {"type": "string"},
                    "orientation": {"type": "string"},
                    "extent": {"type": "string"},
                    "layers": {"type": "array", "items": {"type": "string"}},
                    "legend": {"type": "boolean"},
                    "scalebar": {"type": "boolean"},
                    "north_arrow": {"type": "boolean"},
                    "source_text": {"type": "string"},
                    "overwrite": {"type": "boolean"},
                },
                "required": ["name"],
            },
            handler=create_print_layout,
            risk=ToolRisk.REVERSIBLE,
            toolset="cartography",
        )
    )
    registry.register(
        ToolSpec(
            name="export_layout",
            description="Export an existing Print Layout to PDF or PNG.",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "format": {"type": "string"},
                    "path": {"type": "string"},
                    "dpi": {"type": "integer"},
                },
                "required": ["name", "format"],
            },
            handler=export_layout,
            risk=ToolRisk.REVERSIBLE,
            toolset="cartography",
        )
    )
