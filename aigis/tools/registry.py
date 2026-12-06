"""Tool registry and risk metadata for AIGIS."""

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional


class ToolRisk(str, Enum):
    """Risk classification for a tool."""

    READ = "read"
    REVERSIBLE = "reversible"
    DESTRUCTIVE = "destructive"
    IRREVERSIBLE = "irreversible"
    CODE = "code"


class ToolError(Exception):
    """Raised when a tool cannot be found or fails validation/execution."""


@dataclass
class ToolSpec:
    """Definition of a single callable tool exposed to agents and MCP."""

    name: str
    description: str
    input_schema: dict
    handler: Callable[[dict], dict]
    risk: ToolRisk = ToolRisk.READ
    toolset: str = "core"


class ToolRegistry:
    """In-memory registry of AIGIS tools."""

    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        """Register or replace a tool specification."""
        self._tools[spec.name] = spec

    def get(self, name: str) -> Optional[ToolSpec]:
        """Return the ToolSpec for *name*, or None if not registered."""
        return self._tools.get(name)

    def list_tools(self, toolsets: Optional[set[str]] = None) -> list[dict]:
        """Return registered tools in MCP tools/list format, optionally filtered by toolset."""
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "inputSchema": spec.input_schema,
            }
            for spec in self._tools.values()
            if toolsets is None or spec.toolset in toolsets
        ]

    def call(self, name: str, arguments: Optional[dict] = None) -> dict:
        """Invoke a registered tool by name with *arguments*."""
        spec = self._tools.get(name)
        if spec is None:
            raise ToolError(f"Unknown tool: {name}")
        return spec.handler(arguments or {})
