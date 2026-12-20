"""Neutral message/tool-call types and base LLM adapter."""

from dataclasses import dataclass, field
from typing import Callable, Optional
import urllib.error
import urllib.parse
import urllib.request


class LlmError(Exception):
    """Raised when an LLM HTTP call or stream parsing fails."""


@dataclass
class ToolCall:
    """Provider-neutral tool call."""

    id: str
    name: str
    arguments: dict = field(default_factory=dict)


@dataclass
class Message:
    """Provider-neutral conversation message."""

    role: str  # "system" | "user" | "assistant" | "tool"
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: Optional[str] = None
    name: Optional[str] = None
    image_base64: Optional[str] = None
    images_base64: list[str] = field(default_factory=list)
    provider_meta: dict = field(default_factory=dict)


@dataclass
class AssistantTurn:
    """Result of one streaming assistant completion."""

    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict = field(default_factory=lambda: {"input": 0, "output": 0})
    stop_reason: str = "end_turn"
    provider_meta: dict = field(default_factory=dict)


def default_transport(
    method: str,
    url: str,
    headers: dict[str, str],
    body_bytes: Optional[bytes] = None,
    stream: bool = False,
):
    """Default stdlib HTTP transport using urllib (respects system proxy)."""
    scheme = urllib.parse.urlparse(url).scheme.lower()
    if scheme not in ("http", "https"):
        raise LlmError(f"Unsupported URL scheme '{scheme}'; only http/https allowed.")
    req = urllib.request.Request(
        url,
        data=body_bytes,
        headers=headers,
        method=method.upper(),
    )
    opener = urllib.request.build_opener(
        urllib.request.HTTPHandler(),
        urllib.request.HTTPSHandler(),
        urllib.request.ProxyHandler(),
    )
    try:
        resp = opener.open(req, timeout=120)
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise LlmError(f"HTTP {exc.code}: {err_body or exc.reason}") from exc
    except Exception as exc:
        raise LlmError(f"Network error: {exc}") from exc

    if stream:
        def _line_iter():
            try:
                for line in resp:
                    yield line
            finally:
                resp.close()

        return _line_iter()

    try:
        return resp.read()
    finally:
        resp.close()


class LlmAdapter:
    """Base class for provider-specific LLM adapters."""

    default_base_url: str = ""
    supports_images: bool = False

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "",
        transport: Optional[Callable] = None,
    ):
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or self.default_base_url).rstrip("/")
        self.transport = transport or default_transport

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
        raise NotImplementedError

    def list_models(self) -> list[str]:
        raise NotImplementedError
