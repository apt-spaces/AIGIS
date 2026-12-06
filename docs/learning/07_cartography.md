# 07 — Kartografi, Print Layout & Visual Preview

- **Simbologi & Label (`aigis/carto/`):** Sebelum mengubah renderer atau label, `snapshot_style()` mengekspor QML XML lama sehingga Undo dapat mengembalikan tampilan persis seperti semula.
- **Print Layout:** `create_print_layout` menyusun peta, judul, legenda, scale bar, north arrow, dan catatan sumber secara otomatis, lalu `export_layout` mengekspor ke PDF/PNG via `QgsLayoutExporter`.
- **Feedback Visual:** `render_map_preview` dan `render_layout_preview` menghasilkan PNG + base64 agar model multimodal (dan pengguna di chat) dapat melihat hasil kartografi secara langsung.
