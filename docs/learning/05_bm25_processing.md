# 05 — Indeks BM25 & Engine Processing Dinamis

- Agar ratusan algoritma QGIS tidak membebani context window LLM, AIGIS hanya memaparkan 3 meta-tool (`search_algorithms` → `describe_algorithm` → `run_algorithm`).
- `ProcessingIndex` (`aigis/processing_index/bm25.py`) memakai Okapi BM25 murni Python ditambah kamus sinonim Indonesia–Inggris (`synonyms_id_en.json`).
- `run_algorithm` menjalankan algoritma di `QgsProcessingAlgRunnerTask` sambil memompa `QCoreApplication.processEvents()` agar UI QGIS tetap responsif dan bisa dibatalkan lewat tombol **Stop**.
