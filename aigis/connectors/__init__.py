"""Open-data connectors toolset registration."""

from ..tools.journal import TaskJournal
from ..tools.registry import ToolRegistry
from .basemaps import register_basemap_tools
from .ckan import register_ckan_tools
from .geocode import register_geocode_tools
from .overpass import register_overpass_tools
from .ows import register_ows_tools
from .stac import register_stac_tools


def register_connector_tools(
    registry: ToolRegistry, iface, journal: TaskJournal
) -> None:
    """Register all M5 open-data connector tools."""
    register_geocode_tools(registry)
    register_overpass_tools(registry, iface, journal)
    register_stac_tools(registry, iface, journal)
    register_basemap_tools(registry, journal)
    register_ows_tools(registry, journal)
    register_ckan_tools(registry)
