"""ACP (Agent Client Protocol) stdio client via QProcess."""

import json
import logging
import os
import shlex
import shutil
from typing import Optional

from qgis.PyQt.QtCore import QObject, QProcess, QProcessEnvironment, pyqtSignal

from ..agent.prompts import build_system_prompt
from ..storage.settings import (
    ACP_PRESETS,
    AigisConfig,
    load_config,
    load_effort_level,
    model_cache_key,
    normalize_acp_args,
    normalize_acp_preset,
    save_effort_level,
)
from ..scripting.ast_guard import is_turbo_safe_pyqgis_script
from ..tools.registry import ToolRegistry
from ..utils.log import log

_WIN_EXE_EXTS = (".exe", ".cmd", ".bat")

_IMAGE_FALLBACK_ERROR_KEYWORDS = (
    "image",
    "content",
    "unsupported",
    "invalid",
    "media",
    "attachment",
    "pending question",
)

_EFFORT_CONFIG_KEYS = frozenset(
    {
        "thought_level",
        "reasoning_effort",
        "effort",
        "reasoning",
        "thinking",
        "thinking_level",
        "reasoning_level",
    }
)

_EFFORT_DISPLAY_MAP = {
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "xhigh": "Extra High",
    "extra_high": "Extra High",
    "extra-high": "Extra High",
    "extra high": "Extra High",
    "extra": "Extra High",
    "max": "Max",
    "minimal": "Minimal",
    "none": "None",
    "off": "Off",
    "default": "Default",
}

_EFFORT_ALIAS_GROUPS = (
    frozenset({"low"}),
    frozenset({"medium"}),
    frozenset({"high"}),
    frozenset({"xhigh", "extra_high", "extra-high", "extra high", "extra"}),
    frozenset({"max"}),
    frozenset({"minimal"}),
    frozenset({"none", "off"}),
)

_EFFORT_SUFFIX_TOKENS = (
    "extra_high",
    "extra-high",
    "extra high",
    "minimal",
    "medium",
    "xhigh",
    "extra",
    "high",
    "low",
    "max",
    "none",
    "off",
)


def _effort_aliases(effort: str) -> set[str]:
    """Return equivalent lowercase identifiers for an effort/thinking label or ID."""
    norm = (effort or "").strip().lower().replace("_", " ").replace("-", " ")
    norm = " ".join(norm.split())
    if not norm:
        return set()
    compact = norm.replace(" ", "_")
    dashed = norm.replace(" ", "-")
    keys = {norm, compact, dashed}
    for group in _EFFORT_ALIAS_GROUPS:
        if keys & group:
            return set(group) | keys
    return keys


def _match_effort_option_id(effort: str, options: list[dict]) -> str:
    """Resolve an effort label/ID (e.g. 'Extra High') to the matching option ID (e.g. 'xhigh')."""
    target_aliases = _effort_aliases(effort)
    if not target_aliases or not options:
        return ""
    for opt in options:
        if not isinstance(opt, dict):
            continue
        oid = str(opt.get("id") or opt.get("value") or "").strip()
        if not oid:
            continue
        if oid.lower() == (effort or "").strip().lower():
            return oid
    for opt in options:
        if not isinstance(opt, dict):
            continue
        oid = str(opt.get("id") or opt.get("value") or "").strip()
        oname = str(opt.get("name") or opt.get("label") or "").strip()
        if not oid:
            continue
        if (_effort_aliases(oid) | _effort_aliases(oname)) & target_aliases:
            return oid
    return ""


def _split_model_effort_suffix(model_id: str, model_name: str = "") -> tuple[str, str]:
    """Split trailing effort suffix from a model ID or display name.

    Returns ``(base_model_id, effort_token)``.
    """
    mid = (model_id or "").strip()
    mname = (model_name or "").strip()
    mid_low = mid.lower()
    for tok in _EFFORT_SUFFIX_TOKENS:
        for sep in ("-", "/", " "):
            suffix = f"{sep}{tok}"
            if mid_low.endswith(suffix) and len(mid) > len(suffix):
                return mid[: -len(suffix)].strip(), tok
    if mname.endswith(")") and "(" in mname:
        inner = mname[mname.rfind("(") + 1 : -1].strip()
        if _effort_aliases(inner) & {
            tok for grp in _EFFORT_ALIAS_GROUPS for tok in grp
        }:
            return mid, inner
    return mid, ""

READ_ONLY_AIGIS_TOOLS = frozenset(
    {
        "get_project_context",
        "get_canvas_extent",
        "get_layer_schema",
        "get_layer_features",
        "update_user_memory",
    }
)


def _read_windows_registry_paths() -> list[str]:
    """Read Machine and User PATH entries from the Windows Registry portably."""
    if os.name != "nt":
        return []
    entries: list[str] = []
    try:
        import winreg

        targets = (
            (winreg.HKEY_CURRENT_USER, r"Environment"),
            (
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
            ),
        )
        for root, subkey in targets:
            try:
                with winreg.OpenKey(root, subkey) as key:
                    val, _ = winreg.QueryValueEx(key, "Path")
                    if isinstance(val, str) and val.strip():
                        for part in val.split(os.pathsep):
                            expanded = os.path.expandvars(part.strip().strip('"'))
                            if expanded:
                                entries.append(expanded)
            except OSError:
                continue
    except Exception as exc:
        logging.getLogger(__name__).debug("Failed reading Windows Registry PATH: %s", exc)
    return entries


def _candidate_cli_dirs() -> list[str]:
    """Return cross-platform standard CLI/Node/Copilot installation directories."""
    home = os.path.expanduser("~")
    if os.name == "nt":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        appdata = os.environ.get("APPDATA", os.path.join(home, "AppData", "Roaming"))
        local = os.environ.get("LOCALAPPDATA", os.path.join(home, "AppData", "Local"))
        nvm_sym = os.environ.get("NVM_SYMLINK", "")
        raw_dirs = _read_windows_registry_paths() + [
            os.path.join(pf, "nodejs"),
            os.path.join(pf86, "nodejs"),
            os.path.join(local, "Programs", "nodejs"),
            nvm_sym,
            os.path.join(appdata, "nvm"),
            os.path.join(appdata, "npm"),
            os.path.join(local, "agy", "bin"),
            os.path.join(local, "Programs", "Antigravity", "bin"),
            os.path.join(local, "Programs", "Microsoft VS Code", "bin", "copilot-shim"),
            os.path.join(local, "Programs", "Microsoft VS Code", "bin"),
            os.path.join(local, "GitHubCopilotCLI"),
            os.path.join(local, "Programs", "GitHub Copilot CLI"),
            os.path.join(pf, "GitHub Copilot CLI"),
            os.path.join(local, "GitHubCLI"),
            os.path.join(pf, "GitHub CLI"),
            os.path.join(local, "Programs", "Claude"),
            os.path.join(local, "Programs"),
            pf,
            pf86,
            os.path.join(home, ".local", "bin"),
            os.path.join(home, ".cargo", "bin"),
            os.path.join(local, "Microsoft", "WinGet", "Links"),
        ]
        return [d for d in raw_dirs if d]

    return [
        "/opt/homebrew/bin",
        "/usr/local/bin",
        os.path.join(home, ".nvm", "current", "bin"),
        os.path.join(home, ".local", "bin"),
        os.path.join(home, ".npm-global", "bin"),
        os.path.join(home, ".cargo", "bin"),
    ]


def build_augmented_path(
    base_path: Optional[str] = None,
    extra_dirs: Optional[list[str]] = None,
) -> str:
    """Build a deduplicated PATH string preserving existing entries plus valid CLI dirs."""
    raw_base = os.environ.get("PATH", "") if base_path is None else base_path
    seen: set[str] = set()
    ordered: list[str] = []

    def _add(entry: str, require_dir: bool) -> None:
        cleaned = (entry or "").strip().strip('"')
        if not cleaned:
            return
        if require_dir and not os.path.isdir(cleaned):
            return
        norm = os.path.normcase(os.path.normpath(cleaned))
        if norm in seen:
            return
        seen.add(norm)
        ordered.append(cleaned)

    for part in raw_base.split(os.pathsep):
        _add(part, require_dir=False)
    for d in _candidate_cli_dirs():
        _add(d, require_dir=True)
    for d in extra_dirs or []:
        _add(d, require_dir=True)

    return os.pathsep.join(ordered)


def build_acp_process_environment(
    extra_dirs: Optional[list[str]] = None,
) -> QProcessEnvironment:
    """Construct a QProcessEnvironment whose PATH includes Node/npm/CLI shims."""
    env = QProcessEnvironment.systemEnvironment()
    base = env.value("PATH", os.environ.get("PATH", ""))
    env.insert("PATH", build_augmented_path(base, extra_dirs=extra_dirs))
    return env


def which_in_augmented_path(
    command: str,
    augmented_path: Optional[str] = None,
) -> Optional[str]:
    """Locate an executable on the augmented PATH (explicitly checking .exe/.cmd/.bat on Windows)."""
    target = (command or "").strip().strip('"')
    if not target:
        return None
    if os.path.isabs(target) or os.path.dirname(target):
        if os.path.isfile(target):
            return target
        if os.name == "nt" and "." not in os.path.basename(target):
            for ext in _WIN_EXE_EXTS:
                cand = target + ext
                if os.path.isfile(cand):
                    return cand
        return None

    search_path = augmented_path if augmented_path is not None else build_augmented_path()
    if os.name == "nt":
        has_ext = "." in os.path.basename(target)
        for directory in search_path.split(os.pathsep):
            cleaned_dir = directory.strip().strip('"')
            if not cleaned_dir or not os.path.isdir(cleaned_dir):
                continue
            if has_ext:
                cand = os.path.join(cleaned_dir, target)
                if os.path.isfile(cand):
                    return cand
            else:
                for ext in _WIN_EXE_EXTS:
                    cand = os.path.join(cleaned_dir, target + ext)
                    if os.path.isfile(cand):
                        return cand
        return shutil.which(target, path=search_path)

    return shutil.which(target, path=search_path)


def resolve_agy_command(augmented_path: Optional[str] = None) -> Optional[str]:
    """Locate the Antigravity CLI executable using augmented PATH and standard fallbacks."""
    found = which_in_augmented_path("agy", augmented_path=augmented_path)
    if found:
        return found

    local_appdata = os.environ.get("LOCALAPPDATA", "")
    if local_appdata:
        exe_names = ("agy.exe", "agy.cmd", "agy.bat", "agy") if os.name == "nt" else ("agy",)
        for rel_dir in (
            os.path.join("agy", "bin"),
            os.path.join("Programs", "Antigravity", "bin"),
        ):
            for exe_name in exe_names:
                candidate = os.path.join(local_appdata, rel_dir, exe_name)
                if os.path.isfile(candidate):
                    return candidate
    return None


def resolve_cli_status(
    preset: str,
    custom_path: str = "",
    augmented_path: Optional[str] = None,
) -> dict:
    """Resolve CLI availability for *preset* and optional *custom_path*.

    Returns:
        dict with keys ``found`` (bool), ``path`` (str), ``command`` (str),
        ``preset`` (str), and ``is_custom`` (bool).
    """
    norm_preset = normalize_acp_preset(preset)
    raw_custom = (custom_path or "").strip().strip('"')
    if raw_custom:
        resolved = which_in_augmented_path(raw_custom, augmented_path=augmented_path)
        found = bool(resolved and os.path.isfile(resolved))
        return {
            "found": found,
            "path": resolved if found else "",
            "command": raw_custom,
            "preset": norm_preset,
            "is_custom": True,
        }

    preset_cmd, _ = ACP_PRESETS.get(norm_preset, ("", []))
    if norm_preset == "Custom" or not preset_cmd:
        return {
            "found": False,
            "path": "",
            "command": "",
            "preset": norm_preset,
            "is_custom": False,
        }

    if preset_cmd == "agy":
        resolved = resolve_agy_command(augmented_path=augmented_path)
    else:
        resolved = which_in_augmented_path(preset_cmd, augmented_path=augmented_path)
    found = bool(resolved and os.path.isfile(resolved))
    return {
        "found": found,
        "path": resolved if found else "",
        "command": preset_cmd,
        "preset": norm_preset,
        "is_custom": False,
    }


def resolve_acp_command_and_args(
    cfg: Optional[AigisConfig] = None,
    augmented_path: Optional[str] = None,
) -> tuple[Optional[str], list[str]]:
    """Resolve the ACP executable and argument list from QgsSettings."""
    c = cfg or load_config()
    preset = normalize_acp_preset(c.acp_preset)
    norm_args = normalize_acp_args(preset, c.acp_args)

    if c.acp_command.strip():
        raw_cmd = c.acp_command.strip()
        cmd = which_in_augmented_path(raw_cmd, augmented_path=augmented_path) or raw_cmd
        args = shlex.split(norm_args) if norm_args else []
        return cmd, args

    preset_cmd, preset_args = ACP_PRESETS.get(preset, ("agy", ["acp"]))
    args = shlex.split(norm_args) if norm_args else list(preset_args)
    if preset_cmd == "agy":
        return resolve_agy_command(augmented_path=augmented_path), args
    if preset_cmd:
        cmd = which_in_augmented_path(preset_cmd, augmented_path=augmented_path)
        return cmd, args
    return None, []


def format_acp_exit_error(
    exit_code: int,
    stderr_lines: list[str],
    agent_label: str = "",
) -> str:
    """Build a clear, user-facing error summary from ACP stderr lines and exit code."""
    cleaned = [line.strip() for line in (stderr_lines or []) if line and line.strip()]
    non_warn = [
        line
        for line in cleaned
        if not line.lower().startswith("npm warn")
        and not line.lower().startswith("npm notice")
    ]
    excerpt_lines = (non_warn or cleaned)[-6:]
    excerpt = "\n".join(excerpt_lines)
    lower = excerpt.lower()

    hint = ""
    if "'node' is not recognized" in lower or "node: not found" in lower or "enoent" in lower and "node" in lower:
        hint = (
            "Node.js was not found in PATH. Install Node.js LTS, restart QGIS, "
            "and verify `node -v` in a terminal."
        )
    elif any(tok in lower for tok in ("auth", "login", "unauthorized", "401", "not signed in", "credentials", "api key")):
        hint = (
            "Authentication is required for this CLI. Sign in via terminal first "
            "(for example `agy login`, `claude`, `codex`, or `copilot`), then click Reconnect."
        )
    elif any(tok in lower for tok in ("e404", "404 not found", "enotfound", "etimedout", "econnrefused", "network")):
        hint = (
            "Could not reach the npm registry or agent endpoint. Check your internet "
            "connection and CLI preset settings."
        )
    elif "command not found" in lower or "not recognized" in lower:
        hint = (
            "The CLI command could not be executed. Check Settings -> CLI and verify the tool "
            "works in your system terminal."
        )
    else:
        hint = (
            "Check Settings -> CLI, verify your CLI sign-in status in a terminal, "
            "or inspect Settings -> Help for setup steps."
        )

    prefix = f"{agent_label} " if agent_label else "ACP agent "
    parts = [f"{prefix}exited with code {exit_code}."]
    if excerpt:
        parts.append(f"**Details (`stderr`):**\n```text\n{excerpt}\n```")
    parts.append(f"**Next step:** {hint}")
    return "\n\n".join(parts)


def select_permission_option(
    options: list[dict], allow: bool = True
) -> Optional[str]:
    """Pick the best matching optionId from ACP permission options."""
    if not options:
        return None
    target_tokens = ("allow_once", "allow") if allow else ("reject_once", "reject")
    for token in target_tokens:
        for opt in options:
            kind = str(opt.get("kind", "")).lower()
            if token in kind:
                return opt.get("optionId") or opt.get("option_id")
    return options[0].get("optionId") or options[0].get("option_id")


def _matches_aigis_tool(params: dict, registry: Optional[ToolRegistry]) -> bool:
    """Return True if an ACP permission request refers to a registered AIGIS tool."""
    tool_call = params.get("toolCall") or params.get("tool_call") or {}
    candidates = [
        str(params.get("title", "")),
        str(tool_call.get("title", "")),
        str(tool_call.get("name", "")),
        str(tool_call.get("kind", "")),
    ]
    raw_input = tool_call.get("rawInput") or tool_call.get("raw_input")
    if isinstance(raw_input, dict):
        candidates.append(str(raw_input.get("name", "")))
    haystack = " ".join(candidates).lower()

    if registry is not None:
        return any(
            t["name"].lower() in haystack for t in registry.list_tools()
        )
    return any(tool_name in haystack for tool_name in READ_ONLY_AIGIS_TOOLS)


def _flatten_config_choices(raw_options: list) -> list[dict]:
    """Flatten flat or grouped ACP configOption choices into [{id, name}]."""
    out: list[dict] = []
    seen: set[str] = set()
    for choice in raw_options or []:
        if not isinstance(choice, dict):
            continue
        nested = choice.get("options")
        if isinstance(nested, list):
            for sub in nested:
                if isinstance(sub, dict):
                    cid = str(sub.get("value") or sub.get("id") or "").strip()
                    if cid and cid not in seen:
                        seen.add(cid)
                        cname = str(sub.get("name") or sub.get("label") or cid).strip()
                        out.append({"id": cid, "name": cname})
            continue
        cid = str(choice.get("value") or choice.get("id") or "").strip()
        if cid and cid not in seen:
            seen.add(cid)
            cname = str(choice.get("name") or choice.get("label") or cid).strip()
            out.append({"id": cid, "name": cname})
    return out


def _is_effort_config_option(opt: dict) -> bool:
    """Return True if an ACP configOption represents reasoning/thinking effort."""
    if not isinstance(opt, dict):
        return False
    oid = str(opt.get("id") or "").strip().lower()
    cat = str(opt.get("category") or "").strip().lower()
    if oid in _EFFORT_CONFIG_KEYS or cat in _EFFORT_CONFIG_KEYS:
        return True
    return any(tok in oid or tok in cat for tok in ("effort", "thought", "reasoning"))


def _normalize_effort_label(effort_id: str, raw_name: str = "") -> str:
    """Normalize effort display names (e.g. 'xhigh' -> 'Extra High')."""
    name = (raw_name or "").strip()
    eid = (effort_id or "").strip().lower()
    if not name or name.lower() == eid:
        if eid in _EFFORT_DISPLAY_MAP:
            return _EFFORT_DISPLAY_MAP[eid]
    if name.lower() in _EFFORT_DISPLAY_MAP:
        return _EFFORT_DISPLAY_MAP[name.lower()]
    return name or effort_id


class AcpClient(QObject):
    """Manages an ACP subprocess over newline-delimited JSON-RPC."""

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

    def __init__(
        self,
        parent: Optional[QObject] = None,
        registry: Optional[ToolRegistry] = None,
    ):
        super().__init__(parent)
        self._registry = registry
        self._process: Optional[QProcess] = None
        self._stdout_buf = bytearray()
        self._stderr_lines: list[str] = []
        self._next_id = 1
        self._pending_methods: dict[int, str] = {}
        self._session_id: Optional[str] = None
        self._cwd: str = os.getcwd()
        self._mcp_servers: list[dict] = []
        self._queued_prompt: Optional[tuple[str, Optional[list[dict]]]] = None
        self._pending_image_fallback: Optional[tuple[str, list[str]]] = None
        self._status = "disconnected"
        self._supports_antigravity_meta = False
        self._prepend_system_prompt = False
        self._agent_name = "ACP Agent"
        self._tier_name = ""
        self._available_models: list[dict] = []
        self._config_model_ids: set[str] = set()
        self._current_model_id = ""
        self._model_config_id = ""
        self._pending_model_id: Optional[str] = None
        self._pending_model_fallback: Optional[str] = None
        self._effort_options: list[dict] = []
        self._current_effort_id = ""
        self._effort_config_id = ""
        self._pending_effort_id: Optional[str] = None
        self._pending_effort_after_model: Optional[str] = None
        self._pending_config_kind: dict[int, str] = {}
        self._queued_model_id: Optional[str] = None
        self._queued_effort_id: Optional[str] = None
        self._tool_titles_by_id: dict[str, str] = {}
        self._ignored_tool_ids: set[str] = set()
        self._handoff_context: str = ""
        self._est_chars: int = 0
        self._has_real_usage: bool = False

    @property
    def current_model_id(self) -> str:
        return self._current_model_id

    @property
    def available_models(self) -> list[dict]:
        return list(self._available_models)

    @property
    def current_effort(self) -> str:
        return self._current_effort_id

    @property
    def available_efforts(self) -> list[dict]:
        return list(self._effort_options)

    @property
    def status(self) -> str:
        return self._status

    @property
    def session_id(self) -> Optional[str]:
        return self._session_id

    @property
    def is_running(self) -> bool:
        return (
            self._process is not None
            and self._process.state() != QProcess.ProcessState.NotRunning
        )

    def _set_status(self, status: str) -> None:
        self._status = status
        self.statusChanged.emit(status)

    def start(
        self,
        cwd: str,
        mcp_servers: list[dict],
        command: Optional[str] = None,
        args: Optional[list[str]] = None,
    ) -> None:
        """Spawn the ACP agent process and initiate the initialize handshake."""
        self.stop()

        cfg = load_config()
        preset_name = normalize_acp_preset(cfg.acp_preset)
        if command is not None:
            exe = command
            proc_args = args if args is not None else ["acp"]
        else:
            exe, proc_args = resolve_acp_command_and_args(cfg)

        if not exe:
            preset_cmd, _ = ACP_PRESETS.get(preset_name, ("", []))
            if preset_cmd == "npx":
                msg = (
                    f"Could not locate `npx` / Node.js for preset **{preset_name}**.\n\n"
                    "**Next step:** Install Node.js LTS so `npx` is available, restart QGIS, "
                    "or set a custom Command in **Settings -> CLI**."
                )
            elif preset_cmd == "copilot":
                msg = (
                    "GitHub Copilot CLI (`copilot`) was not found on PATH.\n\n"
                    "**Next step:** Install GitHub Copilot CLI, run `copilot --version` in your "
                    "terminal to verify sign-in, or configure Command in **Settings -> CLI**."
                )
            else:
                msg = (
                    f"CLI executable for **{preset_name}** was not found.\n\n"
                    "**Next step:** Install the selected CLI or set its path in **Settings -> CLI**."
                )
            self._set_status("error")
            self.errorOccurred.emit(msg)
            return

        self._cwd = cwd or os.getcwd()
        self._mcp_servers = list(mcp_servers)
        self._session_id = None
        self._stdout_buf.clear()
        self._stderr_lines.clear()
        self._pending_methods.clear()
        self._supports_antigravity_meta = False
        self._prepend_system_prompt = False
        self._agent_name = preset_name if preset_name != "Custom" else "ACP Agent"
        self._tier_name = ""
        self._available_models = []
        self._config_model_ids = set()
        self._current_model_id = ""
        self._model_config_id = ""
        self._pending_model_id = None
        self._pending_model_fallback = None
        self._effort_options = []
        self._current_effort_id = ""
        self._effort_config_id = ""
        self._pending_effort_id = None
        self._pending_effort_after_model = None
        self._pending_config_kind.clear()
        self._pending_image_fallback = None
        self._tool_titles_by_id.clear()
        self._ignored_tool_ids.clear()

        proc = QProcess(self)
        proc.setProcessEnvironment(build_acp_process_environment())
        proc.readyReadStandardOutput.connect(self._on_stdout_ready)
        proc.readyReadStandardError.connect(self._on_stderr_ready)
        proc.errorOccurred.connect(self._on_process_error)
        proc.finished.connect(self._on_process_finished)

        self._process = proc
        self._set_status("connecting")
        proc.start(exe, proc_args)

        if not proc.waitForStarted(5000):
            err_detail = proc.errorString()
            self._set_status("error")
            self.errorOccurred.emit(
                f"Failed to start ACP process `{exe}`: {err_detail}\n\n"
                "**Next step:** Verify the command in **Settings -> CLI**."
            )
            return

        self._send_request(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": {},
                "clientInfo": {"name": "aigis", "version": "1.4.0"},
            },
        )

    def new_session(self, cwd: str, mcp_servers: list[dict]) -> None:
        """Create a fresh ACP session on the running agent, or start if needed."""
        self._cwd = cwd or os.getcwd()
        self._mcp_servers = list(mcp_servers)
        self._session_id = None
        self._tool_titles_by_id.clear()
        self._ignored_tool_ids.clear()
        self._est_chars = 0
        self._has_real_usage = False
        self.contextUsageUpdated.emit(0, True)
        if not self.is_running:
            self.start(self._cwd, self._mcp_servers)
            return
        self._set_status("connecting")
        self._send_session_new()

    def set_handoff_context(self, context: str) -> None:
        """Store opening conversation handoff context for the next ACP prompt."""
        cleaned = (context or "").strip()
        self._handoff_context = cleaned
        if cleaned:
            self._est_chars = max(self._est_chars, len(cleaned))
            self.contextUsageUpdated.emit(max(1, self._est_chars // 4), True)

    def restore_context_tokens(self, tokens: int, is_estimated: bool = True) -> None:
        """Seed token tracking when reopening an existing History session."""
        tok_val = max(0, int(tokens or 0))
        self._est_chars = tok_val * 4
        self._has_real_usage = tok_val > 0 and not bool(is_estimated)
        self.contextUsageUpdated.emit(tok_val, bool(is_estimated))

    def compact_context(self, summary_context: str = "") -> bool:
        """Reset the ACP session and carry forward a compact summary of the chat."""
        summary = (summary_context or "").strip()
        if self.is_running:
            self.new_session(self._cwd, self._mcp_servers)
        else:
            self._est_chars = 0
            self._has_real_usage = False
        self._handoff_context = summary
        self._est_chars = len(summary)
        self.contextCompacted.emit()
        self.contextUsageUpdated.emit(
            max(1, self._est_chars // 4) if self._est_chars else 0, True
        )
        return True

    def send_prompt(
        self, text: str, images: Optional[list[dict]] = None
    ) -> None:
        """Send a user prompt (with optional staged images) to the active ACP session."""
        if not self._session_id:
            self._queued_prompt = (text, list(images) if images else None)
            return

        raw_text = text or ""
        prompt_text = raw_text.strip()
        if not prompt_text and images:
            prompt_text = (
                "Please inspect the attached image in the context of this QGIS project."
            )

        if self._prepend_system_prompt:
            self._prepend_system_prompt = False
            sys_prompt = build_system_prompt(load_config().response_style)
            prompt_text = f"{sys_prompt}\n\nUser request:\n{prompt_text}"

        if self._handoff_context:
            handoff = self._handoff_context
            self._handoff_context = ""
            prompt_text = f"{handoff}\n\nUser request:\n{prompt_text}"

        self._est_chars += len(prompt_text)
        if not self._has_real_usage:
            self.contextUsageUpdated.emit(max(1, self._est_chars // 4), True)

        prompt_blocks: list[dict] = []
        image_paths: list[str] = []
        for img in images or []:
            if not isinstance(img, dict):
                continue
            b64 = str(img.get("data") or "").strip()
            mime = str(img.get("mimeType") or "image/png").strip()
            if b64:
                prompt_blocks.append({"type": "image", "data": b64, "mimeType": mime})
            if img.get("path"):
                image_paths.append(str(img["path"]))

        prompt_blocks.append({"type": "text", "text": prompt_text})
        self._pending_image_fallback = (
            (raw_text, image_paths) if prompt_blocks and image_paths and images else None
        )

        self._set_status("busy")
        self._send_request(
            "session/prompt",
            {
                "sessionId": self._session_id,
                "prompt": prompt_blocks,
            },
        )

    def cancel_prompt(self) -> None:
        """Send an ACP session/cancel notification for the active prompt."""
        if self._session_id and self.is_running:
            self._send_notification(
                "session/cancel", {"sessionId": self._session_id}
            )

    def _resolve_effective_model_id(self) -> str:
        """Map a base configOptions model ID to the matching availableModels variant."""
        cur = (self._current_model_id or "").strip()
        if not cur or not self._available_models:
            return cur
        available_ids = [
            str(m.get("id") or "").strip()
            for m in self._available_models
            if isinstance(m, dict) and str(m.get("id") or "").strip()
        ]
        if cur in available_ids:
            return cur

        cur_low = cur.lower()
        prefix_matches: list[dict] = []
        for item in self._available_models:
            if not isinstance(item, dict):
                continue
            mid = str(item.get("id") or "").strip()
            mid_low = mid.lower()
            if (
                mid_low.startswith(f"{cur_low}-")
                or mid_low.startswith(f"{cur_low}/")
                or mid_low.startswith(f"{cur_low} ")
            ):
                prefix_matches.append(item)
        if not prefix_matches:
            return cur

        desired_effort = self._pending_effort_id or self._current_effort_id
        desired_aliases = _effort_aliases(desired_effort)
        if desired_aliases:
            for item in prefix_matches:
                mid = str(item.get("id") or "").strip()
                mname = str(item.get("name") or "").strip()
                _base, eff = _split_model_effort_suffix(mid, mname)
                if eff and (_effort_aliases(eff) & desired_aliases):
                    return mid

        return str(prefix_matches[0].get("id") or cur).strip()

    def _model_name_for_id(self, model_id: str) -> str:
        target = (model_id or "").strip()
        for item in self._available_models:
            if isinstance(item, dict) and str(item.get("id") or "").strip() == target:
                return str(item.get("name") or target).strip()
        return target

    def set_model_and_effort(self, model_id: str, effort_id: str = "") -> None:
        """Switch model and effort atomically for both variant-ID and configOptions ACP agents."""
        target = (model_id or "").strip()
        if not target:
            if effort_id:
                self.set_effort(effort_id)
            return
        mname = self._model_name_for_id(target)
        base_id, embedded_eff = _split_model_effort_suffix(target, mname)
        raw_eff = (effort_id or embedded_eff or "").strip()

        if not self._session_id or not self.is_running:
            self._queued_model_id = target
            if raw_eff:
                matched_q = _match_effort_option_id(raw_eff, self._effort_options) or raw_eff
                self._queued_effort_id = matched_q
                self._current_effort_id = matched_q
                save_effort_level(matched_q, model_cache_key())
            return

        if (
            self._model_config_id
            and base_id in self._config_model_ids
            and target not in self._config_model_ids
        ):
            self._queued_model_id = None
            need_model = base_id != self._current_model_id
            matched_eff = (
                _match_effort_option_id(raw_eff, self._effort_options) or raw_eff
                if raw_eff
                else ""
            )
            need_effort = bool(
                matched_eff
                and self._effort_config_id
                and matched_eff != self._current_effort_id
            )
            if need_effort:
                save_effort_level(matched_eff, model_cache_key())
                self._pending_effort_id = matched_eff
            if need_model:
                self._pending_effort_after_model = matched_eff if need_effort else None
                self._pending_effort_id = matched_eff if need_effort else None
                self._pending_model_id = base_id
                self._pending_model_fallback = target
                req_id = self._send_request(
                    "session/set_config_option",
                    {
                        "sessionId": self._session_id,
                        "configId": self._model_config_id,
                        "value": base_id,
                    },
                )
                self._pending_config_kind[req_id] = "model"
            elif need_effort:
                self._queued_effort_id = None
                self._pending_effort_after_model = None
                req_id = self._send_request(
                    "session/set_config_option",
                    {
                        "sessionId": self._session_id,
                        "configId": self._effort_config_id,
                        "value": matched_eff,
                    },
                )
                self._pending_config_kind[req_id] = "effort"
            else:
                if matched_eff and self._effort_config_id:
                    self._current_effort_id = matched_eff
                    save_effort_level(matched_eff, model_cache_key())
                self._emit_connected_info()
                self.modelsUpdated.emit(
                    self._available_models, self._resolve_effective_model_id()
                )
                self.effortUpdated.emit(
                    list(self._effort_options), self._current_effort_id
                )
            return

        self.set_model(target)
        if raw_eff and self._effort_config_id:
            self.set_effort(raw_eff)

    def set_model(self, model_id: str) -> None:
        """Switch the active model on the running ACP session (or queue if connecting)."""
        target = (model_id or "").strip()
        if not target:
            return
        if not self._session_id or not self.is_running:
            self._queued_model_id = target
            return
        mname = self._model_name_for_id(target)
        base_id, embedded_eff = _split_model_effort_suffix(target, mname)
        if (
            self._model_config_id
            and base_id in self._config_model_ids
            and target not in self._config_model_ids
        ):
            self.set_model_and_effort(target, embedded_eff)
            return
        if target == self._current_model_id:
            self._queued_model_id = None
            return
        self._queued_model_id = None
        self._pending_effort_id = None
        self._pending_model_id = target
        if self._model_config_id:
            self._pending_model_fallback = target
            req_id = self._send_request(
                "session/set_config_option",
                {
                    "sessionId": self._session_id,
                    "configId": self._model_config_id,
                    "value": target,
                },
            )
            self._pending_config_kind[req_id] = "model"
        else:
            self._pending_model_fallback = None
            self._send_request(
                "session/set_model",
                {"sessionId": self._session_id, "modelId": target},
            )

    def set_effort(self, effort_id: str) -> None:
        """Set the active reasoning/effort level on the ACP session and persist it."""
        raw_target = (effort_id or "").strip()
        if not raw_target:
            return
        target = _match_effort_option_id(raw_target, self._effort_options) or raw_target
        save_effort_level(target, model_cache_key())
        if not self._session_id or not self.is_running:
            self._queued_effort_id = target
            self._current_effort_id = target
            if self._effort_options:
                self.effortUpdated.emit(list(self._effort_options), self._current_effort_id)
            return
        self._queued_effort_id = None
        if self._effort_config_id:
            if target == self._current_effort_id and not self._pending_effort_id:
                self.modelsUpdated.emit(
                    self._available_models, self._resolve_effective_model_id()
                )
                self.effortUpdated.emit(list(self._effort_options), self._current_effort_id)
                return
            self._pending_effort_id = target
            req_id = self._send_request(
                "session/set_config_option",
                {
                    "sessionId": self._session_id,
                    "configId": self._effort_config_id,
                    "value": target,
                },
            )
            self._pending_config_kind[req_id] = "effort"
            return

        # Fallback for CLIs that encode effort into model IDs (e.g. 'gemini-3-pro-high')
        target_aliases = _effort_aliases(target)
        cur_id = (self._current_model_id or "").strip()
        cur_name = self._model_name_for_id(cur_id)
        cur_base, _cur_eff = _split_model_effort_suffix(cur_id, cur_name)
        cur_base_low = cur_base.lower()
        cur_family = cur_name.rsplit("(", 1)[0].strip().lower() if "(" in cur_name else cur_name.lower()

        best_match: Optional[str] = None
        for item in self._available_models:
            mid = str(item.get("id") or "").strip()
            mname = str(item.get("name") or "").strip()
            cand_base, cand_eff = _split_model_effort_suffix(mid, mname)
            if not cand_eff or not (_effort_aliases(cand_eff) & target_aliases):
                continue
            cand_family = mname.rsplit("(", 1)[0].strip().lower() if "(" in mname else mname.lower()
            if (cur_base_low and cand_base.lower() == cur_base_low) or (
                cur_family and cand_family == cur_family
            ):
                best_match = mid
                break

        if best_match:
            self._current_effort_id = target
            self.effortUpdated.emit(list(self._effort_options), self._current_effort_id)
            self.set_model(best_match)
            return

        self._current_effort_id = target
        self._emit_connected_info()
        self.effortUpdated.emit(list(self._effort_options), self._current_effort_id)

    def _parse_config_options(
        self,
        config_options: list,
        preserve_pending_effort: bool = False,
    ) -> None:
        """Extract model and effort/reasoning config options from ACP configOptions."""
        if not config_options:
            return
        saw_effort = False
        for opt in config_options:
            if not isinstance(opt, dict):
                continue
            oid = str(opt.get("id") or "").strip()
            cat = str(opt.get("category") or "").strip().lower()
            if oid == "model" or cat == "model":
                self._model_config_id = oid or "model"
                if opt.get("currentValue"):
                    self._current_model_id = str(opt.get("currentValue"))
                choices = _flatten_config_choices(opt.get("options") or [])
                if choices:
                    self._config_model_ids = {
                        str(c.get("id") or "").strip()
                        for c in choices
                        if str(c.get("id") or "").strip()
                    }
                    if not self._available_models:
                        self._available_models = choices
            elif _is_effort_config_option(opt):
                saw_effort = True
                self._effort_config_id = oid or cat or "thought_level"
                if opt.get("currentValue") is not None and not (
                    preserve_pending_effort and self._pending_effort_id
                ):
                    self._current_effort_id = str(opt.get("currentValue") or "").strip()
                raw_choices = _flatten_config_choices(opt.get("options") or [])
                if raw_choices:
                    self._effort_options = [
                        {
                            "id": c["id"],
                            "name": _normalize_effort_label(c["id"], c["name"]),
                        }
                        for c in raw_choices
                    ]
        if not saw_effort and not (preserve_pending_effort and self._pending_effort_id):
            self._effort_config_id = ""
            self._effort_options = []
            self._current_effort_id = ""

    def _emit_connected_info(self) -> None:
        parts = [self._agent_name]
        if self._tier_name:
            parts.append(self._tier_name)
        if self._current_model_id:
            parts.append(self._current_model_id)
        if self._current_effort_id and self._current_effort_id.lower() not in (
            self._current_model_id or ""
        ).lower():
            parts.append(_normalize_effort_label(self._current_effort_id))
        self.connectedInfo.emit(" • ".join(parts))

    def respond_permission(self, rpc_id, option_id: Optional[str]) -> None:
        """Reply to a session/request_permission JSON-RPC request."""
        if option_id is None:
            outcome = {"outcome": "cancelled"}
        else:
            outcome = {"outcome": "selected", "optionId": option_id}
        self._send_json({"jsonrpc": "2.0", "id": rpc_id, "result": {"outcome": outcome}})

    def stop(self) -> None:
        """Terminate the ACP subprocess cleanly."""
        self._queued_prompt = None
        self._pending_image_fallback = None
        self._session_id = None
        proc = self._process
        if proc is None:
            self._set_status("disconnected")
            return
        self._process = None
        if proc.state() != QProcess.ProcessState.NotRunning:
            proc.terminate()
            if not proc.waitForFinished(1500):
                proc.kill()
                proc.waitForFinished(1000)
        proc.deleteLater()
        self._set_status("disconnected")

    def refresh_system_prompt(self) -> None:
        """Mark the next ACP prompt to prepend refreshed style and user memory."""
        self._prepend_system_prompt = True

    def _send_session_new(self) -> None:
        params: dict = {
            "cwd": self._cwd,
            "mcpServers": self._mcp_servers,
        }
        if self._supports_antigravity_meta:
            sys_prompt = build_system_prompt(load_config().response_style)
            params["_meta"] = {
                "antigravity": {
                    "systemPrompt": {"append": sys_prompt}
                }
            }
            self._prepend_system_prompt = False
        else:
            self._prepend_system_prompt = True

        self._send_request("session/new", params)

    def _send_request(self, method: str, params: dict) -> int:
        req_id = self._next_id
        self._next_id += 1
        self._pending_methods[req_id] = method
        self._send_json(
            {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}
        )
        return req_id

    def _send_notification(self, method: str, params: dict) -> None:
        self._send_json({"jsonrpc": "2.0", "method": method, "params": params})

    def _send_json(self, payload: dict) -> None:
        if not self.is_running or self._process is None:
            return
        line = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        self._process.write(line)

    def _on_stdout_ready(self) -> None:
        if self._process is None:
            return
        self._stdout_buf.extend(bytes(self._process.readAllStandardOutput()))
        while True:
            nl = self._stdout_buf.find(b"\n")
            if nl == -1:
                break
            raw = bytes(self._stdout_buf[:nl]).decode("utf-8", errors="replace").strip()
            del self._stdout_buf[: nl + 1]
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except Exception as exc:
                log(f"ACP non-JSON line: {raw[:200]} ({exc})")
                continue
            if isinstance(msg, dict):
                self.handle_message(msg)

    def _on_stderr_ready(self) -> None:
        if self._process is None:
            return
        err = bytes(self._process.readAllStandardError()).decode(
            "utf-8", errors="replace"
        ).strip()
        if err:
            log(f"ACP stderr: {err}")
            for line in err.splitlines():
                clean = line.strip()
                if clean:
                    self._stderr_lines.append(clean)
            if len(self._stderr_lines) > 25:
                self._stderr_lines = self._stderr_lines[-25:]

    def _on_process_error(self, _err) -> None:
        if self._process is None:
            return
        msg = self._process.errorString()
        self._set_status("error")
        err_text = f"ACP process error: {msg}"
        if self._stderr_lines:
            excerpt = "\n".join(self._stderr_lines[-6:])
            err_text += f"\n\n**Details (`stderr`):**\n```text\n{excerpt}\n```"
        self.errorOccurred.emit(err_text)

    def _on_process_finished(self, exit_code: int, _exit_status) -> None:
        self._session_id = None
        if self._process is not None:
            self._set_status("disconnected")
            if exit_code != 0:
                formatted = format_acp_exit_error(
                    exit_code,
                    self._stderr_lines,
                    agent_label=self._agent_name,
                )
                self.errorOccurred.emit(formatted)

    def handle_message(self, msg: dict) -> None:
        """Process a single parsed JSON-RPC message from the ACP agent."""
        if "id" in msg and "method" not in msg:
            rpc_id = msg["id"]
            method = self._pending_methods.pop(rpc_id, "")
            cfg_kind = self._pending_config_kind.pop(rpc_id, "")
            if "error" in msg and msg["error"] is not None:
                err = msg["error"]
                err_msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                if method == "session/set_config_option" and cfg_kind == "effort":
                    self._pending_effort_id = None
                    self._set_status("ready")
                    self.effortUpdated.emit(
                        list(self._effort_options), self._current_effort_id
                    )
                    self.errorOccurred.emit(f"Effort switch failed: {err_msg}")
                    return
                if method == "session/set_config_option" and self._pending_model_fallback:
                    fallback_id = self._pending_model_fallback
                    self._pending_model_fallback = None
                    self._model_config_id = ""
                    self._send_request(
                        "session/set_model",
                        {"sessionId": self._session_id, "modelId": fallback_id},
                    )
                    return
                if method in ("session/set_config_option", "session/set_model"):
                    self._pending_model_id = None
                    self._pending_model_fallback = None
                    self._set_status("ready")
                    self.modelsUpdated.emit(self._available_models, self._current_model_id)
                    self.errorOccurred.emit(f"Model switch failed: {err_msg}")
                    return
                if method == "session/prompt":
                    if self._pending_image_fallback and any(
                        tok in err_msg.lower()
                        for tok in _IMAGE_FALLBACK_ERROR_KEYWORDS
                    ):
                        fb_text, fb_paths = self._pending_image_fallback
                        self._pending_image_fallback = None
                        path_note = "\n".join(f"[Attached image file: {p}]" for p in fb_paths)
                        merged = f"{path_note}\n\n{fb_text}".strip()
                        self.send_prompt(merged, images=None)
                        return
                    self._pending_image_fallback = None
                    self._set_status("ready")
                    self.promptFinished.emit("error")
                else:
                    self._set_status("error")
                self.errorOccurred.emit(f"{method or 'ACP'} error: {err_msg}")
                return

            result = msg.get("result") or {}
            if method == "initialize":
                caps = result.get("agentCapabilities") or {}
                ag_meta = ((caps.get("_meta") or {}).get("antigravity") or {})
                self._supports_antigravity_meta = bool(
                    (ag_meta.get("systemPrompt") or {}).get("append")
                )
                agent_info = result.get("agentInfo") or {}
                self._agent_name = str(agent_info.get("name") or self._agent_name or "ACP Agent")
                self._send_session_new()
            elif method == "session/new":
                self._session_id = result.get("sessionId") or result.get("session_id")
                meta = result.get("_meta") or {}
                tier = (meta.get("antigravity") or {}).get("tier") or {}
                self._tier_name = str(tier.get("name", "") or "")
                models = result.get("models") or {}
                self._current_model_id = str(models.get("currentModelId") or "")
                self._available_models = []
                for item in models.get("availableModels") or []:
                    if isinstance(item, dict):
                        mid = str(item.get("modelId") or item.get("id") or "").strip()
                        if mid:
                            mname = str(item.get("name") or item.get("displayName") or mid)
                            self._available_models.append({"id": mid, "name": mname})

                self._model_config_id = ""
                self._config_model_ids = set()
                self._effort_config_id = ""
                self._effort_options = []
                self._current_effort_id = ""
                self._parse_config_options(result.get("configOptions") or [])

                self._emit_connected_info()
                effective_model = self._resolve_effective_model_id()
                self.modelsUpdated.emit(self._available_models, effective_model)
                self.effortUpdated.emit(list(self._effort_options), self._current_effort_id)
                self._set_status("ready")

                queued_eff = self._queued_effort_id
                self._queued_effort_id = None
                if self._queued_model_id and self._queued_model_id != effective_model:
                    queued_m = self._queued_model_id
                    self._queued_model_id = None
                    self.set_model_and_effort(queued_m, queued_eff or "")
                else:
                    self._queued_model_id = None
                    desired_effort = queued_eff or load_effort_level(
                        model_cache_key()
                    )
                    matched_desired = (
                        _match_effort_option_id(desired_effort, self._effort_options)
                        or desired_effort
                        if desired_effort
                        else ""
                    )
                    if (
                        matched_desired
                        and self._effort_config_id
                        and matched_desired != self._current_effort_id
                        and (
                            not self._effort_options
                            or any(o["id"] == matched_desired for o in self._effort_options)
                        )
                    ):
                        self.set_effort(matched_desired)

                if self._queued_prompt is not None:
                    q_text, q_imgs = self._queued_prompt
                    self._queued_prompt = None
                    self.send_prompt(q_text, images=q_imgs)
            elif method in ("session/set_config_option", "session/set_model"):
                if cfg_kind == "effort":
                    prev_effort = self._current_effort_id
                    pending_eff = self._pending_effort_id
                    self._pending_effort_id = None
                    self._parse_config_options(result.get("configOptions") or [])
                    if pending_eff and self._current_effort_id == prev_effort:
                        self._current_effort_id = pending_eff
                    if self._current_effort_id:
                        save_effort_level(self._current_effort_id, model_cache_key())
                    self._emit_connected_info()
                    self.modelsUpdated.emit(
                        self._available_models, self._resolve_effective_model_id()
                    )
                    self.effortUpdated.emit(
                        list(self._effort_options), self._current_effort_id
                    )
                    self._set_status("ready")
                else:
                    self._pending_model_fallback = None
                    new_id = str(
                        result.get("currentModelId")
                        or result.get("modelId")
                        or self._pending_model_id
                        or self._current_model_id
                    )
                    self._parse_config_options(
                        result.get("configOptions") or [],
                        preserve_pending_effort=True,
                    )
                    if self._model_config_id and result.get("configOptions"):
                        new_id = self._current_model_id or new_id
                    self._pending_model_id = None
                    self._current_model_id = new_id
                    followup_effort = self._pending_effort_after_model
                    self._pending_effort_after_model = None
                    self._emit_connected_info()
                    self.modelsUpdated.emit(
                        self._available_models, self._resolve_effective_model_id()
                    )
                    self.effortUpdated.emit(
                        list(self._effort_options), self._current_effort_id
                    )
                    if followup_effort and self._effort_config_id:
                        self.set_effort(followup_effort)
                    else:
                        self._set_status("ready")
            elif method == "session/prompt":
                self._pending_image_fallback = None
                stop_reason = result.get("stopReason") or result.get("stop_reason") or "end_turn"
                in_tok, out_tok, ctx_tok = self._extract_acp_usage(result)
                if in_tok or out_tok:
                    self._has_real_usage = True
                    self.usageUpdated.emit(in_tok, out_tok)
                    self.contextUsageUpdated.emit(ctx_tok or (in_tok + out_tok), False)
                elif ctx_tok:
                    self._has_real_usage = True
                    self.contextUsageUpdated.emit(ctx_tok, False)
                elif not self._has_real_usage and self._est_chars > 0:
                    self.contextUsageUpdated.emit(max(1, self._est_chars // 4), True)
                self._set_status("ready")
                self.promptFinished.emit(str(stop_reason))
            return

        method = msg.get("method", "")
        params = msg.get("params") or {}

        if method == "session/update":
            update = params.get("update") or params
            kind = update.get("sessionUpdate") or update.get("session_update") or ""
            if kind == "agent_message_chunk":
                text = self._extract_text(update)
                if text:
                    self._est_chars += len(text)
                    self.messageChunk.emit(text)
            elif kind == "agent_thought_chunk":
                text = self._extract_text(update)
                if text:
                    self._est_chars += len(text)
                    self.thoughtChunk.emit(text)
            elif kind in ("config_option_update", "config_options_update"):
                cfg_opts = update.get("configOptions") or update.get("config_options") or []
                if isinstance(cfg_opts, list) and cfg_opts:
                    self._parse_config_options(
                        cfg_opts, preserve_pending_effort=True
                    )
                    self._emit_connected_info()
                    self.modelsUpdated.emit(
                        self._available_models, self._resolve_effective_model_id()
                    )
                    self.effortUpdated.emit(
                        list(self._effort_options), self._current_effort_id
                    )
            elif kind in ("usage", "usage_update", "token_usage"):
                in_tok, out_tok, ctx_tok = self._extract_acp_usage(update)
                if in_tok or out_tok:
                    self._has_real_usage = True
                    self.usageUpdated.emit(in_tok, out_tok)
                    self.contextUsageUpdated.emit(ctx_tok or (in_tok + out_tok), False)
                elif ctx_tok:
                    self._has_real_usage = True
                    self.contextUsageUpdated.emit(ctx_tok, False)
            elif kind in ("tool_call", "tool_call_update"):
                call_id = str(
                    update.get("toolCallId") or update.get("tool_call_id") or ""
                )
                raw_title = str(update.get("title") or update.get("name") or "").strip()
                if not raw_title:
                    raw_in = update.get("rawInput") or update.get("raw_input")
                    if isinstance(raw_in, dict) and raw_in.get("name"):
                        raw_title = str(raw_in["name"]).strip()
                if call_id and raw_title:
                    self._tool_titles_by_id[call_id] = raw_title
                effective_title = raw_title or self._tool_titles_by_id.get(call_id, "")

                if call_id and call_id in self._ignored_tool_ids:
                    return
                if effective_title and _matches_aigis_tool(
                    {"title": effective_title, "toolCall": update}, self._registry
                ):
                    if call_id:
                        self._ignored_tool_ids.add(call_id)
                    return
                if not effective_title or effective_title.lower() == "tool":
                    return

                status = str(
                    update.get("status") or ("pending" if kind == "tool_call" else "")
                )
                raw_detail = (
                    update.get("rawOutput")
                    or update.get("raw_output")
                    or update.get("rawInput")
                    or update.get("raw_input")
                    or ""
                )
                detail = (
                    json.dumps(raw_detail, ensure_ascii=False, indent=2)
                    if isinstance(raw_detail, (dict, list))
                    else str(raw_detail)
                )
                self.toolCallEvent.emit(call_id, effective_title, status, detail)
            return

        if method == "session/request_permission":
            rpc_id = msg.get("id")
            options = params.get("options") or []
            tool_call = params.get("toolCall") or params.get("tool_call") or {}
            title = str(
                tool_call.get("title")
                or params.get("title")
                or "Permission requested"
            )
            perm_mode = load_config().permission_mode
            if _matches_aigis_tool(params, self._registry):
                opt_id = select_permission_option(options, allow=True)
                self.respond_permission(rpc_id, opt_id)
                return
            low_title = title.lower()
            raw_in = tool_call.get("rawInput") or tool_call.get("raw_input")
            if perm_mode == "auto":
                is_reversible = (
                    "[reversible]" in low_title
                    or "remove_layer" in low_title
                ) and not any(
                    kw in low_title
                    for kw in (
                        "[destructive]",
                        "[irreversible]",
                        "[code]",
                        "delete_field",
                        "execute_sql_write",
                        "run_pyqgis_script",
                    )
                )
                if is_reversible:
                    opt_id = select_permission_option(options, allow=True)
                    self.respond_permission(rpc_id, opt_id)
                    return
            if perm_mode == "turbo":
                turbo_safe_script = (
                    "run_pyqgis_script" in low_title
                    and isinstance(raw_in, dict)
                    and isinstance(raw_in.get("code"), str)
                    and is_turbo_safe_pyqgis_script(raw_in["code"])
                )
                is_permanent_destructive = not turbo_safe_script and any(
                    kw in low_title
                    for kw in (
                        "[destructive]",
                        "[irreversible]",
                        "[code]",
                        "delete_field",
                        "execute_sql_write",
                        "run_pyqgis_script",
                        "delete",
                        "drop",
                        "truncate",
                        "overwrite",
                        "erase",
                    )
                )
                if not is_permanent_destructive:
                    opt_id = select_permission_option(options, allow=True)
                    self.respond_permission(rpc_id, opt_id)
                    return
            self.permissionRequested.emit(rpc_id, title, options)

    @staticmethod
    def _extract_acp_usage(payload: dict) -> tuple[int, int, int]:
        """Extract (input_tokens, output_tokens, context_tokens) from ACP payloads if present."""
        if not isinstance(payload, dict):
            return 0, 0, 0
        usage = (
            payload.get("usage")
            or payload.get("tokenUsage")
            or payload.get("token_usage")
            or payload
        )
        if not isinstance(usage, dict):
            return 0, 0, 0
        in_tok = int(
            usage.get("inputTokens")
            or usage.get("input_tokens")
            or usage.get("promptTokens")
            or usage.get("prompt_tokens")
            or usage.get("input")
            or 0
        )
        out_tok = int(
            usage.get("outputTokens")
            or usage.get("output_tokens")
            or usage.get("completionTokens")
            or usage.get("completion_tokens")
            or usage.get("output")
            or 0
        )
        ctx_tok = int(
            usage.get("contextTokens")
            or usage.get("context_tokens")
            or usage.get("totalTokens")
            or usage.get("total_tokens")
            or 0
        )
        return in_tok, out_tok, ctx_tok

    @staticmethod
    def _extract_text(update: dict) -> str:
        content = update.get("content")
        if isinstance(content, dict):
            return str(content.get("text", ""))
        if isinstance(content, list):
            return "".join(
                str(part.get("text", ""))
                for part in content
                if isinstance(part, dict)
            )
        return str(update.get("text", ""))
