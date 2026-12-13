"""Unit tests for JsonTranslator and completeness across all 13 UI languages."""

import ast
import json
from pathlib import Path
import re
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from aigis.i18n.translator import SUPPORTED_LANGUAGES, JsonTranslator

_PLACEHOLDER_RE = re.compile(r"\{[0-9]+\}")


def collect_ui_source_strings() -> set[str]:
    """Collect static string literals passed to tr(), _t(), t(), or _N() in UI & plugin.py."""
    keys: set[str] = set()
    targets = sorted((REPO_ROOT / "aigis" / "ui").glob("*.py")) + [
        REPO_ROOT / "aigis" / "plugin.py"
    ]
    for py_file in targets:
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                fn = node.func
                attr = fn.attr if isinstance(fn, ast.Attribute) else None
                name = fn.id if isinstance(fn, ast.Name) else None
                if attr in ("tr", "_t") or name in ("t", "_N"):
                    keys.add(node.args[0].value)
    return keys


class TestI18n(unittest.TestCase):
    """Verify JSON translation lookup and full 13-language UI coverage."""

    def test_translator_lookup(self):
        tr = JsonTranslator()
        self.assertEqual(tr.translate("AigisDock", "Send"), "Kirim")
        self.assertEqual(tr.translate("AigisDock", "New Chat"), "Chat Baru")
        self.assertIsNone(tr.translate("AigisDock", "__unknown__"))

        for code, _label in SUPPORTED_LANGUAGES:
            if code == "en":
                continue
            lang_tr = JsonTranslator(lang_code=code)
            self.assertIsNone(lang_tr.translate("AigisDock", "__unknown__"))
            for key, val in lang_tr._map.items():
                res = lang_tr.translate("AigisDock", key)
                self.assertIsNotNone(res)
                self.assertNotEqual(res, "")
                self.assertEqual(res, val)

    def test_all_ui_tr_strings_present_in_id_json(self):
        id_json = REPO_ROOT / "aigis" / "i18n" / "id.json"
        mapping = json.loads(id_json.read_text(encoding="utf-8"))
        missing = [
            f"{text!r}"
            for text in sorted(collect_ui_source_strings())
            if text not in mapping
        ]
        self.assertEqual(missing, [], "Missing id.json translations:\n" + "\n".join(missing))

    def test_all_13_languages_complete_and_valid(self):
        self.assertEqual(len(SUPPORTED_LANGUAGES), 13)
        keys = sorted(collect_ui_source_strings())
        i18n_dir = REPO_ROOT / "aigis" / "i18n"

        problems: list[str] = []
        for code, _label in SUPPORTED_LANGUAGES:
            if code == "en":
                continue
            path = i18n_dir / f"{code}.json"
            if not path.is_file():
                problems.append(f"{code}: file missing")
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                problems.append(f"{code}: root is not a JSON object")
                continue
            for k, v in data.items():
                if not isinstance(k, str) or not isinstance(v, str):
                    problems.append(f"{code}: non-string entry {k!r}")
                elif not v.strip():
                    problems.append(f"{code}: empty translation for {k!r}")
                else:
                    if set(_PLACEHOLDER_RE.findall(k)) != set(_PLACEHOLDER_RE.findall(v)):
                        problems.append(f"{code}: placeholder mismatch for {k!r} -> {v!r}")
            missing = [k for k in keys if k not in data]
            if missing:
                problems.append(
                    f"{code}: missing {len(missing)} key(s), first={missing[0]!r}"
                )

        self.assertEqual(problems, [], "i18n issues:\n" + "\n".join(problems))


if __name__ == "__main__":
    unittest.main()
