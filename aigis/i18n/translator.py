"""QTranslator subclass backed by plain JSON dictionaries (13 languages, no lrelease needed)."""

import json
import os
from typing import Optional

from qgis.PyQt.QtCore import QLocale, QTranslator
from qgis.core import QgsSettings

SUPPORTED_LANGUAGES = (
    ("en", "English"),
    ("id", "Indonesia"),
    ("es", "Español"),
    ("pt_BR", "Português (Brasil)"),
    ("fr", "Français"),
    ("de", "Deutsch"),
    ("it", "Italiano"),
    ("zh_CN", "简体中文"),
    ("ja", "日本語"),
    ("ko", "한국어"),
    ("th", "ไทย"),
    ("ms", "Bahasa Melayu"),
    ("vi", "Tiếng Việt"),
)

_SUPPORTED_CODES = {code for code, _ in SUPPORTED_LANGUAGES}


def resolve_language(ui_language: Optional[str] = None) -> str:
    """Resolve the active UI language code from settings or QGIS locale."""
    lang = (ui_language or "").strip()
    if not lang:
        lang = str(
            QgsSettings().value("aigis/ui_language", "en", type=str) or "en"
        ).strip()

    lower = lang.lower()
    if lower != "auto":
        for code in _SUPPORTED_CODES:
            if code.lower() == lower:
                return code
        prefix = lower.split("_")[0].split("-")[0]
        for code in _SUPPORTED_CODES:
            if code.lower().startswith(prefix):
                return code
        return "en"

    locale_name = str(
        QgsSettings().value("locale/userLocale", QLocale().name(), type=str) or "en"
    ).strip()
    loc_lower = locale_name.lower()
    if loc_lower.startswith("pt_br") or loc_lower.startswith("pt-br") or loc_lower.startswith("pt"):
        return "pt_BR"
    if loc_lower.startswith("zh"):
        return "zh_CN"
    prefix = loc_lower.split("_")[0].split("-")[0]
    if prefix in _SUPPORTED_CODES:
        return prefix
    return "en"


def should_use_indonesian(ui_language: Optional[str] = None) -> bool:
    """Return True if Indonesian UI translation should be active."""
    return resolve_language(ui_language) == "id"


class JsonTranslator(QTranslator):
    """Translates Qt tr() strings using a JSON mapping file."""

    def __init__(
        self,
        json_path: Optional[str] = None,
        parent=None,
        lang_code: str = "id",
    ):
        super().__init__(parent)
        if json_path is None:
            json_path = os.path.join(os.path.dirname(__file__), f"{lang_code}.json")
        self._path = json_path
        self._map: dict[str, str] = {}
        if os.path.isfile(self._path):
            with open(self._path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                self._map = {
                    str(k): str(v)
                    for k, v in data.items()
                    if v is not None and str(v).strip() != ""
                }

    def translate(
        self,
        _context: str,
        source_text: str,
        _disambiguation: Optional[str] = None,
        _n: int = -1,
    ) -> Optional[str]:
        if not source_text:
            return None
        val = self._map.get(source_text)
        if not val:
            return None
        return val
