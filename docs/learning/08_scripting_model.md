# 08 — Skrip PyQGIS Aman & Model Compiler

- **AST Guard (`aigis/scripting/ast_guard.py`):** Memeriksa AST Python sebelum eksekusi untuk memblokir modul berbahaya (`subprocess`, `socket`, `ctypes`, dll.), `os.system/remove`, `shutil.rmtree`, `eval/exec`, dan akses dunder (`__subclasses__`). Selain itu `run_pyqgis_script` bertipe `ToolRisk.CODE` sehingga kode selalu ditampilkan untuk disetujui pengguna.
- **Model Compiler (`model_compiler.py`):** Mencatat riwayat `run_algorithm` per task dan menyusunnya menjadi `QgsProcessingModelAlgorithm` (`.model3`) lengkap dengan parameter input dan chaining output antar langkah, lalu me-refresh provider `model` di Processing Toolbox.
