"""Pure-stdlib stdio-to-HTTP MCP shim for AIGIS.

Reads newline-delimited JSON-RPC messages from stdin, forwards them via
HTTP POST to the in-process QGIS MCP server, and writes responses to stdout.
"""

import glob
import json
import logging
import os
import sys
import urllib.error
import urllib.request


def _write_line(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _load_connection_fallback() -> tuple[str, str]:
    conn_file = os.environ.get("AIGIS_MCP_CONN_FILE", "").strip()
    candidates: list[str] = []
    if conn_file and os.path.isfile(conn_file):
        candidates.append(conn_file)
    else:
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            pattern = os.path.join(
                appdata, "QGIS", "QGIS3", "profiles", "*", "aigis", "mcp_connection.json"
            )
            candidates = sorted(
                glob.glob(pattern),
                key=lambda p: os.path.getmtime(p),
                reverse=True,
            )

    for path in candidates:
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            url = str(data.get("url", "")).strip()
            token = str(data.get("token", "")).strip()
            if url:
                return url, token
        except Exception as exc:
            logging.getLogger(__name__).debug("Skipping unreadable MCP connection file %s: %s", path, exc)
            continue
    return "", ""


def main() -> int:
    url = os.environ.get("AIGIS_MCP_URL", "").strip()
    token = os.environ.get("AIGIS_MCP_TOKEN", "").strip()
    if not url:
        url, token = _load_connection_fallback()
    if not url:
        sys.stderr.write(
            "AIGIS_MCP_URL is not set and mcp_connection.json was not found.\n"
        )
        return 1

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    while True:
        line = sys.stdin.readline()
        if not line:
            break
        raw = line.strip()
        if not raw:
            continue

        req_id = None
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                req_id = parsed.get("id")
        except Exception:
            parsed = None

        req = urllib.request.Request(
            url,
            data=raw.encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with opener.open(req, timeout=600) as resp:
                status = resp.status
                body = resp.read().decode("utf-8", errors="replace").strip()
                if status == 202 or not body:
                    continue
                try:
                    obj = json.loads(body)
                    _write_line(obj)
                except Exception:
                    sys.stdout.write(body + "\n")
                    sys.stdout.flush()
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            if req_id is not None:
                _write_line(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {
                            "code": -32000,
                            "message": f"HTTP {exc.code}: {err_body or exc.reason}",
                        },
                    }
                )
        except Exception as exc:
            if req_id is not None:
                _write_line(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {
                            "code": -32000,
                            "message": f"MCP bridge error: {exc}",
                        },
                    }
                )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
