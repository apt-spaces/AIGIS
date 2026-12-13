# Hướng dẫn nhanh AIGIS (v1.5.0)

AIGIS là plugin trợ lý AI mã nguồn mở do **APT.Spaces** phát triển cho **QGIS 3.40–3.44+** (hỗ trợ Qt5 và Qt6). Bạn có thể kiểm tra lớp dữ liệu bằng gợi ý `@mention`, chạy công cụ Processing, tải bản đồ nền, lấy dữ liệu OpenStreetMap, truy vấn SQL trên GeoPackage hoặc PostGIS, làm việc ngay trong Print Layout Designer và lưu thói quen thao tác vào hồ sơ `memory.md` cho từng người dùng.

## Cài đặt
Tải xuống hoặc đóng gói `dist/aigis-1.5.0.zip`, mở QGIS → *Plugins → Manage and Install Plugins → Install from ZIP* rồi bật **AIGIS**.

## Cách dùng nhanh
- Nhấn biểu tượng **AIGIS** trên thanh công cụ QGIS hoặc trên thanh công cụ **Print Layout Designer** (cả hai dùng chung backend, lịch sử trò chuyện và ngữ cảnh bố cục/Atlas đang mở).
- Gõ `@` trong khung nhập để tự động hoàn tất tên lớp đang tải, dán ảnh chụp màn hình bằng `Ctrl+V` (nhấn vào ảnh hoặc tệp đính kèm để xem kích thước đầy đủ) và theo dõi chỉ báo cửa sổ ngữ cảnh động ở phía dưới cùng nút **Compact** để tóm tắt cuộc trò chuyện dài.
- Chuyển đổi dịch vụ bất cứ lúc nào (**Local Agent CLI**, API key cá nhân hoặc **Ollama** ngoại tuyến tại `http://localhost:11434/v1`) với **Context Handoff** tự động từ lịch sử hiện tại, và dùng mục **Report a Bug** ở thanh tiêu đề để mở GitHub Issue hoặc chọn **Copy Debug Info**.
- Mở **Settings** để quản lý hồ sơ **Users** (`memory.md`), giao diện **Light/Dark**, **13 ngôn ngữ** hiển thị và mục **Help gồm 8 chủ đề đóng/mở**.

---
[← Back to main README](../../README.md) · **Author:** [APT.Spaces](https://github.com/apt-spaces) · **License:** GPL-3.0
