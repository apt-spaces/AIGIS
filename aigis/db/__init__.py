"""Database, SQL, Virtual Layer, and Table Join toolset."""

from ..tools.journal import TaskJournal
from ..tools.registry import ToolRegistry
from .connections import register_connection_tools
from .join import register_join_tools
from .sql_tools import register_sql_tools
from .virtual import register_virtual_tools


def register_database_tools(
    registry: ToolRegistry, _iface, journal: TaskJournal
) -> None:
    """Register all M6 database and SQL tools."""
    register_connection_tools(registry)
    register_sql_tools(registry, journal)
    register_virtual_tools(registry, journal)
    register_join_tools(registry, journal)
