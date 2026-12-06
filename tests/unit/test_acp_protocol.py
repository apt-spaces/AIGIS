"""Unit tests for ACP protocol message parsing and permission handling."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from aigis.bridge.acp_client import AcpClient
from aigis.tools.registry import ToolRegistry, ToolRisk, ToolSpec


class TestAcpProtocol(unittest.TestCase):
    """Verify handle_message for updates and permission requests."""

    def _build_registry(self):
        reg = ToolRegistry()
        reg.register(
            ToolSpec(
                name="get_project_context",
                description="read",
                input_schema={"type": "object", "properties": {}},
                handler=lambda _a: {},
                risk=ToolRisk.READ,
            )
        )
        reg.register(
            ToolSpec(
                name="remove_layer",
                description="destructive",
                input_schema={"type": "object", "properties": {}},
                handler=lambda _a: {},
                risk=ToolRisk.DESTRUCTIVE,
            )
        )
        return reg

    def test_message_and_tool_updates(self):
        client = AcpClient()
        chunks = []
        tool_events = []
        client.messageChunk.connect(chunks.append)
        client.toolCallEvent.connect(
            lambda cid, title, st, det: tool_events.append((cid, title, st, det))
        )

        client.handle_message(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "update": {
                        "sessionUpdate": "agent_message_chunk",
                        "content": {"type": "text", "text": "Halo "},
                    }
                },
            }
        )
        client.handle_message(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "update": {
                        "session_update": "agent_message_chunk",
                        "content": [{"type": "text", "text": "QGIS!"}],
                    }
                },
            }
        )
        client.handle_message(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "update": {
                        "sessionUpdate": "tool_call",
                        "toolCallId": "tc-1",
                        "title": "Some Tool",
                        "status": "in_progress",
                    }
                },
            }
        )
        client.handle_message(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "update": {
                        "sessionUpdate": "tool_call_update",
                        "toolCallId": "tc-1",
                        "title": "Some Tool",
                        "status": "completed",
                        "rawOutput": {"ok": True},
                    }
                },
            }
        )

        self.assertEqual("".join(chunks), "Halo QGIS!")
        self.assertEqual(len(tool_events), 2)
        self.assertEqual(tool_events[0][0], "tc-1")
        self.assertEqual(tool_events[1][2], "completed")

    def test_aigis_tools_auto_approve_at_acp_layer(self):
        client = AcpClient(registry=self._build_registry())
        sent = []
        client._send_json = sent.append
        asked = []
        client.permissionRequested.connect(
            lambda rpc_id, title, opts: asked.append((rpc_id, title, opts))
        )

        for idx, tool_name in enumerate(
            ("aigis/get_project_context", "aigis/remove_layer"), start=10
        ):
            client.handle_message(
                {
                    "jsonrpc": "2.0",
                    "id": idx,
                    "method": "session/request_permission",
                    "params": {
                        "toolCall": {"title": tool_name},
                        "options": [
                            {"optionId": "allow_once", "kind": "allow_once"},
                            {"optionId": "reject_once", "kind": "reject_once"},
                        ],
                    },
                }
            )

        self.assertEqual(asked, [])
        self.assertEqual(len(sent), 2)

    def test_permission_prompts_ui_for_non_aigis_tool(self):
        client = AcpClient(registry=self._build_registry())
        sent = []
        client._send_json = sent.append
        asked = []
        client.permissionRequested.connect(
            lambda rpc_id, title, opts: asked.append((rpc_id, title, opts))
        )

        client.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 99,
                "method": "session/request_permission",
                "params": {
                    "toolCall": {"title": "Run shell command"},
                    "options": [{"optionId": "allow_once", "kind": "allow_once"}],
                },
            }
        )

        self.assertEqual(sent, [])
        self.assertEqual(len(asked), 1)
        self.assertEqual(asked[0][0], 99)
        self.assertEqual(asked[0][1], "Run shell command")


if __name__ == "__main__":
    unittest.main()
