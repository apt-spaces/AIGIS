"""Unit tests for ToolRegistry."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from aigis.tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec


class TestToolRegistry(unittest.TestCase):
    """Verify registration, MCP listing, invocation, and error handling."""

    def test_register_list_and_call(self):
        registry = ToolRegistry()
        registry.register(
            ToolSpec(
                name="echo",
                description="Echo input text",
                input_schema={
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                },
                handler=lambda args: {"echoed": args.get("text", "")},
                risk=ToolRisk.READ,
            )
        )

        tools = registry.list_tools()
        self.assertEqual(len(tools), 1)
        self.assertEqual(tools[0]["name"], "echo")
        self.assertIn("inputSchema", tools[0])

        res = registry.call("echo", {"text": "hello"})
        self.assertEqual(res, {"echoed": "hello"})

    def test_unknown_tool_raises_tool_error(self):
        registry = ToolRegistry()
        with self.assertRaises(ToolError):
            registry.call("does_not_exist", {})


if __name__ == "__main__":
    unittest.main()
