"""Unit tests for plugin metadata.txt."""

import configparser
from pathlib import Path
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_DIR = REPO_ROOT / "aigis"
METADATA_PATH = PLUGIN_DIR / "metadata.txt"


class TestMetadata(unittest.TestCase):
    """Validate required fields and values in metadata.txt."""

    def setUp(self):
        self.parser = configparser.ConfigParser()
        self.parser.optionxform = str
        read_files = self.parser.read(METADATA_PATH, encoding="utf-8")
        self.assertTrue(read_files, f"Missing {METADATA_PATH}")
        self.assertIn("general", self.parser)
        self.general = self.parser["general"]

    def test_required_keys_present(self):
        required = [
            "name",
            "qgisMinimumVersion",
            "description",
            "about",
            "version",
            "author",
            "email",
        ]
        for key in required:
            self.assertIn(key, self.general, f"Missing key: {key}")
            self.assertTrue(
                self.general[key].strip(), f"Empty value for key: {key}"
            )

    def test_qgis4_compatibility_version(self):
        self.assertTrue(
            self.general.get("qgisMaximumVersion", "").startswith("4.")
        )
        self.assertNotIn("supportsQt6", self.general)

    def test_icon_exists(self):
        icon_rel = self.general.get("icon", "")
        self.assertTrue(icon_rel, "Missing icon entry")
        icon_path = PLUGIN_DIR / icon_rel
        self.assertTrue(icon_path.is_file(), f"Icon not found: {icon_path}")


if __name__ == "__main__":
    unittest.main()
