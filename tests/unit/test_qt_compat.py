"""Unit tests ensuring Qt5/Qt6 compatibility across plugin sources."""

from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_DIR = REPO_ROOT / "aigis"

DIRECT_PYQT_RE = re.compile(r"^\s*(from|import)\s+PyQt[56]\b")
EXEC_UNDERSCORE_RE = re.compile(r"\bexec_\s*\(")


class TestQtCompat(unittest.TestCase):
    """Scan plugin Python files for banned Qt5-only patterns."""

    def test_no_direct_pyqt_imports_or_exec_(self):
        violations = []
        for py_file in sorted(PLUGIN_DIR.rglob("*.py")):
            rel = py_file.relative_to(REPO_ROOT)
            lines = py_file.read_text(encoding="utf-8").splitlines()
            for lineno, line in enumerate(lines, start=1):
                if DIRECT_PYQT_RE.search(line):
                    violations.append(f"{rel}:{lineno}: direct PyQt import: {line.strip()}")
                if EXEC_UNDERSCORE_RE.search(line):
                    violations.append(f"{rel}:{lineno}: deprecated exec_(): {line.strip()}")

        self.assertEqual(violations, [], "\n".join(violations))


if __name__ == "__main__":
    unittest.main()
