"""Cartography, labeling, Print Layout, and visual preview toolset."""

from ..tools.journal import TaskJournal
from ..tools.registry import ToolRegistry
from .labeling import register_labeling_tools
from .layout_builder import register_layout_tools
from .preview import register_preview_tools
from .raster_styles import register_raster_style_tools
from .renderers import register_renderer_tools


def register_cartography_tools(
    registry: ToolRegistry, iface, journal: TaskJournal
) -> None:
    """Register all M7 cartography, layout, and preview tools."""
    register_renderer_tools(registry, iface, journal)
    register_raster_style_tools(registry, iface, journal)
    register_labeling_tools(registry, iface, journal)
    register_layout_tools(registry, iface, journal)
    register_preview_tools(registry, iface)
