"""Dynamic QGIS Processing meta-tools: search, describe, and run algorithms."""

import os
import time
from typing import Optional

from qgis.PyQt.QtCore import QCoreApplication
from qgis.core import (
    QgsApplication,
    QgsMapLayer,
    QgsProcessing,
    QgsProcessingAlgRunnerTask,
    QgsProcessingAlgorithm,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProcessingParameterDefinition,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterMapLayer,
    QgsProcessingParameterMultipleLayers,
    QgsProcessingParameterRasterLayer,
    QgsProcessingParameterVectorLayer,
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
)

from ..processing_index.bm25 import ProcessingIndex
from .core_mutate import RASTER_EXTENSIONS
from .core_read import _find_layer, _to_jsonable
from .journal import TaskJournal
from .registry import ToolError, ToolRegistry, ToolRisk, ToolSpec


class _FeedbackCollector(QgsProcessingFeedback):
    """Captures error and info messages from a Processing run."""

    def __init__(self):
        super().__init__()
        self.errors: list[str] = []

    def reportError(self, error: str, fatalError: bool = False) -> None:
        self.errors.append(str(error))
        super().reportError(error, fatalError)


class ProcessingController:
    """Holds the lazy BM25 index and active Processing feedback for cancellation."""

    def __init__(self):
        self.index = ProcessingIndex()
        self._indexed = False
        self._active_feedback: Optional[QgsProcessingFeedback] = None
        self.history: list[dict] = []

    def ensure_indexed(self) -> int:
        if not self._indexed:
            count = self.index.build_from_qgis()
            self._indexed = True
            return count
        return self.index.total_docs

    def cancel_active(self) -> None:
        """Cancel the currently running Processing algorithm, if any."""
        if self._active_feedback is not None:
            self._active_feedback.cancel()


def _is_destination_param(param: QgsProcessingParameterDefinition) -> bool:
    if hasattr(param, "isDestination") and callable(param.isDestination):
        return bool(param.isDestination())
    return param.type() in (
        "sink",
        "vectorDestination",
        "rasterDestination",
        "fileDestination",
        "folderDestination",
    )


def _is_optional_param(param: QgsProcessingParameterDefinition) -> bool:
    try:
        flag = QgsProcessingParameterDefinition.Flag.FlagOptional
    except AttributeError:
        flag = getattr(QgsProcessingParameterDefinition, "FlagOptional", 0)
    return bool(param.flags() & flag)


def _no_threading_flag(alg) -> bool:
    try:
        flag = QgsProcessingAlgorithm.Flag.FlagNoThreading
    except AttributeError:
        flag = getattr(QgsProcessingAlgorithm, "FlagNoThreading", 0)
    return bool(alg.flags() & flag)


def _resolve_parameters(alg, raw_params: dict) -> dict:
    """Resolve layer names, enum labels, and default temporary outputs."""
    resolved = dict(raw_params or {})
    layer_param_types = (
        QgsProcessingParameterFeatureSource,
        QgsProcessingParameterVectorLayer,
        QgsProcessingParameterRasterLayer,
        QgsProcessingParameterMapLayer,
    )

    for p in alg.parameterDefinitions():
        pname = p.name()
        if _is_destination_param(p):
            if pname not in resolved or resolved[pname] in (None, ""):
                resolved[pname] = QgsProcessing.TEMPORARY_OUTPUT
            continue

        if pname not in resolved or resolved[pname] is None:
            continue

        val = resolved[pname]
        if isinstance(p, layer_param_types):
            if isinstance(val, str) and not os.path.exists(val):
                resolved[pname] = _find_layer(val)
        elif isinstance(p, QgsProcessingParameterMultipleLayers):
            if isinstance(val, list):
                new_list = []
                for item in val:
                    if isinstance(item, str) and not os.path.exists(item):
                        new_list.append(_find_layer(item))
                    else:
                        new_list.append(item)
                resolved[pname] = new_list
        elif isinstance(p, QgsProcessingParameterEnum):
            if isinstance(val, str):
                options = [str(opt) for opt in p.options()]
                lowered = [opt.lower() for opt in options]
                if val.strip().lower() in lowered:
                    resolved[pname] = lowered.index(val.strip().lower())

    return resolved


def register_processing_tools(
    registry: ToolRegistry, iface, journal: TaskJournal
) -> ProcessingController:
    """Register search_algorithms, describe_algorithm, and run_algorithm."""
    controller = ProcessingController()

    def search_algorithms(args: dict) -> dict:
        query = (args.get("query") or "").strip()
        if not query:
            raise ToolError("Parameter 'query' is required.")
        try:
            limit = int(args.get("limit", 10))
        except (TypeError, ValueError) as exc:
            raise ToolError(f"Invalid 'limit': {args.get('limit')}") from exc
        limit = max(1, min(25, limit))
        provider = args.get("provider")

        controller.ensure_indexed()
        matches = controller.index.search(query, limit=limit, provider=provider)
        return {
            "query": query,
            "total_indexed": controller.index.total_docs,
            "matches": matches,
        }

    def describe_algorithm(args: dict) -> dict:
        alg_id = (args.get("algorithm_id") or "").strip()
        if not alg_id:
            raise ToolError("Parameter 'algorithm_id' is required.")
        reg = QgsApplication.processingRegistry()
        alg = reg.algorithmById(alg_id) if reg is not None else None
        if alg is None:
            raise ToolError(f"Processing algorithm not found: {alg_id}")

        params = []
        for p in alg.parameterDefinitions():
            item = {
                "name": p.name(),
                "description": p.description(),
                "type": p.type(),
                "required": not _is_optional_param(p),
                "default": _to_jsonable(p.defaultValue()),
                "is_destination": _is_destination_param(p),
            }
            if isinstance(p, QgsProcessingParameterEnum):
                item["options"] = [
                    {"index": idx, "label": str(opt)}
                    for idx, opt in enumerate(p.options())
                ]
            params.append(item)

        outputs = [
            {
                "name": o.name(),
                "description": o.description(),
                "type": o.type(),
            }
            for o in alg.outputDefinitions()
        ]

        prov = alg.provider()
        return {
            "id": alg.id(),
            "name": alg.displayName(),
            "group": alg.group() or "",
            "provider": prov.id() if prov is not None else "",
            "short_description": alg.shortDescription() or "",
            "parameters": params,
            "outputs": outputs,
        }

    def run_algorithm(args: dict) -> dict:
        alg_id = (args.get("algorithm_id") or "").strip()
        if not alg_id:
            raise ToolError("Parameter 'algorithm_id' is required.")
        reg = QgsApplication.processingRegistry()
        alg = reg.algorithmById(alg_id) if reg is not None else None
        if alg is None:
            raise ToolError(f"Processing algorithm not found: {alg_id}")

        raw_params = args.get("parameters") or {}
        if not isinstance(raw_params, dict):
            raise ToolError("Parameter 'parameters' must be an object/dictionary.")
        load_outputs = bool(args.get("load_outputs", True))
        output_name = (args.get("output_name") or "").strip()

        resolved = _resolve_parameters(alg, raw_params)

        context = QgsProcessingContext()
        context.setProject(QgsProject.instance())
        context.setTransformContext(QgsProject.instance().transformContext())
        feedback = _FeedbackCollector()
        controller._active_feedback = feedback

        try:
            task_mgr = QgsApplication.taskManager()
            if not _no_threading_flag(alg) and task_mgr is not None:
                state = {"done": False, "ok": False, "results": {}}
                task = QgsProcessingAlgRunnerTask(alg, resolved, context, feedback)

                def _on_executed(successful: bool, results: dict) -> None:
                    state["ok"] = bool(successful)
                    state["results"] = dict(results or {})
                    state["done"] = True

                task.executed.connect(_on_executed)
                task_mgr.addTask(task)
                while not state["done"]:
                    QCoreApplication.processEvents()
                    time.sleep(0.01)

                ok = state["ok"]
                results = state["results"]
            else:
                results, ok = alg.run(resolved, context, feedback)
        finally:
            if controller._active_feedback is feedback:
                controller._active_feedback = None

        if feedback.isCanceled():
            raise ToolError(f"Algorithm '{alg_id}' was cancelled.")
        if not ok:
            detail = "; ".join(feedback.errors) if feedback.errors else "execution failed"
            raise ToolError(f"Algorithm '{alg_id}' failed: {detail}")

        loaded_layers: list[dict] = []
        added_ids: list[str] = []
        output_map: dict[str, str] = {}

        if load_outputs and isinstance(results, dict):
            first = True
            for key, val in results.items():
                layer_obj = None
                if val is not None:
                    taken = context.takeResultLayer(str(val))
                    if isinstance(taken, QgsMapLayer) and taken.isValid():
                        layer_obj = taken

                if layer_obj is None and isinstance(val, str) and os.path.isfile(val):
                    ext = os.path.splitext(val)[1].lower()
                    if ext in RASTER_EXTENSIONS:
                        cand = QgsRasterLayer(val, os.path.basename(val))
                    else:
                        cand = QgsVectorLayer(val, os.path.basename(val), "ogr")
                    if cand.isValid():
                        layer_obj = cand

                if layer_obj is not None:
                    if first and output_name:
                        layer_obj.setName(output_name)
                    else:
                        layer_obj.setName(f"{alg.displayName()} ({key})")
                    first = False
                    QgsProject.instance().addMapLayer(layer_obj)
                    added_ids.append(layer_obj.id())
                    output_map[str(key)] = layer_obj.id()

                    item = {
                        "id": layer_obj.id(),
                        "name": layer_obj.name(),
                        "crs": layer_obj.crs().authid() if layer_obj.crs().isValid() else "",
                    }
                    if isinstance(layer_obj, QgsVectorLayer):
                        item["type"] = "vector"
                        item["feature_count"] = layer_obj.featureCount()
                    elif isinstance(layer_obj, QgsRasterLayer):
                        item["type"] = "raster"
                    loaded_layers.append(item)

        if added_ids:
            def _undo(ids=list(added_ids)):
                proj = QgsProject.instance()
                for lid in ids:
                    proj.removeMapLayer(lid)

            journal.record(f"Remove outputs from '{alg_id}'", _undo)

        layer_params: dict = {}
        for pk, pv in resolved.items():
            if isinstance(pv, QgsMapLayer):
                layer_params[pk] = pv.id()
            elif isinstance(pv, list) and any(isinstance(x, QgsMapLayer) for x in pv):
                layer_params[pk] = [
                    x.id() if isinstance(x, QgsMapLayer) else x for x in pv
                ]

        controller.history.append(
            {
                "task_id": journal.active_task_id or "default",
                "alg_id": alg_id,
                "raw_params": dict(raw_params),
                "layer_params": layer_params,
                "outputs": output_map,
            }
        )

        return {
            "algorithm_id": alg_id,
            "loaded_layers": loaded_layers,
            "raw_outputs": _to_jsonable(results),
        }

    registry.register(
        ToolSpec(
            name="search_algorithms",
            description=(
                "Search all QGIS Processing algorithms (native, GDAL, GRASS, etc.) "
                "using BM25 with Indonesian and English GIS synonyms."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search query in Indonesian or English (e.g., 'buffer', 'potong poligon', 'hillshade').",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum matches to return (1-25, default 10).",
                    },
                    "provider": {
                        "type": "string",
                        "description": "Optional provider filter (e.g., 'native', 'gdal', 'grass').",
                    },
                },
                "required": ["query"],
            },
            handler=search_algorithms,
            risk=ToolRisk.READ,
            toolset="processing",
        )
    )
    registry.register(
        ToolSpec(
            name="describe_algorithm",
            description=(
                "Inspect the full parameter definitions, types, defaults, enum options, "
                "and outputs of a QGIS Processing algorithm before running it."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "algorithm_id": {
                        "type": "string",
                        "description": "Processing algorithm ID (e.g., 'native:buffer').",
                    }
                },
                "required": ["algorithm_id"],
            },
            handler=describe_algorithm,
            risk=ToolRisk.READ,
            toolset="processing",
        )
    )
    registry.register(
        ToolSpec(
            name="run_algorithm",
            description=(
                "Execute any QGIS Processing algorithm with given parameters, "
                "automatically resolving project layer names, loading outputs into QGIS, "
                "and recording them for 1-click Undo."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "algorithm_id": {
                        "type": "string",
                        "description": "Processing algorithm ID (e.g., 'native:buffer').",
                    },
                    "parameters": {
                        "type": "object",
                        "description": "Dictionary of parameter names and values.",
                    },
                    "load_outputs": {
                        "type": "boolean",
                        "description": "Whether to load output layers into the QGIS project (default true).",
                    },
                    "output_name": {
                        "type": "string",
                        "description": "Optional display name for the primary output layer.",
                    },
                },
                "required": ["algorithm_id", "parameters"],
            },
            handler=run_algorithm,
            risk=ToolRisk.REVERSIBLE,
            toolset="processing",
        )
    )

    return controller
