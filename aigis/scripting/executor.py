"""Guarded in-process PyQGIS script executor with output capture and limited undo."""

from contextlib import redirect_stderr, redirect_stdout
import io
import logging
import traceback

import qgis.core as qgis_core
from qgis.core import QgsProject

from ..tools.core_read import _to_jsonable
from ..tools.journal import TaskJournal
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec
from .ast_guard import check_code

MAX_OUTPUT_CHARS = 20000
_LOGGER = logging.getLogger(__name__)


def register_script_executor_tools(
    registry: ToolRegistry, iface, journal: TaskJournal
) -> None:
    """Register run_pyqgis_script tool (ToolRisk.CODE — always requires approval)."""

    def run_pyqgis_script(args: dict) -> dict:
        code = args.get("code") or ""
        if not code.strip():
            raise ToolError("Parameter 'code' is required.")

        violations = check_code(code)
        if violations:
            raise ToolError(
                "PyQGIS script blocked by AST safety guard:\n- "
                + "\n- ".join(violations)
            )

        project = QgsProject.instance()
        before_ids = set(project.mapLayers().keys())

        namespace: dict = {
            "iface": iface,
            "QgsProject": QgsProject,
            "result": None,
        }
        for name in dir(qgis_core):
            if not name.startswith("_"):
                namespace[name] = getattr(qgis_core, name)
        try:
            import processing  # noqa: F401

            namespace["processing"] = processing
        except Exception as exc:
            _LOGGER.debug("Processing module unavailable in script namespace: %s", exc)

        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()

        try:
            compiled = compile(code, "<aigis_pyqgis>", "exec")
            with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
                exec(compiled, namespace)  # nosec B102 - AST-guarded by ast_guard.check_code and gated behind user confirmation (ToolRisk.CODE)
        except Exception:
            return {
                "ok": False,
                "stdout": stdout_buf.getvalue()[:MAX_OUTPUT_CHARS],
                "stderr": stderr_buf.getvalue()[:MAX_OUTPUT_CHARS],
                "traceback": traceback.format_exc()[:MAX_OUTPUT_CHARS],
            }

        after_ids = list(project.mapLayers().keys())
        new_ids = [lid for lid in after_ids if lid not in before_ids]
        if new_ids:
            def _undo(ids=list(new_ids)):
                proj = QgsProject.instance()
                for lid in ids:
                    proj.removeMapLayer(lid)

            journal.record(
                f"Remove {len(new_ids)} layer(s) created by PyQGIS script",
                _undo,
            )

        return {
            "ok": True,
            "stdout": stdout_buf.getvalue()[:MAX_OUTPUT_CHARS],
            "stderr": stderr_buf.getvalue()[:MAX_OUTPUT_CHARS],
            "result": _to_jsonable(namespace.get("result")),
            "added_layers": new_ids,
            "undo_scope": "only newly added layers",
        }

    registry.register(
        ToolSpec(
            name="run_pyqgis_script",
            description=(
                "Execute a guarded PyQGIS script in-process as a last resort when "
                "built-in tools and Processing algorithms cannot express the operation. "
                "Always requires user confirmation."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "code": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["code"],
            },
            handler=run_pyqgis_script,
            risk=ToolRisk.CODE,
            toolset="scripting",
        )
    )
