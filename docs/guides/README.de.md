# AIGIS Kurzanleitung (v1.5.1)

AIGIS ist ein Open-Source-KI-Plugin von **APT.Spaces** für **QGIS 3.40–3.44+** (Qt5 und Qt6). Sie können Layer per `@mention`-Autovervollständigung prüfen, Processing-Werkzeuge ausführen, Basemaps laden, OpenStreetMap-Daten abrufen, GeoPackage oder PostGIS per SQL abfragen, direkt im Print Layout Designer arbeiten und Ihre Arbeitsgewohnheiten in persönlichen `memory.md`-Profilen speichern.

## Installation
Laden Sie `dist/aigis-1.5.1.zip` herunter (oder erstellen Sie das Paket), öffnen Sie QGIS → *Erweiterungen → Erweiterungen verwalten und installieren → Aus ZIP installieren* und aktivieren Sie **AIGIS**.

## Kurzeinführung
- Klicken Sie auf das **AIGIS**-Symbol in der QGIS-Werkzeugleiste oder direkt in der Werkzeugleiste des **Print Layout Designers** – beide Fenster teilen sich Backend, Verlauf sowie den aktuellen Layout- und Atlas-Kontext.
- Tippen Sie `@` im Eingabefeld für die Layer-Autovervollständigung, fügen Sie Screenshots mit `Ctrl+V` ein (Klick auf Bild oder Anhang öffnet die Vollbild-Vorschau) und behalten Sie unten die dynamische Kontextfenster-Anzeige samt **Compact**-Button zum Verdichten langer Chats im Blick.
- Wechseln Sie jederzeit zwischen **Local Agent CLI**, eigenem API-Key oder lokalem **Ollama** (`http://localhost:11434/v1`) mit nahtlosem **Context Handoff** aus dem aktiven Verlauf; über das Käfer-Symbol im Header (**Report a Bug**) öffnen Sie ein GitHub-Issue oder nutzen **Copy Debug Info**.
- Öffnen Sie **Settings**, um Multi-User-Profile (`memory.md`), **Light/Dark**-Themes, **13 UI-Sprachen** und die **8 aufklappbaren Hilfethemen** zu verwalten.

---
[← Back to main README](../../README.md) · **Author:** [APT.Spaces](https://github.com/apt-spaces) · **License:** GPL-3.0
