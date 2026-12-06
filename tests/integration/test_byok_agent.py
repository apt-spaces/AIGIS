"""Headless integration tests for ByokAgent QThread loop & confirmation gate."""

from pathlib import Path
import sys
import time
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from qgis.PyQt.QtCore import QCoreApplication  # noqa: E402
from qgis.testing import start_app  # noqa: E402
from qgis.testing.mocked import get_iface  # noqa: E402
from qgis.core import QgsSettings  # noqa: E402

APP = start_app()

from aigis.agent.byok_agent import ByokAgent, compact_messages  # noqa: E402
from aigis.llm.base import AssistantTurn, LlmAdapter, Message, ToolCall  # noqa: E402
from aigis.tools.core_read import register_core_read_tools  # noqa: E402
from aigis.tools.executor import ToolExecutor  # noqa: E402
from aigis.tools.registry import ToolRegistry, ToolRisk, ToolSpec  # noqa: E402


class _ScriptedAdapter(LlmAdapter):
    def __init__(self, turns):
        super().__init__()
        self._turns = list(turns)
        self._idx = 0
        self.seen_tool_names = []

    def stream_chat(
        self, messages, tools, model, temperature=0.2, on_text=None, cancel_flag=None
    ):
        self.seen_tool_names.append([t["name"] for t in tools])
        turn = self._turns[self._idx]
        self._idx += 1
        if turn.text and on_text:
            on_text(turn.text)
        return turn

    def list_models(self):
        return ["fake-model"]


class TestByokAgent(unittest.TestCase):
    """Verify ByokAgent QThread tool loop and QGIS confirmation resolution."""

    def setUp(self):
        QgsSettings().setValue("aigis/byok_provider", "gemini")
        QgsSettings().setValue("aigis/byok_model", "fake-model")
        QgsSettings().setValue("aigis/confirm_destructive", True)

        self.registry = ToolRegistry()
        register_core_read_tools(self.registry, get_iface())
        self.registry.register(
            ToolSpec(
                name="danger_op",
                description="destructive",
                input_schema={"type": "object", "properties": {}},
                handler=lambda _a: {"done": True},
                risk=ToolRisk.DESTRUCTIVE,
                toolset="core",
            )
        )
        self.registry.register(
            ToolSpec(
                name="add_basemap",
                description="basemap",
                input_schema={"type": "object", "properties": {}},
                handler=lambda _a: {"added": True},
                risk=ToolRisk.REVERSIBLE,
                toolset="connectors",
            )
        )
        self.executor = ToolExecutor(self.registry)

    def test_byok_tool_loop_and_destructive_confirmation(self):
        scripted = _ScriptedAdapter(
            [
                AssistantTurn(
                    text="",
                    tool_calls=[
                        ToolCall(id="1", name="get_project_context", arguments={})
                    ],
                    usage={"input": 10, "output": 5},
                ),
                AssistantTurn(
                    text="",
                    tool_calls=[
                        ToolCall(id="2", name="danger_op", arguments={})
                    ],
                    usage={"input": 15, "output": 5},
                ),
                AssistantTurn(
                    text="Selesai diperiksa dan dijalankan.",
                    tool_calls=[],
                    usage={"input": 20, "output": 8},
                ),
            ]
        )

        agent = ByokAgent(
            self.executor, adapter_factory=lambda _p, _k, _u: scripted
        )
        chunks = []
        done = []
        pending_cids = []
        agent.messageChunk.connect(chunks.append)
        agent.promptFinished.connect(done.append)
        self.executor.confirmationRequested.connect(
            lambda cid, _n, _a, _r: pending_cids.append(cid)
        )

        agent.start()
        agent.send_prompt("Cek lalu jalankan danger_op")

        deadline = time.monotonic() + 10.0
        while not done and time.monotonic() < deadline:
            QCoreApplication.processEvents()
            if pending_cids:
                self.executor.resolve_confirmation(pending_cids.pop(0), True)
            time.sleep(0.01)

        agent.stop()
        self.assertEqual(done, ["end_turn"])
        self.assertEqual("".join(chunks), "Selesai diperiksa dan dijalankan.")

    def test_on_demand_load_toolset_and_compaction(self):
        scripted = _ScriptedAdapter(
            [
                AssistantTurn(
                    text="",
                    tool_calls=[
                        ToolCall(id="1", name="load_toolset", arguments={"name": "connectors"})
                    ],
                ),
                AssistantTurn(
                    text="Toolset connectors siap.",
                    tool_calls=[],
                ),
            ]
        )
        agent = ByokAgent(
            self.executor, adapter_factory=lambda _p, _k, _u: scripted
        )
        done = []
        agent.promptFinished.connect(done.append)
        agent.start()
        agent.send_prompt("Muat toolset connectors")

        deadline = time.monotonic() + 10.0
        while not done and time.monotonic() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.01)

        agent.stop()
        self.assertNotIn("add_basemap", scripted.seen_tool_names[0])
        self.assertIn("add_basemap", scripted.seen_tool_names[1])

        # Test compaction helper
        msgs = [Message(role="system", content="sys")] + [
            Message(role="user" if i % 2 == 0 else "assistant", content=f"msg {i}")
            for i in range(10)
        ]
        fake_summary_adapter = _ScriptedAdapter(
            [AssistantTurn(text="Ringkasan singkat.", tool_calls=[])]
        )
        compacted = compact_messages(msgs, fake_summary_adapter, "fake-model")
        self.assertIsNotNone(compacted)
        self.assertLess(len(compacted), len(msgs))
        self.assertIn("Ringkasan singkat.", compacted[1].content)


if __name__ == "__main__":
    unittest.main()
