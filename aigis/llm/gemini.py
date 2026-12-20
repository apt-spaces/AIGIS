"""Google Gemini API (AI Studio) adapter over raw HTTP/SSE."""

import json
from typing import Callable, Optional

from .base import AssistantTurn, LlmAdapter, LlmError, Message, ToolCall
from .schema import sanitize_schema_for_gemini
from .sse import iter_sse_events


class GeminiAdapter(LlmAdapter):
    """Gemini v1beta streaming adapter with function calling & thoughtSignature."""

    default_base_url = "https://generativelanguage.googleapis.com"
    supports_images = True

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["x-goog-api-key"] = self.api_key
        return headers

    def build_request_body(
        self,
        messages: list[Message],
        tools: list[dict],
        temperature: float,
        model: str = "",
        reasoning_effort: str = "",
    ) -> dict:
        system_texts: list[str] = []
        contents: list[dict] = []

        for msg in messages:
            if msg.role == "system":
                if msg.content:
                    system_texts.append(msg.content)
                continue

            if msg.role == "user":
                parts: list[dict] = []
                if msg.content:
                    parts.append({"text": msg.content})
                imgs = list(msg.images_base64 or [])
                if not imgs and msg.image_base64:
                    imgs = [msg.image_base64]
                for b64 in imgs:
                    if b64:
                        parts.append(
                            {
                                "inlineData": {
                                    "mimeType": "image/png",
                                    "data": b64,
                                }
                            }
                        )
                if parts:
                    contents.append({"role": "user", "parts": parts})
                continue

            if msg.role == "assistant":
                raw_parts = (msg.provider_meta or {}).get("gemini_parts")
                if raw_parts:
                    contents.append({"role": "model", "parts": raw_parts})
                else:
                    parts = []
                    if msg.content:
                        parts.append({"text": msg.content})
                    for tc in msg.tool_calls:
                        parts.append(
                            {
                                "functionCall": {
                                    "name": tc.name,
                                    "args": tc.arguments,
                                }
                            }
                        )
                    if parts:
                        contents.append({"role": "model", "parts": parts})
                continue

            if msg.role == "tool":
                try:
                    parsed = json.loads(msg.content) if msg.content else {}
                except Exception:
                    parsed = {"text": msg.content}
                parts = [
                    {
                        "functionResponse": {
                            "name": msg.name or "",
                            "response": {"result": parsed},
                        }
                    }
                ]
                if msg.image_base64:
                    parts.append(
                        {
                            "inlineData": {
                                "mimeType": "image/png",
                                "data": msg.image_base64,
                            }
                        }
                    )
                contents.append({"role": "user", "parts": parts})

        gen_cfg: dict = {"temperature": float(temperature)}
        eff = (reasoning_effort or "").strip().lower()
        low_model = (model or "").strip().lower()
        if eff and "gemini-2.5" in low_model:
            budget_map = {"low": 1024, "medium": 8192, "high": 24576, "xhigh": 24576, "extra_high": 24576}
            if eff in budget_map:
                gen_cfg["thinkingConfig"] = {"thinkingBudget": budget_map[eff]}
        elif eff and ("gemini-3" in low_model or "gemini-4" in low_model):
            level_map = {"low": "LOW", "medium": "MEDIUM", "high": "HIGH", "xhigh": "HIGH", "extra_high": "HIGH"}
            if eff in level_map:
                gen_cfg["thinkingConfig"] = {"thinkingLevel": level_map[eff]}
        body: dict = {
            "contents": contents,
            "generationConfig": gen_cfg,
        }
        if system_texts:
            body["systemInstruction"] = {
                "parts": [{"text": "\n\n".join(system_texts)}]
            }
        if tools:
            decls = []
            for t in tools:
                decl = {
                    "name": t["name"],
                    "description": t.get("description", ""),
                }
                params = sanitize_schema_for_gemini(t.get("inputSchema") or {})
                if params:
                    decl["parameters"] = params
                decls.append(decl)
            body["tools"] = [{"functionDeclarations": decls}]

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
            raise LlmError("No Gemini model selected. Choose a model in Settings.")
        url = f"{self.base_url}/v1beta/models/{model}:streamGenerateContent?alt=sse"
        body = self.build_request_body(
            messages,
            tools,
            temperature,
            model=model,
            reasoning_effort=reasoning_effort,
        )
        lines = self.transport(
            "POST",
            url,
            self._headers(),
            json.dumps(body, ensure_ascii=False).encode("utf-8"),
            True,
        )

        full_text: list[str] = []
        tool_calls: list[ToolCall] = []
        raw_parts: list[dict] = []
        usage = {"input": 0, "output": 0}
        stop_reason = "end_turn"

        for _ev, data_str in iter_sse_events(lines):
            if cancel_flag and cancel_flag():
                stop_reason = "cancelled"
                break
            if not data_str or data_str == "[DONE]":
                continue
            chunk = json.loads(data_str)

            um = chunk.get("usageMetadata") or {}
            if um:
                usage["input"] = int(um.get("promptTokenCount", usage["input"]))
                usage["output"] = int(
                    um.get("candidatesTokenCount", usage["output"])
                )

            candidates = chunk.get("candidates") or []
            if not candidates:
                continue
            cand = candidates[0]
            if cand.get("finishReason"):
                stop_reason = str(cand["finishReason"]).lower()

            parts = (cand.get("content") or {}).get("parts") or []
            for part in parts:
                raw_parts.append(part)
                if "text" in part and part["text"] and not part.get("thought"):
                    txt = str(part["text"])
                    full_text.append(txt)
                    if on_text:
                        on_text(txt)
                if "functionCall" in part:
                    fc = part["functionCall"]
                    tc_id = f"gemini_call_{len(tool_calls) + 1}"
                    tool_calls.append(
                        ToolCall(
                            id=tc_id,
                            name=str(fc.get("name", "")),
                            arguments=dict(fc.get("args") or {}),
                        )
                    )

        return AssistantTurn(
            text="".join(full_text),
            tool_calls=tool_calls,
            usage=usage,
            stop_reason=stop_reason,
            provider_meta={"gemini_parts": raw_parts} if raw_parts else {},
        )

    def list_models(self) -> list[str]:
        url = f"{self.base_url}/v1beta/models"
        raw = self.transport("GET", url, self._headers(), None, False)
        data = json.loads(raw.decode("utf-8"))
        models = []
        for item in data.get("models") or []:
            methods = item.get("supportedGenerationMethods") or []
            if "generateContent" in methods:
                name = str(item.get("name", ""))
                if name.startswith("models/"):
                    name = name[len("models/") :]
                if name:
                    models.append(name)
        return models
