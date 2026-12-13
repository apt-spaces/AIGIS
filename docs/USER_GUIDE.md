# Panduan Pengguna AIGIS (v1.5.0)

**AIGIS** adalah plugin asisten AI untuk **QGIS 3.40–3.44+** (siap Qt5 & Qt6) yang dikembangkan oleh **APT.Spaces**. Anda bisa memakainya secara gratis tanpa langganan, baik lewat CLI agen lokal yang sudah login di komputer, API key sendiri, maupun model AI lokal yang berjalan offline.

---

## 1. Pemasangan & Membuka Panel
- **Lewat ZIP rilis:** Pasang `dist\aigis-1.5.0.zip` dari *Plugins → Manage and Install Plugins → Install from ZIP*.
- **Lewat tautan pengembangan (Windows):** Jalankan `powershell -ExecutionPolicy Bypass -File scripts\deploy.ps1` untuk menautkan folder `aigis/` ke profil QGIS aktif Anda.
- Aktifkan **AIGIS** di *Plugins → Manage and Install Plugins → Installed*.
- Buka panel dengan mengklik ikon **AIGIS** di toolbar utama QGIS, menu *Plugins → AIGIS*, atau *View → Panels → AIGIS*. Panel tetap aman saat digabungkan ke tab bersama *Browser* atau *Processing Toolbox*.

---

## 2. Mengenal Tampilan Panel

### A. Bar Header Atas
- **Status (`● Ready` / `◌ Thinking…`):** Menampilkan kondisi koneksi backend AI. Arahkan kursor ke label status untuk melihat model aktif dan ringkasan giliran/tool.
- **Undo:** Membatalkan seluruh aksi yang bisa di-undo pada tugas terakhir (menampilkan jumlah langkah, misalnya `2`).
- **New Chat:** Memulai sesi percakapan baru yang bersih tanpa menghapus daftar model yang tersimpan.
- **History:** Membuka jendela riwayat percakapan yang tersimpan di SQLite, lengkap dengan pencarian, pratinjau pesan, dan hapus massal.
- **Reconnect:** Menyambungkan ulang backend AI jika koneksi CLI terhenti.
- **Report a Bug (ikon bug):** Membuka menu berisi dua pilihan: **Open GitHub Issue** (otomatis mengisi template isu dengan versi QGIS/OS/backend tanpa API key atau path pribadi) dan **Copy Debug Info** untuk menyalin info diagnostik aman ke clipboard.
- **Settings:** Membuka jendela pengaturan 5 tab.

### B. Kartu Sambutan & Pratinjau Gambar
Saat membuka chat baru, kartu sambutan menampilkan 3 tombol perintah cepat yang langsung berubah mengikuti bahasa antarmuka. Gambar yang ditempel atau dilampirkan bisa diklik (baik di chip lampiran maupun di dalam gelembung pesan) untuk melihat pratinjau ukuran penuh.

### C. Kotak Ketik (*Composer*)
- **Autocomplete `@mention` Layer:** Ketik `@` di kotak ketik untuk memunculkan daftar layer yang sedang dimuat di QGIS, lengkap dengan penanda layer aktif dan jumlah fitur yang terseleksi. Gunakan tombol panah `Up`/`Down`, `Enter`/`Tab`, atau klik mouse untuk menyisipkannya.
- **Tinggi Otomatis & Pintasan:** Kotak ketik otomatis menyesuaikan tinggi mengikuti teks maupun placeholder panjang. Tekan `Enter` untuk mengirim, `Shift+Enter` untuk baris baru, dan `Esc` untuk menghentikan respons yang sedang berjalan.
- **Paste Screenshot (`Ctrl+V`) & Lampiran:** Tempel gambar dari clipboard atau seret file `.png`, `.jpg`, `.shp`, `.gpkg`, `.geojson`, `.tif`, `.csv`, maupun `.kml` ke panel sebelum mengirim. File sementara dan hasil unduhan disimpan di folder temp sistem (`aigis_tmp`) sehingga folder proyek `.qgz` Anda tetap bersih.
- **Pemilih Model, Mode Izin, & Indikator Context Window:** Ganti model aktif dan pilih mode izin (**Review**, **Default**, **Auto**, **Turbo**) dari bar bawah kotak ketik. Di bagian bawah panel juga tampil indikator kapasitas context window (kuning di atas 70%, merah di atas 90%) beserta tombol **Compact**, dan ringkasan obrolan otomatis diteruskan bila Anda berpindah service AI di tengah sesi.

---

## 3. Pengaturan 5 Tab (`Settings`)

Dialog pengaturan kini berisi 5 tab (**General**, **CLI**, **API-Key**, **Users**, dan **Help**) dengan tombol **`?`** bulat di sebelah tiap opsi serta dukungan tema **Light** dan **Dark** yang konsisten.

- **General:** Pilih mode koneksi (**Local Agent CLI** atau **Direct API Key / Local AI**), **13 bahasa UI**, tema (**Follow QGIS**, **Light**, **Dark**), serta gaya respons (**Normal** atau **Concise / Caveman**).
- **CLI:** Pilih preset **Antigravity**, **Claude Code**, **Codex**, **GitHub Copilot**, atau **Custom**. Biarkan kolom *Command* kosong agar AIGIS mendeteksi program secara otomatis lewat PATH sistem.
- **API-Key:** Pilih **Gemini**, **OpenAI**, **Anthropic**, atau **openai_compatible** (untuk Ollama di `http://localhost:11434/v1` atau LM Studio di `http://localhost:1234/v1`). API key yang Anda ketik otomatis tersimpan saat menekan **OK**.
- **Users (Multi-User & `memory.md`):** Buat, ganti, atau hapus profil pengguna beserta file `memory.md` pribadi di folder pengaturan QGIS (terpisah dari riwayat chat). Saat opsi belajar otomatis aktif, AIGIS mencatat preferensi permanen Anda seperti CRS bawaan, pola penamaan layer, atau gaya peta ke `memory.md` selama percakapan berjalan.
- **Help:** Menampilkan 8 topik panduan yang dapat dibuka-tutup satu per satu dalam 13 bahasa.

---

## 4. Panel AIGIS di Jendela Print Layout Designer

Saat Anda membuka jendela **Print Layout Designer**, ikon **AIGIS** ikut muncul di toolbar layout. Klik ikon tersebut untuk membuka panel AIGIS langsung di samping kanvas layout dengan berbagi backend dan riwayat percakapan yang sama. Setiap perintah yang dikirim dari jendela designer otomatis membawa konteks nama layout dan status **Atlas** yang sedang aktif.

---

## 5. Keamanan & Konfirmasi Aksi

Aksi yang menghapus data, menulis ke database SQL, memicu menu plugin lain, atau menjalankan skrip PyQGIS selalu menampilkan kartu **Approve / Reject** berisi detail argumennya sebelum dijalankan (kecuali jika mode **Turbo** diaktifkan secara sadar).
