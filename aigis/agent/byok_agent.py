"""In-process BYOK multi-provider agent running its LLM loop on a QThread."""

import inspect
import json
import threading
from typing import Callable, Optional

from qgis.PyQt.QtCore import QObject, QThread, Qt, pyqtSignal, pyqtSlot

from ..llm.base import LlmAdapter, LlmError, Message
from ..llm.factory import create_adapter
from ..storage.secrets import get_api_key
from ..storage.settings import (
    load_cached_models,
    load_config,
    load_effort_level,
    model_cache_key,
    save_cached_models,
    save_config,
    save_effort_level,
)
from ..tools.executor import ToolExecutor
from .prompts import build_system_prompt

MAX_TOOL_RESULT_CHARS = 20000

OPTIONAL_TOOLSETS = (
    "connectors",
    "database",
    "cartography",
    "scripting",
    "plugins",
)

LOAD_TOOLSET_DECL = {
    "name": "load_toolset",
    "description": (
        "Load an additional domain toolset into the current session on demand: "
        "'connectors' (OSM/STAC/WMS/WFS/basemaps/CKAN), 'database' (PostGIS/GPKG SQL/join), "
        "'cartography' (symbology/labels/Print Layout/PDF/preview), 'scripting' "
        "(PyQGIS script/model3 compiler), or 'plugins' (3rd-party plugins/QMS)."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "Toolset name to load.",
            }
        },
        "required": ["name"],
    },
}


def estimate_tokens(messages: list[Message]) -> int:
    """Rough token count estimate (~4 chars per token)."""
    return sum(len(m.content or "") for m in messages) // 4


def compact_messages(
    messages: list[Message],
    adapter: LlmAdapter,
    model: str,
    min_messages: int = 9,
    keep_recent: int = 6,
) -> Optional[list[Message]]:
    """Summarize older turns while preserving system prompt and recent messages."""
    if len(messages) < max(3, min_messages):
        return None

    sys_msg = messages[0] if messages[0].role == "system" else None
    start_idx = 1 if sys_msg is not None else 0
    split_idx = max(start_idx + 1, len(messages) - max(1, keep_recent))

    # Do not split in the middle of an assistant(tool_calls) -> tool sequence
    while split_idx > start_idx and messages[split_idx].role == "tool":
        split_idx -= 1
    if split_idx <= start_idx:
        return None

    middle = messages[start_idx:split_idx]
    tail = messages[split_idx:]

    transcript = "\n".join(
        f"[{m.role}] {m.content[:1000]}" for m in middle if m.content
    )
    prompt = [
        Message(
            role="system",
            content="Summarize the following GIS conversation and project state concisely.",
        ),
        Message(role="user", content=transcript or "(empty)"),
    ]
    turn = adapter.stream_chat(
        messages=prompt, tools=[], model=model, temperature=0.1
    )
    summary_msg = Message(
        role="system",
        content=f"Ringkasan percakapan sebelumnya:\n{turn.text.strip()}",
    )
    new_list = ([sys_msg] if sys_msg is not None else []) + [summary_msg] + tail
    return new_list


class _MainThreadDispatcher(QObject):
    """Receives tool call requests on the main thread and invokes ToolExecutor."""

    def __init__(self, executor: ToolExecutor, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._executor = executor

    @pyqtSlot(str, dict, object, dict)
    def dispatchTool(
        self, name: str, args: dict, done_event: object, out_box: dict
    ) -> None:
        def _on_done(outcome: dict) -> None:
            out_box["outcome"] = outcome
            done_event.set()

        self._executor.execute_async(name, args, _on_done)


class _ByokWorker(QObject):
    """Worker object living on a background QThread running the LLM loop."""

    chunkReady = pyqtSignal(str)
    usageUpdated = pyqtSignal(int, int)
    contextUsageUpdated = pyqtSignal(int, bool)
    contextCompacted = pyqtSignal()
    compactFinished = pyqtSignal(bool)
    modelsUpdated = pyqtSignal(list, str)
    requestTool = pyqtSignal(str, dict, object, dict)
    finished = pyqtSignal(str)
    errorOccurred = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    @pyqtSlot(object, str, str)
    def fetchModels(self, adapter: LlmAdapter, current_model: str, _cache_key: str) -> None:
        """Fetch available models from the adapter in the background worker thread."""
        try:
            raw_models = adapter.list_models()
        except Exception:
            return
        models_list: list[dict] = []
        seen: set[str] = set()
        for item in raw_models or []:
            if isinstance(item, dict):
                mid = str(item.get("id") or item.get("name") or "").strip()
                mname = str(item.get("name") or mid).strip()
            else:
                mid = str(item or "").strip()
                mname = mid
            if mid and mid not in seen:
                seen.add(mid)
                models_list.append({"id": mid, "name": mname})
        cur = (current_model or "").strip()
        if cur and cur not in seen:
            models_list.insert(0, {"id": cur, "name": cur})
        active = cur or (models_list[0]["id"] if models_list else "")
        if models_list:
            self.modelsUpdated.emit(models_list, active)

    @pyqtSlot(object, list, object, object, str, float, int, int, str)
    def runTurn(
        self,
        adapter: LlmAdapter,
        messages: list,
        registry,
        active_toolsets: set,
        model: str,
        temperature: float,
        max_steps: int,
        compact_threshold: int,
        reasoning_effort: str = "",
    ) -> None:
        self._cancelled = False
        try:
            if estimate_tokens(messages) > compact_threshold:
                compacted = compact_messages(messages, adapter, model)
                if compacted is not None:
                    messages[:] = compacted
                    self.contextCompacted.emit()
                    self.contextUsageUpdated.emit(estimate_tokens(messages), True)

            for _step in range(max(1, max_steps)):
                if self._cancelled:
                    self.finished.emit("cancelled")
                    return

                tools = registry.list_tools(toolsets=active_toolsets) + [
                    LOAD_TOOLSET_DECL
                ]
                call_kwargs = {
                    "messages": messages,
                    "tools": tools,
                    "model": model,
                    "temperature": temperature,
                    "on_text": self.chunkReady.emit,
                    "cancel_flag": lambda: self._cancelled,
                }
                if reasoning_effort:
                    try:
                        sig = inspect.signature(adapter.stream_chat)
                        if "reasoning_effort" in sig.parameters or any(
                            p.kind == inspect.Parameter.VAR_KEYWORD
                            for p in sig.parameters.values()
                        ):
                            call_kwargs["reasoning_effort"] = reasoning_effort
                    except (TypeError, ValueError):
                        pass
                turn = adapter.stream_chat(**call_kwargs)

                in_tok = int((turn.usage or {}).get("input", 0))
                out_tok = int((turn.usage or {}).get("output", 0))
                if in_tok or out_tok:
                    self.usageUpdated.emit(in_tok, out_tok)
                if in_tok > 0:
                    self.contextUsageUpdated.emit(in_tok + out_tok, False)
                else:
                    self.contextUsageUpdated.emit(estimate_tokens(messages), True)

                messages.append(
                    Message(
                        role="assistant",
                        content=turn.text,
                        tool_calls=list(turn.tool_calls),
                        provider_meta=dict(turn.provider_meta or {}),
                    )
                )

                if self._cancelled:
                    self.finished.emit("cancelled")
                    return

                if not turn.tool_calls:
                    self.finished.emit(turn.stop_reason or "end_turn")
                    return

                for tc in turn.tool_calls:
                    if self._cancelled:
                        self.finished.emit("cancelled")
                        return

                    if tc.name == "load_toolset":
                        ts_name = str(
                            (tc.arguments or {}).get("name") or ""
                        ).strip().lower()
                        if ts_name not in OPTIONAL_TOOLSETS:
                            content_str = json.dumps(
                                {
                                    "error": f"Unknown toolset '{ts_name}'. Available: {list(OPTIONAL_TOOLSETS)}"
                                }
                            )
                        else:
                            active_toolsets.add(ts_name)
                            loaded = registry.list_tools(toolsets={ts_name})
                            content_str = json.dumps(
                                {
                                    "loaded_toolset": ts_name,
                                    "tools": [
                                        {
                                            "name": t["name"],
                                            "description": t["description"],
                                        }
                                        for t in loaded
                                    ],
                                },
                                ensure_ascii=False,
                            )
                        messages.append(
                            Message(
                                role="tool",
                                content=content_str,
                                tool_call_id=tc.id,
                                name="load_toolset",
                            )
                        )
                        continue

                    done_event = threading.Event()
                    out_box: dict = {}
                    self.requestTool.emit(tc.name, tc.arguments, done_event, out_box)
                    while not done_event.wait(0.1):
                        if self._cancelled:
                            self.finished.emit("cancelled")
                            return

                    outcome = out_box.get("outcome") or {
                        "ok": False,
                        "error": "Tool execution did not return an outcome.",
                    }
                    b64_img = None
                    if outcome.get("ok"):
                        raw_res = outcome.get("result")
                        res_obj = (
                            dict(raw_res)
                            if isinstance(raw_res, dict)
                            else {"value": raw_res}
                        )
                        raw_img = res_obj.pop("_image_png_base64", None)
                        if raw_img and getattr(adapter, "supports_images", False):
                            b64_img = str(raw_img)
                        content_str = json.dumps(res_obj, ensure_ascii=False)[
                            :MAX_TOOL_RESULT_CHARS
                        ]
                    else:
                        content_str = json.dumps(
                            {"error": outcome.get("error", "Tool error")},
                            ensure_ascii=False,
                        )

                    messages.append(
                        Message(
                            role="tool",
                            content=content_str,
                            tool_call_id=tc.id,
                            name=tc.name,
                            image_base64=b64_img,
                        )
                    )

            self.finished.emit("max_steps")
        except LlmError as exc:
            self.errorOccurred.emit(str(exc))
            self.finished.emit("error")
        except Exception as exc:
            self.errorOccurred.emit(f"BYOK agent error: {exc}")
            self.finished.emit("error")

    @pyqtSlot(object, list, str)
    def runCompact(
        self,
        adapter: LlmAdapter,
        messages: list,
        model: str,
    ) -> None:
        """Manually summarize older conversation turns on the worker thread."""
        try:
            compacted = compact_messages(
                messages, adapter, model, min_messages=4, keep_recent=2
            )
            if compacted is not None:
                messages[:] = compacted
                self.contextCompacted.emit()
                self.contextUsageUpdated.emit(estimate_tokens(messages), True)
                self.compactFinished.emit(True)
                return
            self.compactFinished.emit(False)
        except Exception as exc:
            self.errorOccurred.emit(f"Context compaction error: {exc}")
            self.compactFinished.emit(False)


class ByokAgent(QObject):
    """In-process BYOK agent matching the AcpClient signal/method interface."""

    statusChanged = pyqtSignal(str)
    connectedInfo = pyqtSignal(str)
    messageChunk = pyqtSignal(str)
    thoughtChunk = pyqtSignal(str)
    toolCallEvent = pyqtSignal(str, str, str, str)
    permissionRequested = pyqtSignal(object, str, list)
    promptFinished = pyqtSignal(str)
    errorOccurred = pyqtSignal(str)
    usageUpdated = pyqtSignal(int, int)
    contextUsageUpdated = pyqtSignal(int, bool)
    contextCompacted = pyqtSignal()
    modelsUpdated = pyqtSignal(list, str)
    effortUpdated = pyqtSignal(list, str)

    _startWorkerTurn = pyqtSignal(object, list, object, object, str, float, int, int, str)
    _startFetchModels = pyqtSignal(object, str, str)
    _startCompact = pyqtSignal(object, list, str)

    def __init__(
        self,
        executor: ToolExecutor,
        adapter_factory: Optional[Callable] = None,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self._executor = executor
        self._registry = executor.registry
        self._adapter_factory = adapter_factory
        self._adapter: Optional[LlmAdapter] = None
        self._model = ""
        self._available_models: list[dict] = []
        self._effort = ""
        self._available_efforts: list[dict] = []
        self._temperature = 0.2
        self._max_steps = 25
        self._compact_threshold = 60000
        self._status = "disconnected"
        self._active_toolsets: set[str] = {"core", "processing"}
        self._messages: list[Message] = [
            Message(role="system", content=self._byok_system_prompt())
        ]

        self._dispatcher = _MainThreadDispatcher(executor, self)
        self._thread: Optional[QThread] = None
        self._worker: Optional[_ByokWorker] = None
        self._busy = False
        self._handoff_context = ""

    @staticmethod
    def _byok_system_prompt() -> str:
        base = build_system_prompt(load_config().response_style)
        return (
            base
            + " Note: initially only 'core' and 'processing' toolsets are loaded. "
            "Call load_toolset(name) whenever you need 'connectors', 'database', "
            "'cartography', 'scripting', or 'plugins'."
        )

    @property
    def status(self) -> str:
        return self._status

    @property
    def is_running(self) -> bool:
        return self._adapter is not None

    @property
    def current_model_id(self) -> str:
        return self._model

    @property
    def available_models(self) -> list[dict]:
        return list(self._available_models)

    @property
    def current_effort(self) -> str:
        return self._effort

    @property
    def available_efforts(self) -> list[dict]:
        return list(self._available_efforts)

    @staticmethod
    def _efforts_for_model(model_id: str) -> list[dict]:
        low = (model_id or "").strip().lower()
        reasoning_prefixes = (
            "o1",
            "o3",
            "o4",
            "gpt-5",
            "codex",
            "claude-3-7",
            "claude-3.7",
            "claude-4",
            "claude-5",
            "claude-sonnet-4",
            "claude-opus-4",
            "claude-haiku-4",
            "claude-sonnet-5",
            "claude-opus-5",
            "gemini-2.5",
            "gemini-3",
            "gemini-4",
            "deepseek-r1",
            "qwen3",
            "qwq",
            "gpt-oss",
        )
        if any(tok in low for tok in reasoning_prefixes):
            return [
                {"id": "low", "name": "Low"},
                {"id": "medium", "name": "Medium"},
                {"id": "high", "name": "High"},
            ]
        return []

    def _set_status(self, status: str) -> None:
        self._status = status
        self.statusChanged.emit(status)

    def _ensure_thread(self) -> None:
        if self._thread is not None and self._worker is not None:
            return
        self._thread = QThread(self)
        self._worker = _ByokWorker()
        self._worker.moveToThread(self._thread)

        self._startWorkerTurn.connect(
            self._worker.runTurn, Qt.ConnectionType.QueuedConnection
        )
        self._startFetchModels.connect(
            self._worker.fetchModels, Qt.ConnectionType.QueuedConnection
        )
        self._startCompact.connect(
            self._worker.runCompact, Qt.ConnectionType.QueuedConnection
        )
        self._worker.modelsUpdated.connect(
            self._on_worker_models_fetched, Qt.ConnectionType.QueuedConnection
        )
        self._worker.chunkReady.connect(
            self.messageChunk.emit, Qt.ConnectionType.QueuedConnection
        )
        self._worker.usageUpdated.connect(
            self.usageUpdated.emit, Qt.ConnectionType.QueuedConnection
        )
        self._worker.contextUsageUpdated.connect(
            self.contextUsageUpdated.emit, Qt.ConnectionType.QueuedConnection
        )
        self._worker.contextCompacted.connect(
            self.contextCompacted.emit, Qt.ConnectionType.QueuedConnection
        )
        self._worker.compactFinished.connect(
            self._on_compact_finished, Qt.ConnectionType.QueuedConnection
        )
        self._worker.requestTool.connect(
            self._dispatcher.dispatchTool, Qt.ConnectionType.QueuedConnection
        )
        self._worker.finished.connect(
            self._on_worker_finished, Qt.ConnectionType.QueuedConnection
        )
        self._worker.errorOccurred.connect(
            self.errorOccurred.emit, Qt.ConnectionType.QueuedConnection
        )
        self._thread.start()

    def start(
        self,
        _cwd: str = "",
        _mcp_servers: Optional[list[dict]] = None,
        _command: Optional[str] = None,
        _args: Optional[list[str]] = None,
    ) -> None:
        """Prepare the configured LLM adapter without spawning an external CLI."""
        cfg = load_config()
        self._model = cfg.byok_model.strip()
        self._temperature = cfg.temperature
        self._max_steps = cfg.max_steps
        self._compact_threshold = cfg.compact_threshold_tokens

        api_key = get_api_key(cfg.byok_provider)
        if self._adapter_factory is not None:
            self._adapter = self._adapter_factory(
                cfg.byok_provider, api_key, cfg.byok_base_url
            )
        else:
            self._adapter = create_adapter(
                cfg.byok_provider, api_key=api_key, base_url=cfg.byok_base_url
            )

        self._ensure_thread()
        cache_key = model_cache_key(cfg)
        cached_models, cached_cur = load_cached_models(cache_key)
        self._available_models = list(cached_models)
        seen_ids = {m["id"] for m in self._available_models if m.get("id")}
        if self._model and self._model not in seen_ids:
            self._available_models.insert(0, {"id": self._model, "name": self._model})
        elif not self._model:
            if cached_cur:
                self._model = cached_cur
            elif self._available_models:
                self._model = self._available_models[0]["id"]

        self._available_efforts = self._efforts_for_model(self._model)
        saved_effort = load_effort_level(cache_key)
        if self._available_efforts:
            valid_ids = {e["id"] for e in self._available_efforts}
            self._effort = saved_effort if saved_effort in valid_ids else "medium"
        else:
            self._effort = ""

        self._available_efforts = self._efforts_for_model(self._model)
        saved_effort = load_effort_level(model_cache_key(cfg))
        if self._available_efforts:
            valid_ids = {e["id"] for e in self._available_efforts}
            self._effort = saved_effort if saved_effort in valid_ids else "medium"
        else:
            self._effort = ""
        model_label = self._model or "(no model)"
        self.connectedInfo.emit(f"BYOK • {cfg.byok_provider} • {model_label}")
        self.modelsUpdated.emit(list(self._available_models), self._model)
        self.effortUpdated.emit(list(self._available_efforts), self._effort)
        self.effortUpdated.emit(list(self._available_efforts), self._effort)
        self._set_status("ready")

        if len(self._available_models) <= 1 and (bool(api_key) or bool(cfg.byok_base_url.strip())):
            self._startFetchModels.emit(self._adapter, self._model, cache_key)

    def _on_worker_models_fetched(self, models: list, active_model: str) -> None:
        clean = [m for m in (models or []) if isinstance(m, dict) and m.get("id")]
        if not clean:
            return
        self._available_models = clean
        if not self._model and active_model:
            self._model = active_model
        cfg = load_config()
        if self._model and not cfg.byok_model:
            cfg.byok_model = self._model
            save_config(cfg)
        save_cached_models(self._available_models, self._model, model_cache_key(cfg))
        self._available_efforts = self._efforts_for_model(self._model)
        saved_effort = load_effort_level(model_cache_key(cfg))
        if self._available_efforts:
            valid_ids = {e["id"] for e in self._available_efforts}
            self._effort = saved_effort if saved_effort in valid_ids else "medium"
        else:
            self._effort = ""
        model_label = self._model or "(no model)"
        self.connectedInfo.emit(f"BYOK • {cfg.byok_provider} • {model_label}")
        self.modelsUpdated.emit(list(self._available_models), self._model)
        self.effortUpdated.emit(list(self._available_efforts), self._effort)

    def set_model(self, model_id: str) -> None:
        """Switch active BYOK model and persist to QgsSettings while keeping cached list."""
        target = (model_id or "").strip()
        if not target:
            return
        cfg = load_config()
        cfg.byok_model = target
        save_config(cfg)
        self._model = target
        if not any(m.get("id") == target for m in self._available_models):
            self._available_models.append({"id": target, "name": target})
        save_cached_models(self._available_models, target, model_cache_key(cfg))
        self._available_efforts = self._efforts_for_model(target)
        saved_effort = load_effort_level(model_cache_key(cfg))
        if self._available_efforts:
            valid_ids = {e["id"] for e in self._available_efforts}
            self._effort = saved_effort if saved_effort in valid_ids else "medium"
        else:
            self._effort = ""
        self.connectedInfo.emit(f"BYOK • {cfg.byok_provider} • {target}")
        self.modelsUpdated.emit(list(self._available_models), target)
        self.effortUpdated.emit(list(self._available_efforts), self._effort)

    def set_effort(self, effort_id: str) -> None:
        """Persist and apply the selected reasoning/effort level for BYOK."""
        target = (effort_id or "").strip().lower()
        if not target:
            return
        self._effort = target
        save_effort_level(target, model_cache_key())
        self.effortUpdated.emit(list(self._available_efforts), self._effort)

    def restore_context_tokens(self, tokens: int, is_estimated: bool = True) -> None:
        """Emit restored context window token usage when reopening a History session."""
        tok_val = max(0, int(tokens or 0))
        self.contextUsageUpdated.emit(tok_val, bool(is_estimated))

    def refresh_system_prompt(self) -> None:
        """Rebuild the leading system message with current style and user memory."""
        prompt = self._byok_system_prompt()
        if self._messages and self._messages[0].role == "system":
            self._messages[0] = Message(role="system", content=prompt)
        else:
            self._messages.insert(0, Message(role="system", content=prompt))

    def set_handoff_context(self, context: str) -> None:
        """Inject prior conversation context for seamless cross-service handoff."""
        cleaned = (context or "").strip()
        self._handoff_context = cleaned
        if not cleaned:
            return
        self._messages = [
            m
            for m in self._messages
            if not (
                m.role == "system"
                and (m.content or "").startswith("[Context Handoff")
            )
        ]
        insert_at = 1 if (self._messages and self._messages[0].role == "system") else 0
        self._messages.insert(insert_at, Message(role="system", content=cleaned))
        self.contextUsageUpdated.emit(estimate_tokens(self._messages), True)

    def compact_context(self) -> bool:
        """Compact older turns in the active BYOK conversation."""
        if self._busy or self._adapter is None or not self._model:
            return False
        if len(self._messages) < 4:
            return False
        self._busy = True
        self._set_status("busy")
        self._startCompact.emit(self._adapter, self._messages, self._model)
        return True

    def _on_compact_finished(self, _ok: bool) -> None:
        self._busy = False
        self._set_status("ready")

    def new_session(
        self, cwd: str = "", mcp_servers: Optional[list[dict]] = None
    ) -> None:
        """Reset conversation history and active toolsets."""
        self.cancel_prompt()
        self._handoff_context = ""
        self._active_toolsets = {"core", "processing"}
        self._messages = [Message(role="system", content=self._byok_system_prompt())]
        self.contextUsageUpdated.emit(0, False)
        self.start(cwd, mcp_servers)

    def send_prompt(self, text: str, images: Optional[list[dict]] = None) -> None:
        """Append a user prompt (with optional staged images) and run the LLM tool loop."""
        if self._adapter is None:
            self.start()
        if not self._model:
            self.errorOccurred.emit(
                "No BYOK model selected. Open Settings -> API-Key and choose a model."
            )
            self._set_status("ready")
            self.promptFinished.emit("error")
            return
        if self._busy:
            self.errorOccurred.emit("Agent is already processing a prompt.")
            return

        b64_images = [
            str(img.get("data") or "").strip()
            for img in (images or [])
            if isinstance(img, dict) and img.get("data")
        ]
        prompt_text = (text or "").strip()
        if not prompt_text and b64_images:
            prompt_text = "Please inspect the attached image in the context of this QGIS project."

        self._messages.append(
            Message(
                role="user",
                content=prompt_text,
                image_base64=b64_images[0] if b64_images else None,
                images_base64=b64_images,
            )
        )
        self._busy = True
        self._set_status("busy")
        self._startWorkerTurn.emit(
            self._adapter,
            self._messages,
            self._registry,
            self._active_toolsets,
            self._model,
            self._temperature,
            self._max_steps,
            self._compact_threshold,
            self._effort,
        )

    def _on_worker_finished(self, stop_reason: str) -> None:
        self._busy = False
        self._set_status("ready")
        self.promptFinished.emit(stop_reason)

    def cancel_prompt(self) -> None:
        """Cancel the active worker loop and reject any pending tool confirmations."""
        if self._worker is not None:
            self._worker.cancel()
        self._executor.reject_all_pending()

    def respond_permission(self, _rpc_id, _option_id: Optional[str]) -> None:
        """No-op for BYOK; confirmations go directly through ToolExecutor."""

    def stop(self) -> None:
        """Stop the background worker thread cleanly."""
        self.cancel_prompt()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(2000)
            self._thread.deleteLater()
            self._thread = None
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        self._adapter = None
        self._busy = False
        self._set_status("disconnected")
