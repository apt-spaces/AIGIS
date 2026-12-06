# AIGIS — AI Agent untuk QGIS (Roadmap & Keputusan Arsitektur)

Tujuan: plugin QGIS pribadi/pembelajaran dengan fitur & UX setara AI Agent by TerraLab, tanpa payment/subscription.

## 1. Hasil cek lingkungan (2 Des 2026)
| Komponen | Temuan |
|---|---|
| QGIS | 3.44.4-Solothurn (`C:\Program Files\QGIS 3.44.4`) |
| Python | 3.12.11 (bawaan QGIS) |
| Qt / PyQt | Qt 5.15.13 / PyQt 5.15.11 |
| GDAL | 3.11.4 |
| Provider Processing | native, GDAL, GRASS 8.4 (grassprovider). SAGA belum aktif (folder `apps\saga` ada, plugin SAGA NextGen belum terpasang) |
| Paket Python tersedia | httpx, requests, pydantic, psycopg2, shapely, geopandas, pandas, numpy, yaml, pygments, sqlite3 |
| Paket TIDAK ada | openai, anthropic, google-genai, pystac(-client), jsonschema, websockets, aiohttp, keyring, markdown |
| Qt modul | QtWebEngine ✖, QtWebKit ✔ (deprecated, tidak ada di Qt6), QtNetwork ✔, QtWebSockets ✔ |
| CLI agen lokal | Antigravity CLI (`agy` 1.5.21) ✔ (login Google AI Pro, di `%LOCALAPPDATA%\agy\bin\agy.exe`), Claude Code 2.1.332 ✔, Codex CLI 0.167.2 ✔, Node v26.13 ✔, Antigravity.exe ✔, Gemini CLI ✖ (login individu Gemini CLI telah dimigrasi ke Antigravity) |
| Workspace | `<repo-root>` |

## 2. Keputusan arsitektur (terkunci)
| # | Topik | Keputusan |
|---|---|---|
| D1 | Otak agen | Hybrid: loop agen BYOK berjalan in-process; SATU Tool Registry yang juga diekspos sebagai MCP server lokal untuk CLI agen |
| D2 | Klien LLM | Adapter tipis buatan sendiri di atas httpx (tanpa SDK). Format pesan/tool-call internal netral, streaming SSE, retry/backoff |
| D3 | Target versi | QGIS 3.40 LTR–3.44 + siap QGIS 4 (Qt6): selalu `qgis.PyQt`, enum ber-scope lengkap, `supportsQt6=True`. Uji utama di 3.44.4 |
| D4 | UI chat | Widget Qt native: kartu pesan (`QTextBrowser.setMarkdown`), kartu tool-call collapsible ber-status, kode di-highlight pygments |
| D5 | Undo | Task Journal: setiap tool mutasi mendaftarkan UndoRecord (aksi kebalikan), data di-backup sebelum commit, Undo = putar balik LIFO. Tool tanpa inverse = `irreversible`, wajib konfirmasi |
| D6 | Skrip PyQGIS | Static check AST (deny-list) + kode selalu ditampilkan dengan pilihan Approve/Edit/Tolak + eksekusi in-process + stdout/error dikembalikan ke LLM. Dipakai sebagai jalan terakhir |
| D7 | Konteks & tool | ±12–15 core tool selalu aktif + meta-tool Processing (`search_algorithms` → `describe_algorithm` → `run_algorithm`) + toolset domain lewat `load_toolset(nama)`. Pencarian BM25 lokal + kamus sinonim ID/EN |
| D8 | Local Agent CLI | Plugin = ACP client (JSON-RPC stdio) yang men-spawn agen CLI dan menyuntikkan MCP server AIGIS lewat `session/new`; target pertama: `agy acp` (Antigravity CLI via ACP stdio + MCP stdio shim, perintah dapat dikonfigurasi). Tersedia juga mode "MCP-only" untuk CLI yang dijalankan dari terminal |
| D9 | Secrets | API key di QgsAuthManager (terenkripsi master password) + fallback env var `GEMINI_API_KEY`/`OPENAI_API_KEY`/`ANTHROPIC_API_KEY`. Setelan non-rahasia di QgsSettings (`aigis/...`) |
| D10 | MCP server | `QTcpServer` di main thread: HTTP minimal + JSON-RPC (MCP Streamable HTTP, spec ≥ 2025-06-18), bind 127.0.0.1, bearer token acak per sesi QGIS. Ditambah shim stdio `aigis_mcp_stdio.py` (meneruskan stdio ↔ HTTP) untuk CLI yang hanya mendukung stdio |
| D11 | Threading | Loop agen di `QThread` worker; tool dieksekusi di main thread lewat dispatcher (signal + `threading.Event`); algoritma berat lewat `QgsProcessingAlgRunnerTask`/`QgsTask` dengan progress & cancel |
| D12 | Tingkat risiko tool | `read` / `reversible` / `destructive` / `irreversible` / `code`. Default: read & reversible jalan otomatis; destructive minta konfirmasi; irreversible & code selalu minta konfirmasi. Semua bisa diatur di Settings |
| D13 | Persistensi | SQLite di `<profil QGIS>/aigis/aigis.db`: sesi, pesan, journal, trace. Trace JSONL per task untuk debugging/pembelajaran. Log ke tab `AIGIS` di QgsMessageLog |
| D14 | Bahasa | String UI berbahasa Inggris dibungkus `self.tr()` (terjemahan ID menyusul). Agen menjawab dalam bahasa yang dipakai pengguna |
| D15 | Data upload/URL | Drag-drop/attach → salin ke `<folder proyek>/aigis_data/` (atau folder temp bila proyek belum disimpan) → muat layer. URL: COG/GeoTIFF via `/vsicurl/`, selain itu diunduh dulu |
| D16 | Feedback visual | Render kanvas/layout ke PNG lalu dikirim ke model multimodal agar agen bisa mengecek hasil kartografinya sendiri (opsional per provider) |
| D17 | Batas keamanan loop | Maks langkah per task (default 25), anggaran token, tombol Stop/Cancel kapan saja |

> [!NOTE]
> Langganan **Google AI Pro** berlaku untuk login akun Google (Antigravity CLI `agy` / OAuth), bukan kuota Gemini API key. Oleh karena itu, backend uji utama sejak M1 adalah **Antigravity CLI (`agy acp`) via ACP + MCP**. Mode BYOK (Gemini AI Studio free tier, Ollama lokal, maupun API key berbayar) masuk di **M4**.

## 3. Arsitektur
```mermaid
flowchart LR
  UI["Chat Dock (Qt widgets)"] --> Orchestrator["Agent Orchestrator (QThread)"]
  Orchestrator --> Adapters["LLM Adapters: Gemini / OpenAI / Anthropic / OpenAI-compatible"]
  UI --> ACP["ACP Client (stdio)"]
  ACP --> CLI["Local Agent CLI (Claude Code / Codex / Gemini / agy)"]
  CLI --> MCP["MCP Server (QTcpServer + stdio shim)"]
  Orchestrator --> Registry["Tool Registry + Risk Policy"]
  MCP --> Registry
  Registry --> Dispatcher["Main-thread Dispatcher"]
  Dispatcher --> Journal["Task Journal (Undo)"]
  Dispatcher --> Toolsets["Toolsets: project, layers, processing, connectors, db, carto, layout, script, plugins"]
  Toolsets --> QGIS["QGIS API / Processing / Providers"]
```

## 4. Struktur repo (rencana)
```
AIGIS/
  aigis/                     # paket plugin (yang di-deploy)
    __init__.py  plugin.py  metadata.txt  icons/
    ui/          # dock, message cards, step cards, confirm/undo widgets, settings dialog
    agent/       # orchestrator, prompts, context builder, compaction
    llm/         # base.py (format netral), gemini.py, openai.py, anthropic.py, openai_compat.py, sse.py
    tools/       # registry.py, risk.py, dispatcher.py, journal.py, toolsets/<domain>.py
    processing_index/  # bm25.py, synonyms_id_en.json
    connectors/  # overpass.py, stac.py, ows.py, basemaps.json, ckan.py, arcgis_rest.py
    db/          # connections.py, sql_tools.py, backup.py
    carto/       # renderers.py, labeling.py, raster_styles.py, layout_builder.py
    scripting/   # ast_guard.py, executor.py, model_compiler.py
    bridge/      # mcp_server.py, aigis_mcp_stdio.py, acp_client.py
    plugins3p/   # detector.py, adapters/<plugin>.py
    storage/     # sqlite store, auth (QgsAuthManager wrapper)
  tests/         # unit (Python murni) + integration (qgis.testing.start_app)
  scripts/       # deploy (junction ke folder plugins profil), package zip, run_tests
  docs/          # ROADMAP.md, ADR, catatan belajar
```

## 5. Roadmap bertahap
Setiap milestone punya kriteria selesai berupa skenario demo yang harus lolos.

### M0 — Fondasi & tooling
- Skeleton plugin (metadata `supportsQt6=True`, `qgisMinimumVersion=3.40`), dock kosong, ikon toolbar.
- Script deploy (junction ke `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\aigis`), script package zip, rekomendasi pakai Plugin Reloader.
- Harness test: unit test + integration test headless memakai Python bawaan QGIS. Logging ke QgsMessageLog, git repo + .gitignore.
- ✅ Selesai jika: plugin muncul dan reload tanpa error di 3.44.4, test kosong lolos.

### M1 — Chat MVP + jembatan Antigravity CLI (`agy acp` + MCP) + konteks read-only
- Dock chat dengan kartu pesan markdown, kartu langkah tool live (⏳/✔/✖ + durasi + ringkasan argumen/hasil), tombol Stop.
- MCP server (D10) dengan core tool read-only: `get_project_context` (layer, CRS, extent, seleksi, layout yang ada), `get_layer_schema`, `get_layer_features` (sampel/terbatas), `get_canvas_extent`.
- ACP client via `QProcess` (async di main thread, tanpa QThread) yang men-spawn Antigravity CLI (`agy acp`, dapat dikonfigurasi) dan menyuntikkan MCP server AIGIS di `session/new`, merender `session/update`, dan menjembatani `session/request_permission` ke kartu konfirmasi. Shim stdio `aigis_mcp_stdio.py`.
- ✅ Selesai jika: "Layer apa saja di proyek ini dan apa CRS-nya?" dijawab benar lewat `agy acp` yang login dengan akun Google AI Pro (tanpa API key), dengan langkah tool terlihat live.

### M2 — Tool framework, keamanan & Undo
- Metadata risiko di registry, kartu konfirmasi inline (Approve/Tolak + detail dampak).
- Task Journal + tombol 1-click Undo per task (LIFO), backup data sebelum commit.
- Tool mutasi: tambah/hapus/rename layer, visibilitas, zoom, seleksi, tambah/hapus/kalkulasi field, edit atribut.
- Upload file drag-drop/attach + muat dari URL (D15).
- ✅ Selesai jika: "hapus layer X lalu tambah field luas di layer Y" → muncul konfirmasi → dieksekusi lewat Antigravity CLI (`agy acp`) → Undo memulihkan keduanya persis seperti semula.

### M3 — Engine Processing dinamis
- Indeks BM25 atas seluruh algoritma (id, nama, grup, tag, shortHelp) + sinonim ID/EN, di-refresh saat provider berubah.
- `search_algorithms`, `describe_algorithm` (parameter + tipe + default), `run_algorithm` via QgsTask dengan progress di kartu langkah, cancel, output dimuat ke proyek dan tercatat di journal.
- Dukungan native/GDAL/GRASS. SAGA NextGen opsional bila dipasang.
- ✅ Selesai jika: "buat buffer 500 m dari sungai lalu clip dengan batas kecamatan" berjalan otomatis tanpa daftar algoritma dimasukkan ke prompt.

### M4 — BYOK multi-provider & pengaturan
- Orchestrator in-process di QThread (D11) + adapter Gemini AI Studio, OpenAI, Anthropic, OpenAI-compatible (Ollama/LM Studio/OpenRouter, base URL kustom).
- Dialog Settings: provider, model (daftar diambil dari endpoint `/models` bila ada), suhu, maks langkah. API key via QgsAuthManager + env fallback.
- Persistensi sesi di SQLite, riwayat percakapan, tampilan pemakaian token, prompt caching bila didukung provider.
- Dukungan CLI lain (Claude Code / Codex / `agy`) + panel "Koneksi MCP" (mode MCP-only untuk CLI yang dijalankan dari terminal).
- ✅ Selesai jika: skenario M1–M3 lolos di ≥2 provider BYOK + Claude Code, dan provider bisa diganti di tengah sesi tanpa restart.

### M5 — Konektor data terbuka
- OpenStreetMap via Overpass (query builder dari bbox kanvas/area bernama, hasil disimpan ke GPKG).
- STAC (klien httpx murni: search, filter tanggal/awan, muat aset COG via `/vsicurl/`).
- WMS/WFS/WMTS/XYZ + katalog basemap bawaan (`basemaps.json`), ArcGIS REST FeatureServer/MapServer.
- Portal open-data: pencarian CKAN, GeoJSON/GeoTIFF dari URL.
- ✅ Selesai jika: "ambil semua sekolah OSM di extent ini + basemap satelit + citra Sentinel-2 terbaru dengan awan <10%" berhasil.

### M6 — Database, SQL & editing lanjutan
- API koneksi QGIS (`QgsAbstractDatabaseProviderConnection`) untuk PostGIS/GeoPackage/SpatiaLite dari koneksi yang sudah tersimpan: list schema/tabel, `executeSql`.
- SELECT berjalan otomatis. DML/DDL wajib konfirmasi dan didahului backup (salinan tabel) untuk undo.
- SQL atas layer proyek via Virtual Layer, table join (`QgsVectorLayerJoinInfo` / `native:joinattributestable`), field calculator.
- ✅ Selesai jika: join CSV penduduk ke poligon desa, query SQL kepadatan > X di GPKG, lalu Undo membatalkan perubahan tabel.

### M7 — Kartografi & Print Layout
- Simbologi: single, categorized, graduated (metode klasifikasi + color ramp QgsStyle), rule-based. Raster: hillshade, singleband pseudocolor, multiband. Labeling (rule-based, buffer, placement).
- Layout builder: peta, legenda, scale bar, north arrow, judul, sumber data. Ukuran kertas/orientasi, ekspor PDF/PNG via QgsLayoutExporter, pratinjau di chat.
- Feedback visual (D16): agen mengecek hasil render dan merevisi sendiri.
- ✅ Selesai jika: "buat peta tematik kepadatan penduduk A3 landscape lengkap, ekspor PDF" menghasilkan PDF yang rapi, dan Undo menghapus layout + style.

### M8 — Skrip PyQGIS & kompilasi Model
- `ast_guard` (deny-list: subprocess, os.system, shutil.rmtree, os.remove di luar folder kerja, socket, exec/eval bersarang), kartu kode Approve/Edit/Tolak, eksekusi dengan capture stdout/traceback → self-correct.
- Kompilasi langkah Processing dalam satu task menjadi `QgsProcessingModelAlgorithm` → simpan `.model3` (input diparameterisasi) dan daftarkan ke Processing Toolbox. Langkah non-Processing dicatat sebagai peringatan.
- ✅ Selesai jika: workflow M3 diekspor menjadi `.model3` yang bisa dijalankan ulang dari Toolbox dengan input berbeda.

### M9 — Plugin pihak ketiga
- Deteksi: `qgis.utils.available_plugins`/`active_plugins` + metadata. Tool `list_plugins`.
- Kontrol berlapis: (1) lewat Processing provider milik plugin (mis. ORS Tools), (2) adapter khusus (QuickMapServices: tambah layanan basemap; DataPlotly: buat plot; qgis2web: ekspor web map), (3) jalan terakhir: memicu action menu (rapuh, wajib konfirmasi).
- Saran install bila plugin yang dibutuhkan belum ada (tanpa auto-install).
- ✅ Selesai jika: "buat isochrone 15 menit dengan ORS Tools lalu ekspor ke web map qgis2web" berjalan (dengan plugin terpasang).

### M10 — Polish & parity
- Kompaksi konteks percakapan panjang, ringkasan konteks proyek hemat token, perbaikan pemuatan toolset on-demand.
- Terjemahan UI ke Indonesia, tema gelap/terang mengikuti QGIS, shortcut keyboard.
- Suite evaluasi: ±30 skenario prompt (semua milestone) dijalankan ulang tiap rilis, dibandingkan antar provider.
- Dokumentasi pengguna + catatan belajar per modul.
- ✅ Selesai jika: semua skenario evaluasi lolos di minimal 2 provider + 1 CLI agen.

## 6. Risiko & mitigasi
| Risiko | Mitigasi |
|---|---|
| Skrip LLM in-process tidak benar-benar ter-sandbox | D6: AST guard + approval wajib + diprioritaskan terakhir |
| UI freeze karena panggilan QGIS di thread salah | D11: semua tool lewat dispatcher main-thread; algoritma berat lewat QgsTask |
| Undo tidak lengkap untuk data yang sudah di-commit | Backup sebelum commit; tool tanpa inverse ditandai irreversible dan wajib konfirmasi |
| Format API provider berubah | Adapter terisolasi per provider + test kontrak dengan rekaman respons |
| Dukungan ACP/MCP CLI berbeda-beda (mis. `agy` belum di PATH) | Perintah agen dapat dikonfigurasi + mode MCP-only + shim stdio |
| Flag/perintah ACP `agy` berubah / batas kuota AI Pro | Perintah agen dapat dikonfigurasi; fallback BYOK di M4 |
| Breaking change di QGIS 4 / Qt6 | D3 sejak M0, uji berkala di QGIS 4 bila sempat |
| Context window membengkak | D7 (meta-tool + toolset on-demand) + kompaksi (M10) |

## 7. Status
- **M0 (Fondasi & tooling):** selesai & terverifikasi (2 Des 2026) — uji otomatis lolos, plugin aktif di QGIS 3.44.4 (profil APTANA).
- **M1 (Chat MVP + Antigravity CLI ACP/MCP + konteks read-only):** selesai & terverifikasi (2 Des 2026) — terhubung ke `agy acp` (Google AI Pro), live tool steps & pembacaan proyek berjalan di QGIS 3.44.4.
- **M2 (Tool framework, keamanan & Undo):** selesai & terverifikasi (2 Des 2026) — `create_scratch_layer` dan 1-click Undo terverifikasi di QGIS 3.44.4.
- **M3 (Engine Processing dinamis):** selesai & terverifikasi (3 Des 2026) — `native:buffer` 50m dan verifikasi otomatis berjalan di QGIS 3.44.4.
- **M4 (BYOK multi-provider, ToolExecutor, Settings & History):** selesai (3 Des 2026) — 38 unit & integration test lolos; menunggu uji manual di QGIS.
- **M5 (Konektor data terbuka — OSM, STAC, OWS, Basemap, CKAN):** selesai (3 Des 2026) — 46 unit & integration test lolos; menunggu uji manual di QGIS.
- **M6 (Database, SQL, Virtual Layer & Join):** selesai (3 Des 2026) — 51 unit & integration test lolos; menunggu uji manual di QGIS.
- **M7 (Kartografi, Labeling, Print Layout & Visual Preview):** selesai (3 Des 2026) — 54 unit & integration test lolos; menunggu uji manual di QGIS.
- **M8 (Skrip PyQGIS aman & Model Compiler `.model3`):** selesai (3 Des 2026) — 60 unit & integration test lolos; menunggu uji manual di QGIS.
- **M9 (Deteksi & kontrol plugin pihak ketiga):** selesai (3 Des 2026) — 63 unit & integration test lolos; menunggu uji manual di QGIS.
- **M10 (Polish & parity — Toolset on-demand, Kompaksi, i18n, Tema, Eval & Docs):** selesai (3 Des 2026) — 67 unit & integration test lolos, paket `dist/aigis-1.0.0.zip` terverifikasi; siap review manual M4–M10.
