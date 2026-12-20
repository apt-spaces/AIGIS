"""Sanitization helpers to strip secrets, tokens, and personal file paths."""

import getpass
import os
import re

_SECRET_PATTERNS = (
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"), "[REDACTED_KEY]"),
    (re.compile(r"\bAIza[A-Za-z0-9_-]{12,}\b"), "[REDACTED_KEY]"),
    (
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{10,}\b"),
        "[REDACTED_TOKEN]",
    ),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), "[REDACTED_TOKEN]"),
    (
        re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}"),
        r"\1[REDACTED_TOKEN]",
    ),
    (
        re.compile(
            r"(?i)((?:api[_-]?key|token|secret|password|passwd|auth)\s*[=:]\s*)([\"']?)[^\s\"';,]{4,}\2"
        ),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"(?<![/\\A-Za-z0-9_.-])[A-Fa-f0-9]{40,}(?![/\\A-Za-z0-9_.-])"),
        "[REDACTED_HEX]",
    ),
    (
        re.compile(
            r"(?<![/\\A-Za-z0-9_.-])(?=[A-Za-z0-9+/=]*[0-9])(?=[A-Za-z0-9+/=]*[A-Za-z])[A-Za-z0-9+/]{40,}={0,2}(?![/\\A-Za-z0-9_.-])"
        ),
        "[REDACTED_TOKEN]",
    ),
)

_WIN_PATH_RE = re.compile(r"""[A-Za-z]:[\\/][^\s"'<>|\r\n]+""")
_UNIX_PATH_RE = re.compile(
    r"""/(?:Users|home|var|tmp|opt|etc|mnt|media|srv|root|Applications|Library)/[^\s"'<>|\r\n]+"""
)


def _redact_path_match(match: re.Match) -> str:
    raw = match.group(0)
    trimmed = raw.rstrip(".,;:)]}")
    suffix = raw[len(trimmed) :]
    base = trimmed.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    if base:
        return f"<path>/{base}{suffix}"
    return f"<path>{suffix}"


def sanitize_text(text: str) -> str:
    """Remove API keys, bearer/PAT tokens, long secrets, usernames, and local paths."""
    if not text:
        return ""

    out = str(text)
    for pattern, repl in _SECRET_PATTERNS:
        out = pattern.sub(repl, out)

    home = os.path.expanduser("~")
    if home and home not in ("~", "/", "\\"):
        home_norm = home.rstrip("/\\")
        variants = {home_norm, home_norm.replace("\\", "/"), home_norm.replace("/", "\\")}
        for variant in variants:
            if variant:
                out = re.sub(re.escape(variant), "~", out, flags=re.IGNORECASE)

    try:
        user = getpass.getuser()
    except Exception:
        user = ""
    if user and len(user) >= 2:
        out = re.sub(
            rf"([/\\](?:Users|home)[/\\]){re.escape(user)}(?=[/\\\s\"'<>|]|$)",
            r"\1<user>",
            out,
            flags=re.IGNORECASE,
        )

    out = _WIN_PATH_RE.sub(_redact_path_match, out)
    out = _UNIX_PATH_RE.sub(_redact_path_match, out)
    return out


_MD_BOLD_STAR_RE = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
_MD_BOLD_UNDER_RE = re.compile(r"(?<!\w)__(.+?)__(?!\w)", re.DOTALL)
_MD_FENCE_RE = re.compile(r"```[A-Za-z0-9_-]*\n?(.*?)```", re.DOTALL)
_MD_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def strip_markdown_bold(text: str) -> str:
    """Remove raw Markdown bold markers (**text** / __text__) while keeping text intact."""
    if not text:
        return ""
    out = str(text)
    out = _MD_BOLD_STAR_RE.sub(r"\1", out)
    out = _MD_BOLD_UNDER_RE.sub(r"\1", out)
    return out


def to_plain_text(text: str) -> str:
    """Convert Markdown-formatted error or status text into clean plain text."""
    if not text:
        return ""
    out = str(text)
    out = _MD_FENCE_RE.sub(lambda m: m.group(1).strip("\n"), out)
    out = strip_markdown_bold(out)
    out = _MD_INLINE_CODE_RE.sub(r"\1", out)
    out = _MD_LINK_RE.sub(r"\1 (\2)", out)
    return out
