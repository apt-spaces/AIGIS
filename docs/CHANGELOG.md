# Riwayat Perubahan (Changelog) AIGIS

## v1.4.1 (2026-12-06)
- Memperbaiki kompatibilitas Qt6 di `raster_styles.py` dan menghapus flag `supportsQt6` yang usang di `metadata.txt`.
- Mengganti parser XML OWS ke `QDomDocument` bawaan Qt serta memperketat validasi skema URL HTTP/HTTPS dan nama tabel cadangan SQL.
- Menambahkan pencatatan log debug pada blok penanganan error di seluruh modul dan menyertakan konfigurasi `.bandit` untuk lolos pemindaian keamanan QGIS Plugins Repository.

## v1.4.0 (2026-12-06)
- **Preset CLI Bersih, GitHub Copilot, & Deteksi PATH Portabel:**
  - Menyederhanakan preset `ACP_PRESETS` menjadi `Antigravity`, `Claude Code`, `Codex`, `GitHub Copilot`, dan `Custom`, memperbarui paket npm ke `@agentclientprotocol/claude-agent-acp` dan `@agentclientprotocol/codex-acp`, serta menyertakan migrasi otomatis dari pengaturan lama.
  - Membangun `PATH` portabel di Windows (`winreg` + folder standar Node.js/npm/Antigravity/Copilot) dan macOS/Linux untuk `QProcess` sehingga CLI berjalan otomatis tanpa mengisi kolom `Command` manual.
  - Menampilkan kutipan `stderr` serta petunjuk perbaikan langsung di kartu error berikon `!` merah saat proses CLI berhenti dengan kode error.
- **Sinkronisasi Model BYOK & Penyimpanan API Key Anti-Lupa:**
  - Daftar model dari **Refresh models** maupun `adapter.list_models()` kini tersimpan per-backend dan langsung mengaktifkan pemilih model di panel chat utama.
  - API key yang diketik di Settings otomatis tersimpan saat menekan **OK** (memakai `QgsAuthManager` bila master password aktif, atau DPAPI Windows terenkripsi per-pengguna bila master password belum diatur).
- **Redesign Settings 4 Tab (`General`, `CLI`, `API-Key`, `Help`) & Bantuan `?`:**
  - Menghapus tab UI `MCP / Terminal` (server MCP internal tetap berjalan di balik layar untuk CLI lokal), merapikan tata letak tab `API-Key`, menambahkan tombol `?` pada setiap opsi, serta menyediakan tab `Help` dan terjemahan langsung saat mengganti bahasa.
- **Upgrade Composer & Kontrol Permission Cepat:**
  - Mendukung paste gambar dari clipboard (`Ctrl+V`), staging chip lampiran gambar/file geospasial sebelum dikirim, thumbnail gambar di bubble user, blok kutipan beraksen garis kiri, pemisahan pesan pembatalan sistem, serta pengelompokan langkah tool yang bisa dibuka-tutup (`TurnStepsGroup`) bebas baris duplikat `"Tool"`.
  - Memindahkan pengaturan izin ke tombol pill cepat (`Request Review`, `Default`, `Auto`, `Turbo`) di bar bawah chat, dan memperbaiki hitung ulang tinggi kotak ketik multi-baris beserta placeholder ringkas.

## v1.3.3 (2026-12-03)
- **Integrasi Logo Resmi & Paket Ikon VectorCraft 100% Orisinal:**
  - Mengintegrasikan logo resmi AIGIS ([aigis.svg](aigis/icons/aigis.svg) dan `aigis-16..128.png`) ke ikon toolbar QGIS, header panel, layar sambutan, kartu jawaban AI, serta `README.md`.
  - Mendesain dan mengekspor 21 ikon UI seragam dari `ADD-INS_ASSETS.vectorcraft` ke `aigis/icons/ui/*.svg` (`send`, `stop`, `attach`, `plus`, `history`, `refresh`, `settings`, `undo`, `copy`, `check`, `edit`, `retry`, `arrow_down`, `chevron_right`, `chevron_down`, `close`, `quote`, `trash`, `step_ok`, `step_err`, `step_run`).
- **Persiapan Repositori GitHub:**
  - Membersihkan path lokal personal dari seluruh dokumentasi publik, menghapus file sisa uji coba di root, dan merapikan `.gitignore` (`GEMINI.md`, `MEMORY.md`, `AIGIS-LOGO/`, `docs/REVIEW_CHECKLIST.md`, dll.).

## v1.3.2 (2026-12-03)
- **Overhaul UI/UX Pro & Bundel Tutorial Rilis:**
  - **Engine Ikon SVG HiDPI (`aigis/ui/icons.py`):** Mengganti seluruh simbol teks/emoji (`📎`, `↩`, `＋`, `◷`, `↻`, `⚙`, `Send ↑`, `■ Stop`, dan aksi pesan) dengan ikon SVG Lucide-style 2x HiDPI yang tajam di tema terang maupun gelap.
  - **Composer & Welcome Card Modern:** Memperbaiki *Welcome Card* agar chip tombol cepat tampil dengan bingkai kartu rapi, menambah banner kutipan (*Quote Banner*) yang bisa ditutup dengan tombol `×`, menjaga pemilih model ringkas di kiri, serta mengganti tombol kirim/henti menjadi tombol bulat `32×32` dengan highlight fokus biru.
  - **Timeline Tool Steps & Floating `New message`:** Mengubah `StepCard` menjadi baris timeline ramping berindentasi tanpa kotak penuh, menyederhanakan bar aktivitas menjadi pil kecil dengan penghitung waktu (`✦ Thinking · 1.2s`), dan memindahkan `↓ Latest` / `New message` menjadi overlay mengambang di atas daftar chat.
  - **History Dialog Desain Ulang:** Kartu sesi terpisah jarak `5px`, kotak pencarian, jumlah sesi, tombol **Select All**, multi-select (`Ctrl+Click` / `Shift+Click`), serta panel preview memakai widget kartu pesan asli.
  - **Bundel Dokumentasi di ZIP Rilis:** `scripts/package.ps1` kini menyertakan `README.md`, `LICENSE`, `docs/USER_GUIDE.md`, `docs/TROUBLESHOOTING.md`, dan 12 panduan bahasa di `docs/guides/` di dalam `dist/aigis-1.3.2.zip`.

## v1.3.1 (2026-12-03)
- **Perbaikan UI/UX Hasil Review v1.3.0:**
  - **Bar Aktivitas & Tombol Stop Tunggal:** Menghapus tombol *Cancel* ganda di bar aktivitas dan mengubah bar status menjadi teks ramping tanpa bingkai kotak, sehingga berbeda jelas dari kotak ketik (*composer*).
  - **Tombol Mengambang `↓ Latest` & Indikator Pesan Baru:** Memperbaiki deteksi *scroll* menggunakan `rangeChanged` agar tombol langsung muncul saat di atas dan berubah menjadi `● ↓ New message` ketika ada respons baru masuk.
  - **Aksi Pesan Berbasis Ikon:** Mengganti teks `Copy`, `Edit`, `Retry`, dan `Undo` menjadi ikon SVG minimalis yang hemat ruang dan konsisten di semua bahasa.
  - **Quote / Reply via Klik Kanan:** Memindahkan fitur *Quote / Reply* ke menu klik kanan ketika user memblok teks pada respons, disertai perbaikan tema menu klik kanan (*light/dark*) agar teks selalu kontras dan terbaca.
  - **Cache Model Per-CLI:** Memisahkan cache daftar model berdasarkan backend dan preset/perintah CLI agar berganti CLI (mis. Antigravity ke Claude Code) tidak menampilkan daftar model lama.
  - **History Dialog Lebih Rapi & Multi-Delete:** Menambahkan pemisah antar-sesi dengan ringkasan 2 baris, merender *markdown* di panel preview, serta mendukung pilih banyak sesi (`Ctrl+Click` / `Shift+Click`) untuk dihapus sekaligus.
  - **Gaya Respons Opsional:** Menambahkan opsi **Response Style** (*Normal* / *Concise (Caveman)*) di **Settings → General**.

## v1.3.0 (2026-12-03)
- **Penyempurnaan UI/UX Final:**
  - Kotak ketik (*chat bar*) kini ringkas 1 baris saat kosong dan otomatis membesar sesuai jumlah baris teks.
  - Pemilih model baru dengan submenu **Model → Effort** (*Low / Medium / High / Extra High*), langsung aktif saat QGIS dibuka berkat cache model + *auto-connect*.
  - Kartu proses (*StepCard*) dan kartu izin (*PermissionCard*) dibuat mini; kartu izin otomatis menyusut menjadi 1 baris setelah disetujui/ditolak sehingga hanya chat utama yang menonjol.
  - Tombol **Cancel** langsung di dalam bar aktivitas (`◌ Thinking...`), tombol mengambang **`↓ Latest`** saat scroll ke atas, serta *tooltip* jelas di semua ikon.
  - Aksi pesan (`Copy`, `Edit`, `Retry`, `Undo`, `Quote`), `HistoryDialog` interaktif (kartu terpisah + **Open Chat**), dan sapaan sambutan acak yang minimalis.
- **13 Bahasa & Pengaturan Ramah Pemula:** Menambahkan dukungan bahasa Spanyol, Portugis (Brasil), Prancis, Jerman, Italia, Mandarin Sederhana, Jepang, Korea, Thailand, Melayu, dan Vietnam (total 13 bahasa termasuk Inggris & Indonesia), serta menyederhanakan istilah teknis di Settings.
- **Persiapan GitHub:** Menambahkan `LICENSE` (MIT), `.gitignore`, `README.md` utama, 12 panduan singkat multibahasa di `docs/guides/`, dan memperbarui metadata ke author `APT.SPACES`.

## v1.2.0 (2026-12-03)
- **Redesign UI/UX Modern:**
  - Header 1 baris bersih (`AIGIS` + status + tombol ikon `↩`, `＋`, `◷`, `↻`, `⚙`).
  - Kartu sambutan modern dengan 3 tombol contoh cepat yang bisa langsung diklik.
  - Kotak ketik (*composer*) menyatu berbentuk kartu membulat bersama tombol `📎`, dropdown model, dan `Send ↑` / `■ Stop`.
  - Bar aktivitas animasi (`◌ Connecting…` / `◌ Thinking…`) di atas composer saat agen bekerja.
  - Bubble pesan user lebih bersih, *tool step pill* lebih ramping dengan indikator warna, dan scrollbar tipis.
- **Perbaikan Tema & Sesi:**
  - Memperbaiki `is_dark()` agar membaca palet aplikasi QGIS (`QApplication.palette()`), sehingga beralih dari **Dark** kembali ke **Follow QGIS** tidak lagi menyisakan bubble gelap.
  - Mengganti **Theme** atau **UI Language** di Settings kini langsung diterapkan tanpa memutus sesi chat yang sedang berjalan.
  - Mengklik **New Chat (`＋`)** tetap mempertahankan daftar model di dropdown dan menghilangkan duplikat ID model mentah.

## v1.1.0 (2026-12-03)
- **Pemilih Model Langsung & Tema Manual:** Menambah dropdown model di panel chat serta pilihan tema **Follow QGIS / Light / Dark** di Settings.
- **Bahasa Default English (`en`):** Mengubah bahasa tampilan bawaan ke English (Bahasa Indonesia tetap tersedia di Settings).
- **Perbaikan Preview Gambar:** Mengganti tag HTML `<img>` pada `QTextBrowser` dengan kartu `ImagePreviewCard` (`QPixmap` + tombol **Open**).
- **Perbaikan Teks Meluber:** Menerapkan *word wrap* dan kebijakan ukuran horizontal `Ignored` pada kartu langkah, kartu izin, dan kartu pesan.
- **Perbaikan M5 & M7:**
  - Memperbaiki URI XYZ `add_basemap` menggunakan `QgsDataSourceUri` agar tile basemap tampil di kanvas.
  - Menambah dukungan node-ref `out skel qt;` di `overpass_json_to_geojson`.
  - Menggeser posisi *scale bar* Print Layout ke dalam bingkai peta dengan latar putih bersih.
- **Data Contoh M6:** Menambahkan `scripts/create_sample_data.py` untuk membuat `sample_data/desa_sample.gpkg` dan `sample_data/penduduk_sample.csv`.

## v1.0.0 (2026-12-02)
- Rilis awal lengkap Milestone M0–M10: jembatan ACP/MCP (`agy acp`), BYOK multi-provider (Gemini, OpenAI, Anthropic, Ollama), gerbang konfirmasi sisi QGIS + 1-Click Undo, indeks Processing BM25, konektor OSM/STAC/Basemap/OWS/CKAN, SQL GeoPackage/PostGIS + Table Join + Virtual Layer, kartografi & Print Layout PDF/PNG, PyQGIS AST guard + `.model3` compiler, deteksi plugin pihak ketiga, terjemahan EN/ID, dan paket `dist/aigis-1.0.0.zip`.
