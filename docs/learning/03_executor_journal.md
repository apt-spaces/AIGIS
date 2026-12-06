# 03 — ToolExecutor & TaskJournal (1-Click Undo)

- **ToolExecutor:** Memeriksa tingkat risiko tool sebelum eksekusi. Aksi `DESTRUCTIVE`, `IRREVERSIBLE`, dan `CODE` ditahan di antrean `_pending` hingga `resolve_confirmation(call_id, approved)` dipanggil oleh `PermissionCard`.
- **TaskJournal:** Setiap task (1 prompt pengguna) memanggil `begin_task()`. Setiap tool mutasi mendaftarkan `UndoRecord` (fungsi kebalikan: hapus layer baru, pulihkan snapshot QML/memori layer yang dihapus, pulihkan nilai field, atau restore tabel SQL dari backup). Saat **Undo** ditekan, seluruh record diputar balik secara **LIFO**.
