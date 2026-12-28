# Dokumentasi UI & UX AIGIS (v1.6.0)

Dokumen ini menjelaskan rancangan antarmuka (**UI**) dan pengalaman pengguna (**UX**) pada panel samping **AIGIS** di QGIS (`aigis/ui/`) untuk rilis final **1.6.0** (*Living Topography*), termasuk struktur tata letak, sistem warna WCAG AA (58/58 pasangan terverifikasi), tipografi tunggal offline, paket 48 ikon SVG terkurasi dan 8 ikon siluet provider, katalog komponen, dan galeri tangkapan layar.

---

## 1. Prinsip Desain (v1.6.0 Living Topography)

1. **Living Topography & Tipografi Tunggal:** Menggunakan palet Light (`#F0F5FA` / `#FFFFFF` / `#E4EEF7` / `#E2F0FA`) dan Dark (`#08111F` / `#0E1B2E` / `#15263E` / `#0F2A3A`), 48 ikon SVG terkurasi plus 8 siluet provider (basis `#12192c`, viewBox `24×24`, stroke `1,75 px`) di `aigis/icons/ui/`, dan font offline tunggal **Plus Jakarta Sans** (bobot 200 sampai 800, angka tabular `tnum`) di `aigis/fonts/` tanpa CDN dan tanpa mencampur font monospace.
2. **Komposer Satu Baris & Welcome Canvas:** Layar Welcome dipusatkan secara vertikal dengan emblem transparan, judul **"What are we mapping today?"**, dan kontur animasi lembut berbasis `QPainter` + `QTimer` (hanya di Welcome, dapat diatur `Subtle`/`Reduced`/`Off` di Settings). Seluruh kontrol aksi komposer menyatu dalam satu baris.
3. **Kontrol Aman Berdasarkan Risiko:** Matriks izin 4x3 membedakan aksi baca, edit proyek reversibel (termasuk `remove_layer` yang dapat di-Undo), eksekusi kode PyQGIS, dan perubahan disk permanen (`delete_field`, `execute_sql_write`, `os.remove`, `subprocess`) yang selalu meminta persetujuan manual bahkan pada mode `Turbo`.
4. **Reflow Bebas Non-Locking (< 280 px):** Panel dock tidak mengunci lebar minimum (`minimumSizeHint` `0`), tetap merapat rapi pada `280 px`, dan beralih ke mode ultra-ringkas di bawah `255 px` agar tidak menahan lebar panel QGIS lain.
5. **Kontras WCAG AA & Tema Instan:** Mendukung **Follow QGIS**, **Light**, dan **Dark** yang berubah seketika tanpa memutus sesi chat, dengan kontras teks minimal 4,5:1 dan batas komponen UI minimal 3,0:1.

---

## 2. Anatomi Panel (`AigisDock`)

Panel utama (`aigis/ui/dock.py`, lebar minimum `280 px`) tersusun secara vertikal menjadi **4 zona**:

```text
+---------------------------------------------------------------+
| [1] HEADER (AigisHeader)                                      |
|  AIGIS  ● Ready            [Undo] [New] [Hist] [Re] [Bug] [⚙] |
+---------------------------------------------------------------+
| [2] CHAT FEED (AigisFeedScroll)                               |
|  Welcome Hero (3 chip cepat) / User Bubble / TurnStepsGroup   |
|  Assistant Card / PermissionCard (Tier 1/2/3) / ImagePreview  |
+---------------------------------------------------------------+
| [3] ACTIVITY BAR (tampil saat backend bekerja)                |
|  ◌ Thinking…                                                  |
+---------------------------------------------------------------+
| [4] COMPOSER (satu baris aksi, reflow hingga 280 px)          |
|  Ask AIGIS anything about your map… (@mention atomik 6 tipe)  |
|  -----------------------------------------------------------  |
|  [Attach] [Neon Medium ▾] [Default ▾]          [○] [Send]     |
+---------------------------------------------------------------+
```

### Pemetaan File Komponen UI
| File | Tanggung Jawab |
| :--- | :--- |
| [dock.py](../aigis/ui/dock.py) | Panel dock utama, header, feed scroll, welcome hero, activity bar, `ComposerInput` atomik 6 tipe `@mention`, Attach 2 tahap, `ModelEffortButton`, `ContextRingButton` + `ContextWindowPopup`, dan reflow 280 px. |
| [layout_dock.py](../aigis/ui/layout_dock.py) | Integrasi ikon toolbar dan dock AIGIS di jendela Print Layout Designer dengan konteks nama layout dan status Atlas. |
| [theme.py](../aigis/ui/theme.py) | Pemuatan font offline `ensure_ui_font()`, deteksi tema `is_dark()`, `card_colors()`, `mention_colors()` (6 tipe), `context_ring_colors()`, dan stylesheet widget/dialog. |
| [icons.py](../aigis/ui/icons.py) | Engine render 46 ikon SVG HiDPI (`svg_pixmap()`, `svg_icon()`), `emblem_pixmap()`, dan `clear_svg_cache()`. |
| [message_card.py](../aigis/ui/message_card.py) | Bubble pesan `user` (thumbnail klik-besar), kartu jawaban `assistant`, dan info `system`. |
| [step_card.py](../aigis/ui/step_card.py) | Grup langkah *collapsible* (`TurnStepsGroup`) dan baris langkah tool (`StepCard`). |
| [permission_card.py](../aigis/ui/permission_card.py) | Kartu persetujuan 3 tingkat risiko (Tier 1 Baca, Tier 2 Modifikasi bisa di-Undo, Tier 3 Destruktif wajib konfirmasi manual). |
| [image_card.py](../aigis/ui/image_card.py) | Kartu pratinjau gambar peta PNG + tombol **Open**. |
| [image_preview_dialog.py](../aigis/ui/image_preview_dialog.py) | Dialog pratinjau gambar ukuran penuh saat pengguna mengklik chip lampiran atau thumbnail pesan. |
| [native_notify.py](../aigis/ui/native_notify.py) | Pengirim notifikasi bawaan OS (Windows Toast / Action Center, macOS, Linux) dengan fallback lencana header 4 detik. |
| [welcome_canvas.py](../aigis/ui/welcome_canvas.py) | Latar kontur Living Topography khusus layar Welcome berbasis `QPainter` + `QTimer` (maksimal 30 fps, jeda otomatis). |
| [bug_report.py](../aigis/ui/bug_report.py) | Pembaca versi dinamis `read_aigis_version()`, info sistem tersanitasi `<USER_HOME>/<QGIS_PROFILE>/aigis/`, dan pembuat tautan GitHub Issue. |
| [settings_dialog.py](../aigis/ui/settings_dialog.py) | Dialog pengaturan 7 tab (*General*, *CLI*, *API-Key*, *Skills*, *Users*, *Help*, *About*) dengan sidebar kiri collapsible (`148 px` / `48 px`, `Ctrl+B`). |
| [history_dialog.py](../aigis/ui/history_dialog.py) | Dialog riwayat sesi chat (SQLite) dengan pencarian, multi-select, dan pemulihan token context window. |

---

## 3. Sistem Warna & Token WCAG AA (`aigis/ui/theme.py`)

### Palet Inti (`card_colors(dark)["ui"]`)

| Token | Light Mode | Dark Mode | Fungsi |
| :--- | :--- | :--- | :--- |
| `surface` | `#F4F7F9` | `#0F1419` | Latar belakang utama area feed chat |
| `panel` / `composer_bg` | `#FFFFFF` | `#161C24` | Latar header, welcome card, dan komposer |
| `elevated` | `#FFFFFF` | `#1E2631` | Latar kontrol terangkat dan hover chip |
| `border` / `border_subtle` | `#64748B` / `#CBD5E1` | `#58687E` / `#26303E` | Garis batas UI aktif dan pembatas halus |
| `text` / `muted` | `#0F172A` / `#475569` | `#EEF2F6` / `#94A3B8` | Teks utama dan teks sekunder |
| `accent` / `accent_fg` | `#047857` / `#FFFFFF` | `#34D399` / `#042F2E` | Tombol primer (`Send`, `Approve`) dan identitas utama |
| `cyan` / `link` | `#0E7490` | `#67E8F9` | Tautan dan segmen `Instructions and tools` |
| `focus` / `geo_blue` | `#1D4ED8` | `#93C5FD` | Focus ring keyboard |
| `warn` | `#B45309` | `#FCD34D` | Peringatan context window (70–89%) dan aksen `Turbo` |
| `danger` | `#B91C1C` | `#DC2626` | Tombol Stop dan status kritis |

### Ambang Cincin Context Window (`context_ring_colors(dark)`)
- **Normal (0–69%):** `#047857` (Light) / `#34D399` (Dark)
- **Peringatan (70–89%):** `#B45309` (Light) / `#FCD34D` (Dark)
- **Kritis (90–100%):** `#B91C1C` (Light) / `#FCA5A5` (Dark)

### Warna 6 Tipe Mention Atomik (`mention_colors(dark)`)

| Tipe | Ikon SVG | Light (`fg` / `bg`) | Dark (`fg` / `bg`) |
| :--- | :--- | :--- | :--- |
| `skill` | `mention_skill.svg` | `#3730A3` / `#EEF2FF` | `#A5B4FC` / `#1E1B4B` |
| `layer` | `mention_layer.svg` | `#0E7490` / `#ECFEFF` | `#67E8F9` / `#083344` |
| `point` | `mention_point.svg` | `#1D4ED8` / `#EFF6FF` | `#93C5FD` / `#172554` |
| `line` | `mention_line.svg` | `#92400E` / `#FFFBEB` | `#FCD34D` / `#2E2210` |
| `polygon` | `mention_polygon.svg` | `#065F46` / `#ECFDF5` | `#6EE7B7` / `#0D2B24` |
| `raster` | `mention_raster.svg` | `#9A3412` / `#FFF7ED` | `#FDBA74` / `#2C160C` |

---

## 4. Alur Interaksi Utama

```mermaid
flowchart TD
    A["Pengguna buka panel AIGIS"] --> B["Tampil Welcome Hero + 3 Quick Chips"]
    B --> C["Ketik perintah, @mention atomik, atau Attach 2 tahap"]
    C --> D["Welcome Hero hilang, Bubble User muncul"]
    D --> E["Activity Bar aktif dan tombol Send berubah ke Stop"]
    E --> F{"Tingkat risiko tool?"}
    F -- "Tier 1 (Baca)" --> G["Jalan otomatis"]
    F -- "Tier 2 (Modifikasi)" --> H["Jalan + catat Undo (sesuai mode izin)"]
    F -- "Tier 3 (Destruktif)" --> I["Wajib PermissionCard manual (termasuk di Turbo)"]
    I -- "Approve" --> H
    I -- "Reject" --> J["Dibatalkan"]
    G --> K["Streaming jawaban Assistant + Toast selesai"]
    H --> K
```

### Pintasan Keyboard
- `Enter` / `Ctrl+Enter`: Kirim pesan.
- `Shift+Enter`: Baris baru di kotak input.
- `Esc`: Hentikan proses AI yang sedang berjalan.
- `Backspace` / `Delete`: Menghapus token `@mention` atomik secara utuh.
- `Ctrl+B` (di `SettingsDialog`): Ciutkan atau lebarkan sidebar navigasi (`148 px` / `48 px`).
- Pintasan global `Ctrl+Alt+G` tidak dipakai lagi sejak `v1.5.0` karena sering bentrok di QGIS.

---

## 5. Galeri Screenshot UI/UX (v1.6.0)

Seluruh 27 tangkapan layar di bawah ini dirender langsung dari widget Qt AIGIS v1.6.0 melalui `scripts/capture_ui_screenshots.py` dan tersimpan di [screenshots](screenshots/).

| Tampilan Awal (Light) | Tampilan Awal (Dark) |
| :---: | :---: |
| ![Welcome Light](screenshots/01_welcome_light.png) | ![Welcome Dark](screenshots/02_welcome_dark.png) |

| Alur Chat (Light) | Alur Chat (Dark) |
| :---: | :---: |
| ![Chat Flow Light](screenshots/03_chat_flow_light.png) | ![Chat Flow Dark](screenshots/04_chat_flow_dark.png) |

| Reflow 280 px (Light) | Reflow 280 px (Dark) |
| :---: | :---: |
| ![Reflow 280 Light](screenshots/22_dock_reflow_280_light.png) | ![Reflow 280 Dark](screenshots/23_dock_reflow_280_dark.png) |

| Popup Context Window (Dark) | Mention Atomik 6 Tipe (Dark) |
| :---: | :---: |
| ![Context Popover Dark](screenshots/24_context_popover_dark.png) | ![Atomic Mention Dark](screenshots/25_atomic_mention_dark.png) |

| `@mention` & Context Bar (Light) | Context Warning (Dark) |
| :---: | :---: |
| ![Dock Mention Light](screenshots/12_dock_mention_context_light.png) | ![Context Warn Dark](screenshots/13_dock_context_warn_dark.png) |

| Langkah Tool Terbuka & Error | Dialog Pratinjau Gambar |
| :---: | :---: |
| ![Expanded Steps](screenshots/11_steps_expanded_error_cancel.png) | ![Image Preview](screenshots/14_image_preview_dialog.png) |

| Riwayat (`HistoryDialog`) | Menu Report a Bug |
| :---: | :---: |
| ![History Dialog](screenshots/06_history_dialog.png) | ![Bug Report Menu](screenshots/17_bug_report_menu.png) |

| Toast Notifikasi (Light) | Toast Notifikasi (Dark) |
| :---: | :---: |
| ![Toast Light](screenshots/20_toast_light.png) | ![Toast Dark](screenshots/21_toast_dark.png) |

| Settings `About` Expanded (Light) | Settings `About` Collapsed (Dark) |
| :---: | :---: |
| ![About Expanded Light](screenshots/26_settings_about_expanded_light.png) | ![About Collapsed Dark](screenshots/27_settings_about_collapsed_dark.png) |

| Settings `API-Key` | Settings `General` |
| :---: | :---: |
| ![Settings API-Key](screenshots/05_settings_dialog.png) | ![Settings General](screenshots/08_settings_general_cli.png) |

| Settings `CLI` Hint | Settings `CLI` Status (Dark) |
| :---: | :---: |
| ![Settings CLI Hint](screenshots/09_settings_cli_hint.png) | ![Settings CLI Status Dark](screenshots/19_settings_cli_status_dark.png) |

| Settings `Dark` Reopened | Settings `Users` (Dark) |
| :---: | :---: |
| ![Settings Dark Reopened](screenshots/18_settings_dark_reopened.png) | ![Settings Dark Users](screenshots/15_settings_dark_users.png) |

| Settings `Help` Accordion (Dark) | Settings `Help` (EN) |
| :---: | :---: |
| ![Settings Help Accordion Dark](screenshots/16_settings_help_accordion_dark.png) | ![Settings Help EN](screenshots/07_settings_help.png) |

| Settings `Bantuan` (ID) |
| :---: |
| ![Settings Help ID](screenshots/10_settings_help_id.png) |
