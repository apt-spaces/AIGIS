# Panduan Pengguna AIGIS (v1.6.0)

**AIGIS** adalah plugin asisten AI untuk **QGIS 3.40–3.44+** (siap Qt5 & Qt6) yang dikembangkan oleh **APT.Spaces**. Plugin ini bisa dipakai gratis tanpa langganan, baik lewat CLI agen lokal yang sudah login di komputer, API key sendiri, maupun model AI lokal yang berjalan offline.

---

## 1. Pemasangan & Membuka Panel
- **Lewat ZIP rilis:** Pasang `dist\aigis-1.6.0.zip` dari *Plugins → Manage and Install Plugins → Install from ZIP*.
- **Lewat tautan pengembangan (Windows):** Jalankan `powershell -ExecutionPolicy Bypass -File scripts\deploy.ps1` untuk menautkan folder `aigis/` ke profil QGIS aktif Anda.
- Aktifkan **AIGIS** di *Plugins → Manage and Install Plugins → Installed*.
- Buka panel dengan mengklik ikon **AIGIS** di toolbar utama QGIS, menu *Plugins → AIGIS*, atau *View → Panels → AIGIS*. Panel tetap aman saat digabungkan ke tab bersama *Browser* atau *Processing Toolbox*.

---

## 2. Mengenal Tampilan Panel

### A. Bar Header Atas
- **Status (`● Ready` / `◌ Thinking…`):** Menampilkan kondisi koneksi backend AI. Saat panel dipersempit hingga `<= 300 px`, teks status disembunyikan otomatis agar tombol header tidak terpotong. Arahkan kursor ke label status untuk melihat model aktif dan ringkasan giliran/tool.
- **Undo:** Membatalkan seluruh aksi yang bisa di-undo pada tugas terakhir (menampilkan jumlah langkah, misalnya `2`).
- **New Chat:** Memulai sesi percakapan baru yang bersih tanpa menghapus daftar model yang tersimpan.
- **History:** Membuka jendela riwayat percakapan SQLite dengan pencarian, pratinjau pesan, pemulihan angka token context window, dan hapus massal.
- **Reconnect:** Menyambungkan ulang backend AI jika koneksi CLI terhenti.
- **Report a Bug (ikon bug):** Membuka menu berisi dua pilihan: **Open GitHub Issue** (otomatis mengisi template isu dengan versi QGIS/OS/backend tanpa API key atau path pribadi) dan **Copy Debug Info** untuk menyalin info diagnostik tersanitasi ke clipboard.
- **Settings:** Membuka jendela pengaturan 7 tab (`General`, `CLI`, `API-Key`, `Skills`, `Users`, `Help`, `About`) dengan sidebar kiri yang bisa diciutkan.

### B. Kartu Sambutan & Pratinjau Gambar
Saat membuka chat baru, kartu sambutan menampilkan 3 tombol perintah cepat yang langsung berubah mengikuti bahasa antarmuka. Gambar yang ditempel atau dilampirkan bisa diklik (baik di chip lampiran maupun di dalam gelembung pesan) untuk melihat pratinjau ukuran penuh.

### C. Kotak Ketik (*Composer*) Satu Baris
Seluruh kontrol aksi berada dalam satu baris di bawah kotak input dan otomatis merapat pada panel selebar `280 px` (label effort diringkas, jarak antar kontrol `4 px`).

- **Mention Atomik `@` (6 tipe):** Ketik `@` untuk memunculkan daftar kandidat berikon SVG sesuai 6 tipe entitas (`skill`, `layer`, `point`, `line`, `polygon`, `raster`). Mention yang dipilih tampil sebagai callout inline berwarna; satu tekanan `Backspace` tepat setelah chip (atau `Delete` tepat sebelum) menghapus seluruh token sekaligus sehingga nama berspasi seperti `Batas Administrasi` tidak terpecah.
- **Attach 2 Tahap:** Klik ikon lampiran untuk memilih salah satu dari 4 kategori (`Images`, `Vector Files`, `Raster Files`, `Tabular Files`). Dialog berkas sistem kemudian hanya menampilkan 2 filter: kategori yang dipilih dan `All Supported Files`. Anda juga tetap bisa menempel screenshot lewat `Ctrl+V` atau menyeret berkas ke panel. File sementara disimpan di folder temp sistem (`aigis_tmp`) sehingga folder proyek `.qgz` tetap bersih.
- **Pemilih Model & Effort:** Menampilkan nama model (tanpa awalan angka `4` pada `Gemini 4`) dan tingkat effort dalam submenu **Effort / Reasoning**, tersimpan per backend.
- **Permission Mode (`fit-content`):** Pilih mode izin langsung dari dropdown yang menyesuaikan lebar teks aktif: **Request Review**, **Default**, **Auto**, atau **Turbo** (beraksen amber).
- **Cincin Context Window 24×24 & Compact:** Klik cincin progres di sebelah kiri tombol Kirim untuk membuka popup rincian pemakaian (`Instructions and tools`, `Conversation`, `Free`) dengan bar horizontal tersegmen dan tombol **Compact** di bagian bawah. Bagian `Usage` disembunyikan otomatis bila layanan tidak membuka endpoint kuota. Saat Anda berpindah backend AI di tengah sesi, ringkasan konteks aktif diteruskan otomatis.
- **Tinggi Otomatis & Pintasan:** Tekan `Enter` untuk mengirim, `Shift+Enter` untuk baris baru, dan `Esc` untuk menghentikan respons yang sedang berjalan.

---

## 3. Pengaturan 7 Tab (`Settings`)

Dialog pengaturan memakai rail navigasi vertikal di sisi kiri yang dapat diciutkan antara mode besar (`148 px`, ikon dan teks) dan mode ringkas (`48 px`, ikon dan tooltip) lewat tombol toggle atau pintasan `Ctrl+B`. Status lipat tersimpan otomatis di pengaturan QGIS.

- **General:** Pilih mode koneksi (**Local Agent CLI** atau **Direct API Key / Local AI**), **13 bahasa UI**, tema (**Follow QGIS**, **Light**, **Dark**), animasi latar Welcome (**Subtle**, **Reduced**, **Off**), notifikasi sistem operasi saat selesai/error/izin, serta gaya respons (**Normal** atau **Concise / Caveman**).
- **CLI:** Pilih preset **Antigravity**, **Claude Code**, **Codex**, **GitHub Copilot**, atau **Custom**. AIGIS mendeteksi program secara otomatis lewat `PATH` sistem (termasuk fallback `.exe`/`.cmd`/`.bat` di Windows) dan menyediakan status deteksi langsung beserta tombol **Browse…**.
- **API-Key:** Pilih **Gemini**, **OpenAI**, **Anthropic**, atau **openai_compatible** (untuk Ollama di `http://localhost:11434/v1` atau LM Studio di `http://localhost:1234/v1`). API key yang Anda ketik otomatis tersimpan saat menekan **OK**.
- **Skills:** Lihat daftar `SKILL.md` terdeteksi (bawaan, direktori pengguna, proyek aktif, dan folder kustom), atur skill agar selalu aktif (*Always*) atau dipanggil manual lewat `/`, serta tambah atau hapus folder skill kustom.
- **Users (Multi-User & `memory.md`):** Buat, ganti, atau hapus profil pengguna beserta file `memory.md` pribadi di folder pengaturan QGIS (terpisah dari riwayat chat). Saat opsi belajar otomatis aktif, AIGIS mencatat preferensi permanen Anda seperti CRS bawaan, pola penamaan layer, atau gaya peta ke `memory.md` selama percakapan berjalan.
- **Help:** Menampilkan 8 topik panduan yang dapat dibuka-tutup satu per satu dalam 13 bahasa.
- **About:** Menampilkan emblem resmi AIGIS, versi dinamis dari `aigis/metadata.txt`, ringkasan runtime QGIS/Qt/Python, path profil tersanitasi (`<USER_HOME>/<QGIS_PROFILE>/aigis/`), dan tombol **Copy System Info**.

---

## 4. Panel AIGIS di Jendela Print Layout Designer

Saat Anda membuka jendela **Print Layout Designer**, ikon **AIGIS** ikut muncul di toolbar layout. Klik ikon tersebut untuk membuka panel AIGIS langsung di samping kanvas layout dengan berbagi backend, riwayat percakapan, dan jurnal Undo yang sama. Setiap perintah dari jendela designer otomatis membawa konteks nama layout dan status **Atlas** yang sedang aktif.

---

## 5. Keamanan 3 Tingkat & Konfirmasi Aksi

Kartu izin (`PermissionCard`) membagi aksi menjadi tiga tingkat risiko:
- **Tier 1 (Baca):** Hanya membaca data proyek atau layer, berjalan otomatis tanpa memblokir alur kerja.
- **Tier 2 (Modifikasi):** Mengubah proyek atau layer dengan dukungan tombol **Undo**.
- **Tier 3 (Destruktif):** Menghapus data, mengubah SQL, atau menjalankan skrip PyQGIS. Konfirmasi manual (**Approve / Reject**) tetap wajib muncul bahkan saat mode **Turbo** aktif.
