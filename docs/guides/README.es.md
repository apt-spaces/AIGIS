# Guía rápida de AIGIS (v1.5.1)

AIGIS es un complemento de IA de código abierto creado por **APT.Spaces** para **QGIS 3.40–3.44+** (compatible con Qt5 y Qt6). Permite inspeccionar capas con autocompletado `@mention`, ejecutar herramientas de Processing, cargar mapas base, descargar datos de OpenStreetMap, consultar GeoPackage o PostGIS con SQL, diseñar composiciones en Print Layout Designer y guardar sus preferencias en perfiles `memory.md` por usuario.

## Instalación
Descargue o genere `dist/aigis-1.5.1.zip`, abra QGIS → *Complementos → Administrar e instalar complementos → Instalar desde ZIP* y active **AIGIS**.

## Uso básico
- Pulse el icono de **AIGIS** en la barra de herramientas de QGIS o en la barra de **Print Layout Designer**; ambos paneles comparten el mismo backend, historial y contexto activo de diseño y Atlas.
- Escriba `@` en el cuadro de chat para autocompletar capas cargadas, pegue capturas con `Ctrl+V` (haga clic en cualquier imagen o chip adjunto para verla a tamaño completo) y controle el indicador dinámico de ventana de contexto con el botón **Compact** para resumir chats largos.
- Cambie de servicio en cualquier momento (**Local Agent CLI**, API key propia u **Ollama** sin conexión en `http://localhost:11434/v1`) con **Context Handoff** automático desde su historial activo, y use el icono de error en la cabecera (**Report a Bug**) para abrir un issue en GitHub o usar **Copy Debug Info**.
- Abra **Settings** para gestionar perfiles multiusuario (`memory.md`), tema **Light/Dark**, **13 idiomas** de interfaz y la sección de **Ayuda desplegable de 8 temas**.

---
[← Back to main README](../../README.md) · **Author:** [APT.Spaces](https://github.com/apt-spaces) · **License:** GPL-3.0
