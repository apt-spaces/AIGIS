"""QGIS plugin entry point for AIGIS."""


def classFactory(iface):
    """Instantiate and return the AIGIS plugin."""
    from .plugin import AigisPlugin

    return AigisPlugin(iface)
