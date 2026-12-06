"""Unit tests for JsonTranslator and completeness of aigis/i18n/id.json."""

import ast
import json
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from aigis.i18n.translator import JsonTranslator


class TestI18n(unittest.TestCase):
    """Verify JSON translation lookup and full UI string coverage."""

    def test_translator_lookup(self):
        tr = JsonTranslator()
        self.assertEqual(tr.translate("AigisDock", "Send"), "Kirim")
        self.assertEqual(tr.translate("AigisDock", "New Chat"), "Chat Baru")
        self.assertEqual(tr.translate("AigisDock", "__unknown__"), "")

    def test_all_ui_tr_strings_present_in_id_json(self):
        id_json = REPO_ROOT / "aigis" / "i18n" / "id.json"
        mapping = json.loads(id_json.read_text(encoding="utf-8"))

        missing = []
        for py_file in sorted((REPO_ROOT / "aigis" / "ui").glob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "tr"
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)
                ):
                    text = node.args[0].value
                    if text not in mapping:
                        missing.append(f"{py_file.name}: {text!r}")

        self.assertEqual(missing, [], "Missing translations:\n" + "\n".join(missing))


if __name__ == "__main__":
    unittest.main()
