"""Lightweight JSON-backed UI translation support for AIGIS."""

from .translator import (
    SUPPORTED_LANGUAGES,
    JsonTranslator,
    resolve_language,
    should_use_indonesian,
)

__all__ = [
    "JsonTranslator",
    "SUPPORTED_LANGUAGES",
    "resolve_language",
    "should_use_indonesian",
]
