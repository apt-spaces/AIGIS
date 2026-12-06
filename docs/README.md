# Dokumentasi AIGIS (v1.4.0)

Selamat datang di folder dokumentasi **AIGIS** — plugin asisten AI untuk **QGIS 3.40–3.44+** (siap Qt6 / QGIS 4) yang dibuat untuk pemakaian pribadi dan pembelajaran, tanpa sistem langganan atau pembayaran.

---

## Mulai Cepat (30 Detik)

1. **Pasang / Perbarui ke QGIS:**
   - Dari folder proyek: jalankan `powershell -ExecutionPolicy Bypass -File scripts\deploy.ps1` (otomatis menautkan folder `aigis/` ke profil QGIS aktif Anda), **atau**
   - Lewat menu QGIS: *Plugins → Manage and Install Plugins → Install from ZIP* → pilih `dist\aigis-1.4.0.zip`.
2. **Buka Panel AIGIS:**
   - Klik ikon **AIGIS** di toolbar QGIS (atau menu *Plugins → AIGIS*).
3. **Mulai Bertanya:**
   - Klik salah satu tombol contoh cepat di kartu sambutan, atau ketik perintah langsung di kotak chat (mis. *"Tambahkan basemap esri_world_imagery"*).

---

## Daftar Isi Dokumentasi

| Dokumen | Isi Utama |
| :--- | :--- |
| [USER_GUIDE.md](USER_GUIDE.md) | Panduan lengkap pemakaian UI, tombol header, ganti model, tema, mode izin, dan pilihan online/offline. |
| [UI_UX_DESIGN.md](UI_UX_DESIGN.md) | Dokumentasi desain UI & UX: anatomi panel, *design tokens* Light/Dark, katalog komponen, dan alur interaksi. |
| [TOOLS_REFERENCE.md](TOOLS_REFERENCE.md) | Daftar seluruh kemampuan AIGIS (layer, Processing, basemap, OSM, SQL, layout PDF, PyQGIS) beserta contoh kalimat perintah. |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Solusi masalah umum, cara pakai AI offline (Ollama), info kuota, serta cara menjalankan tes & eval. |
| [CHANGELOG.md](CHANGELOG.md) | Catatan perubahan dari versi `v1.0.0` hingga `v1.4.0`. |
| [REVIEW_CHECKLIST.md](REVIEW_CHECKLIST.md) | Daftar cek uji manual di dalam QGIS untuk memverifikasi tiap fitur. |
| [ROADMAP.md](ROADMAP.md) | Peta jalan pengembangan & arsitektur Milestone M0–M10. |

---

## Catatan Pembelajaran Teknis (`learning/`)

Untuk mempelajari cara kerja internal plugin ini langkah demi langkah:

1. [01_arsitektur.md](learning/01_arsitektur.md) — Struktur plugin QGIS & alur komponen
2. [02_acp_mcp.md](learning/02_acp_mcp.md) — Cara kerja jembatan ACP & MCP server lokal
3. [03_executor_journal.md](learning/03_executor_journal.md) — Gerbang konfirmasi & sistem 1-Click Undo
4. [04_llm_adapters.md](learning/04_llm_adapters.md) — Adapter Gemini, OpenAI, Anthropic, dan Ollama
5. [05_bm25_processing.md](learning/05_bm25_processing.md) — Pencarian dinamis ratusan algoritma Processing QGIS
6. [06_connectors_db.md](learning/06_connectors_db.md) — Konektor OSM, STAC, Basemap, dan SQL GeoPackage/PostGIS
7. [07_cartography.md](learning/07_cartography.md) — Simbologi otomatis, labeling, dan Print Layout PDF/PNG
8. [08_scripting_model.md](learning/08_scripting_model.md) — Eksekutor skrip PyQGIS aman & ekspor `.model3`
