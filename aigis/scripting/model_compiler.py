"""Compile Processing workflow history into a reusable QGIS .model3 file."""

import logging
import os
import re

from qgis.core import (
    QgsApplication,
    QgsProcessingModelAlgorithm,
    QgsProcessingModelChildAlgorithm,
    QgsProcessingModelChildParameterSource,
    QgsProcessingModelOutput,
    QgsProcessingModelParameter,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterRasterLayer,
    QgsProject,
    QgsRasterLayer,
)

from ..tools.journal import TaskJournal
from ..tools.processing_tools import ProcessingController, _is_destination_param
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec


def _refresh_model_provider() -> None:
    reg = QgsApplication.processingRegistry()
    if reg is None:
        return
    prov = reg.providerById("model")
    if prov is not None:
        try:
            prov.refreshAlgorithms()
        except Exception as exc:
            logging.getLogger(__name__).debug("Failed refreshing model provider algorithms: %s", exc)


def register_model_compiler_tools(
    registry: ToolRegistry,
    journal: TaskJournal,
    processing_controller: ProcessingController,
) -> None:
    """Register export_processing_model tool."""

    def export_processing_model(args: dict) -> dict:
        name = (args.get("name") or "").strip()
        group = (args.get("group") or "AIGIS").strip()
        task_arg = (args.get("task") or "last").strip()
        if not name:
            raise ToolError("Parameter 'name' is required.")

        history = processing_controller.history
        if not history:
            raise ToolError(
                "No Processing algorithm runs recorded yet in this session."
            )

        if task_arg == "last":
            target_task_id = history[-1]["task_id"]
        else:
            target_task_id = task_arg

        steps = [h for h in history if h["task_id"] == target_task_id]
        if not steps:
            raise ToolError(
                f"No Processing steps found for task '{target_task_id}'."
            )

        model = QgsProcessingModelAlgorithm(name, group)
        reg = QgsApplication.processingRegistry()

        prev_outputs: dict[str, tuple[str, str]] = {}
        input_param_map: dict[str, str] = {}
        input_counter = 0

        for idx, step in enumerate(steps):
            alg_id = step["alg_id"]
            alg = reg.algorithmById(alg_id) if reg is not None else None
            if alg is None:
                raise ToolError(f"Algorithm '{alg_id}' not found in registry.")

            child_id = f"alg_{idx + 1}"
            child = QgsProcessingModelChildAlgorithm(alg_id)
            child.setChildId(child_id)
            child.setDescription(alg.displayName())

            is_last_step = idx == len(steps) - 1
            model_outputs = {}

            for p in alg.parameterDefinitions():
                pname = p.name()
                if _is_destination_param(p):
                    if is_last_step and (pname in step["outputs"] or not model_outputs):
                        out_name = f"output_{idx + 1}"
                        model_out = QgsProcessingModelOutput(
                            out_name, f"{alg.displayName()} Output"
                        )
                        model_out.setChildId(child_id)
                        model_out.setChildOutputName(pname)
                        model_outputs[pname] = model_out
                    continue

                if pname in step["layer_params"]:
                    lid_val = step["layer_params"][pname]
                    if isinstance(lid_val, list):
                        sources = []
                        for lid in lid_val:
                            sources.append(
                                _resolve_layer_source(
                                    str(lid),
                                    prev_outputs,
                                    input_param_map,
                                    model,
                                    lambda: _next_input_name(),
                                )
                            )
                        child.addParameterSources(pname, sources)
                    else:
                        lid = str(lid_val)
                        if lid in prev_outputs:
                            src_cid, src_out = prev_outputs[lid]
                            src = QgsProcessingModelChildParameterSource.fromChildOutput(
                                src_cid, src_out
                            )
                        else:
                            if lid not in input_param_map:
                                input_counter += 1
                                mp_name = f"input_{input_counter}"
                                lyr = QgsProject.instance().mapLayer(lid)
                                desc = lyr.name() if lyr is not None else mp_name
                                if isinstance(lyr, QgsRasterLayer):
                                    pdef = QgsProcessingParameterRasterLayer(mp_name, desc)
                                else:
                                    pdef = QgsProcessingParameterFeatureSource(mp_name, desc)
                                model.addModelParameter(
                                    pdef, QgsProcessingModelParameter(mp_name)
                                )
                                input_param_map[lid] = mp_name
                            mp_name = input_param_map[lid]
                            src = QgsProcessingModelChildParameterSource.fromModelParameter(
                                mp_name
                            )
                        child.addParameterSources(pname, [src])
                elif pname in step["raw_params"]:
                    child.addParameterSources(
                        pname,
                        [
                            QgsProcessingModelChildParameterSource.fromStaticValue(
                                step["raw_params"][pname]
                            )
                        ],
                    )

            if model_outputs:
                child.setModelOutputs(model_outputs)

            model.addChildAlgorithm(child)
            for out_key, out_lid in step["outputs"].items():
                prev_outputs[str(out_lid)] = (child_id, str(out_key))

        settings_dir = QgsApplication.qgisSettingsDirPath() or os.path.expanduser("~")
        models_dir = os.path.join(settings_dir, "processing", "models")
        os.makedirs(models_dir, exist_ok=True)
        safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "aigis_model"
        model_path = os.path.join(models_dir, f"{safe_name}.model3")

        if not model.toFile(model_path):
            raise ToolError(f"Failed to save Processing model to {model_path}.")

        _refresh_model_provider()

        warnings = []
        for entry in journal.tasks:
            if entry.task_id == target_task_id:
                for rec in entry.records:
                    if not rec.description.startswith("Remove outputs from '"):
                        warnings.append(
                            f"Non-Processing step not included in model: {rec.description}"
                        )

        def _undo(path=model_path):
            if os.path.isfile(path):
                os.remove(path)
            _refresh_model_provider()

        journal.record(f"Remove exported Processing model '{safe_name}.model3'", _undo)
        return {
            "name": name,
            "group": group,
            "model_path": model_path,
            "step_count": len(steps),
            "inputs": list(input_param_map.values()),
            "warnings": warnings,
        }

    def _next_input_name():
        return ""

    def _resolve_layer_source(
        lid, prev_outputs, input_param_map, model, _unused
    ):
        if lid in prev_outputs:
            src_cid, src_out = prev_outputs[lid]
            return QgsProcessingModelChildParameterSource.fromChildOutput(
                src_cid, src_out
            )
        if lid not in input_param_map:
            mp_name = f"input_{len(input_param_map) + 1}"
            lyr = QgsProject.instance().mapLayer(lid)
            desc = lyr.name() if lyr is not None else mp_name
            if isinstance(lyr, QgsRasterLayer):
                pdef = QgsProcessingParameterRasterLayer(mp_name, desc)
            else:
                pdef = QgsProcessingParameterFeatureSource(mp_name, desc)
            model.addModelParameter(pdef, QgsProcessingModelParameter(mp_name))
            input_param_map[lid] = mp_name
        return QgsProcessingModelChildParameterSource.fromModelParameter(
            input_param_map[lid]
        )

    registry.register(
        ToolSpec(
            name="export_processing_model",
            description=(
                "Compile the Processing steps from the latest (or specified) task "
                "into a reusable QGIS Processing Model (.model3) and register it "
                "in the Processing Toolbox."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "group": {"type": "string"},
                    "task": {"type": "string"},
                },
                "required": ["name"],
            },
            handler=export_processing_model,
            risk=ToolRisk.REVERSIBLE,
            toolset="scripting",
        )
    )
