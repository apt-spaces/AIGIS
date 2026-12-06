"""Unit tests for the PyQGIS AST safety guard."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from aigis.scripting.ast_guard import check_code


class TestAstGuard(unittest.TestCase):
    """Verify safe code passes and every banned construct is blocked."""

    def test_safe_pyqgis_passes(self):
        code = (
            "layer = QgsVectorLayer('Point?crs=EPSG:4326', 'pts', 'memory')\n"
            "QgsProject.instance().addMapLayer(layer)\n"
            "result = layer.name()\n"
        )
        self.assertEqual(check_code(code), [])

    def test_banned_constructs_blocked(self):
        bad_samples = [
            "import subprocess",
            "from socket import socket",
            "import os\nos.system('dir')",
            "import os\nos.remove('x.txt')",
            "import shutil\nshutil.rmtree('x')",
            "eval('1+1')",
            "exec('x=1')",
            "().__class__.__subclasses__()",
            "def broken(:\n  pass",
        ]
        for sample in bad_samples:
            violations = check_code(sample)
            self.assertTrue(
                len(violations) > 0, f"Expected violation for: {sample}"
            )


if __name__ == "__main__":
    unittest.main()
