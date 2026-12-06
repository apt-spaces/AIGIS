"""Integration tests for ToolExecutor risk gating and pending cancellation."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from qgis.testing import start_app  # noqa: E402

APP = start_app()

from aigis.tools.executor import ToolExecutor  # noqa: E402
from aigis.tools.registry import ToolRegistry, ToolRisk, ToolSpec  # noqa: E402


class TestToolExecutor(unittest.TestCase):
    """Verify READ/REVERSIBLE auto-run and DESTRUCTIVE/CODE confirmation."""

    def setUp(self):
        self.registry = ToolRegistry()
        self.registry.register(
            ToolSpec(
                name="read_op",
                description="read",
                input_schema={"type": "object", "properties": {}},
                handler=lambda _a: {"ok": 1},
                risk=ToolRisk.READ,
            )
        )
        self.registry.register(
            ToolSpec(
                name="danger_op",
                description="danger",
                input_schema={"type": "object", "properties": {}},
                handler=lambda _a: {"wiped": True},
                risk=ToolRisk.DESTRUCTIVE,
            )
        )
        self.executor = ToolExecutor(self.registry)

    def test_auto_run_read_and_gate_destructive(self):
        outcomes = []
        self.executor.execute_async("read_op", {}, outcomes.append)
        self.assertEqual(len(outcomes), 1)
        self.assertTrue(outcomes[0]["ok"])

        pending = []
        self.executor.confirmationRequested.connect(
            lambda cid, n, _a, r: pending.append((cid, n, r))
        )
        self.executor.execute_async("danger_op", {}, outcomes.append)
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0][2], "destructive")

        self.executor.resolve_confirmation(pending[0][0], True)
        self.assertEqual(len(outcomes), 2)
        self.assertTrue(outcomes[1]["ok"])
        self.assertEqual(outcomes[1]["result"], {"wiped": True})

    def test_reject_all_pending(self):
        outcomes = []
        self.executor.execute_async("danger_op", {}, outcomes.append)
        self.assertEqual(self.executor.pending_count, 1)
        rejected = self.executor.reject_all_pending()
        self.assertEqual(rejected, 1)
        self.assertEqual(len(outcomes), 1)
        self.assertFalse(outcomes[0]["ok"])


if __name__ == "__main__":
    unittest.main()
