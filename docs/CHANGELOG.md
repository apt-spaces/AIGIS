# Riwayat Perubahan (Changelog) AIGIS

## v1.6.0 (2026-12-28)
- **Sistem Desain Living Topography, Welcome Canvas, dan Ikon Provider:** Menerapkan palet Living Topography Light (`#F0F5FA` / `#FFFFFF` / `#E4EEF7` / `#E2F0FA`) dan Dark (`#08111F` / `#0E1B2E` / `#15263E` / `#0F2A3A`) yang terverifikasi 58/58 WCAG AA di seluruh antarmuka QGIS, membundel font tunggal **Plus Jakarta Sans** dengan angka tabular (`tnum`) termasuk untuk kode inline, serta menyertakan 48 ikon SVG terkurasi dan 8 ikon siluet provider monokrom di Model Selector (`Antigravity`, `Claude`, `Codex`, `Copilot`, `Gemini`, `OpenAI`, `Anthropic`, `Ollama`). Layar Welcome dipusatkan secara vertikal dengan emblem transparan, judul **"What are we mapping today?"**, serta latar kontur topografi lembut berbasis `QPainter` dan `QTimer` (maksimal 30 fps, jeda otomatis saat chat aktif atau jendela disembunyikan) yang dapat diatur di **Settings → General → Welcome Background Animation** (`Subtle`, `Reduced`, `Off`).
- **Dukungan Agent Skills Nyata (`SKILL.md`), Tab Settings → Skills, dan Pembedaan Chip `/` vs `@`:** Menambahkan pemindai portabel (`aigis/storage/skills.py`) untuk `SKILL.md` dari 5 skill GIS bawaan di dalam plugin, folder standar pengguna (`~/.gemini/config/skills/`, `~/.claude/skills/`, `~/.codex/skills/`, `~/.agents/skills/`), folder skill proyek aktif, dan folder kustom di **Settings → Skills**. Popup `/` menampilkan ikon, nama `/skill`, deskripsi 1 baris, dan lencana sumber (`Built-in`, `User`, `Project`). Instruksi `SKILL.md` disuntikkan ke backend BYOK maupun ACP termasuk skill *always-on*. Secara visual, chip `/` bergaya command (`3 px` chamfer, rel kiri solid `2,5 px`, Violet-Indigo) dibedakan jelas dari pil `@` geospasial (`6 px` radius, 5 warna tipe layer).
- **Chip Mention Terkirim & Pemulihan Riwayat SQLite:** Gelembung pesan user yang sudah terkirim dan sesi yang dipulihkan dari **History** (`aigis.db` dengan migrasi kolom `mentions_json` aman) tetap merender chip atomik `/` dan `@` dengan kontras WCAG AA di atas latar bubble Light (`#E2F0FA`) maupun Dark (`#0F2A3A`).
- **Matriks Permission 4x3 Bebas Jargon & `remove_layer` Reversibel:** Memindahkan `remove_layer` (lepas layer dari daftar proyek dengan snapshot `TaskJournal` Undo) ke edit proyek reversibel sehingga berjalan otomatis pada mode `Auto` dan `Turbo`. Skrip `run_pyqgis_script` yang non-destruktif terhadap disk/sistem berjalan otomatis pada mode `Turbo`, sedangkan penghapusan file/data permanen (`delete_field`, `execute_sql_write`, `os.remove`, `subprocess`) selalu meminta konfirmasi (`Allow Delete`), termasuk saat mode `Turbo` aktif. Menghapus jargon internal `"Tier 3"` dari seluruh menu dan kartu izin.
- **Notifikasi Bawaan OS & Reflow Non-Locking (< 280 px):** Mengganti popup toast kustom dengan notifikasi bawaan sistem operasi (Windows Toast / Action Center dan padanan macOS/Linux) serta lencana status inline 4 detik di header panel sebagai fallback jika notifikasi OS tidak tersedia. Melepaskan penguncian lebar minimum dock (`minimumSizeHint` `0`) dengan pemadatan responsif 3 tahap (`>= 300 px`, `280 px`, `< 255 px`) agar panel dapat dipersempit bebas mengikuti panel QGIS lain.
- **Polesan Komposer, Quote, & Lisensi:** Menyediakan menu Attach 2 tahap berkolom ganda, pil Model `Auto · Default` dengan tooltip detail, pemisah 1 px menyatu di sidebar `SettingsDialog` 7 tab (`148 px` / `48 px`, `Ctrl+B`), menu klik kanan `Quote selection` dan tombol `Quote response` di 13 bahasa UI, posisi aman pil `New message`, serta konsistensi lisensi `GPL-3.0`.

## v1.5.1 (2026-12-20)
- **Dark Theme konsisten saat Settings dibuka ulang:** `SettingsDialog` kini menyinkronkan palet dan stylesheet bertarget `QDialog` beserta pembaruan ulang (`unpolish`/`polish`) saat jendela ditampilkan. Label, radio button, combo box, tombol `?`, dan tombol `OK`/`Cancel` tetap mengikuti tema Gelap maupun Terang setiap kali dialog dibuka lagi.
- **Notifikasi pop-up saat AI selesai atau butuh izin:** Menambahkan toast ringan bertema Terang/Gelap yang muncul ketika AI menyelesaikan jawaban, mengalami galat, atau menunggu persetujuan. Notifikasi tidak mengambil fokus dari jendela QGIS, bisa diklik untuk langsung menyorot panel AIGIS, dan dapat dimatikan lewat **Settings → General**.
- **Fallback tangkapan layar ACP lebih luas:** Deteksi galat lampiran gambar di klien ACP kini juga menangkap pesan yang menyebut `media`, `attachment`, atau `pending question`, lalu otomatis mengirim ulang sebagai teks biasa beserta path file gambar sementara agar alur percakapan tidak terputus.
- **Pilihan Effort / Reasoning di menu model:** Submenu **Effort / Reasoning** pada pemilih model sekarang meneruskan pilihan ke backend ACP (`session/set_config_option` maupun varian model) dan BYOK, menyimpannya per backend, serta langsung memperbarui label tombol model di panel chat.
- **Riwayat pemakaian Context Window tersimpan per sesi:** Jumlah token dan status estimasi kini dicatat di `aigis.db` (dengan migrasi skema otomatis untuk basis data lama). Saat pengguna membuka ulang sesi lama dari History, indikator context window memulihkan nilai terakhir atau menghitung ulang dari pesan tersimpan, tidak lagi kembali ke 0%.
- **Integrasi Print Layout Designer di QGIS 3.44+:** Memperbaiki pemasangan ikon toolbar, entri menu, dan `AigisLayoutDock` untuk jendela Print Layout yang dibuka sebelum maupun sesudah plugin dimuat. Panel di dalam designer berbagi backend, riwayat, serta jurnal Undo yang sama dengan panel utama, membawa konteks nama layout dan status Atlas aktif, dan bersih dilepas saat jendela ditutup atau plugin di-unload.
- **Deteksi CLI Windows, pemilih file Browse, dan sanitasi teks galat:** Pencarian CLI di Windows kini memeriksa `PATH` Registry (User dan System) serta direktori instalasi umum dengan ekstensi `.exe`, `.cmd`, dan `.bat`. Tab **Settings → CLI** menampilkan status deteksi langsung beserta tombol **Browse…**, kartu galat CLI tidak ditemukan menyediakan tombol **Open Settings → CLI**, dan tanda markdown mentah (`**...**`) dibersihkan dari teks polos di galat, toast, serta **Copy Debug Info** / **Report a Bug**.

## v1.5.0 (2026-12-13)
- **Perbaikan Kritis Panel, Shortcut, & Direktori Sementara:**
  - Memutus loop sinyal `toggled` / `visibilityChanged` di `aigis/plugin.py` agar panel AIGIS tidak lagi menghilang permanen saat digabungkan ke tab bersama *Browser* atau *Processing Toolbox*.
  - Menghapus pintasan `Ctrl+Alt+G` yang sering bentrok di QGIS sehingga menu *Plugins → AIGIS* tampil bersih.
  - Memindahkan `_aigis_data_dir()` ke direktori temporary sistem (`aigis_tmp`) sehingga folder proyek pengguna tidak lagi terisi folder tambahan.
- **Perbaikan Bahasa (13 Bahasa Penuh) & Total Dark/Light Theme:**
  - Memperbaiki `JsonTranslator.translate()` agar mengembalikan `None` (bukan string kosong) saat kunci tidak ditemukan, sehingga tombol standar Qt (`OK` / `Cancel`) dan radio button tidak pernah tampil kosong.
  - Melengkapi seluruh terjemahan UI untuk 13 bahasa, memperbarui teks `Welcome Card` dan `PermissionCard` saat bahasa diganti, serta menaikkan tinggi dasar kotak input menjadi `34 px` agar placeholder bahasa panjang seperti Prancis dan Melayu tidak terpotong.
  - Menyatukan tema Dark dan Light melalui `dialog_stylesheet()` di `SettingsDialog`, `HistoryDialog`, `ImagePreviewDialog`, popup petunjuk `?`, dan tombol `?` bulat `20×20 px`.
- **Fitur Baru UI & Alur Kerja QGIS:**
  - Mengubah tab **Help** di Settings menjadi 8 topik akordion yang tertutup secara bawaan dan terlokalisasi penuh.
  - Menambahkan autocomplete `@mention` layer di kotak chat dengan penanda layer aktif dan jumlah fitur terseleksi.
  - Menambahkan ikon **Report a Bug** di bar header panel dengan opsi **Open GitHub Issue** dan **Copy Debug Info** yang disanitasi dari API key, token, dan path pribadi.
  - Mengintegrasikan ikon toolbar dan dock AIGIS langsung ke jendela **Print Layout Designer** dengan berbagi satu backend/riwayat yang sama serta menyisipkan konteks nama layout dan Atlas aktif.
  - Menjadikan chip lampiran gambar dan thumbnail gambar di gelembung chat dapat diklik untuk membuka dialog pratinjau ukuran penuh.
- **Profil Multi-User & Memori Pribadi (`memory.md`):**
  - Menambahkan tab **Users** di Settings untuk mengelola profil pengguna (`Add User`, `Switch User`, `Delete User`) dan menyunting `memory.md` di folder pengaturan QGIS (terpisah dari riwayat chat).
  - Menyuntikkan `memory.md` ke system prompt backend ACP dan BYOK serta menambahkan tool `update_user_memory` agar AIGIS mencatat preferensi kerja jangka panjang pengguna secara otomatis.
- **Indikator Context Window & Context Handoff Antar-Service:**
  - Menampilkan indikator pemakaian context window di bagian bawah panel chat (peringatan kuning di atas 70%, merah di atas 90%) lengkap dengan tombol **Compact** dan pembaruan kapasitas otomatis saat berganti model atau service.
  - Meneruskan ringkasan konteks percakapan aktif dari `HistoryStore` ketika pengguna berpindah backend AI di tengah sesi.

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
- **Persiapan GitHub:** Menambahkan `LICENSE` (GPL-3.0), `.gitignore`, `README.md` utama, 12 panduan singkat multibahasa di `docs/guides/`, dan memperbarui metadata ke author `APT.SPACES`.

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
