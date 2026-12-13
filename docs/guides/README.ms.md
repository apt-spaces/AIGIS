# Panduan Ringkas AIGIS (v1.5.0)

AIGIS ialah pemalam pembantu AI sumber terbuka oleh **APT.Spaces** untuk **QGIS 3.40–3.44+** (menyokong Qt5 dan Qt6). Anda boleh menyemak lapisan dengan autolengkap `@mention`, menjalankan alat Processing, memuatkan peta asas, memuat turun data OpenStreetMap, menjalankan pertanyaan SQL pada GeoPackage atau PostGIS, bekerja terus dalam Print Layout Designer, serta menyimpan keutamaan kerja anda dalam profil `memory.md` berbilang pengguna.

## Pemasangan
Muat turun atau bina `dist/aigis-1.5.0.zip`, buka QGIS → *Plugins → Manage and Install Plugins → Install from ZIP*, dan aktifkan **AIGIS**.

## Cara Guna
- Klik ikon **AIGIS** pada bar alat QGIS atau dalam bar alat **Print Layout Designer** (berkongsi bahagian belakang, sejarah perbualan serta konteks susun atur dan Atlas yang aktif).
- Taip `@` di kotak sembang untuk autolengkap lapisan yang dimuatkan, tampal tangkapan skrin dengan `Ctrl+V` (klik mana-mana imej atau cip lampiran untuk pratonton saiz penuh), dan pantau penunjuk tetingkap konteks dinamik di bahagian bawah bersama butang **Compact** untuk meringkaskan perbualan panjang.
- Tukar perkhidmatan AI bila-bila masa (**Local Agent CLI**, kunci API peribadi, atau **Ollama** luar talian di `http://localhost:11434/v1`) dengan **Context Handoff** automatik daripada sejarah aktif anda, dan gunakan menu **Report a Bug** di pengepala untuk membuka isu GitHub atau menggunakan **Copy Debug Info**.
- Buka **Settings** untuk mengurus profil **Users** (`memory.md`), tema **Light/Dark**, **13 bahasa** antara muka, dan tab **Help 8 topik boleh lipat**.

---
[← Back to main README](../../README.md) · **Author:** [APT.Spaces](https://github.com/apt-spaces) · **License:** GPL-3.0
