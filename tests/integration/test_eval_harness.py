"""Integration test for the M10 evaluation harness (fake provider)."""

import os
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from scripts.run_eval import run_eval_suite


class TestEvalHarness(unittest.TestCase):
    """Run a subset of scenarios offline with provider='fake'."""

    def test_run_eval_subset_fake_provider(self):
        scenarios_file = os.path.join(REPO_ROOT, "tests", "eval", "scenarios.yaml")
        with tempfile.TemporaryDirectory() as tmp:
            report_path = os.path.join(tmp, "eval_report.md")
            results = run_eval_suite(
                scenarios_file,
                provider="fake",
                limit=5,
                report_path=report_path,
            )
            self.assertEqual(len(results), 5)
            self.assertTrue(all(r["passed"] for r in results), results)
            self.assertTrue(os.path.isfile(report_path))


if __name__ == "__main__":
    unittest.main()
