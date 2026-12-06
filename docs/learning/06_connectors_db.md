# 06 — Konektor Data Terbuka & Database SQL

- **Konektor (`aigis/connectors/`):** Overpass API (`out geom;` → konversi ke GeoJSON lalu GeoPackage), STAC (`POST /search` → `/vsicurl/` COG), katalog basemap XYZ (`basemaps.json`), WMS/WFS GetCapabilities XML parser, dan CKAN open-data search.
- **Database (`aigis/db/`):** Memakai `QgsAbstractDatabaseProviderConnection` untuk PostGIS, GeoPackage, dan SpatiaLite. Query `SELECT` jalan otomatis; DML (`UPDATE/DELETE/INSERT`) otomatis membuat tabel backup `aigis_bak_*` sebelum eksekusi untuk Undo.
