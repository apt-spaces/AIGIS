"""Unit tests for Gemini JSON Schema sanitization."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from aigis.llm.schema import sanitize_schema_for_gemini


class TestSchemaSanitize(unittest.TestCase):
    """Verify unsupported schema keys and empty objects are stripped."""

    def test_empty_object_returns_empty(self):
        self.assertEqual(
            sanitize_schema_for_gemini({"type": "object", "properties": {}}), {}
        )

    def test_strips_additional_properties_nested(self):
        raw = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "params": {
                    "type": "object",
                    "additionalProperties": True,
                    "properties": {},
                },
                "name": {"type": "string"},
            },
            "required": ["name"],
        }
        cleaned = sanitize_schema_for_gemini(raw)
        self.assertNotIn("additionalProperties", cleaned)
        self.assertNotIn("additionalProperties", cleaned["properties"]["params"])
        self.assertNotIn("properties", cleaned["properties"]["params"])
        self.assertEqual(cleaned["required"], ["name"])


if __name__ == "__main__":
    unittest.main()
