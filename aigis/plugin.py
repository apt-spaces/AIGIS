"""Core plugin lifecycle management for AIGIS."""

import logging
import os
from qgis.PyQt.QtCore import QCoreApplication, Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction
from qgis.core import QgsApplication, QgsProject

from .agent.byok_agent import ByokAgent
from .bridge.acp_client import AcpClient
from .bridge.mcp_server import McpServer
from .carto import register_cartography_tools
from .connectors import register_connector_tools
from .db import register_database_tools
from .i18n import JsonTranslator, resolve_language
from .plugins3p import register_plugin3p_tools
from .scripting import register_scripting_tools
from .storage.history import HistoryStore
from .storage.settings import load_config
from .tools.core_mutate import register_core_mutate_tools
from .tools.core_read import register_core_read_tools
from .tools.executor import ToolExecutor
from .tools.journal import TaskJournal
from .tools.processing_tools import register_processing_tools
from .tools.registry import ToolRegistry
from .ui.dock import AigisDock
from .ui.history_dialog import HistoryDialog
from .ui.icons import brand_icon
from .ui.settings_dialog import SettingsDialog
from .utils.log import log


class AigisPlugin:
    """Main QGIS plugin class managing toolbar action, menu, dock, and bridges."""

    def __init__(self, iface):
        self.iface = iface
        self.dock = None
        self.action = None
        self.registry = None
        self.journal = None
        self.executor = None
        self.processing_controller = None
        self.mcp_server = None
        self.backend = None
        self.history_store = None
        self.translator = None
        self.plugin_dir = os.path.dirname(__file__)

    def tr(self, message: str) -> str:
        """Translate a UI string using Qt's translation system."""
        return QCoreApplication.translate("AigisPlugin", message)

    def _project_cwd(self) -> str:
        proj_file = QgsProject.instance().fileName()
        if proj_file:
            proj_dir = os.path.dirname(proj_file)
            if os.path.isdir(proj_dir):
                return proj_dir
        return os.path.expanduser("~")

    def _create_backend(self):
        cfg = load_config()
        if cfg.backend == "byok":
            return ByokAgent(self.executor)
        return AcpClient(registry=self.registry)

    def _sync_translator(self) -> None:
        app = QCoreApplication.instance()
        if app is None:
            return
        if self.translator is not None:
            app.removeTranslator(self.translator)
            self.translator = None
        lang = resolve_language()
        if lang != "en":
            self.translator = JsonTranslator(lang_code=lang, parent=app)
            app.installTranslator(self.translator)

    @staticmethod
    def _backend_signature(cfg) -> tuple:
        return (
            cfg.backend,
            cfg.acp_preset,
            cfg.acp_command,
            cfg.acp_args,
            cfg.byok_provider,
            cfg.byok_base_url,
            cfg.byok_model,
            cfg.temperature,
            cfg.max_steps,
            cfg.response_style,
            cfg.compact_threshold_tokens,
        )

    def _open_settings(self) -> None:
        old_cfg = load_config()
        url = self.mcp_server.url if self.mcp_server else ""
        conn_path = self.mcp_server.connection_file_path if self.mcp_server else ""
        dlg = SettingsDialog(
            mcp_url=url,
            conn_file_path=conn_path,
            parent=self.iface.mainWindow(),
        )
        if dlg.exec():
            new_cfg = load_config()
            self._sync_translator()
            if self._backend_signature(old_cfg) != self._backend_signature(new_cfg):
                if self.backend is not None:
                    self.backend.stop()
                self.backend = self._create_backend()
                if self.dock is not None:
                    self.dock.set_backend(self.backend)
            if self.dock is not None:
                self.dock.retranslate_ui()
                self.dock.apply_theme()

    def _open_history(self) -> None:
        if self.history_store is None:
            return
        dlg = HistoryDialog(self.history_store, parent=self.iface.mainWindow())
        if dlg.exec() and dlg.selected_session_id and self.dock is not None:
            self.dock.load_history_session(dlg.selected_session_id)

    def initGui(self):
        """Register toolbar icon, plugin menu entry, MCP/ACP/BYOK bridges, and dock."""
        self._sync_translator()

        self.registry = ToolRegistry()
        self.journal = TaskJournal()
        register_core_read_tools(self.registry, self.iface)
        register_core_mutate_tools(self.registry, self.iface, self.journal)
        self.processing_controller = register_processing_tools(
            self.registry, self.iface, self.journal
        )
        register_connector_tools(self.registry, self.iface, self.journal)
        register_database_tools(self.registry, self.iface, self.journal)
        register_cartography_tools(self.registry, self.iface, self.journal)
        register_scripting_tools(
            self.registry, self.iface, self.journal, self.processing_controller
        )
        register_plugin3p_tools(self.registry, self.iface, self.journal)

        self.executor = ToolExecutor(self.registry)
        self.mcp_server = McpServer(self.executor)
        port = self.mcp_server.start()
        log(f"MCP server listening on 127.0.0.1:{port}")

        settings_dir = QgsApplication.qgisSettingsDirPath() or os.path.expanduser("~")
        db_path = os.path.join(settings_dir, "aigis", "aigis.db")
        self.history_store = HistoryStore(db_path)

        self.backend = self._create_backend()

        self.action = QAction(
            brand_icon(),
            self.tr("AIGIS"),
            self.iface.mainWindow(),
        )
        self.action.setCheckable(True)
        self.action.setShortcut("Ctrl+Alt+G")
        self.action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)

        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu(self.tr("&AIGIS"), self.action)
        try:
            self.iface.registerMainWindowAction(self.action, "Ctrl+Alt+G")
        except Exception as exc:
            logging.getLogger(__name__).debug("Shortcut registration skipped: %s", exc)

        self.dock = AigisDock(self.iface.mainWindow())
        self.dock.attach_backend(
            self.backend,
            self.executor,
            self.mcp_server,
            journal=self.journal,
            registry=self.registry,
            processing_controller=self.processing_controller,
            history_store=self.history_store,
            cwd_provider=self._project_cwd,
        )
        self.dock.settingsRequested.connect(self._open_settings)
        self.dock.historyRequested.connect(self._open_history)

        self.iface.addDockWidget(
            Qt.DockWidgetArea.RightDockWidgetArea,
            self.dock,
        )
        self.dock.hide()

        self.action.toggled.connect(self.dock.setVisible)
        self.dock.visibilityChanged.connect(self.action.setChecked)

        log("AIGIS loaded")

    def unload(self):
        """Stop bridges and remove menu entry, toolbar icon, and dock widget."""
        if self.backend is not None:
            self.backend.stop()
            self.backend = None

        if self.mcp_server is not None:
            self.mcp_server.stop()
            self.mcp_server = None

        self.executor = None
        self.processing_controller = None
        self.history_store = None
        self.journal = None
        self.registry = None

        if self.action is not None:
            try:
                self.iface.unregisterMainWindowAction(self.action)
            except Exception as exc:
                logging.getLogger(__name__).debug("Shortcut unregister skipped: %s", exc)
            self.iface.removePluginMenu(self.tr("&AIGIS"), self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None

        if self.translator is not None:
            app = QCoreApplication.instance()
            if app is not None:
                app.removeTranslator(self.translator)
            self.translator = None

        if self.dock is not None:
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None

        log("AIGIS unloaded")
