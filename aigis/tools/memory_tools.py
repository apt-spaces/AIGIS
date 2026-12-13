"""Non-destructive user memory tool for persisting learned preferences."""

from typing import Optional

from ..storage.memory_store import MemoryStore
from .registry import ToolError, ToolRegistry, ToolRisk, ToolSpec


def register_memory_tools(
    registry: ToolRegistry, store: Optional[MemoryStore] = None
) -> MemoryStore:
    """Register the update_user_memory core tool on *registry*."""
    mem_store = store or MemoryStore()

    def update_user_memory(args: dict) -> dict:
        note = str(args.get("note") or "").strip()
        if not note:
            raise ToolError("Parameter 'note' is required.")
        category = str(args.get("category") or "preference").strip().lower()
        return mem_store.append_learned_note(note, category=category)

    registry.register(
        ToolSpec(
            name="update_user_memory",
            description=(
                "Save one concise factual note about a lasting user GIS preference "
                "(default CRS, layer naming, units, output style, or recurring habit) "
                "into the active user's memory.md file."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "note": {
                        "type": "string",
                        "description": "One concise factual sentence describing the preference.",
                    },
                    "category": {
                        "type": "string",
                        "enum": ["preference", "crs", "naming", "workflow", "other"],
                        "description": "Category of the remembered preference.",
                    },
                },
                "required": ["note"],
            },
            handler=update_user_memory,
            risk=ToolRisk.READ,
            toolset="core",
        )
    )
    return mem_store
