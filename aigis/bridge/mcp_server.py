"""Local HTTP+JSON-RPC MCP server running on Qt's main event loop."""

from datetime import datetime, timezone
import json
import logging
import os
import secrets
import shutil
import sys
from typing import Optional

from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtNetwork import QAbstractSocket, QHostAddress, QTcpServer
from qgis.core import QgsApplication

from ..tools.executor import ToolExecutor


def resolve_python_executable() -> str:
    """Find a standalone Python executable suitable for running the stdio shim."""
    prefix_python = os.path.join(sys.prefix, "python.exe")
    if os.path.isfile(prefix_python):
        return prefix_python

    exe_name = os.path.basename(sys.executable).lower()
    if "python" in exe_name and os.path.isfile(sys.executable):
        return sys.executable

    found = shutil.which("python") or shutil.which("python3")
    return found or "python"


class McpServer(QObject):
    """Minimal Streamable-HTTP MCP server backed by ToolExecutor."""

    def __init__(self, executor: ToolExecutor, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._executor = executor
        self._registry = executor.registry
        self._server = QTcpServer(self)
        self._server.newConnection.connect(self._on_new_connection)
        self._token = secrets.token_urlsafe(24)
        self._buffers: dict[object, bytes] = {}
        self._conn_file_path = ""

    @property
    def port(self) -> int:
        return int(self._server.serverPort())

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/mcp"

    @property
    def token(self) -> str:
        return self._token

    @property
    def is_listening(self) -> bool:
        return self._server.isListening()

    @property
    def connection_file_path(self) -> str:
        return self._conn_file_path

    def start(self) -> int:
        """Start listening on localhost with an ephemeral port."""
        if not self._server.isListening():
            ok = self._server.listen(
                QHostAddress(QHostAddress.SpecialAddress.LocalHost), 0
            )
            if not ok:
                raise RuntimeError(
                    f"Failed to start MCP server: {self._server.errorString()}"
                )
        self._write_connection_file()
        return self.port

    def _write_connection_file(self) -> None:
        try:
            settings_dir = QgsApplication.qgisSettingsDirPath()
            if not settings_dir:
                return
            aigis_dir = os.path.join(settings_dir, "aigis")
            os.makedirs(aigis_dir, exist_ok=True)
            conn_path = os.path.join(aigis_dir, "mcp_connection.json")
            payload = {
                "url": self.url,
                "token": self.token,
                "pid": os.getpid(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            with open(conn_path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            self._conn_file_path = conn_path
        except Exception as exc:
            logging.getLogger(__name__).debug("Failed to write MCP connection file: %s", exc)

    def stop(self) -> None:
        """Stop the TCP server and close any open client sockets."""
        for sock in list(self._buffers.keys()):
            try:
                sock.close()
            except Exception as exc:
                logging.getLogger(__name__).debug("Failed to close client socket: %s", exc)
        self._buffers.clear()
        if self._server.isListening():
            self._server.close()

    def stdio_server_config(self) -> dict:
        """Return ACP mcpServers entry pointing to the stdio-to-HTTP shim."""
        shim_path = os.path.join(os.path.dirname(__file__), "aigis_mcp_stdio.py")
        env_list = [
            {"name": "AIGIS_MCP_URL", "value": self.url},
            {"name": "AIGIS_MCP_TOKEN", "value": self.token},
        ]
        if self._conn_file_path:
            env_list.append(
                {"name": "AIGIS_MCP_CONN_FILE", "value": self._conn_file_path}
            )
        return {
            "name": "aigis",
            "command": resolve_python_executable(),
            "args": [shim_path],
            "env": env_list,
        }

    def _on_new_connection(self) -> None:
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            self._buffers[sock] = b""
            sock.readyRead.connect(lambda s=sock: self._on_ready_read(s))
            sock.disconnected.connect(lambda s=sock: self._on_disconnected(s))

    def _on_disconnected(self, sock) -> None:
        self._buffers.pop(sock, None)
        sock.deleteLater()

    def _on_ready_read(self, sock) -> None:
        data = bytes(sock.readAll())
        self._buffers[sock] = self._buffers.get(sock, b"") + data

        while True:
            buf = self._buffers.get(sock, b"")
            sep_idx = buf.find(b"\r\n\r\n")
            if sep_idx == -1:
                break

            header_bytes = buf[:sep_idx]
            rest = buf[sep_idx + 4 :]

            header_lines = header_bytes.decode("latin-1").split("\r\n")
            request_line = header_lines[0] if header_lines else ""
            parts = request_line.split(" ")
            method = parts[0].upper() if parts else ""

            headers: dict[str, str] = {}
            for line in header_lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            try:
                content_length = int(headers.get("content-length", "0"))
            except ValueError:
                content_length = 0

            if len(rest) < content_length:
                break

            body = rest[:content_length]
            self._buffers[sock] = rest[content_length:]

            close_after = headers.get("connection", "").lower() == "close"
            deferred = self._handle_http(sock, method, headers, body, close_after)
            if close_after or deferred:
                break

    def _send_http(
        self,
        sock,
        status_code: int,
        reason: str,
        body_bytes: bytes,
        close_after: bool,
        content_type: str = "application/json",
    ) -> None:
        if sock.state() != QAbstractSocket.SocketState.ConnectedState:
            return
        conn_header = "close" if close_after else "keep-alive"
        header = (
            f"HTTP/1.1 {status_code} {reason}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(body_bytes)}\r\n"
            f"Connection: {conn_header}\r\n"
            "\r\n"
        ).encode("latin-1")
        sock.write(header + body_bytes)
        sock.flush()
        if close_after:
            sock.disconnectFromHost()

    def _handle_http(
        self,
        sock,
        method: str,
        headers: dict[str, str],
        body: bytes,
        close_after: bool,
    ) -> bool:
        """Handle one HTTP request. Return True if response is deferred asynchronously."""
        auth = headers.get("authorization", "")
        if auth != f"Bearer {self._token}":
            err = json.dumps({"error": "Unauthorized"}).encode("utf-8")
            self._send_http(sock, 401, "Unauthorized", err, close_after)
            return False

        if method != "POST":
            err = json.dumps({"error": "Method Not Allowed"}).encode("utf-8")
            self._send_http(sock, 405, "Method Not Allowed", err, close_after)
            return False

        try:
            payload = json.loads(body.decode("utf-8"))
        except Exception as exc:
            resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            self._send_http(
                sock, 200, "OK", json.dumps(resp).encode("utf-8"), close_after
            )
            return False

        rpc_id = payload.get("id")
        rpc_method = payload.get("method", "")
        params = payload.get("params") or {}

        if rpc_id is None or rpc_method.startswith("notifications/"):
            self._send_http(sock, 202, "Accepted", b"", close_after)
            return False

        if rpc_method == "tools/call":
            tool_name = params.get("name", "")
            arguments = params.get("arguments") or {}

            def _on_done(outcome: dict, s=sock, rid=rpc_id, ca=close_after) -> None:
                if outcome.get("ok"):
                    raw_res = outcome.get("result")
                    res_dict = dict(raw_res) if isinstance(raw_res, dict) else {"value": raw_res}
                    b64_img = res_dict.pop("_image_png_base64", None)
                    text = json.dumps(res_dict, ensure_ascii=False, indent=2)
                    content = [{"type": "text", "text": text}]
                    if b64_img:
                        content.append(
                            {
                                "type": "image",
                                "data": str(b64_img),
                                "mimeType": "image/png",
                            }
                        )
                    rpc_resp = {
                        "jsonrpc": "2.0",
                        "id": rid,
                        "result": {"content": content, "isError": False},
                    }
                else:
                    rpc_resp = {
                        "jsonrpc": "2.0",
                        "id": rid,
                        "result": {
                            "content": [
                                {
                                    "type": "text",
                                    "text": outcome.get("error") or "Tool error",
                                }
                            ],
                            "isError": True,
                        },
                    }
                resp_bytes = json.dumps(rpc_resp, ensure_ascii=False).encode("utf-8")
                self._send_http(s, 200, "OK", resp_bytes, ca)

            self._executor.execute_async(tool_name, arguments, _on_done)
            return True

        response_obj = self._handle_sync_rpc(rpc_id, rpc_method, params)
        resp_bytes = json.dumps(response_obj, ensure_ascii=False).encode("utf-8")
        self._send_http(sock, 200, "OK", resp_bytes, close_after)
        return False

    def _handle_sync_rpc(self, rpc_id, method: str, params: dict) -> dict:
        if method == "initialize":
            client_ver = params.get("protocolVersion") or "2025-06-18"
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "protocolVersion": client_ver,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "aigis-qgis", "version": "0.4.0"},
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": rpc_id, "result": {}}

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {"tools": self._registry.list_tools()},
            }

        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
