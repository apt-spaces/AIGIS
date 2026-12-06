# 01 — Arsitektur AIGIS

AIGIS memakai arsitektur **Hybrid dengan satu Tool Registry**:
- Semua kemampuan QGIS (baca proyek, mutasi layer, Processing, konektor, database, kartografi, skrip, plugin pihak ketiga) didaftarkan ke satu `ToolRegistry` (`aigis/tools/registry.py`).
- Eksekusi selalu melewati `ToolExecutor` (`aigis/tools/executor.py`) di main thread QGIS agar aman terhadap Qt/QGIS API dan memiliki gerbang konfirmasi risiko (`READ`, `REVERSIBLE`, `DESTRUCTIVE`, `IRREVERSIBLE`, `CODE`).
- Dua jenis otak agen memakai registry yang sama:
  1. **ACP Client** (`aigis/bridge/acp_client.py`) → men-spawn CLI lokal seperti `agy acp` yang terhubung balik ke `McpServer` (`aigis/bridge/mcp_server.py`).
  2. **BYOK Agent** (`aigis/agent/byok_agent.py`) → menjalankan loop LLM di `QThread` dan memanggil `ToolExecutor` lewat `QueuedConnection`.
