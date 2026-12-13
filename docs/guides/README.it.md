# Guida rapida AIGIS (v1.5.0)

AIGIS è un plugin AI open source sviluppato da **APT.Spaces** per **QGIS 3.40–3.44+** (pronto per Qt5 e Qt6). Consente di ispezionare i layer con completamento automatico `@mention`, eseguire algoritmi Processing, caricare mappe di base, scaricare dati OpenStreetMap, interrogare GeoPackage o PostGIS tramite SQL, lavorare in Print Layout Designer e salvare le proprie preferenze nei profili multi-utente `memory.md`.

## Installazione
Scarica o compila `dist/aigis-1.5.0.zip`, apri QGIS → *Plugin → Gestisci e installa plugin → Installa da ZIP* e attiva **AIGIS**.

## Utilizzo rapido
- Clicca sull’icona **AIGIS** nella barra degli strumenti di QGIS o nella barra di **Print Layout Designer**: entrambe le finestre condividono lo stesso backend, la cronologia e il contesto attivo di layout e Atlas.
- Digita `@` nella chat per completare automaticamente i layer caricati, incolla screenshot con `Ctrl+V` (clicca su immagini o allegati per l’anteprima a dimensione reale) e controlla in basso l’indicatore dinamico della finestra di contesto con il pulsante **Compact** per sintetizzare le chat lunghe.
- Cambia servizio in qualsiasi momento (**Local Agent CLI**, chiave API personale o **Ollama** offline su `http://localhost:11434/v1`) con **Context Handoff** automatico dalla cronologia attiva; dal menu **Report a Bug** nell’intestazione puoi aprire una segnalazione GitHub o usare **Copy Debug Info**.
- Apri **Settings** per gestire i profili **Users** (`memory.md`), i temi **Light/Dark**, **13 lingue** dell’interfaccia e la guida **Help a 8 argomenti comprimibili**.

---
[← Back to main README](../../README.md) · **Author:** [APT.Spaces](https://github.com/apt-spaces) · **License:** GPL-3.0
