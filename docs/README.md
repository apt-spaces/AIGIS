# Dokumentasi AIGIS (v1.6.0)

Selamat datang di dokumentasi resmi **AIGIS** dari **APT.Spaces**, plugin asisten AI untuk **QGIS 3.40–3.44+** (siap Qt5 & Qt6), gratis tanpa langganan dan mendukung mode online maupun offline.

---

## Mulai Cepat (30 Detik)

1. **Pasang ke QGIS:**
   - Dari folder proyek: jalankan `powershell -ExecutionPolicy Bypass -File scripts\deploy.ps1`, atau
   - Lewat menu QGIS: *Plugins → Manage and Install Plugins → Install from ZIP* → pilih `dist\aigis-1.6.0.zip`.
2. **Buka Panel AIGIS:**
   - Klik ikon **AIGIS** di toolbar utama QGIS, menu *Plugins → AIGIS*, atau toolbar di jendela **Print Layout Designer**.
3. **Mulai Bekerja:**
   - Klik salah satu contoh di kartu sambutan, ketik `@` untuk menyisipkan layer sebagai mention atomik, atau tulis perintah langsung di kotak chat.

---

## Daftar Isi Dokumentasi

| Dokumen | Isi Utama |
| :--- | :--- |
| [USER_GUIDE.md](USER_GUIDE.md) | Panduan pemakaian panel, komposer satu baris, Attach 2 tahap, `@mention` atomik, cincin Context Window, Settings 6 tab collapsible, pratinjau gambar, Print Layout dock, `Users/memory.md`, dan mode izin. |
| [UI_UX_DESIGN.md](UI_UX_DESIGN.md) | Dokumentasi desain antarmuka v1.6.0, palet WCAG AA Light/Dark, 46 ikon SVG, komponen, alur interaksi, dan galeri 27 screenshot. |
| [TOOLS_REFERENCE.md](TOOLS_REFERENCE.md) | Daftar tool AIGIS (layer, Processing, basemap, OSM, SQL, layout PDF, memori pengguna, PyQGIS) beserta contoh perintah. |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Solusi kendala umum, panduan Ollama offline, pemakaian tombol Bug Report, dan cara menjalankan tes. |
| [CHANGELOG.md](CHANGELOG.md) | Catatan perubahan lengkap dari `v1.1.0` hingga `v1.6.0`. |
| [ROADMAP.md](ROADMAP.md) | Peta jalan pengembangan & arsitektur Milestone M0–M10. |

---

## Catatan Pembelajaran Teknis (`learning/`)

Untuk mempelajari arsitektur internal plugin ini langkah demi langkah:

1. [01_arsitektur.md](learning/01_arsitektur.md): Struktur plugin QGIS & alur komponen
2. [02_acp_mcp.md](learning/02_acp_mcp.md): Cara kerja jembatan ACP & MCP server lokal
3. [03_executor_journal.md](learning/03_executor_journal.md): Gerbang konfirmasi & sistem Undo berbasis jurnal
4. [04_llm_adapters.md](learning/04_llm_adapters.md): Adapter Gemini, OpenAI, Anthropic, dan Ollama
5. [05_bm25_processing.md](learning/05_bm25_processing.md): Pencarian dinamis ratusan algoritma Processing QGIS
6. [06_connectors_db.md](learning/06_connectors_db.md): Konektor OSM, STAC, Basemap, dan SQL GeoPackage/PostGIS
7. [07_cartography.md](learning/07_cartography.md): Simbologi otomatis, labeling, dan Print Layout PDF/PNG
8. [08_scripting_model.md](learning/08_scripting_model.md): Eksekutor skrip PyQGIS dengan pengaman AST & ekspor `.model3`
