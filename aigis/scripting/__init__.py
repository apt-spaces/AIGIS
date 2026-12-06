"""Guarded PyQGIS script execution and Processing Model (.model3) compiler."""

from ..tools.journal import TaskJournal
from ..tools.processing_tools import ProcessingController
from ..tools.registry import ToolRegistry
from .executor import register_script_executor_tools
from .model_compiler import register_model_compiler_tools


def register_scripting_tools(
    registry: ToolRegistry,
    iface,
    journal: TaskJournal,
    processing_controller: ProcessingController,
) -> None:
    """Register run_pyqgis_script and export_processing_model tools."""
    register_script_executor_tools(registry, iface, journal)
    register_model_compiler_tools(registry, journal, processing_controller)
