"""Unified tool execution and QGIS-side risk confirmation gate."""

import json
import time
from typing import Callable, Optional
import uuid

from qgis.PyQt.QtCore import QObject, pyqtSignal
from qgis.core import QgsSettings

from ..scripting.ast_guard import is_turbo_safe_pyqgis_script
from .registry import ToolError, ToolRegistry, ToolRisk


TIER3_RISKS = frozenset(
    {ToolRisk.DESTRUCTIVE, ToolRisk.IRREVERSIBLE, ToolRisk.CODE}
)


def needs_confirmation(
    risk: ToolRisk,
    mode: Optional[str] = None,
    tool_name: str = "",
    args: Optional[dict] = None,
) -> bool:
    """Return True if a tool with *risk* requires user approval under active permission mode.

    4x3 Permission Matrix:
    - review:  ask for every tool (READ, REVERSIBLE, CODE, DESTRUCTIVE, IRREVERSIBLE).
    - default: auto-run READ; ask for REVERSIBLE, CODE, DESTRUCTIVE, IRREVERSIBLE.
    - auto:    auto-run READ and REVERSIBLE (including remove_layer); ask for CODE, DESTRUCTIVE, IRREVERSIBLE.
    - turbo:   auto-run READ, REVERSIBLE, and non-destructive run_pyqgis_script; always ask for
               DESTRUCTIVE, IRREVERSIBLE, and destructive scripts.
    """
    if mode is not None:
        perm_mode = (mode or "default").strip().lower()
    else:
        perm_mode = str(
            QgsSettings().value("aigis/permission_mode", "", type=str) or ""
        ).strip().lower()

    if perm_mode == "review":
        return True

    if risk == ToolRisk.READ:
        return False

    if risk == ToolRisk.REVERSIBLE:
        return perm_mode not in ("auto", "turbo")

    if (
        perm_mode == "turbo"
        and risk == ToolRisk.CODE
        and (tool_name or "").strip().lower() == "run_pyqgis_script"
        and isinstance(args, dict)
        and isinstance(args.get("code"), str)
        and is_turbo_safe_pyqgis_script(args["code"])
    ):
        return False

    if risk in TIER3_RISKS:
        return True

    return True


class ToolExecutor(QObject):
    """Executes registry tools with risk gating, timing, and UI signals."""

    toolCallStarted = pyqtSignal(str, str, dict)
    toolCallFinished = pyqtSignal(str, str, bool, str, int, object)
    confirmationRequested = pyqtSignal(str, str, dict, str)

    def __init__(self, registry: ToolRegistry, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._registry = registry
        self._pending: dict[str, tuple[str, dict, Callable[[dict], None]]] = {}

    @property
    def registry(self) -> ToolRegistry:
        return self._registry

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    def execute_async(
        self,
        name: str,
        args: Optional[dict],
        callback: Callable[[dict], None],
    ) -> str:
        """Execute *name* immediately or queue for confirmation if risky."""
        call_id = uuid.uuid4().hex[:12]
        clean_args = dict(args or {})
        spec = self._registry.get(name)

        if spec is None:
            err = f"Unknown tool: {name}"
            self.toolCallStarted.emit(call_id, name, clean_args)
            self.toolCallFinished.emit(call_id, name, False, err, 0, None)
            callback({"ok": False, "result": None, "error": err})
            return call_id

        if needs_confirmation(spec.risk, tool_name=name, args=clean_args):
            self._pending[call_id] = (name, clean_args, callback)
            self.confirmationRequested.emit(
                call_id, name, clean_args, spec.risk.value
            )
            return call_id

        self._run_now(call_id, name, clean_args, callback)
        return call_id

    def resolve_confirmation(self, call_id: str, approved: bool) -> bool:
        """Approve or reject a pending confirmation request."""
        entry = self._pending.pop(call_id, None)
        if entry is None:
            return False
        name, clean_args, callback = entry
        if approved:
            self._run_now(call_id, name, clean_args, callback)
        else:
            err = "User rejected this action in QGIS."
            self.toolCallStarted.emit(call_id, name, clean_args)
            self.toolCallFinished.emit(call_id, name, False, err, 0, None)
            callback({"ok": False, "result": None, "error": err})
        return True

    def reject_all_pending(self) -> int:
        """Reject all pending confirmation requests (e.g., on Stop/New Chat)."""
        pending_ids = list(self._pending.keys())
        for cid in pending_ids:
            self.resolve_confirmation(cid, False)
        return len(pending_ids)

    def _run_now(
        self,
        call_id: str,
        name: str,
        clean_args: dict,
        callback: Callable[[dict], None],
    ) -> None:
        self.toolCallStarted.emit(call_id, name, clean_args)
        t0 = time.monotonic()
        try:
            result = self._registry.call(name, clean_args)
            duration_ms = int((time.monotonic() - t0) * 1000)
            summary_obj = dict(result) if isinstance(result, dict) else result
            if isinstance(summary_obj, dict) and "_image_png_base64" in summary_obj:
                summary_obj.pop("_image_png_base64", None)
            summary = json.dumps(summary_obj, ensure_ascii=False, indent=2)[:500]
            self.toolCallFinished.emit(
                call_id, name, True, summary, duration_ms, result
            )
            callback({"ok": True, "result": result, "error": None})
        except ToolError as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            msg = str(exc)
            self.toolCallFinished.emit(call_id, name, False, msg, duration_ms, None)
            callback({"ok": False, "result": None, "error": msg})
        except Exception as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            msg = f"Unexpected tool error: {exc}"
            self.toolCallFinished.emit(call_id, name, False, msg, duration_ms, None)
            callback({"ok": False, "result": None, "error": msg})
