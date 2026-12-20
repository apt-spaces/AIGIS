"""Diagnostic collection and GitHub issue URL builder for bug reports."""

import os
import platform
import sys
import urllib.parse

from qgis.PyQt.QtCore import QT_VERSION_STR
from qgis.core import Qgis

try:
    from qgis.PyQt.QtCore import PYQT_VERSION_STR
except ImportError:  # pragma: no cover - Qt6 fallback
    PYQT_VERSION_STR = ""

from ..storage.settings import load_config
from ..utils.sanitize import sanitize_text, to_plain_text

GITHUB_NEW_ISSUE_URL = "https://github.com/apt-spaces/AIGIS/issues/new"


def _read_aigis_version() -> str:
    meta_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "metadata.txt")
    )
    if not os.path.isfile(meta_path):
        return "unknown"
    try:
        with open(meta_path, "r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip().startswith("version="):
                    return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return "unknown"


def collect_debug_info(backend_label: str = "", last_error: str = "") -> str:
    """Return sanitized diagnostic info safe to paste or send to GitHub Issues."""
    cfg = load_config()
    try:
        qgis_ver = Qgis.version()
    except Exception:
        qgis_ver = getattr(Qgis, "QGIS_VERSION", "unknown")

    if cfg.backend == "byok":
        backend_desc = (
            f"byok (provider={cfg.byok_provider}, model={cfg.byok_model or 'default'})"
        )
        if cfg.byok_base_url:
            backend_desc += f" [custom base_url={cfg.byok_base_url}]"
    else:
        backend_desc = f"acp (preset={cfg.acp_preset})"

    lines = [
        f"AIGIS: {_read_aigis_version()}",
        f"QGIS: {qgis_ver}",
        f"OS: {platform.platform()}",
        f"Qt: {QT_VERSION_STR} | PyQt: {PYQT_VERSION_STR or 'n/a'}",
        f"Python: {sys.version.split()[0]}",
        f"Backend: {backend_desc}",
    ]
    if backend_label:
        lines.append(f"Session info: {backend_label}")
    lines.append(
        f"UI: lang={cfg.ui_language}, theme={cfg.ui_theme}, perm={cfg.permission_mode}"
    )
    if last_error:
        trimmed_err = to_plain_text(last_error).strip()[:1500]
        lines.append("")
        lines.append("Last error:")
        lines.append(trimmed_err)

    return sanitize_text("\n".join(lines))


def build_issue_url(info: str) -> str:
    """Build a prefilled GitHub new-issue URL from sanitized debug info."""
    safe_info = sanitize_text(info or "")
    body = (
        "## What happened\n"
        "<!-- Describe what you expected vs. what happened -->\n\n"
        "## Steps to reproduce\n"
        "1. \n2. \n\n"
        "## Environment\n"
        f"```\n{safe_info}\n```\n"
    )
    if len(body) > 6000:
        body = body[:5990] + "\n```\n"
    query = urllib.parse.urlencode({"title": "[Bug] ", "body": body})
    return f"{GITHUB_NEW_ISSUE_URL}?{query}"
