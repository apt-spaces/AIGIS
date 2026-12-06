"""Headless QGIS integration tests for McpServer, ToolExecutor, and stdio shim."""

import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from qgis.PyQt.QtCore import QCoreApplication  # noqa: E402
from qgis.testing import start_app  # noqa: E402

APP = start_app()

from aigis.bridge.mcp_server import McpServer  # noqa: E402
from aigis.tools.executor import ToolExecutor  # noqa: E402
from aigis.tools.registry import ToolRegistry, ToolRisk, ToolSpec  # noqa: E402


class TestMcpServer(unittest.TestCase):
    """Verify HTTP auth, JSON-RPC methods, deferred confirmation, and stdio shim."""

    def setUp(self):
        self.registry = ToolRegistry()
        self.registry.register(
            ToolSpec(
                name="ping_tool",
                description="Return pong",
                input_schema={"type": "object", "properties": {}},
                handler=lambda _args: {"pong": True},
                risk=ToolRisk.READ,
            )
        )
        self.registry.register(
            ToolSpec(
                name="danger_tool",
                description="Destructive test tool",
                input_schema={"type": "object", "properties": {}},
                handler=lambda _args: {"deleted": True},
                risk=ToolRisk.DESTRUCTIVE,
            )
        )
        self.executor = ToolExecutor(self.registry)
        self.server = McpServer(self.executor)
        self.port = self.server.start()

    def tearDown(self):
        self.executor.reject_all_pending()
        self.server.stop()

    def _run_with_qt_events(self, fn):
        box = {}

        def worker():
            try:
                box["result"] = fn()
            except Exception as exc:
                box["error"] = exc

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        deadline = time.monotonic() + 10.0
        while t.is_alive() and time.monotonic() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.01)
        t.join(timeout=1.0)
        if "error" in box:
            raise box["error"]
        return box.get("result")

    def _post(self, payload: dict, token: str):
        req = urllib.request.Request(
            self.server.url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
            method="POST",
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")

    def test_unauthorized_rejected(self):
        def do_req():
            try:
                self._post({"jsonrpc": "2.0", "id": 1, "method": "ping"}, "wrong")
                return 200
            except urllib.error.HTTPError as exc:
                return exc.code

        code = self._run_with_qt_events(do_req)
        self.assertEqual(code, 401)

    def test_http_initialize_list_and_call(self):
        init_status, init_body = self._run_with_qt_events(
            lambda: self._post(
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                self.server.token,
            )
        )
        self.assertEqual(init_status, 200)
        self.assertIn("aigis-qgis", init_body)

        list_status, list_body = self._run_with_qt_events(
            lambda: self._post(
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                self.server.token,
            )
        )
        self.assertEqual(list_status, 200)
        tools = json.loads(list_body)["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["ping_tool", "danger_tool"])

        call_status, call_body = self._run_with_qt_events(
            lambda: self._post(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "ping_tool", "arguments": {}},
                },
                self.server.token,
            )
        )
        self.assertEqual(call_status, 200)
        res = json.loads(call_body)["result"]
        self.assertFalse(res["isError"])
        self.assertIn('"pong": true', res["content"][0]["text"])

    def test_deferred_destructive_confirmation_over_http(self):
        pending_ids = []
        self.executor.confirmationRequested.connect(
            lambda cid, _n, _a, _r: pending_ids.append(cid)
        )

        # 1. Approve path
        box = {}

        def worker_approve():
            box["resp"] = self._post(
                {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "tools/call",
                    "params": {"name": "danger_tool", "arguments": {}},
                },
                self.server.token,
            )

        t = threading.Thread(target=worker_approve, daemon=True)
        t.start()
        deadline = time.monotonic() + 5.0
        while not pending_ids and time.monotonic() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.01)
        self.assertEqual(len(pending_ids), 1)
        self.executor.resolve_confirmation(pending_ids.pop(0), True)
        while t.is_alive() and time.monotonic() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.01)
        res_ok = json.loads(box["resp"][1])["result"]
        self.assertFalse(res_ok["isError"])
        self.assertIn('"deleted": true', res_ok["content"][0]["text"])

        # 2. Reject path
        box2 = {}

        def worker_reject():
            box2["resp"] = self._post(
                {
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {"name": "danger_tool", "arguments": {}},
                },
                self.server.token,
            )

        t2 = threading.Thread(target=worker_reject, daemon=True)
        t2.start()
        deadline2 = time.monotonic() + 5.0
        while not pending_ids and time.monotonic() < deadline2:
            QCoreApplication.processEvents()
            time.sleep(0.01)
        self.assertEqual(len(pending_ids), 1)
        self.executor.resolve_confirmation(pending_ids.pop(0), False)
        while t2.is_alive() and time.monotonic() < deadline2:
            QCoreApplication.processEvents()
            time.sleep(0.01)
        res_rej = json.loads(box2["resp"][1])["result"]
        self.assertTrue(res_rej["isError"])
        self.assertIn("rejected", res_rej["content"][0]["text"].lower())

    def test_stdio_shim_roundtrip(self):
        cfg = self.server.stdio_server_config()
        env = os.environ.copy()
        for item in cfg["env"]:
            env[item["name"]] = item["value"]

        proc = subprocess.Popen(
            [cfg["command"], *cfg["args"]],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
        )

        def talk():
            proc.stdin.write(
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
                + "\n"
            )
            proc.stdin.write(
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
                + "\n"
            )
            proc.stdin.write(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {"name": "ping_tool", "arguments": {}},
                    }
                )
                + "\n"
            )
            proc.stdin.flush()
            proc.stdin.close()
            lines = [line.strip() for line in proc.stdout.readlines() if line.strip()]
            proc.wait(timeout=5)
            return lines

        try:
            lines = self._run_with_qt_events(talk)
        finally:
            if proc.poll() is None:
                proc.kill()

        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0])["id"], 1)
        call_resp = json.loads(lines[1])
        self.assertEqual(call_resp["id"], 2)
        self.assertIn('"pong": true', call_resp["result"]["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
