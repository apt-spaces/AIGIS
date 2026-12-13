"""Context window capacity lookup and token formatting helpers for AIGIS."""

from typing import Optional

from .settings import AigisConfig, load_config

DEFAULT_CONTEXT_LIMIT = 128_000

SERVICE_CONTEXT_LIMITS: dict[str, int] = {
    "github copilot": 512_000,
    "copilot": 512_000,
    "codex": 1_000_000,
    "antigravity": 1_000_000,
    "claude code": 200_000,
    "claude": 200_000,
    "anthropic": 200_000,
    "gemini": 1_000_000,
    "openai": 128_000,
    "ollama": 32_000,
    "lmstudio": 32_000,
    "openai_compatible": 128_000,
    "custom": 128_000,
}

# Ordered from most specific to broadest substring match.
MODEL_CONTEXT_LIMITS: tuple[tuple[str, int], ...] = (
    ("codex", 1_000_000),
    ("gpt-5", 400_000),
    ("gpt-4.1", 1_000_000),
    ("gpt-4o", 128_000),
    ("gpt-4-turbo", 128_000),
    ("gpt-4", 128_000),
    ("gpt-3.5", 16_000),
    ("o1", 200_000),
    ("o3", 200_000),
    ("o4", 200_000),
    ("claude", 200_000),
    ("gemini", 1_000_000),
    ("deepseek", 128_000),
    ("qwen3", 128_000),
    ("qwen2.5", 128_000),
    ("qwen", 32_000),
    ("llama-3.3", 128_000),
    ("llama3.3", 128_000),
    ("llama-3.2", 128_000),
    ("llama3.2", 128_000),
    ("llama-3.1", 128_000),
    ("llama3.1", 128_000),
    ("llama-4", 128_000),
    ("llama4", 128_000),
    ("llama3", 32_000),
    ("llama-3", 32_000),
    ("mistral", 32_000),
    ("gemma", 32_000),
    ("phi", 32_000),
)


def get_context_limit(service: str = "", model: str = "") -> int:
    """Return the context window capacity (in tokens) for a service and/or model."""
    norm_model = (model or "").strip().lower()
    norm_service = (service or "").strip().lower()

    if norm_model and norm_model not in ("default", "auto"):
        if "claude" in norm_model and ("1m" in norm_model or "[1m]" in norm_model):
            return 1_000_000
        for pattern, limit in MODEL_CONTEXT_LIMITS:
            if pattern in norm_model:
                return limit

    if norm_service in SERVICE_CONTEXT_LIMITS:
        return SERVICE_CONTEXT_LIMITS[norm_service]

    for key, limit in SERVICE_CONTEXT_LIMITS.items():
        if key and key in norm_service:
            return limit

    return DEFAULT_CONTEXT_LIMIT


def format_token_count(n: int) -> str:
    """Format a token count compactly (e.g., 850, 24k, 512k, 1M)."""
    val = max(0, int(n))
    if val < 1_000:
        return str(val)
    if val >= 1_000_000:
        millions = val / 1_000_000.0
        if val % 1_000_000 == 0 or millions >= 10.0:
            return f"{round(millions)}M"
        return f"{millions:.1f}M".replace(".0M", "M")
    thousands = val / 1_000.0
    if val % 1_000 == 0 or thousands >= 10.0:
        return f"{round(thousands)}k"
    return f"{thousands:.1f}k".replace(".0k", "k")


def context_usage_level(used: int, limit: int) -> tuple[float, str]:
    """Compute context usage percentage and severity ('normal', 'warn', or 'danger')."""
    cap = max(1, int(limit))
    pct = max(0.0, (max(0, int(used)) / cap) * 100.0)
    if pct > 90.0:
        return pct, "danger"
    if pct > 70.0:
        return pct, "warn"
    return pct, "normal"


def resolve_service_name(cfg: Optional[AigisConfig] = None) -> str:
    """Return the logical service name from active AigisConfig."""
    c = cfg if cfg is not None else load_config()
    if c.backend == "byok":
        provider = (c.byok_provider or "").strip().lower()
        base_url = (c.byok_base_url or "").strip().lower()
        if provider == "openai_compatible" and (
            "11434" in base_url or "ollama" in base_url
        ):
            return "ollama"
        if provider == "openai_compatible" and (
            "1234" in base_url or "lmstudio" in base_url
        ):
            return "lmstudio"
        return provider or "openai"
    return (c.acp_preset or "Antigravity").strip()
