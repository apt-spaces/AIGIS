# Daftar Kemampuan & Contoh Perintah AIGIS

AIGIS memiliki puluhan *tool* yang bekerja langsung di dalam QGIS. Anda cukup menuliskan perintah dalam bahasa sehari-hari (Indonesia atau Inggris), lalu AIGIS akan memilih *tool* yang sesuai.

**Keterangan Tingkat Keamanan:**
- **Otomatis:** Hanya membaca data, langsung dijalankan tanpa mengubah proyek.
- **Bisa Undo:** Mengubah proyek/layer, tetapi bisa dibatalkan dengan 1 klik tombol `↩`.
- **Butuh Konfirmasi:** Aksi destruktif/skrip, selalu meminta persetujuan **Approve / Reject** lebih dulu.

---

## 1. Inspeksi & Pengelolaan Layer Dasar
| Kemampuan | Keamanan | Contoh Perintah |
| :--- | :--- | :--- |
| Cek proyek, daftar layer, CRS, extent | Otomatis | *"Layer apa saja yang sedang terbuka dan apa proyeksinya?"* |
| Cek kolom atribut & sampel fitur | Otomatis | *"Tampilkan struktur kolom dan 5 data pertama layer desa"* |
| Buat *temporary scratch layer* baru | Bisa Undo | *"Buatkan temporary layer LineString UTM Zone 50N dengan field nama"* |
| Tambah / hitung / ubah field | Bisa Undo / Konfirmasi | *"Tambah field luas_ha bertipe double lalu hitung luasnya"* |
| Ubah nama, CRS, atau visibilitas layer | Bisa Undo | *"Ubah nama layer menjadi Jalan_Utama dan sembunyikan sementara"* |
| Catat preferensi pengguna ke `memory.md` (`update_user_memory`) | Otomatis | *"Ingat bahwa saya selalu memakai CRS EPSG:32749 untuk proyek di area ini"* |
| Hapus layer atau hapus field | Butuh Konfirmasi | *"Hapus layer sementara yang barusan dibuat"* |

---

## 2. Analisis Processing QGIS Dinamis
AIGIS mencari algoritma Processing QGIS secara dinamis (termasuk istilah GIS Bahasa Indonesia & Inggris).

| Kemampuan | Keamanan | Contoh Perintah |
| :--- | :--- | :--- |
| Pencarian & eksekusi algoritma (`native:*`, GDAL, dll.) | Bisa Undo | *"Buat buffer 50 meter dari layer saluran lalu simpan ke temporary layer"* |
| Gabungan multi-langkah (*buffer → clip*, *dissolve*, *reproject*) | Bisa Undo | *"Buffer sungai 100 m lalu potong (clip) dengan batas kecamatan"* |

---

## 3. Konektor Data Terbuka & Basemap
| Kemampuan | Keamanan | Contoh Perintah |
| :--- | :--- | :--- |
| Daftar & tambah basemap XYZ (`osm_standard`, `esri_world_imagery`, `esri_world_topo`, `opentopomap`, `carto_positron`, `carto_dark`) | Bisa Undo | *"Tambahkan basemap esri_world_imagery"* |
| Geocoding lokasi | Otomatis | *"Cari koordinat dan bounding box Tanjung Selor"* |
| Unduh data OpenStreetMap (Overpass API) ke GeoPackage | Bisa Undo | *"Download semua bangunan OSM di area kanvas saat ini"* |
| Cari & muat citra satelit STAC (`stac_search`, `stac_load_asset`) | Bisa Undo | *"Cari citra Sentinel-2 di kanvas dengan tutupan awan < 10%"* |
| Koneksi WMS / WFS / CKAN Open Data | Otomatis / Bisa Undo | *"Cari dataset batas administrasi dari portal CKAN"* |

---

## 4. Database, SQL & Table Join
Data contoh siap pakai tersedia di folder `sample_data/` ([desa_sample.gpkg](../sample_data/desa_sample.gpkg) dan [penduduk_sample.csv](../sample_data/penduduk_sample.csv)).

| Kemampuan | Keamanan | Contoh Perintah |
| :--- | :--- | :--- |
| Daftar tabel & jalankan SQL `SELECT` (GeoPackage / PostGIS) | Otomatis | *"Jalankan SQL SELECT * FROM desa WHERE luas_ha > 450 pada desa_sample.gpkg"* |
| Ubah data SQL (`UPDATE` / `INSERT` / `DELETE`) | Butuh Konfirmasi + Undo | *"Ubah status menjadi 'terverifikasi' untuk kode_desa = '6504010004'"* |
| Gabung tabel (*Table Join* CSV/tabel ke layer) | Bisa Undo | *"Gabungkan penduduk_sample.csv ke layer desa berdasarkan kode_desa"* |
| Buat *Virtual Layer* SQL QGIS | Bisa Undo | *"Buat virtual layer untuk desa dengan status = 'aktif'"* |

---

## 5. Kartografi, Labeling & Print Layout
| Kemampuan | Keamanan | Contoh Perintah |
| :--- | :--- | :--- |
| Simbologi (*single symbol, categorized, graduated, pseudocolor, hillshade*) | Bisa Undo | *"Warnai layer desa secara graduated 5 kelas berdasarkan luas_ha"* |
| Labeling otomatis | Bisa Undo | *"Tampilkan label nama_desa pada layer desa"* |
| Buat & ekspor Print Layout (A4 / A3 / A2 / Letter → PDF / PNG) | Bisa Undo | *"Buatkan Print Layout A3 landscape berjudul Peta Wilayah Desa dan ekspor ke PDF"* |
| Render preview peta kanvas / layout langsung di chat | Otomatis | *"Render preview peta kanvas saat ini"* |

---

## 6. Skrip PyQGIS, Processing Model & Plugin Pihak Ketiga
| Kemampuan | Keamanan | Contoh Perintah |
| :--- | :--- | :--- |
| Jalankan skrip PyQGIS dengan pengaman AST | Butuh Konfirmasi + Undo | *"Jalankan skrip PyQGIS untuk menghitung jumlah fitur tiap kategori"* |
| Ekspor riwayat Processing menjadi file `.model3` | Bisa Undo | *"Ekspor workflow Processing terakhir ke file .model3"* |
| Deteksi plugin terpasang & cari basemap QuickMapServices | Otomatis / Konfirmasi | *"Plugin apa saja yang terpasang di QGIS saya?"* |
