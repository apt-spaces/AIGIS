# Dokumentasi UI & UX AIGIS (v1.4.0)

Dokumen ini menjelaskan rancangan antarmuka (**UI**) dan pengalaman pengguna (**UX**) pada panel samping **AIGIS** di QGIS (`aigis/ui/`), termasuk struktur tata letak, sistem warna (*design tokens*), katalog komponen, serta alur interaksi pengguna.

---

## 1. Konsep & Prinsip Desain (v1.2)

Pada versi `v1.2.0`, antarmuka AIGIS dirancang ulang dari gaya dialog Qt klasik menjadi **AI Sidebar modern** (terinspirasi dari Cursor / Claude / TerraLab) dengan 5 prinsip utama:

1. **Ringkas & Tidak Padat:** Header dipadatkan menjadi 1 baris (`AIGIS` + status + 5 tombol ikon *ghost*) agar area percakapan jauh lebih lega.
2. **Komposer Menyatu (*Unified Composer*):** Kolom ketik, tombol lampirkan (`📎`), pemilih model, dan tombol kirim (`Send ↑` / `■ Stop`) digabung dalam 1 kartu membulat di bagian bawah.
3. **Umpan Balik Proses yang Jelas:** Pengguna tidak boleh merasa aplikasi "macet" — tersedia bar aktivitas animasi (`◌ Thinking...`) dan *tool step pill* dengan ikon status berwarna.
4. **Anti-Melebar (*Zero Horizontal Overflow*):** Teks perintah panjang atau JSON tidak pernah mendorong tombol keluar dari batas panel dock.
5. **Tema Konsisten & Instan:** Mendukung **Follow QGIS**, **Light**, dan **Dark** yang berubah seketika tanpa memutus sesi chat.

---

## 2. Anatomi Panel (`AigisDock`)

Panel utama (`aigis/ui/dock.py`, lebar minimum `280 px`) tersusun secara vertikal menjadi **4 zona**:

```text
+-------------------------------------------------------+
| [1] HEADER (AigisHeader)                              |
|  AIGIS  ● Ready               [↩] [＋] [◷] [↻] [⚙]   |
+-------------------------------------------------------+
| [2] CHAT FEED (AigisFeedScroll)                       |
|  +-------------------------------------------------+  |
|  | ✦ AIGIS                                         |  |
|  | Your AI geospatial assistant in QGIS            |  |
|  | [ → Inspect loaded layers                     ] |  |
|  | [ → Add Esri satellite basemap                ] |  |
|  | [ → Render map preview                        ] |  |
|  +-------------------------------------------------+  |
|                                                       |
|  [User Bubble]   "Tambahkan basemap esri..."          |
|  [Step Pill]     ✓ add_basemap              142 ms ▸  |
|  [Assistant]     ✦ AIGIS — Basemap berhasil dimuat.   |
+-------------------------------------------------------+
| [3] ACTIVITY BAR (AigisActivityBar, tampil saat aktif)|
|  ◌ Thinking...                                        |
+-------------------------------------------------------+
| [4] COMPOSER (AigisComposer)                          |
|  Ask AIGIS anything about your map… (Enter to send)   |
|  ---------------------------------------------------  |
|  [📎] [ Gemini 4 Neon (High) ▾ ]           [ Send ↑ ] |
+-------------------------------------------------------+
```

### Pemetaan File Komponen UI
| File | Tanggung Jawab |
| :--- | :--- |
| [dock.py](../aigis/ui/dock.py) | Panel dock utama, header, feed scroll, welcome hero, activity bar, dan composer. |
| [theme.py](../aigis/ui/theme.py) | Deteksi tema (`is_dark()`), palet warna Light/Dark (`card_colors()`), dan QSS global (`dock_stylesheet()`). |
| [message_card.py](../aigis/ui/message_card.py) | Bubble pesan `user`, kartu jawaban `assistant` (Markdown + CSS), dan info `system`. |
| [step_card.py](../aigis/ui/step_card.py) | Grup langkah *collapsible* (`TurnStepsGroup`) dan baris langkah tool (`StepCard`) yang menampilkan status eksekusi, durasi, serta detail JSON. |
| [permission_card.py](../aigis/ui/permission_card.py) | Kartu persetujuan aksi berisiko tinggi dengan tombol **Approve** & **Reject**. |
| [image_card.py](../aigis/ui/image_card.py) | Kartu pratinjau gambar PNG (`QPixmap`, lebar `320 px`) + tombol **Open**. |
| [settings_dialog.py](../aigis/ui/settings_dialog.py) | Dialog pengaturan 4 tab (*General*, *CLI*, *API-Key*, *Help*) lengkap dengan tombol bantuan `?` di setiap opsi. |
| [history_dialog.py](../aigis/ui/history_dialog.py) | Dialog riwayat sesi chat (SQLite) dengan daftar sesi dan pratinjau isi. |

---

## 3. Sistem Warna & Tema (*Design Tokens*)

AIGIS membaca preferensi tema dari `aigis/ui_theme` (`auto`, `light`, `dark`). Pada mode **Follow QGIS (`auto`)**, fungsi `is_dark()` membaca palet aplikasi utama (`QApplication.palette()`) sehingga tidak terpengaruh oleh stylesheet internal panel saat beralih dari Dark ke Light.

### Palet Warna Utama (`card_colors()` di `theme.py`)

| Token | Light Mode | Dark Mode | Fungsi |
| :--- | :--- | :--- | :--- |
| `ui.surface` | `#F8FAFC` | `#14171C` | Latar belakang utama area feed chat |
| `ui.panel` | `#FFFFFF` | `#1C2027` | Latar header, welcome card, activity bar |
| `ui.border` | `#E2E8F0` | `#2B313C` | Garis tepi halus antar komponen |
| `ui.text` | `#0F172A` | `#E2E8F0` | Teks utama |
| `ui.muted` | `#64748B` | `#8B95A5` | Teks sekunder, status, durasi |
| `ui.accent` | `#2563EB` | `#3B82F6` | Tombol utama (`Send ↑`, `Approve`), highlight fokus |
| `ui.danger` | `#DC2626` | `#EF4444` | Tombol `■ Stop` & status error |
| `user.bg` / `border` | `#E8F1FD` / `#C7DDFB` | `#1D3658` / `#2F5485` | Bubble pesan pengguna |
| `assistant.bg` | `#FFFFFF` | `#1E222A` | Kartu jawaban AIGIS |
| `step.ok` / `err` / `run` | `#10B981` / `#EF4444` / `#D97706` | `#34D399` / `#F87171` / `#FBBF24` | Ikon status tool (`✓`, `✕`, `◌`) |
| `perm.bg` / `border` | `#FFFBEB` / `#F59E0B` | `#2B2214` / `#8F6522` | Kartu konfirmasi aksi destruktif |

---

## 4. Katalog Komponen & State UX

### A. Welcome Hero (`AigisWelcomeCard`)
- Muncul saat chat kosong atau setelah klik **New Chat (`＋`)**.
- Berisi judul `✦ AIGIS`, subjudul singkat, dan **3 tombol chip cepat** (*Inspect loaded layers*, *Add Esri satellite basemap*, *Render map preview*).
- Otomatis hilang setelah pengguna mengirim pesan pertama atau melampirkan file.

### B. Kartu Pesan (`MessageCard`)
- **User:** Bubble membulat (`radius: 12px`), label header disembunyikan agar tampilan terasa seperti chat modern.
- **Assistant:** Kartu lapang (`radius: 10px`) dengan header `✦ AIGIS`, mendukung Markdown, tabel, blok kode (`Consolas`), dan tautan klik-langsung.
- **System:** Pil info ringkas (`radius: 8px`) untuk notifikasi non-kritis (mis. file dimuat, undo selesai, error).

### C. Pil Langkah Tool (`StepCard`)
- **State `running`:** Menampilkan `◌` (amber).
- **State `ok`:** Menampilkan `✓` (hijau) + durasi (`ms`).
- **State `err`:** Menampilkan `✕` (merah) + detail error.
- Judul dipotong otomatis maksimal `110` karakter (`…`) dengan teks penuh tersedia di *tooltip*; detail argumen/hasil dapat dibuka-tutup lewat tombol `▸` / `▾`.

### D. Kartu Konfirmasi (`PermissionCard`)
- Muncul sebelum aksi destruktif, skrip PyQGIS, atau aksi plugin pihak ketiga.
- Menampilkan judul izin, pratinjau kode/argumen (`QPlainTextEdit` *word-wrapped*), serta tombol **Reject** (sekunder) dan **Approve** (aksen biru).
- Setelah diklik, kedua tombol langsung terkunci dan label berubah menjadi `— Approved` atau `— Rejected`.

### E. Kartu Pratinjau Gambar (`ImagePreviewCard`)
- Menampilkan thumbnail PNG hasil `render_map_preview` / `render_layout_preview` (diskalakan halus ke lebar `320 px`), nama file, dan tombol **Open** untuk membuka file di penampil gambar bawaan OS.

### F. Bar Aktivitas & Pemilih Model
- **Activity Bar:** Muncul otomatis saat status `connecting` atau `busy` dengan animasi titik setiap `350 ms` (`◌ Thinking.`, `..`, `...`).
- **Model Dropdown (`AigisModelCombo`):** Otomatis terisi dari ACP (`availableModels`) atau BYOK, mempertahankan daftar model saat **New Chat**, dan mencocokkan awalan ID model agar tidak ada duplikat entri mentah.

---

## 5. Alur Interaksi Pengguna (UX Flow)

```mermaid
flowchart TD
    A["Pengguna buka panel AIGIS"] --> B["Tampil Welcome Hero + 3 Quick Chips"]
    B --> C["Ketik perintah / klik chip / drag-drop file"]
    C --> D["Welcome Hero hilang, Bubble User muncul"]
    D --> E["Activity Bar aktif (◌ Thinking...) & Tombol Send -> Stop"]
    E --> F{"Tool berisiko?"}
    F -- "Tidak (Read / Reversible)" --> G["StepCard jalan otomatis + Catat Undo"]
    F -- "Ya (Destructive / Script)" --> H["Tampil PermissionCard (Approve / Reject)"]
    H -- "Approve" --> G
    H -- "Reject" --> I["StepCard ✕ Ditolak"]
    G --> J{"Ada preview_path?"}
    J -- "Ya" --> K["Tampil ImagePreviewCard + Tombol Open"]
    J -- "Tidak" --> L["Streaming Jawaban Assistant (✦ AIGIS)"]
    K --> L
    L --> M["Activity Bar hilang, Tombol ↩ Undo aktif"]
```

### Alur Pengaturan Non-Destruktif
Mengubah **Theme** (`Follow QGIS` / `Light` / `Dark`) atau **UI Language** (`en` / `id` / `auto`) di **⚙ Settings** langsung memanggil `apply_theme()` dan `_sync_translator()` **tanpa memutus koneksi agen** (`backend`) yang sedang aktif.

---

## 6. Standar Responsivitas, Shortcut & Qt5/Qt6

- **Anti-Overflow:** Semua kartu (`MessageCard`, `StepCard`, `PermissionCard`, `ImagePreviewCard`) memakai `QSizePolicy.Policy.Ignored` secara horizontal dan `setMinimumWidth(0)` agar panel dapat dipersempit hingga `280 px` tanpa scrollbar horizontal.
- **Shortcut Keyboard:**
  - `Ctrl+Alt+G`: Buka/tutup panel AIGIS dari jendela utama QGIS.
  - `Enter` / `Ctrl+Enter`: Kirim pesan.
  - `Shift+Enter`: Tambah baris baru di kolom ketik.
  - `Esc`: Hentikan proses AI yang sedang berjalan (*Stop*).
- **Kompatibilitas Qt5 & Qt6:** Seluruh widget hanya mengimpor dari `qgis.PyQt.*`, menggunakan *scoped enums* (mis. `Qt.AlignmentFlag.AlignCenter`, `QSizePolicy.Policy.Ignored`), dan tidak pernah memakai `.exec_()`.

---

## 7. Galeri Screenshot UI/UX (v1.4.0)

Semua tangkapan layar di bawah ini dirender langsung dari widget Qt AIGIS v1.4.0 melalui `scripts/capture_ui_screenshots.py` dan tersimpan di [screenshots](screenshots/):

| Tampilan Awal & Composer (Light) | Tampilan Awal & Composer (Dark) |
| :---: | :---: |
| ![Welcome Light](screenshots/01_welcome_light.png) | ![Welcome Dark](screenshots/02_welcome_dark.png) |

| Alur Chat, Blockquote, `TurnStepsGroup`, & Staging (Light) | Alur Chat, Blockquote, `TurnStepsGroup`, & Staging (Dark) |
| :---: | :---: |
| ![Chat Flow Light](screenshots/03_chat_flow_light.png) | ![Chat Flow Dark](screenshots/04_chat_flow_dark.png) |

| Langkah Tool Terbuka, Pesan Cancel, Error `!`, & Multi-Baris | Riwayat Percakapan (`HistoryDialog`) |
| :---: | :---: |
| ![Expanded Steps & Error](screenshots/11_steps_expanded_error_cancel.png) | ![History Dialog](screenshots/06_history_dialog.png) |

| Pengaturan — Tab `General` | Pengaturan — Tab `CLI` & Pop-up `?` |
| :---: | :---: |
| ![Settings General](screenshots/08_settings_general_cli.png) | ![Settings CLI Hint](screenshots/09_settings_cli_hint.png) |

| Pengaturan — Tab `API-Key` | Pengaturan — Tab `Help` (EN) & `Bantuan` (ID) |
| :---: | :---: |
| ![Settings API-Key](screenshots/05_settings_dialog.png) | ![Settings Help EN](screenshots/07_settings_help.png) |

| Pengaturan — Terjemahan Langsung Bahasa Indonesia |
| :---: |
| ![Settings Help ID](screenshots/10_settings_help_id.png) |

