"""Anthropic Messages API streaming adapter."""

import json
from typing import Callable, Optional

from .base import AssistantTurn, LlmAdapter, LlmError, Message, ToolCall
from .sse import iter_sse_events


class AnthropicAdapter(LlmAdapter):
    """Anthropic /v1/messages streaming adapter with tool_use & tool_result."""

    default_base_url = "https://api.anthropic.com"
    supports_images = True

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
        }
        if self.api_key:
            headers["x-api-key"] = self.api_key
        return headers

    def build_request_body(
        self,
        messages: list[Message],
        tools: list[dict],
        model: str,
        temperature: float,
        reasoning_effort: str = "",
    ) -> dict:
        system_parts: list[str] = []
        api_msgs: list[dict] = []

        for msg in messages:
            if msg.role == "system":
                if msg.content:
                    system_parts.append(msg.content)
                continue

            if msg.role == "user":
                imgs = list(msg.images_base64 or [])
                if not imgs and msg.image_base64:
                    imgs = [msg.image_base64]
                if imgs:
                    blocks = []
                    if msg.content:
                        blocks.append({"type": "text", "text": msg.content})
                    for b64 in imgs:
                        if b64:
                            blocks.append(
                                {
                                    "type": "image",
                                    "source": {
                                        "type": "base64",
                                        "media_type": "image/png",
                                        "data": b64,
                                    },
                                }
                            )
                    api_msgs.append({"role": "user", "content": blocks})
                else:
                    api_msgs.append({"role": "user", "content": msg.content})
                continue

            if msg.role == "assistant":
                blocks = []
                if msg.content:
                    blocks.append({"type": "text", "text": msg.content})
                for tc in msg.tool_calls:
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": tc.id,
                            "name": tc.name,
                            "input": tc.arguments,
                        }
                    )
                if blocks:
                    api_msgs.append({"role": "assistant", "content": blocks})
                continue

            if msg.role == "tool":
                if msg.image_base64:
                    tool_content = [
                        {"type": "text", "text": msg.content},
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": msg.image_base64,
                            },
                        },
                    ]
                else:
                    tool_content = msg.content
                result_block = {
                    "type": "tool_result",
                    "tool_use_id": msg.tool_call_id or "",
                    "content": tool_content,
                }
                if api_msgs and api_msgs[-1]["role"] == "user" and isinstance(
                    api_msgs[-1]["content"], list
                ):
                    api_msgs[-1]["content"].append(result_block)
                else:
                    api_msgs.append({"role": "user", "content": [result_block]})

        body: dict = {
            "model": model,
            "max_tokens": 4096,
            "temperature": float(temperature),
            "messages": api_msgs,
            "stream": True,
        }
        eff = (reasoning_effort or "").strip().lower()
        low_model = (model or "").strip().lower()
        if eff and any(
            tok in low_model
            for tok in (
                "claude-3-7",
                "claude-3.7",
                "claude-4",
                "claude-5",
                "claude-sonnet-4",
                "claude-opus-4",
                "claude-sonnet-5",
                "claude-opus-5",
            )
        ):
            budget_map = {"low": 2048, "medium": 8192, "high": 16384, "xhigh": 16384, "extra_high": 16384}
            if eff in budget_map:
                budget = budget_map[eff]
                body["thinking"] = {"type": "enabled", "budget_tokens": budget}
                body["max_tokens"] = max(int(body["max_tokens"]), budget + 4096)
                body.pop("temperature", None)
        if system_parts:
            body["system"] = "\n\n".join(system_parts)
        if tools:
            body["tools"] = [
                {
                    "name": t["name"],
                    "description": t.get("description", ""),
                    "input_schema": t.get(
                        "inputSchema", {"type": "object", "properties": {}}
                    ),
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
            raise LlmError("No Anthropic model selected. Choose a model in Settings.")
        url = f"{self.base_url}/v1/messages"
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
        blocks: dict[int, dict] = {}
        usage = {"input": 0, "output": 0}
        stop_reason = "end_turn"

        for ev_name, data_str in iter_sse_events(lines):
            if cancel_flag and cancel_flag():
                stop_reason = "cancelled"
                break
            if not data_str:
                continue
            payload = json.loads(data_str)
            ev_type = payload.get("type") or ev_name

            if ev_type == "message_start":
                u = (payload.get("message") or {}).get("usage") or {}
                usage["input"] = int(u.get("input_tokens", usage["input"]))
            elif ev_type == "message_delta":
                u = payload.get("usage") or {}
                usage["output"] = int(u.get("output_tokens", usage["output"]))
                delta = payload.get("delta") or {}
                if delta.get("stop_reason"):
                    stop_reason = str(delta["stop_reason"])
            elif ev_type == "content_block_start":
                idx = int(payload.get("index", 0))
                cb = payload.get("content_block") or {}
                blocks[idx] = {
                    "type": cb.get("type", ""),
                    "id": cb.get("id", ""),
                    "name": cb.get("name", ""),
                    "input_parts": [],
                }
            elif ev_type == "content_block_delta":
                idx = int(payload.get("index", 0))
                delta = payload.get("delta") or {}
                dtype = delta.get("type", "")
                if dtype == "text_delta":
                    txt = str(delta.get("text", ""))
                    if txt:
                        full_text.append(txt)
                        if on_text:
                            on_text(txt)
                elif dtype == "input_json_delta":
                    if idx in blocks:
                        blocks[idx]["input_parts"].append(
                            str(delta.get("partial_json", ""))
                        )

        tool_calls: list[ToolCall] = []
        for idx in sorted(blocks.keys()):
            blk = blocks[idx]
            if blk["type"] == "tool_use":
                raw_json = "".join(blk["input_parts"]).strip()
                try:
                    parsed = json.loads(raw_json) if raw_json else {}
                except Exception:
                    parsed = {}
                tool_calls.append(
                    ToolCall(
                        id=blk["id"] or f"toolu_{idx}",
                        name=blk["name"],
                        arguments=parsed if isinstance(parsed, dict) else {},
                    )
                )

        return AssistantTurn(
            text="".join(full_text),
            tool_calls=tool_calls,
            usage=usage,
            stop_reason=stop_reason,
        )

    def list_models(self) -> list[str]:
        url = f"{self.base_url}/v1/models"
        raw = self.transport("GET", url, self._headers(), None, False)
        data = json.loads(raw.decode("utf-8"))
        return [
            str(item["id"])
            for item in (data.get("data") or [])
            if item.get("id")
        ]
