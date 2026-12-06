"""Menu and toolbar QAction discovery and triggering for third-party plugins."""

import logging
from typing import Optional

from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec


def _collect_menu_actions(menu, prefix: str = "") -> list[tuple[str, object]]:
    found: list[tuple[str, object]] = []
    if menu is None:
        return found
    for act in menu.actions():
        text = (act.text() or "").replace("&", "").strip()
        sub = act.menu()
        if sub is not None:
            sub_prefix = f"{prefix} > {text}" if prefix and text else (text or prefix)
            found.extend(_collect_menu_actions(sub, sub_prefix))
        elif text:
            found.append((f"{prefix} > {text}" if prefix else text, act))
    return found


def _gather_all_actions(iface) -> list[tuple[str, object]]:
    items: list[tuple[str, object]] = []
    if iface is None:
        return items
    try:
        items.extend(_collect_menu_actions(iface.pluginMenu(), "Plugins"))
    except Exception as exc:
        logging.getLogger(__name__).debug("Failed collecting plugin menu actions: %s", exc)
    try:
        mw = iface.mainWindow()
        if mw is not None and mw.menuBar() is not None:
            items.extend(_collect_menu_actions(mw.menuBar(), ""))
    except Exception as exc:
        logging.getLogger(__name__).debug("Failed collecting main window menu actions: %s", exc)
    return items


def register_action_tools(registry: ToolRegistry, iface) -> None:
    """Register list_plugin_actions and trigger_plugin_action tools."""

    def list_plugin_actions(args: dict) -> dict:
        plugin_filter = (args.get("plugin") or "").strip().lower()
        actions = _gather_all_actions(iface)
        seen = set()
        out = []
        for label, _act in actions:
            if plugin_filter and plugin_filter not in label.lower():
                continue
            if label in seen:
                continue
            seen.add(label)
            out.append(label)
        return {"count": len(out), "actions": out[:150]}

    def trigger_plugin_action(args: dict) -> dict:
        action_text = (args.get("action_text") or "").strip()
        plugin_filter = (args.get("plugin") or "").strip().lower()
        if not action_text:
            raise ToolError("Parameter 'action_text' is required.")

        target_lower = action_text.lower()
        actions = _gather_all_actions(iface)
        for label, act in actions:
            if plugin_filter and plugin_filter not in label.lower():
                continue
            clean_text = (act.text() or "").replace("&", "").strip().lower()
            if target_lower in clean_text or target_lower in label.lower():
                act.trigger()
                return {
                    "triggered": label,
                    "note": "Plugin action triggered; any resulting dialog is now open for the user.",
                }

        raise ToolError(
            f"Plugin action matching '{action_text}' not found. Run list_plugin_actions first."
        )

    registry.register(
        ToolSpec(
            name="list_plugin_actions",
            description="List menu actions exposed by installed QGIS plugins.",
            input_schema={
                "type": "object",
                "properties": {"plugin": {"type": "string"}},
            },
            handler=list_plugin_actions,
            risk=ToolRisk.READ,
            toolset="plugins",
        )
    )
    registry.register(
        ToolSpec(
            name="trigger_plugin_action",
            description=(
                "Trigger a third-party plugin menu action (opens its dialog for the user). "
                "Always requires confirmation."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "plugin": {"type": "string"},
                    "action_text": {"type": "string"},
                },
                "required": ["action_text"],
            },
            handler=trigger_plugin_action,
            risk=ToolRisk.IRREVERSIBLE,
            toolset="plugins",
        )
    )
