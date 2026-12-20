"""OpenAI and OpenAI-compatible (Ollama, LM Studio, OpenRouter) adapter."""

import json
from typing import Callable, Optional

from .base import AssistantTurn, LlmAdapter, LlmError, Message, ToolCall
from .sse import iter_sse_events


class OpenAICompatAdapter(LlmAdapter):
    """Chat Completions streaming adapter for OpenAI and compatible endpoints."""

    default_base_url = "https://api.openai.com/v1"
    supports_images = True

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def build_request_body(
        self,
        messages: list[Message],
        tools: list[dict],
        model: str,
        temperature: float,
        reasoning_effort: str = "",
    ) -> dict:
        api_msgs: list[dict] = []
        for msg in messages:
            if msg.role == "system":
                api_msgs.append({"role": "system", "content": msg.content})
            elif msg.role == "user":
                imgs = list(msg.images_base64 or [])
                if not imgs and msg.image_base64:
                    imgs = [msg.image_base64]
                if imgs:
                    content = []
                    if msg.content:
                        content.append({"type": "text", "text": msg.content})
                    for b64 in imgs:
                        if b64:
                            content.append(
                                {
                                    "type": "image_url",
                                    "image_url": {
                                        "url": f"data:image/png;base64,{b64}"
                                    },
                                }
                            )
                    api_msgs.append({"role": "user", "content": content})
                else:
                    api_msgs.append({"role": "user", "content": msg.content})
            elif msg.role == "assistant":
                entry: dict = {"role": "assistant", "content": msg.content or None}
                if msg.tool_calls:
                    entry["tool_calls"] = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(
                                    tc.arguments, ensure_ascii=False
                                ),
                            },
                        }
                        for tc in msg.tool_calls
                    ]
                api_msgs.append(entry)
            elif msg.role == "tool":
                api_msgs.append(
                    {
                        "role": "tool",
                        "tool_call_id": msg.tool_call_id or "",
                        "content": msg.content,
                    }
                )
                if msg.image_base64:
                    api_msgs.append(
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": f"Rendered image from tool '{msg.name}':",
                                },
                                {
                                    "type": "image_url",
                                    "image_url": {
                                        "url": f"data:image/png;base64,{msg.image_base64}"
                                    },
                                },
                            ],
                        }
                    )

        body: dict = {
            "model": model,
            "messages": api_msgs,
            "temperature": float(temperature),
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        eff = (reasoning_effort or "").strip().lower()
        low_model = (model or "").strip().lower()
        if eff and any(
            tok in low_model
            for tok in ("o1", "o3", "o4", "gpt-5", "codex", "deepseek-r1", "gpt-oss")
        ):
            if eff in ("xhigh", "extra_high", "extra-high", "extra high", "extra"):
                body["reasoning_effort"] = (
                    "xhigh" if ("gpt-5" in low_model or "codex" in low_model) else "high"
                )
            elif eff in ("low", "medium", "high"):
                body["reasoning_effort"] = eff
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t.get("description", ""),
                        "parameters": t.get(
                            "inputSchema", {"type": "object", "properties": {}}
                        ),
                    },
                }
                for t in tools
            ]
        return body

    def stream_chat(
        self,
        messages: list[Message],
        tools: list[dict],
        model: str,
        temperature: float = 0.2,
        on_text: Optional[Callable[[str], None]] = None,
        cancel_flag: Optional[Callable[[], bool]] = None,
        reasoning_effort: str = "",
    ) -> AssistantTurn:
        if not model:
            raise LlmError("No model selected. Choose a model in Settings.")
        url = f"{self.base_url}/chat/completions"
        body = self.build_request_body(
            messages, tools, model, temperature, reasoning_effort=reasoning_effort
        )
        lines = self.transport(
            "POST",
            url,
            self._headers(),
            json.dumps(body, ensure_ascii=False).encode("utf-8"),
            True,
        )

        full_text: list[str] = []
        tc_acc: dict[int, dict] = {}
        usage = {"input": 0, "output": 0}
        stop_reason = "end_turn"

        for _ev, data_str in iter_sse_events(lines):
            if cancel_flag and cancel_flag():
                stop_reason = "cancelled"
                break
            if not data_str or data_str == "[DONE]":
                continue
            chunk = json.loads(data_str)

            u = chunk.get("usage")
            if isinstance(u, dict):
                usage["input"] = int(u.get("prompt_tokens", usage["input"]))
                usage["output"] = int(u.get("completion_tokens", usage["output"]))

            choices = chunk.get("choices") or []
            if not choices:
                continue
            ch = choices[0]
            if ch.get("finish_reason"):
                stop_reason = str(ch["finish_reason"])
            delta = ch.get("delta") or {}

            content_piece = delta.get("content")
            if content_piece:
                full_text.append(str(content_piece))
                if on_text:
                    on_text(str(content_piece))

            for tc_delta in delta.get("tool_calls") or []:
                idx = int(tc_delta.get("index", 0))
                slot = tc_acc.setdefault(
                    idx, {"id": "", "name": "", "args_parts": []}
                )
                if tc_delta.get("id"):
                    slot["id"] = str(tc_delta["id"])
                fn = tc_delta.get("function") or {}
                if fn.get("name"):
                    slot["name"] += str(fn["name"])
                if fn.get("arguments"):
                    slot["args_parts"].append(str(fn["arguments"]))

        tool_calls: list[ToolCall] = []
        for idx in sorted(tc_acc.keys()):
            slot = tc_acc[idx]
            raw_args = "".join(slot["args_parts"]).strip()
            try:
                parsed_args = json.loads(raw_args) if raw_args else {}
            except Exception:
                parsed_args = {}
            tool_calls.append(
                ToolCall(
                    id=slot["id"] or f"call_{idx}",
                    name=slot["name"],
                    arguments=parsed_args if isinstance(parsed_args, dict) else {},
                )
            )

        return AssistantTurn(
            text="".join(full_text),
            tool_calls=tool_calls,
            usage=usage,
            stop_reason=stop_reason,
        )

    def list_models(self) -> list[str]:
        url = f"{self.base_url}/models"
        raw = self.transport("GET", url, self._headers(), None, False)
        data = json.loads(raw.decode("utf-8"))
        return [
            str(item["id"])
            for item in (data.get("data") or [])
            if item.get("id")
        ]
