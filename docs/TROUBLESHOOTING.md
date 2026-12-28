# Pemecahan Masalah & FAQ AIGIS

---

## 1. Plugin AIGIS Tidak Muncul di Menu Plugins QGIS
- Pastikan plugin sudah diaktifkan di *Plugins → Manage and Install Plugins → Installed* (centang **AIGIS**).
- Pastikan `scripts\deploy.ps1` menautkan plugin ke profil QGIS yang sedang Anda pakai (misalnya profil `default`). Cek di QGIS lewat *Settings → User Profiles → Open Active Profile Folder*, lalu pastikan folder `python\plugins\aigis` ada di sana.

---

## 2. Error CLI Lokal (`ACP exited with code 1` / `node` Tidak Ditemukan)
- **Antigravity / GitHub Copilot / Claude Code / Codex:** AIGIS otomatis menambah folder standar Node.js, npm, Antigravity, dan GitHub Copilot (ekstensi `.exe`, `.cmd`, `.bat` di Windows) ke `PATH` proses serta menampilkan kutipan `stderr` dan tombol **Open Settings → CLI** di kartu error panel chat.
- Jika muncul pesan bahwa `node` atau `npx` tidak ditemukan, pasang Node.js LTS, tutup lalu buka ulang QGIS, dan uji `node -v` di terminal.
- Jika muncul error autentikasi/login, jalankan perintah login CLI terkait di terminal (`agy login`, `claude`, `codex`, atau `copilot`) sebelum menekan tombol **Reconnect**.
- Jika memakai lokasi executable khusus, buka **Settings → tab CLI**, lalu gunakan tombol **Browse…** atau isi kolom **Command**.

---

## 3. Pertanyaan Umum: Mode Online, Offline, dan Kuota

### Apakah kalau tidak pakai API key berarti bisa offline? Haruskah membuat LLM sendiri?
Tidak. **Antigravity CLI (`agy`)** dan **API Key cloud** (Gemini, OpenAI, Anthropic) sama-sama butuh internet, karena model AI berjalan di server mereka.

Jika ingin benar-benar **offline**, Anda tidak perlu membuat LLM sendiri. Cukup:
1. Install aplikasi lokal gratis seperti **Ollama** atau **LM Studio**.
2. Unduh model *open-weight* yang sudah tersedia (misalnya `qwen2.5` atau `llama3.1`).
3. Sambungkan AIGIS lewat **Settings → General** (pilih **Direct API Key / Local AI**) → tab **API-Key** → Provider `openai_compatible` → Base URL `http://localhost:11434/v1`, lalu klik **Refresh models**.

### Kenapa bagian `Usage` tidak muncul di popup cincin Context Window?
Untuk provider BYOK atau CLI yang tidak menyediakan endpoint kuota (seperti kuota mingguan dan 5 jam), AIGIS menyembunyikan bagian `Usage` secara otomatis. Popup tetap menampilkan persentase token, bar tersegmen (`Instructions and tools`, `Conversation`, `Free`), dan tombol **Compact**.

---

## 4. Menjalankan Tes Unit & Eval Script Offline
Selalu pindah ke folder proyek AIGIS terlebih dahulu sebelum menjalankan skrip:

```powershell
cd <repo-root>

# Menjalankan seluruh unit & integration test (termasuk cek Qt5/Qt6)
.\scripts\run_tests.ps1

# Menjalankan eval harness skenario offline
& "C:\Program Files\QGIS 3.44.4\bin\python-qgis.bat" scripts\run_eval.py
```

Jika perintah dijalankan dari folder lain (mis. `C:\path\to\other>`), Python akan gagal menemukan file skripnya.

---

## 5. Menginstal Ulang dari File ZIP atau Melihat Log Error
- **Instal ulang ZIP:** Di QGIS pilih *Plugins → Manage and Install Plugins → Install from ZIP*, lalu pilih [aigis-1.6.0.zip](../dist/aigis-1.6.0.zip).
- **Melihat log detail:** Di QGIS buka panel *Log Messages* (ikon balon percakapan di pojok kanan bawah), lalu buka tab **`AIGIS`**.
- **Melaporkan bug:** Klik ikon bug di header panel AIGIS untuk memilih **Open GitHub Issue** atau **Copy Debug Info**. Output diagnostik sudah disanitasi ke `<USER_HOME>/<QGIS_PROFILE>/aigis/` tanpa API key atau path pribadi.
