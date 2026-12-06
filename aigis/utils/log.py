"""Logging helper for AIGIS."""

from qgis.core import Qgis, QgsMessageLog

TAG = "AIGIS"


def log(msg, level=Qgis.MessageLevel.Info):
    """Write a message to the QGIS message log under the AIGIS tab."""
    QgsMessageLog.logMessage(str(msg), TAG, level)
