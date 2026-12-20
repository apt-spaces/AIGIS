# Guide rapide AIGIS (v1.5.1)

AIGIS est une extension IA open source développée par **APT.Spaces** pour **QGIS 3.40–3.44+** (compatible Qt5 et Qt6). Elle permet d’inspecter des couches via l’autocomplétion `@mention`, lancer des traitements Processing, charger des fonds de carte, télécharger des données OpenStreetMap, exécuter des requêtes SQL sur GeoPackage ou PostGIS, travailler dans Print Layout Designer et conserver vos préférences dans des profils `memory.md` multi-utilisateurs.

## Installation
Téléchargez ou compilez `dist/aigis-1.5.1.zip`, ouvrez QGIS → *Extensions → Installer/Gérer les extensions → Installer depuis un ZIP*, puis activez **AIGIS**.

## Utilisation rapide
- Cliquez sur l’icône **AIGIS** dans la barre d’outils de QGIS ou dans la barre d’outils de **Print Layout Designer** : les deux fenêtres partagent le même moteur, l’historique et le contexte actif de mise en page et d’Atlas.
- Tapez `@` dans la zone de saisie pour auto-compléter les couches chargées, collez des captures avec `Ctrl+V` (cliquez sur une image ou une pièce jointe pour l’aperçu plein format) et suivez l’indicateur dynamique de fenêtre de contexte avec le bouton **Compact** pour résumer les longues discussions.
- Changez de fournisseur à tout moment (**Local Agent CLI**, clé API personnelle ou **Ollama** hors ligne sur `http://localhost:11434/v1`) avec **Context Handoff** automatique depuis votre historique actif, et utilisez le menu **Report a Bug** dans l’en-tête pour ouvrir un ticket GitHub ou copier les diagnostics via **Copy Debug Info**.
- Ouvrez **Settings** pour gérer les profils **Users** (`memory.md`), les thèmes **Light/Dark**, les **13 langues** d’interface et l’**aide repliable en 8 rubriques**.

---
[← Back to main README](../../README.md) · **Author:** [APT.Spaces](https://github.com/apt-spaces) · **License:** GPL-3.0
