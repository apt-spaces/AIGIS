"""Factory for creating provider-specific LLM adapters."""

from typing import Callable, Optional

from .anthropic import AnthropicAdapter
from .base import LlmAdapter, LlmError
from .gemini import GeminiAdapter
from .openai_compat import OpenAICompatAdapter


def create_adapter(
    provider: str,
    api_key: str = "",
    base_url: str = "",
    transport: Optional[Callable] = None,
) -> LlmAdapter:
    """Instantiate an LlmAdapter for *provider*."""
    key = (provider or "gemini").strip().lower()
    if key == "gemini":
        return GeminiAdapter(api_key=api_key, base_url=base_url, transport=transport)
    if key in ("openai", "openai_compatible"):
        return OpenAICompatAdapter(
            api_key=api_key, base_url=base_url, transport=transport
        )
    if key == "anthropic":
        return AnthropicAdapter(api_key=api_key, base_url=base_url, transport=transport)
    raise LlmError(f"Unknown LLM provider: {provider}")
