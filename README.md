<p align="center">
  <img src="aigis/icons/aigis-logo-emblem.png" width="250" alt="AIGIS Logo">
</p>

# AIGIS

**AIGIS** is an AI assistant plugin built for **QGIS 3.40–3.44+** (Qt5 and Qt6 ready). It adds a chat sidebar inside QGIS so you can inspect projects, run Processing algorithms, load basemaps, download OpenStreetMap features, query GeoPackage or PostGIS databases, build Print Layouts, and run guarded PyQGIS scripts — with **1-click Undo** and no subscription fees.

**Author:** [APT.Spaces](https://github.com/apt-spaces) • **License:** [GPL-3.0](LICENSE)

---

## Guides in Other Languages

Read the quick-start & installation guide in your preferred language:

[Indonesia](docs/guides/README.id.md) · [Español](docs/guides/README.es.md) · [Português (Brasil)](docs/guides/README.pt_BR.md) · [Français](docs/guides/README.fr.md) · [Deutsch](docs/guides/README.de.md) · [Italiano](docs/guides/README.it.md) · [简体中文](docs/guides/README.zh_CN.md) · [日本語](docs/guides/README.ja.md) · [한국어](docs/guides/README.ko.md) · [ไทย](docs/guides/README.th.md) · [Bahasa Melayu](docs/guides/README.ms.md) · [Tiếng Việt](docs/guides/README.vi.md)

---

## What It Does

- **Inspect & edit layers:** Check CRS, fields, and feature samples; create scratch layers, rename, reproject, or calculate fields.
- **Dynamic Processing tools:** Search hundreds of QGIS Processing algorithms (`native:*`, GDAL, etc.) by plain description and run multi-step workflows.
- **Open data & basemaps:** Load XYZ basemaps (Esri, OSM, OpenTopoMap, Carto), download OpenStreetMap features via Overpass, search STAC imagery, or connect WMS/WFS/CKAN.
- **Databases & SQL:** Run read-only `SELECT` queries, guarded SQL writes, CSV/table joins, and QGIS Virtual Layers.
- **Cartography & Print Layouts:** Apply graduated/categorized symbology, add labels, build A4/A3/A2 layouts, and export PDF or PNG with inline chat previews.
- **Safety & 1-Click Undo:** Destructive actions (`remove_layer`, `delete_field`, SQL writes, PyQGIS scripts) always ask for **Approve / Reject** first. Every reversible task can be rolled back with one click on `↩`.
- **Flexible AI Backends:**
  - **Local Agent CLI (no API key):** Works with Antigravity (`agy acp`), Claude Code, Codex, or GitHub Copilot (`copilot --acp`).
  - **Direct API Key / Local AI:** Supports Gemini, OpenAI, Anthropic, or completely offline models via **Ollama** / **LM Studio** (`http://localhost:11434/v1`).

---

## Interface Preview

| Welcome (Light) | Active Chat & Preview (Dark) |
| :---: | :---: |
| ![Welcome Light](docs/screenshots/01_welcome_light.png) | ![Chat Flow Dark](docs/screenshots/04_chat_flow_dark.png) |

---

## Installation

### Option 1: Install from ZIP (Recommended)
1. Download or build `dist/aigis-1.4.1.zip`.
2. Open QGIS → **Plugins → Manage and Install Plugins → Install from ZIP**.
3. Select the ZIP file, click **Install Plugin**, and enable **AIGIS** under **Installed**.

### Option 2: Link Directly for Development (Windows)
```powershell
git clone https://github.com/apt-spaces/AIGIS.git
cd AIGIS
powershell -ExecutionPolicy Bypass -File scripts\deploy.ps1
```
Restart QGIS, then enable **AIGIS** in **Plugins → Manage and Install Plugins**.

---

## Quick Usage

1. Click the **AIGIS** icon in the QGIS toolbar to open the sidebar.
2. Pick a model and permission mode (`Review`, `Default`, `Auto`, `Turbo`) from the bottom bar, or open **⚙ Settings** to choose:
   - **Local Agent CLI** (default: Antigravity, Claude Code, Codex, or GitHub Copilot), or
   - **API-Key / Local AI** (enter your API key, or point Base URL to `http://localhost:11434/v1` for offline Ollama).
3. Type a request, paste a screenshot with `Ctrl+V`, attach a layer file, or click one of the starter prompts:
   - *"What layers are loaded in this project?"*
   - *"Add esri_world_imagery basemap"*
   - *"Create a 50m buffer around rivers and save as a temporary layer"*
4. Use **◷ History** to reopen previous conversations, **↩** to undo the last task, or **Cancel / ■ Stop** anytime to halt a running task.

---

## Documentation

- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) — Full user manual
- [docs/UI_UX_DESIGN.md](docs/UI_UX_DESIGN.md) — UI/UX design & screenshot gallery
- [docs/TOOLS_REFERENCE.md](docs/TOOLS_REFERENCE.md) — Available tools and prompt examples
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — Common fixes, offline Ollama setup, and testing
- [docs/CHANGELOG.md](docs/CHANGELOG.md) — Release notes


//tana
