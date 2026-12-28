<p align="center">
  <img src="aigis/icons/aigis-logo-emblem.png" width="250" alt="AIGIS Logo">
</p>

# AIGIS

**AIGIS** is an open-source GIS assistant plugin by [APT.Spaces](https://github.com/apt-spaces) for **QGIS 3.40–3.44+** (Qt5 and Qt6 ready). It runs as a dockable chat panel in the main QGIS window and inside Print Layout Designer windows, with no subscription fees or vendor lock-in.

**Author:** [APT.Spaces](https://github.com/apt-spaces) • **License:** [GPL-3.0](LICENSE)

---

## Guides in Other Languages

Read the quick-start guide in your language:

[Indonesia](docs/guides/README.id.md) · [Español](docs/guides/README.es.md) · [Português (Brasil)](docs/guides/README.pt_BR.md) · [Français](docs/guides/README.fr.md) · [Deutsch](docs/guides/README.de.md) · [Italiano](docs/guides/README.it.md) · [简体中文](docs/guides/README.zh_CN.md) · [日本語](docs/guides/README.ja.md) · [한국어](docs/guides/README.ko.md) · [ไทย](docs/guides/README.th.md) · [Bahasa Melayu](docs/guides/README.ms.md) · [Tiếng Việt](docs/guides/README.vi.md)

---

## What You Can Do

- **Work directly with project layers:** Inspect CRS, schemas, and attributes; type `@` or `/` in the chat box to insert colored atomic mention callouts for layers (`point`, `line`, `polygon`, `raster`, `layer`) and GIS skills that delete cleanly in a single Backspace, create scratch layers, reproject, or calculate fields.
- **Run QGIS Processing workflows:** Search `native:*`, GDAL, and other Processing algorithms by plain description, chain steps together, and export reusable `.model3` models.
- **Pull basemaps and open data:** Load XYZ basemaps (Esri, OSM, OpenTopoMap, Carto), download OpenStreetMap features through Overpass, search STAC imagery, or query WMS/WFS/CKAN portals.
- **Query databases and join tables:** Run SQL `SELECT` queries and safe table edits on GeoPackage or PostGIS, join CSV tables, and build QGIS Virtual Layers.
- **Style maps and work inside Print Layouts:** Apply categorized, graduated, or raster styles, configure labels, build A4/A3/A2 layouts, export PDF or PNG, and open the AIGIS panel directly inside Print Layout Designer windows with live layout and Atlas context.
- **Keep control over changes:** Review clear permission cards (`Read & Inspect`, `Reversible Project Edit`, `Code Execution`, and `Permanent Disk Change`, where permanent disk or data deletions always require manual approval even in `Turbo` mode), roll back reversible tasks with the header Undo button, and click any image attachment or preview thumbnail to inspect it at full size.
- **Remember your GIS habits:** Create personal user profiles with `memory.md` files (stored in your QGIS settings folder, separate from chat history) so AIGIS remembers your default CRS, naming rules, and styling preferences across sessions.
- **Track context usage and switch backends cleanly:** Click the circular **Context Window** progress ring in the composer action bar to view segmented token usage (`Instructions and tools`, `Conversation`, and `Free`) and trigger **Compact**, or carry active session context forward when switching between AI services.
- **Connect your own AI backend:**
  - **Local Agent CLI (no API key):** Works with Antigravity (`agy acp`), Claude Code, Codex, or GitHub Copilot (`copilot --acp`).
  - **Direct API Key / Local AI:** Connects to Gemini, OpenAI, Anthropic, or offline models through **Ollama** and **LM Studio** (`http://localhost:11434/v1`).

---

## Interface Preview

| Welcome (Light) | Active Chat & Preview (Dark) |
| :---: | :---: |
| ![Welcome Light](docs/screenshots/01_welcome_light.png) | ![Chat Flow Dark](docs/screenshots/04_chat_flow_dark.png) |

---

## Installation

### Option 1: Install from ZIP (Recommended)
1. Download or build `dist/aigis-1.6.0.zip`.
2. Open QGIS and go to **Plugins > Manage and Install Plugins > Install from ZIP**.
3. Pick `aigis-1.6.0.zip`, click **Install Plugin**, and enable **AIGIS** under **Installed**.

### Option 2: Link Directly for Development (Windows)
```powershell
git clone https://github.com/apt-spaces/AIGIS.git
cd AIGIS
powershell -ExecutionPolicy Bypass -File scripts\deploy.ps1
```
Restart QGIS, then enable **AIGIS** in **Plugins > Manage and Install Plugins**.

---

## Quick Usage

1. Click the **AIGIS** icon on the QGIS toolbar (or in a Print Layout Designer toolbar) to open the panel.
2. Pick a model/effort and permission mode (`Request Review`, `Default`, `Auto`, `Turbo`) in the single-row composer bar, or open **Settings** (with a collapsible `Ctrl+B` left sidebar and **About** page) to pick a backend, choose from 13 UI languages, switch Light/Dark themes, or set up a `Users` profile.
3. Type a request, type `@` to pick a layer, paste a screenshot with `Ctrl+V`, drag and drop a layer file, or click one of the starter prompts:
   - *"What layers are loaded in this project?"*
   - *"Add esri_world_imagery basemap"*
   - *"Create a 50m buffer around rivers and save as a temporary layer"*
4. Use **History** to reopen older SQLite sessions, **Undo** to revert the latest task, or the header bug icon to copy sanitized diagnostics or open a GitHub issue.

---

## Documentation

- [docs/USER_GUIDE.md](docs/USER_GUIDE.md): Full user manual
- [docs/UI_UX_DESIGN.md](docs/UI_UX_DESIGN.md): UI/UX design and screenshot gallery
- [docs/TOOLS_REFERENCE.md](docs/TOOLS_REFERENCE.md): Available tools and prompt examples
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md): Common fixes, offline Ollama setup, and testing
- [docs/CHANGELOG.md](docs/CHANGELOG.md): Release notes
