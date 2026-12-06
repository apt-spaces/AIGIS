"""Third-party QGIS plugin detection and control toolset."""

from ..tools.journal import TaskJournal
from ..tools.registry import ToolRegistry
from .actions import register_action_tools
from .adapters.qms import register_qms_tools
from .detector import register_detector_tools


def register_plugin3p_tools(
    registry: ToolRegistry, iface, journal: TaskJournal
) -> None:
    """Register all M9 third-party plugin tools."""
    register_detector_tools(registry)
    register_qms_tools(registry, journal)
    register_action_tools(registry, iface)
