"""Raster styling tools (pseudocolor, hillshade, grayscale, multiband)."""

import logging

from qgis.core import (
    QgsColorRampShader,
    QgsHillshadeRenderer,
    QgsMultiBandColorRenderer,
    QgsRasterBandStats,
    QgsRasterLayer,
    QgsRasterShader,
    QgsSingleBandGrayRenderer,
    QgsSingleBandPseudoColorRenderer,
    QgsStyle,
)

from ..tools.core_read import _find_layer
from ..tools.journal import TaskJournal
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec
from .style_utils import restore_style, snapshot_style

_LOGGER = logging.getLogger(__name__)


def register_raster_style_tools(
    registry: ToolRegistry, iface, journal: TaskJournal
) -> None:
    """Register set_raster_style tool."""

    def set_raster_style(args: dict) -> dict:
        layer = _find_layer(args.get("layer", ""))
        if not isinstance(layer, QgsRasterLayer):
            raise ToolError(f"Layer '{layer.name()}' is not a raster layer.")

        mode = (args.get("mode") or "pseudocolor").strip().lower()
        band = int(args.get("band", 1))
        provider = layer.dataProvider()
        prev_xml = snapshot_style(layer)

        if mode == "pseudocolor":
            ramp_name = (args.get("ramp") or "Spectral").strip()
            ramp = QgsStyle.defaultStyle().colorRamp(ramp_name)
            if ramp is None:
                raise ToolError(f"Color ramp '{ramp_name}' not found.")

            min_val = args.get("min")
            max_val = args.get("max")
            if min_val is None or max_val is None:
                try:
                    stats_flag = QgsRasterBandStats.Stats.All
                except AttributeError:
                    stats_flag = getattr(QgsRasterBandStats, "All", 0)
                stats = provider.bandStatistics(band, stats_flag)
                if min_val is None:
                    min_val = stats.minimumValue
                if max_val is None:
                    max_val = stats.maximumValue

            try:
                interp = QgsColorRampShader.Type.Interpolated
            except AttributeError:
                interp = getattr(QgsColorRampShader, "Interpolated", 0)

            fn = QgsColorRampShader(float(min_val), float(max_val), ramp, interp)
            fn.classifyColorRamp(5, band)
            shader = QgsRasterShader()
            shader.setRasterShaderFunction(fn)
            renderer = QgsSingleBandPseudoColorRenderer(provider, band, shader)
        elif mode == "hillshade":
            azimuth = float(args.get("azimuth", 315.0))
            altitude = float(args.get("altitude", 45.0))
            z_factor = float(args.get("z_factor", 1.0))
            renderer = QgsHillshadeRenderer(provider, band, azimuth, altitude)
            renderer.setZFactor(z_factor)
        elif mode == "grayscale":
            renderer = QgsSingleBandGrayRenderer(provider, band)
        elif mode == "multiband":
            r = int(args.get("red_band", 1))
            g = int(args.get("green_band", min(2, layer.bandCount())))
            b = int(args.get("blue_band", min(3, layer.bandCount())))
            renderer = QgsMultiBandColorRenderer(provider, r, g, b)
        else:
            raise ToolError(
                f"Unknown raster mode '{mode}'. Use pseudocolor, hillshade, grayscale, or multiband."
            )

        layer.setRenderer(renderer)
        layer.triggerRepaint()
        if iface is not None:
            try:
                ltv = iface.layerTreeView()
                if ltv is not None:
                    ltv.refreshLayerSymbology(layer.id())
            except Exception as exc:
                _LOGGER.debug("Failed to refresh raster layer symbology: %s", exc)

        lid = layer.id()
        journal.record(
            f"Restore raster style of '{layer.name()}'",
            lambda layer_id=lid, xml=prev_xml: restore_style(layer_id, xml, iface),
        )
        return {"layer": layer.name(), "mode": mode, "band": band}

    registry.register(
        ToolSpec(
            name="set_raster_style",
            description="Style a raster layer (pseudocolor, hillshade, grayscale, or multiband).",
            input_schema={
                "type": "object",
                "properties": {
                    "layer": {"type": "string"},
                    "mode": {"type": "string"},
                    "band": {"type": "integer"},
                    "ramp": {"type": "string"},
                    "min": {"type": "number"},
                    "max": {"type": "number"},
                    "azimuth": {"type": "number"},
                    "altitude": {"type": "number"},
                    "z_factor": {"type": "number"},
                    "red_band": {"type": "integer"},
                    "green_band": {"type": "integer"},
                    "blue_band": {"type": "integer"},
                },
                "required": ["layer", "mode"],
            },
            handler=set_raster_style,
            risk=ToolRisk.REVERSIBLE,
            toolset="cartography",
        )
    )
