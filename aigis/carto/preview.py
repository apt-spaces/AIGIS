"""Visual map and layout PNG preview tools for multimodal inspection."""

import base64
import os
import time

from qgis.PyQt.QtCore import QSize
from qgis.core import (
    QgsLayoutExporter,
    QgsMapRendererParallelJob,
    QgsMapSettings,
    QgsProject,
    QgsRectangle,
)

from ..tools.core_mutate import _aigis_data_dir
from ..tools.core_read import _find_layer
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec

MAX_PREVIEW_BYTES = 1_500_000


def _encode_png_base64(path: str) -> str:
    with open(path, "rb") as fh:
        raw = fh.read()
    if len(raw) > MAX_PREVIEW_BYTES:
        return ""
    return base64.b64encode(raw).decode("ascii")


def register_preview_tools(registry: ToolRegistry, iface) -> None:
    """Register render_map_preview and render_layout_preview tools."""

    def render_map_preview(args: dict) -> dict:
        width = max(256, min(2048, int(args.get("width", 1024))))
        height = max(256, min(2048, int(args.get("height", 768))))
        extent_arg = (args.get("extent") or "canvas").strip()

        project = QgsProject.instance()
        settings = QgsMapSettings()
        if iface is not None and iface.mapCanvas() is not None:
            canvas_settings = iface.mapCanvas().mapSettings()
            if canvas_settings.destinationCrs().isValid():
                settings.setDestinationCrs(canvas_settings.destinationCrs())

        if not settings.destinationCrs().isValid() and project.crs().isValid():
            settings.setDestinationCrs(project.crs())

        layers = list(project.mapLayers().values())
        settings.setLayers(layers)
        settings.setOutputSize(QSize(width, height))

        ext = None
        if extent_arg.lower() == "canvas" and iface is not None and iface.mapCanvas() is not None:
            cand = iface.mapCanvas().extent()
            if not cand.isEmpty():
                ext = QgsRectangle(cand)
        elif extent_arg.lower() != "canvas":
            ext = QgsRectangle(_find_layer(extent_arg).extent())

        if ext is None or ext.isEmpty():
            for lyr in layers:
                if lyr.extent() and not lyr.extent().isEmpty():
                    ext = QgsRectangle(lyr.extent())
                    break
        if ext is None or ext.isEmpty():
            ext = QgsRectangle(-180, -90, 180, 90)
        settings.setExtent(ext)

        previews_dir = os.path.join(_aigis_data_dir(), "previews")
        os.makedirs(previews_dir, exist_ok=True)
        out_path = os.path.join(previews_dir, f"map_{int(time.time() * 1000)}.png")

        job = QgsMapRendererParallelJob(settings)
        job.start()
        job.waitForFinished()
        img = job.renderedImage()
        if img.isNull() or not img.save(out_path, "PNG"):
            raise ToolError("Failed to render map preview PNG.")

        return {
            "preview_path": out_path,
            "width": width,
            "height": height,
            "_image_png_base64": _encode_png_base64(out_path),
        }

    def render_layout_preview(args: dict) -> dict:
        name = (args.get("name") or "").strip()
        dpi = max(50, min(150, int(args.get("dpi", 72))))
        if not name:
            raise ToolError("Parameter 'name' is required.")

        manager = QgsProject.instance().layoutManager()
        layout = manager.layoutByName(name) if manager is not None else None
        if layout is None:
            raise ToolError(f"Layout '{name}' not found.")

        previews_dir = os.path.join(_aigis_data_dir(), "previews")
        os.makedirs(previews_dir, exist_ok=True)
        out_path = os.path.join(previews_dir, f"layout_{int(time.time() * 1000)}.png")

        exporter = QgsLayoutExporter(layout)
        settings = QgsLayoutExporter.ImageExportSettings()
        settings.dpi = dpi
        res = exporter.exportToImage(out_path, settings)
        if res != QgsLayoutExporter.ExportResult.Success:
            raise ToolError(f"Layout preview export failed: {res}")

        b64 = _encode_png_base64(out_path)
        if not b64 and dpi > 50:
            settings.dpi = 50
            exporter.exportToImage(out_path, settings)
            b64 = _encode_png_base64(out_path)

        return {
            "name": name,
            "preview_path": out_path,
            "_image_png_base64": b64,
        }

    registry.register(
        ToolSpec(
            name="render_map_preview",
            description="Render the current QGIS map canvas/layers to a PNG image for visual inspection.",
            input_schema={
                "type": "object",
                "properties": {
                    "width": {"type": "integer"},
                    "height": {"type": "integer"},
                    "extent": {"type": "string"},
                },
            },
            handler=render_map_preview,
            risk=ToolRisk.READ,
            toolset="cartography",
        )
    )
    registry.register(
        ToolSpec(
            name="render_layout_preview",
            description="Render a Print Layout to a low-DPI PNG preview for visual inspection.",
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "dpi": {"type": "integer"},
                },
                "required": ["name"],
            },
            handler=render_layout_preview,
            risk=ToolRisk.READ,
            toolset="cartography",
        )
    )
