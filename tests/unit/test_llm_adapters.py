"""Unit tests for Gemini, OpenAI-compatible, and Anthropic LLM adapters."""

import json
from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from aigis.llm.base import Message
from aigis.llm.factory import create_adapter


class TestLlmAdapters(unittest.TestCase):
    """Verify SSE parsing, tool calls, usage, and request serialization."""

    def test_gemini_adapter_stream_and_thought_signature(self):
        captured = {}

        def fake_transport(method, url, headers, body_bytes, stream):
            captured["method"] = method
            captured["url"] = url
            captured["headers"] = headers
            captured["body"] = json.loads(body_bytes.decode("utf-8"))
            sse_lines = [
                b'data: {"candidates":[{"content":{"parts":[{"text":"Halo "}]}}]}\n\n',
                b'data: {"candidates":[{"content":{"parts":[{"functionCall":{"name":"get_project_context","args":{}},"thoughtSignature":"sig_abc123"}]},"finishReason":"STOP"}],"usageMetadata":{"promptTokenCount":12,"candidatesTokenCount":7}}\n\n',
            ]
            return iter(b"".join(sse_lines).splitlines(keepends=True))

        adapter = create_adapter(
            "gemini", api_key="g-key", transport=fake_transport
        )
        turn = adapter.stream_chat(
            messages=[
                Message(role="system", content="Be concise"),
                Message(role="user", content="Cek layer"),
            ],
            tools=[
                {
                    "name": "get_project_context",
                    "description": "Read context",
                    "inputSchema": {"type": "object", "properties": {}},
                }
            ],
            model="gemini-2.5-flash",
        )

        self.assertEqual(captured["headers"]["x-goog-api-key"], "g-key")
        self.assertIn("systemInstruction", captured["body"])
        self.assertEqual(turn.text, "Halo ")
        self.assertEqual(len(turn.tool_calls), 1)
        self.assertEqual(turn.tool_calls[0].name, "get_project_context")
        self.assertEqual(turn.usage, {"input": 12, "output": 7})

        # Verify thoughtSignature is preserved on the next turn
        req2 = adapter.build_request_body(
            messages=[
                Message(role="user", content="Cek layer"),
                Message(
                    role="assistant",
                    content=turn.text,
                    tool_calls=turn.tool_calls,
                    provider_meta=turn.provider_meta,
                ),
                Message(
                    role="tool",
                    name="get_project_context",
                    tool_call_id=turn.tool_calls[0].id,
                    content='{"layer_count": 1}',
                ),
            ],
            tools=[],
            temperature=0.2,
        )
        model_parts = req2["contents"][1]["parts"]
        self.assertEqual(model_parts[1]["thoughtSignature"], "sig_abc123")

    def test_openai_compat_adapter_stream(self):
        captured = {}

        def fake_transport(method, url, headers, body_bytes, stream):
            captured["headers"] = headers
            captured["body"] = json.loads(body_bytes.decode("utf-8"))
            sse_lines = [
                b'data: {"choices":[{"delta":{"content":"Hi "}}]}\n\n',
                b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1","function":{"name":"get_canvas_","arguments":"{\\"x\\":"}}]}}]}\n\n',
                b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"name":"extent","arguments":"1}"}}]},"finish_reason":"tool_calls"}]}\n\n',
                b'data: {"choices":[],"usage":{"prompt_tokens":20,"completion_tokens":9}}\n\n',
                b"data: [DONE]\n\n",
            ]
            return iter(b"".join(sse_lines).splitlines(keepends=True))

        adapter = create_adapter(
            "openai", api_key="sk-test", transport=fake_transport
        )
        turn = adapter.stream_chat(
            messages=[
                Message(role="system", content="Sys"),
                Message(role="user", content="Extent?"),
            ],
            tools=[
                {
                    "name": "get_canvas_extent",
                    "description": "Extent",
                    "inputSchema": {"type": "object", "properties": {}},
                }
            ],
            model="gpt-4o-mini",
        )

        self.assertEqual(captured["headers"]["Authorization"], "Bearer sk-test")
        self.assertEqual(turn.text, "Hi ")
        self.assertEqual(len(turn.tool_calls), 1)
        self.assertEqual(turn.tool_calls[0].id, "call_1")
        self.assertEqual(turn.tool_calls[0].name, "get_canvas_extent")
        self.assertEqual(turn.tool_calls[0].arguments, {"x": 1})
        self.assertEqual(turn.usage, {"input": 20, "output": 9})

    def test_anthropic_adapter_stream(self):
        captured = {}

        def fake_transport(method, url, headers, body_bytes, stream):
            captured["headers"] = headers
            captured["body"] = json.loads(body_bytes.decode("utf-8"))
            sse_lines = [
                b'event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":30}}}\n\n',
                b'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}\n\n',
                b'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"OK "}}\n\n',
                b'event: content_block_start\ndata: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"toolu_1","name":"get_layer_schema"}}\n\n',
                b'event: content_block_delta\ndata: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\\"layer\\":\\"x\\"}"}}\n\n',
                b'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"tool_use"},"usage":{"output_tokens":15}}\n\n',
            ]
            return iter(b"".join(sse_lines).splitlines(keepends=True))

        adapter = create_adapter(
            "anthropic", api_key="ant-key", transport=fake_transport
        )
        turn = adapter.stream_chat(
            messages=[
                Message(role="system", content="Sys"),
                Message(role="user", content="Schema?"),
            ],
            tools=[
                {
                    "name": "get_layer_schema",
                    "description": "Schema",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"layer": {"type": "string"}},
                    },
                }
            ],
            model="claude-sonnet-4-5",
        )

        self.assertEqual(captured["headers"]["x-api-key"], "ant-key")
        self.assertEqual(captured["body"]["system"], "Sys")
        self.assertEqual(turn.text, "OK ")
        self.assertEqual(len(turn.tool_calls), 1)
        self.assertEqual(turn.tool_calls[0].id, "toolu_1")
        self.assertEqual(turn.tool_calls[0].arguments, {"layer": "x"})
        self.assertEqual(turn.usage, {"input": 30, "output": 15})


if __name__ == "__main__":
    unittest.main()
