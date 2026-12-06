# 04 — Adapter LLM Multi-Provider

- Semua adapter berada di `aigis/llm/` tanpa SDK eksternal (hanya `urllib` + parser SSE `sse.py`).
- Format internal netral (`Message`, `ToolCall`, `AssistantTurn`) diterjemahkan ke 3 dialek utama:
  - **Gemini (`gemini.py`):** `systemInstruction`, `functionDeclarations` (dibersihkan oleh `schema.py`), dan penyimpanan `provider_meta["gemini_parts"]` agar `thoughtSignature` tidak hilang antar giliran.
  - **OpenAI-compatible (`openai_compat.py`):** dipakai oleh OpenAI, Ollama, LM Studio, dan OpenRouter.
  - **Anthropic (`anthropic.py`):** `/v1/messages` dengan `tool_use` dan `tool_result`.
