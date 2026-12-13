# AIGIS 快速指南 (v1.5.0)

AIGIS 是由 **APT.Spaces** 开发的开源 QGIS AI 助手插件，支持 **QGIS 3.40–3.44+**（兼容 Qt5 与 Qt6）。您可以通过 `@mention` 自动补全检查图层、运行 Processing 工具、加载底图、获取 OpenStreetMap 数据、对 GeoPackage 或 PostGIS 执行 SQL 查询、直接在 Print Layout Designer 中排版出图，并将个人操作习惯保存在多用户 `memory.md` 配置文件中。

## 安装方法
下载或构建 `dist/aigis-1.5.0.zip`，打开 QGIS → *插件 → 管理并安装插件 → 从 ZIP 安装*，然后启用 **AIGIS**。

## 快速上手
- 点击 QGIS 工具栏或 **Print Layout Designer** 工具栏中的 **AIGIS** 图标即可打开面板（两者共用同一后端、历史记录以及当前布局和 Atlas 上下文）。
- 在输入框中输入 `@` 自动补全已加载图层，用 `Ctrl+V` 粘贴截图（点击图片或附件标签可查看全尺寸预览），并通过底部的动态上下文窗口指示器和 **Compact** 按钮压缩长对话。
- 随时在 **Local Agent CLI**、个人 API 密钥或离线 **Ollama**（`http://localhost:11434/v1`）之间切换，系统会自动从当前对话历史执行 **Context Handoff**；点击顶部 **Report a Bug** 可提交 GitHub Issue 或使用 **Copy Debug Info**。
- 打开 **Settings** 可管理 **Users**（`memory.md` 配置文件）、**Light/Dark** 主题、**13 种界面语言** 以及 **8 个可折叠主题的 Help 帮助**。

---
[← Back to main README](../../README.md) · **Author:** [APT.Spaces](https://github.com/apt-spaces) · **License:** GPL-3.0
