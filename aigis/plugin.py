"""Core plugin lifecycle management for AIGIS."""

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
from .storage.memory_store import MemoryStore
from .storage.settings import load_config
from .tools.core_mutate import register_core_mutate_tools
from .tools.core_read import register_core_read_tools
from .tools.executor import ToolExecutor
from .tools.journal import TaskJournal
from .tools.memory_tools import register_memory_tools
from .tools.processing_tools import register_processing_tools
from .tools.registry import ToolRegistry
from .ui.dock import AigisDock
from .ui.history_dialog import HistoryDialog
from .ui.icons import brand_icon
from .ui.layout_dock import AigisLayoutDock, describe_layout_context
from .ui.native_notify import _cleanup_tray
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
        self._designer_hosts: list[dict] = []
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

    def _open_settings(self, initial_tab: int = 0) -> None:
        old_cfg = load_config()
        mem_store = MemoryStore()
        old_user = mem_store.active_user()
        old_user_slug = old_user["slug"] if old_user else ""
        old_mem_text = mem_store.read_memory()
        old_auto_learn = mem_store.auto_learn_enabled()

        url = self.mcp_server.url if self.mcp_server else ""
        conn_path = self.mcp_server.connection_file_path if self.mcp_server else ""
        dlg = SettingsDialog(
            mcp_url=url,
            conn_file_path=conn_path,
            parent=self.iface.mainWindow(),
            initial_tab=int(initial_tab) if isinstance(initial_tab, int) else 0,
        )
        if dlg.exec():
            new_cfg = load_config()
            self._sync_translator()
            new_user = mem_store.active_user()
            new_user_slug = new_user["slug"] if new_user else ""
            new_mem_text = mem_store.read_memory()
            new_auto_learn = mem_store.auto_learn_enabled()

            if self._backend_signature(old_cfg) != self._backend_signature(new_cfg):
                if self.backend is not None:
                    self.backend.stop()
                self.backend = self._create_backend()
                if self.dock is not None:
                    self.dock.set_backend(self.backend)
                    service_changed = (
                        old_cfg.backend != new_cfg.backend
                        or old_cfg.acp_preset != new_cfg.acp_preset
                        or old_cfg.byok_provider != new_cfg.byok_provider
                        or old_cfg.byok_base_url != new_cfg.byok_base_url
                    )
                    self.dock.apply_history_handoff(announce=service_changed)
            elif (
                old_user_slug != new_user_slug
                or old_mem_text != new_mem_text
                or old_auto_learn != new_auto_learn
            ):
                if self.backend is not None and hasattr(
                    self.backend, "refresh_system_prompt"
                ):
                    self.backend.refresh_system_prompt()
            if self.dock is not None:
                self.dock.retranslate_ui()
                self.dock.apply_theme()
                if hasattr(self.dock, "refresh_welcome_animation"):
                    self.dock.refresh_welcome_animation()
            for entry in self._designer_hosts:
                host = entry.get("host")
                if host is not None:
                    host.retranslate_ui()
                    host.apply_theme()

    def _open_history(self) -> None:
        if self.history_store is None:
            return
        dlg = HistoryDialog(self.history_store, parent=self.iface.mainWindow())
        if dlg.exec() and dlg.selected_session_id and self.dock is not None:
            self.dock.load_history_session(dlg.selected_session_id)

    def _active_layer(self):
        try:
            return self.iface.activeLayer()
        except Exception:
            return None

    def _toggle_dock(self, checked: bool = False) -> None:
        if self.dock is None:
            return
        if checked:
            self.dock.show()
            self.dock.raise_()
        else:
            self.dock.hide()

    def _on_dock_visibility_changed(self, visible: bool) -> None:
        if self.action is None:
            return
        self.action.blockSignals(True)
        self.action.setChecked(bool(visible))
        self.action.blockSignals(False)

    def _on_designer_opened(self, designer) -> None:
        if designer is None or self.dock is None:
            return
        for existing in list(self._designer_hosts):
            if existing.get("designer") is designer:
                return
            try:
                if existing.get("designer").window() is designer.window():
                    return
            except Exception:
                pass

        try:
            win = designer.window()
        except Exception:
            win = None
        if win is None:
            win = self.iface.mainWindow()

        action = QAction(brand_icon(), self.tr("AIGIS"), win)
        action.setObjectName("AigisLayoutAction")
        action.setToolTip(self.tr("Open AIGIS assistant in this Print Layout"))
        action.setCheckable(True)
        action.setVisible(True)

        toolbar = None
        created_toolbar = False
        for tb_getter in ("layoutToolbar", "actionsToolbar", "navigationToolbar"):
            try:
                getter = getattr(designer, tb_getter, None)
                if callable(getter):
                    candidate = getter()
                    if candidate is not None:
                        toolbar = candidate
                        break
            except Exception as exc:
                log(f"Layout designer {tb_getter}() failed: {exc}")

        if toolbar is not None:
            try:
                toolbar.addAction(action)
            except Exception as exc:
                log(f"Failed adding AIGIS action to layout toolbar: {exc}")
                toolbar = None
        elif win is not None and hasattr(win, "addToolBar"):
            try:
                toolbar = win.addToolBar("AIGIS")
                if toolbar is not None:
                    toolbar.setObjectName("AigisLayoutToolbar")
                    toolbar.addAction(action)
                    toolbar.show()
                    created_toolbar = True
            except Exception as exc:
                log(f"Failed creating fallback AIGIS layout toolbar: {exc}")
                toolbar = None

        menu = None
        for menu_getter in ("layoutMenu", "viewMenu"):
            try:
                getter = getattr(designer, menu_getter, None)
                if callable(getter):
                    candidate = getter()
                    if candidate is not None:
                        candidate.addAction(action)
                        menu = candidate
                        break
            except Exception as exc:
                log(f"Layout designer {menu_getter}() failed: {exc}")

        host = AigisLayoutDock(win)
        host.set_drop_handler(self.dock.stage_attachment)
        dock_added = False
        try:
            designer.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, host)
            dock_added = True
        except Exception as exc:
            log(f"designer.addDockWidget failed: {exc}")
        if not dock_added and win is not None and hasattr(win, "addDockWidget"):
            try:
                win.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, host)
                dock_added = True
            except Exception as exc:
                log(f"Fallback win.addDockWidget failed: {exc}")
        host.hide()

        def _activate_host(h=host, d=designer, act=action) -> None:
            if self.dock is None:
                return
            h.show()
            h.raise_()
            self.dock.borrow_container_to(
                h, lambda ds=d: describe_layout_context(ds)
            )
            act.blockSignals(True)
            act.setChecked(True)
            act.blockSignals(False)

        def _on_action_triggered(checked: bool = False, h=host) -> None:
            if self.dock is None:
                return
            if checked:
                _activate_host()
            else:
                if self.dock._borrower is h:
                    self.dock.reclaim_container()
                h.hide()

        def _on_host_closed(h=host, act=action) -> None:
            if self.dock is not None and self.dock._borrower is h:
                self.dock.reclaim_container()
            act.blockSignals(True)
            act.setChecked(False)
            act.blockSignals(False)

        def _on_bring_here() -> None:
            _activate_host()

        def _on_host_visibility_changed(visible: bool, h=host, d=designer, act=action) -> None:
            act.blockSignals(True)
            act.setChecked(bool(visible))
            act.blockSignals(False)
            if visible and self.dock is not None and self.dock._borrower is not h:
                self.dock.borrow_container_to(
                    h, lambda ds=d: describe_layout_context(ds)
                )

        action.triggered.connect(_on_action_triggered)
        host.closed.connect(_on_host_closed)
        host.bringHereRequested.connect(_on_bring_here)
        host.visibilityChanged.connect(_on_host_visibility_changed)

        self._designer_hosts.append(
            {
                "designer": designer,
                "action": action,
                "host": host,
                "toolbar": toolbar,
                "created_toolbar": created_toolbar,
                "menu": menu,
            }
        )
        ctx = describe_layout_context(designer)
        log(f"AIGIS attached to Print Layout Designer ({ctx or 'untitled'})")

    def _cleanup_designer_entry(self, entry: dict) -> None:
        designer = entry.get("designer")
        action = entry.get("action")
        host = entry.get("host")
        toolbar = entry.get("toolbar")
        created_toolbar = bool(entry.get("created_toolbar"))
        menu = entry.get("menu")

        if self.dock is not None and host is not None and self.dock._borrower is host:
            self.dock.reclaim_container()

        if menu is not None and action is not None:
            try:
                menu.removeAction(action)
            except Exception:
                pass

        if toolbar is not None and action is not None:
            try:
                toolbar.removeAction(action)
            except Exception:
                pass
            if created_toolbar:
                try:
                    toolbar.deleteLater()
                except Exception:
                    pass
        elif designer is not None and action is not None:
            try:
                tb = designer.layoutToolbar()
                if tb is not None:
                    tb.removeAction(action)
            except Exception:
                pass

        if host is not None:
            if designer is not None:
                try:
                    designer.removeDockWidget(host)
                except Exception:
                    pass
            try:
                host.deleteLater()
            except Exception:
                pass

        if action is not None:
            try:
                action.deleteLater()
            except Exception:
                pass

    def _on_designer_will_be_closed(self, designer) -> None:
        remaining: list[dict] = []
        target_win = None
        try:
            target_win = designer.window()
        except Exception:
            target_win = None

        for entry in self._designer_hosts:
            d = entry.get("designer")
            same = d is designer
            if not same and target_win is not None:
                try:
                    same = d.window() is target_win
                except Exception:
                    same = False
            if same:
                self._cleanup_designer_entry(entry)
            else:
                remaining.append(entry)
        self._designer_hosts = remaining

    def initGui(self):
        """Register toolbar icon, plugin menu entry, MCP/ACP/BYOK bridges, and dock."""
        self._sync_translator()

        self.registry = ToolRegistry()
        self.journal = TaskJournal()
        register_core_read_tools(self.registry, self.iface)
        register_memory_tools(self.registry)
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

        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu(self.tr("&AIGIS"), self.action)

        self.dock = AigisDock(self.iface.mainWindow())
        self.dock.set_active_layer_provider(self._active_layer)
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
        if hasattr(self.dock, "settingsTabRequested"):
            self.dock.settingsTabRequested.connect(self._open_settings)
        self.dock.historyRequested.connect(self._open_history)

        self.iface.addDockWidget(
            Qt.DockWidgetArea.RightDockWidgetArea,
            self.dock,
        )
        self.dock.hide()

        self.action.triggered.connect(self._toggle_dock)
        self.dock.visibilityChanged.connect(self._on_dock_visibility_changed)

        try:
            self.iface.layoutDesignerOpened.connect(self._on_designer_opened)
            self.iface.layoutDesignerWillBeClosed.connect(
                self._on_designer_will_be_closed
            )
        except Exception as exc:
            log(f"Layout designer signals unavailable: {exc}")
        try:
            existing_designers = self.iface.openLayoutDesigners()
            if isinstance(existing_designers, (list, tuple)):
                for designer in existing_designers:
                    self._on_designer_opened(designer)
        except Exception as exc:
            log(f"Failed inspecting open layout designers: {exc}")

        log("AIGIS loaded")

    def unload(self):
        """Stop bridges and remove menu entry, toolbar icon, and dock widget."""
        _cleanup_tray()
        try:
            self.iface.layoutDesignerOpened.disconnect(self._on_designer_opened)
        except Exception:
            pass
        try:
            self.iface.layoutDesignerWillBeClosed.disconnect(
                self._on_designer_will_be_closed
            )
        except Exception:
            pass

        for entry in list(self._designer_hosts):
            self._cleanup_designer_entry(entry)
        self._designer_hosts.clear()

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
                self.action.triggered.disconnect(self._toggle_dock)
            except (RuntimeError, TypeError):
                pass
            self.iface.removePluginMenu(self.tr("&AIGIS"), self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None

        if self.translator is not None:
            app = QCoreApplication.instance()
            if app is not None:
                app.removeTranslator(self.translator)
            self.translator = None

        if self.dock is not None:
            try:
                self.dock.visibilityChanged.disconnect(self._on_dock_visibility_changed)
            except (RuntimeError, TypeError):
                pass
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None

        log("AIGIS unloaded")
