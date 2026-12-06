# 02 — Jembatan ACP & MCP

- **MCP Server (`QTcpServer`):** Berjalan di main event loop QGIS pada `127.0.0.1` dengan port acak dan bearer token per sesi. Saat ada request `tools/call` untuk tool berisiko tinggi, respons HTTP ditunda (*deferred*) sampai pengguna menekan **Approve/Reject** di UI.
- **Stdio Shim (`aigis_mcp_stdio.py`):** Skrip Python stdlib murni yang meneruskan JSON-RPC dari `stdin/stdout` ke endpoint HTTP MCP lokal (menggunakan `ProxyHandler({})` agar tidak terhalang proxy sistem).
- **ACP Client (`QProcess`):** Berkomunikasi JSON-RPC per-baris dengan `agy acp` (atau preset Claude Code / Codex) dan menyuntikkan konfigurasi MCP server saat `session/new`.
