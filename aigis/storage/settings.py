"""QgsSettings wrapper for non-secret AIGIS configuration."""

from dataclasses import dataclass, field
import json
import logging
from typing import Optional
from qgis.core import QgsSettings

_LOGGER = logging.getLogger(__name__)

VALID_WELCOME_ANIMATIONS = ("subtle", "reduced", "off")

ACP_PRESETS = {
    "Antigravity": ("agy", ["acp"]),
    "Claude Code": ("npx", ["-y", "@agentclientprotocol/claude-agent-acp"]),
    "Codex": ("npx", ["-y", "@agentclientprotocol/codex-acp"]),
    "GitHub Copilot": ("copilot", ["--acp"]),
    "Custom": ("", []),
}

LEGACY_ACP_PRESET_MAP = {
    "Antigravity (agy acp)": "Antigravity",
    "Claude Code (ACP adapter)": "Claude Code",
    "Codex (ACP adapter)": "Codex",
    "GitHub Copilot (copilot --acp)": "GitHub Copilot",
}

LEGACY_ACP_ARGS_MAP = {
    "-y @zed-industries/claude-code-acp": "-y @agentclientprotocol/claude-agent-acp",
    "@zed-industries/claude-code-acp": "-y @agentclientprotocol/claude-agent-acp",
    "-y @zed-industries/codex-acp": "-y @agentclientprotocol/codex-acp",
    "@zed-industries/codex-acp": "-y @agentclientprotocol/codex-acp",
}

VALID_PERMISSION_MODES = ("review", "default", "auto", "turbo")


def normalize_acp_preset(preset: str) -> str:
    """Map legacy ACP preset labels to clean v1.4.0 preset names."""
    raw = (preset or "").strip()
    if raw in LEGACY_ACP_PRESET_MAP:
        return LEGACY_ACP_PRESET_MAP[raw]
    if raw in ACP_PRESETS:
        return raw
    return "Antigravity" if not raw else raw


def normalize_acp_args(preset: str, raw_args: str) -> str:
    """Migrate deprecated @zed-industries/* args and stale default args to current preset args."""
    norm_preset = normalize_acp_preset(preset)
    trimmed = (raw_args or "").strip()
    if trimmed in LEGACY_ACP_ARGS_MAP:
        return LEGACY_ACP_ARGS_MAP[trimmed]
    if norm_preset in ACP_PRESETS and norm_preset != "Custom":
        _cmd, default_args = ACP_PRESETS[norm_preset]
        default_str = " ".join(default_args)
        if not trimmed or (norm_preset != "Antigravity" and trimmed == "acp"):
            return default_str
    return trimmed


@dataclass
class AigisConfig:
    """Typed snapshot of AIGIS settings."""

    backend: str = "acp"  # "acp" | "byok"
    acp_preset: str = "Antigravity"
    acp_command: str = ""
    acp_args: str = "acp"
    byok_provider: str = "gemini"  # "gemini" | "openai" | "anthropic" | "openai_compatible"
    byok_base_url: str = ""
    byok_model: str = ""
    temperature: float = 0.2
    max_steps: int = 25
    confirm_destructive: bool = True
    permission_mode: str = "default"  # "review" | "default" | "auto" | "turbo"
    ui_language: str = "en"  # "auto" | "en" | "id" | ...
    ui_theme: str = "auto"  # "auto" | "light" | "dark"
    response_style: str = "normal"  # "normal" | "concise"
    compact_threshold_tokens: int = 60000
    welcome_animation: str = "subtle"  # "subtle" | "reduced" | "off"
    custom_skill_dirs: list[str] = field(default_factory=list)
    always_on_skills: list[str] = field(default_factory=list)


def load_config() -> AigisConfig:
    """Load AIGIS configuration from QgsSettings, migrating legacy preset values."""
    s = QgsSettings()
    raw_preset = str(s.value("aigis/acp_preset", "Antigravity", type=str) or "Antigravity")
    norm_preset = normalize_acp_preset(raw_preset)
    raw_args = str(s.value("aigis/acp_args", "acp", type=str) or "")
    norm_args = normalize_acp_args(norm_preset, raw_args)

    confirm_dest = bool(s.value("aigis/confirm_destructive", True, type=bool))
    raw_perm = str(s.value("aigis/permission_mode", "", type=str) or "").strip().lower()
    if raw_perm in VALID_PERMISSION_MODES:
        perm_mode = raw_perm
    else:
        perm_mode = "default" if confirm_dest else "auto"

    raw_anim = str(s.value("aigis/welcome_animation", "subtle", type=str) or "subtle").strip().lower()
    if raw_anim not in VALID_WELCOME_ANIMATIONS:
        raw_anim = "subtle"

    return AigisConfig(
        backend=str(s.value("aigis/backend", "acp", type=str) or "acp"),
        acp_preset=norm_preset,
        acp_command=str(s.value("aigis/acp_command", "", type=str) or ""),
        acp_args=norm_args,
        byok_provider=str(
            s.value("aigis/byok_provider", "gemini", type=str) or "gemini"
        ),
        byok_base_url=str(s.value("aigis/byok_base_url", "", type=str) or ""),
        byok_model=str(s.value("aigis/byok_model", "", type=str) or ""),
        temperature=float(s.value("aigis/temperature", 0.2, type=float)),
        max_steps=int(s.value("aigis/max_steps", 25, type=int)),
        confirm_destructive=confirm_dest,
        permission_mode=perm_mode,
        ui_language=str(s.value("aigis/ui_language", "en", type=str) or "en"),
        ui_theme=str(s.value("aigis/ui_theme", "auto", type=str) or "auto"),
        response_style=str(s.value("aigis/response_style", "normal", type=str) or "normal"),
        compact_threshold_tokens=int(
            s.value("aigis/compact_threshold_tokens", 60000, type=int)
        ),
        welcome_animation=raw_anim,
        custom_skill_dirs=load_custom_skill_dirs(),
        always_on_skills=load_always_on_skills(),
    )


def save_config(cfg: AigisConfig) -> None:
    """Persist AIGIS configuration to QgsSettings."""
    s = QgsSettings()
    norm_preset = normalize_acp_preset(cfg.acp_preset)
    norm_args = normalize_acp_args(norm_preset, cfg.acp_args)
    perm_mode = (cfg.permission_mode or "default").strip().lower()
    if perm_mode not in VALID_PERMISSION_MODES:
        perm_mode = "default"
    confirm_dest = bool(cfg.confirm_destructive)
    if perm_mode in ("review", "default"):
        confirm_dest = True
    elif perm_mode in ("auto", "turbo"):
        confirm_dest = False

    anim_mode = (cfg.welcome_animation or "subtle").strip().lower()
    if anim_mode not in VALID_WELCOME_ANIMATIONS:
        anim_mode = "subtle"

    s.setValue("aigis/backend", cfg.backend)
    s.setValue("aigis/acp_preset", norm_preset)
    s.setValue("aigis/acp_command", cfg.acp_command)
    s.setValue("aigis/acp_args", norm_args)
    s.setValue("aigis/byok_provider", cfg.byok_provider)
    s.setValue("aigis/byok_base_url", cfg.byok_base_url)
    s.setValue("aigis/byok_model", cfg.byok_model)
    s.setValue("aigis/temperature", float(cfg.temperature))
    s.setValue("aigis/max_steps", int(cfg.max_steps))
    s.setValue("aigis/confirm_destructive", confirm_dest)
    s.setValue("aigis/permission_mode", perm_mode)
    s.setValue("aigis/ui_language", cfg.ui_language)
    s.setValue("aigis/ui_theme", cfg.ui_theme)
    s.setValue("aigis/response_style", cfg.response_style)
    s.setValue("aigis/compact_threshold_tokens", int(cfg.compact_threshold_tokens))
    s.setValue("aigis/welcome_animation", anim_mode)
    save_custom_skill_dirs(cfg.custom_skill_dirs)
    save_always_on_skills(cfg.always_on_skills)


def set_permission_mode(mode: str) -> str:
    """Persist quick permission mode and keep confirm_destructive synchronized."""
    norm = (mode or "default").strip().lower()
    if norm not in VALID_PERMISSION_MODES:
        norm = "default"
    s = QgsSettings()
    s.setValue("aigis/permission_mode", norm)
    s.setValue("aigis/confirm_destructive", norm in ("review", "default"))
    return norm


def model_cache_key(cfg: Optional[AigisConfig] = None) -> str:
    """Return a cache key scoped to the active backend and CLI/provider target."""
    c = cfg or load_config()
    if c.backend == "byok":
        return f"byok:{c.byok_provider}|{c.byok_base_url}"
    preset = normalize_acp_preset(c.acp_preset)
    args = normalize_acp_args(preset, c.acp_args)
    return f"acp:{preset}|{c.acp_command}|{args}"


def load_cached_models(cache_key: Optional[str] = None) -> tuple[list[dict], str]:
    """Load the last known model list and active model ID for the active backend."""
    key = cache_key or model_cache_key()
    s = QgsSettings()
    raw_map = str(s.value("aigis/cached_models_by_backend_json", "", type=str) or "")
    if raw_map:
        try:
            parsed_map = json.loads(raw_map)
            if isinstance(parsed_map, dict) and key in parsed_map:
                entry = parsed_map[key]
                if isinstance(entry, dict):
                    raw_models = entry.get("models") or []
                    models = [
                        m for m in raw_models if isinstance(m, dict) and m.get("id")
                    ]
                    current_id = str(entry.get("current_id") or "")
                    return models, current_id
        except Exception as exc:
            _LOGGER.debug("Failed loading cached models map: %s", exc)
        return [], ""

    raw = str(s.value("aigis/cached_models_json", "", type=str) or "")
    current_id = str(s.value("aigis/cached_model_id", "", type=str) or "")
    if not raw:
        return [], current_id
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            models = [m for m in parsed if isinstance(m, dict) and m.get("id")]
            return models, current_id
    except Exception as exc:
        _LOGGER.debug("Failed loading legacy cached models: %s", exc)
    return [], current_id


def save_cached_models(
    models: list[dict], current_id: str, cache_key: Optional[str] = None
) -> None:
    """Persist the model list and active model ID scoped to the active backend."""
    key = cache_key or model_cache_key()
    s = QgsSettings()
    data: dict = {}
    raw_map = str(s.value("aigis/cached_models_by_backend_json", "", type=str) or "")
    if raw_map:
        try:
            parsed = json.loads(raw_map)
            if isinstance(parsed, dict):
                data = parsed
        except Exception:
            data = {}
    data[key] = {"models": models, "current_id": current_id}
    try:
        s.setValue(
            "aigis/cached_models_by_backend_json",
            json.dumps(data, ensure_ascii=False),
        )
    except Exception as exc:
        _LOGGER.debug("Failed saving cached models: %s", exc)


def load_effort_level(cache_key: Optional[str] = None) -> str:
    """Load the persisted reasoning/effort level ID scoped to the active backend."""
    key = cache_key or model_cache_key()
    s = QgsSettings()
    raw_map = str(s.value("aigis/effort_by_backend_json", "", type=str) or "")
    if not raw_map:
        return ""
    try:
        parsed = json.loads(raw_map)
        if isinstance(parsed, dict):
            return str(parsed.get(key) or "").strip()
    except Exception as exc:
        _LOGGER.debug("Failed loading effort level map: %s", exc)
    return ""


def save_effort_level(effort_id: str, cache_key: Optional[str] = None) -> None:
    """Persist the selected reasoning/effort level ID scoped to the active backend."""
    key = cache_key or model_cache_key()
    s = QgsSettings()
    data: dict = {}
    raw_map = str(s.value("aigis/effort_by_backend_json", "", type=str) or "")
    if raw_map:
        try:
            parsed = json.loads(raw_map)
            if isinstance(parsed, dict):
                data = parsed
        except Exception:
            data = {}
    cleaned = (effort_id or "").strip()
    if cleaned:
        data[key] = cleaned
    else:
        data.pop(key, None)
    try:
        s.setValue(
            "aigis/effort_by_backend_json",
            json.dumps(data, ensure_ascii=False),
        )
    except Exception as exc:
        _LOGGER.debug("Failed saving effort level map: %s", exc)


def _load_string_list(setting_key: str) -> list[str]:
    raw = str(QgsSettings().value(setting_key, "", type=str) or "").strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            out: list[str] = []
            seen: set[str] = set()
            for item in parsed:
                val = str(item or "").strip()
                if val and val not in seen:
                    seen.add(val)
                    out.append(val)
            return out
    except Exception as exc:
        _LOGGER.debug("Failed loading list setting %s: %s", setting_key, exc)
    return []


def _save_string_list(setting_key: str, values: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in values or ():
        val = str(item or "").strip()
        if val and val not in seen:
            seen.add(val)
            cleaned.append(val)
    QgsSettings().setValue(setting_key, json.dumps(cleaned, ensure_ascii=False))
    return cleaned


def load_custom_skill_dirs() -> list[str]:
    """Load user-configured custom skill folder paths."""
    return _load_string_list("aigis/custom_skill_dirs_json")


def save_custom_skill_dirs(dirs: list[str]) -> list[str]:
    """Persist user-configured custom skill folder paths."""
    return _save_string_list("aigis/custom_skill_dirs_json", dirs)


def load_always_on_skills() -> list[str]:
    """Load skill names configured to stay always active on every prompt."""
    return _load_string_list("aigis/always_on_skills_json")


def save_always_on_skills(skills: list[str]) -> list[str]:
    """Persist always-on skill names."""
    return _save_string_list("aigis/always_on_skills_json", skills)
