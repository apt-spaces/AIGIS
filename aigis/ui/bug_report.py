"""Diagnostic collection and GitHub issue URL builder for bug reports."""

import os
import platform
import re
import sys
import urllib.parse
from typing import Optional

from qgis.PyQt.QtCore import QT_VERSION_STR, qVersion
from qgis.core import Qgis, QgsApplication

try:
    from qgis.PyQt.QtCore import PYQT_VERSION_STR
except ImportError:  # pragma: no cover - Qt6 fallback
    PYQT_VERSION_STR = ""

from ..storage.settings import load_config
from ..utils.sanitize import sanitize_text, to_plain_text

GITHUB_NEW_ISSUE_URL = "https://github.com/apt-spaces/AIGIS/issues/new"


_PLUGIN_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def read_plugin_version(meta_path: Optional[str] = None) -> str:
    """Return the plugin version from ``metadata.txt``, or ``unknown`` if unreadable."""
    path = meta_path or os.path.join(_PLUGIN_DIR, "metadata.txt")
    if not os.path.isfile(path):
        return "unknown"
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if stripped.startswith("version="):
                    value = stripped.split("=", 1)[1].strip()
                    return value or "unknown"
    except (OSError, UnicodeDecodeError):
        pass
    return "unknown"


_read_aigis_version = read_plugin_version


def _qgis_profile_dir() -> str:
    try:
        return str(QgsApplication.qgisSettingsDirPath() or "")
    except Exception:
        return ""


def _replace_path(text: str, path: str, token: str) -> str:
    base = (path or "").strip().rstrip("/\\")
    if len(base) < 3:
        return text
    variants = {base, base.replace("\\", "/"), base.replace("/", "\\")}
    for variant in sorted(variants, key=len, reverse=True):
        text = re.sub(re.escape(variant), token, text, flags=re.IGNORECASE)
    return text


def sanitize_path(
    text: str, home: Optional[str] = None, profile: Optional[str] = None
) -> str:
    """Replace the QGIS profile with ``<QGIS_PROFILE>`` and the user home with ``<USER_HOME>``."""
    if not text:
        return ""
    out = str(text)
    out = _replace_path(
        out, _qgis_profile_dir() if profile is None else profile, "<QGIS_PROFILE>"
    )
    out = _replace_path(
        out, os.path.expanduser("~") if home is None else home, "<USER_HOME>"
    )
    return out


def detect_qt_binding() -> str:
    """Return a short label such as ``PyQt5 5.15.11`` for the active Qt binding."""
    major = str(qVersion()).split(".")[0]
    return f"PyQt{major} {PYQT_VERSION_STR}".strip() if PYQT_VERSION_STR else f"Qt{major}"


def build_system_info_text(
    plugin_version: Optional[str] = None,
    qgis_version: Optional[str] = None,
    qt_version: Optional[str] = None,
    binding: Optional[str] = None,
    python_version: Optional[str] = None,
    os_info: Optional[str] = None,
    plugin_dir: Optional[str] = None,
    home: Optional[str] = None,
    profile: Optional[str] = None,
) -> str:
    """Return sanitized multi-line system info that is safe to paste into an issue."""
    try:
        qgis_ver = qgis_version or str(Qgis.QGIS_VERSION)
    except Exception:
        qgis_ver = "unknown"
    eff_profile = _qgis_profile_dir() if profile is None else profile
    eff_home = os.path.expanduser("~") if home is None else home
    raw_pdir = plugin_dir or _PLUGIN_DIR
    san_pdir = sanitize_path(raw_pdir, home=eff_home, profile=eff_profile).replace("\\", "/")
    if san_pdir.startswith("<USER_HOME>/") and "<QGIS_PROFILE>" not in san_pdir:
        tail = san_pdir.rsplit("/", 1)[-1] or "aigis"
        san_pdir = f"<USER_HOME>/.../{tail}"
    lines = [
        f"AIGIS: {plugin_version or read_plugin_version()}",
        f"QGIS: {qgis_ver}",
        f"Qt: {qt_version or qVersion()} ({binding or detect_qt_binding()})",
        f"Python: {python_version or sys.version.split()[0]}",
        f"OS: {os_info or platform.platform()}",
        "User home: <USER_HOME>",
        "Local profile: <QGIS_PROFILE>/aigis",
        f"Plugin path: {san_pdir}",
    ]
    text = sanitize_path("\n".join(lines), home=eff_home, profile=eff_profile)
    return sanitize_text(text)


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

    prof_dir = _qgis_profile_dir()
    home_dir = os.path.expanduser("~")
    lines = [
        f"AIGIS: {read_plugin_version()}",
        f"QGIS: {qgis_ver}",
        f"OS: {platform.platform()}",
        f"Qt: {QT_VERSION_STR} | PyQt: {PYQT_VERSION_STR or 'n/a'}",
        f"Python: {sys.version.split()[0]}",
        f"Backend: {backend_desc}",
        f"QGIS profile: {prof_dir or '<QGIS_PROFILE>'}",
        f"User home: {home_dir or '<USER_HOME>'}",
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

    return sanitize_text(sanitize_path("\n".join(lines), home=home_dir, profile=prof_dir))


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
