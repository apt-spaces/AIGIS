# Panduan Pengguna AIGIS (v1.4.0)

**AIGIS** adalah plugin asisten AI untuk **QGIS 3.40–3.44+** (siap Qt6 / QGIS 4) untuk pemakaian pribadi dan pembelajaran, tanpa sistem payment atau subscription.

---

## 1. Instalasi & Membuka Panel
- Jalankan `powershell -ExecutionPolicy Bypass -File scripts\deploy.ps1` untuk menautkan folder `aigis/` ke profil QGIS aktif Anda (mis. `APTANA`).
- Aktifkan **AIGIS** di *Plugins → Manage and Install Plugins → Installed*.
- Klik ikon **AIGIS** di toolbar QGIS atau buka menu *Plugins → AIGIS* (atau tekan `Ctrl+Alt+G`).

---

## 2. Mengenal Tampilan Panel (UI v1.4)

### A. Bar Header Atas
- **Status (`● Ready` / `◌ Thinking…`):** Menunjukkan kondisi koneksi agen AI. Arahkan kursor (*hover*) ke status untuk melihat nama model aktif dan jumlah aktivitas sesi.
- **`↩` (Undo):** Membatalkan semua perubahan dalam satu perintah terakhir sekaligus (1-Click Undo). Jika ada aksi yang bisa dibatalkan, tombol menampilkan angka seperti `↩ 2`.
- **`＋` (New Chat):** Memulai sesi percakapan baru yang bersih (daftar model tetap tersimpan).
- **`◷` (History):** Membuka riwayat percakapan sebelumnya yang tersimpan otomatis.
- **`↻` (Reconnect):** Menyambungkan ulang agen AI jika koneksi terputus.
- **`⚙` (Settings):** Membuka jendela pengaturan.

### B. Kartu Sambutan & Tombol Cepat
Saat chat baru dibuka, muncul kartu sambutan dengan 3 tombol contoh yang bisa langsung diklik (*Inspect loaded layers*, *Add Esri satellite basemap*, *Render map preview*).

### C. Kotak Ketik (*Composer*)
- **Kolom Input:** Ketik pertanyaan atau perintah. Kotak input otomatis membesar mengikuti jumlah baris yang terlipat hingga 5 baris sebelum memunculkan scrollbar. Tekan `Enter` atau `Ctrl+Enter` untuk mengirim, `Shift+Enter` untuk baris baru, dan `Esc` untuk menghentikan proses.
- **Paste Screenshot (`Ctrl+V`) & Staging Lampiran (`📎`):** Tempel gambar langsung dari clipboard Windows atau pilih gambar/file geospasial (`.png`, `.jpg`, `.shp`, `.gpkg`, `.geojson`, `.tif`, `.csv`, `.kml`). Lampiran akan tampil sebagai chip pratinjau di atas kotak input dan baru dikirim saat Anda menekan **Send**.
- **Dropdown Model & Pemilih Izin Cepat:** Ganti model aktif maupun tingkat izin eksekusi (**Request Review**, **Default**, **Auto**, **Turbo**) langsung dari bar bawah chat tanpa perlu membuka Settings.
- **`Send ↑` / `■ Stop`:** Mengirim perintah atau membatalkan proses yang sedang berjalan.
- **Bar Aktivitas Animasi:** Saat AI sedang menyambung atau berpikir, muncul indikator bergerak di atas kotak ketik agar terlihat jelas bahwa proses sedang berjalan.

---

## 3. Pengaturan (`⚙ Settings`)

Dialog pengaturan kini terdiri dari 4 tab (**General**, **CLI**, **API-Key**, dan **Help**) dengan tombol lingkaran **`?`** di samping setiap opsi untuk menampilkan fungsi, syarat di PC, dan contoh pengisian.

### Tab General & CLI
- **Local Agent CLI (Default, tanpa API key):** Mendukung preset **Antigravity**, **Claude Code**, **Codex**, **GitHub Copilot**, maupun **Custom**.
- **Direct API Key / Local AI:** Memakai API key langsung (**Gemini**, **OpenAI**, **Anthropic**) atau server lokal **Ollama / LM Studio** (`openai_compatible`).
- **UI Language & Theme:** Mendukung 13 bahasa dan tema **Follow QGIS**, **Light**, atau **Dark**. Mengganti bahasa langsung memperbarui label tab, bantuan `?`, dan panduan di tab **Help**.

---

## 4. Online vs Offline (Ollama)
- **Antigravity CLI (`agy`)** dan **API Key cloud** (Gemini, OpenAI, Anthropic) sama-sama membutuhkan koneksi internet karena model AI berjalan di server penyedia.
- Jika ingin bekerja **100% offline** (tanpa internet dan tanpa membuat LLM sendiri):
  1. Pasang aplikasi gratis seperti **Ollama** atau **LM Studio**.
  2. Unduh model *open-source* yang sudah jadi (misalnya `qwen2.5` atau `llama3.1`).
  3. Di **AIGIS Settings → General**, pilih **Direct API Key / Local AI** → tab **API-Key** → Provider `openai_compatible` → Base URL `http://localhost:11434/v1` → klik **Refresh models** → klik **OK**.

---

## 5. Keamanan & Kartu Konfirmasi
Semua aksi berisiko tinggi (*hapus layer, hapus field, kalkulasi field, ubah data SQL, skrip PyQGIS, atau aksi plugin pihak ketiga*) **tidak akan dijalankan diam-diam**. AIGIS akan menampilkan kartu **Approve / Reject** berisi detail argumennya agar Anda bisa memeriksa dan menyetujui lebih dulu.
