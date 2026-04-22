import os
from PySide6.QtWidgets import QFileDialog

from gui_modules.config_manager import SettingsDialog, DesignFilesDialog
from gui_modules.data_viewer import DesignDataBrowser
from gui_modules.library_manager import LibraryManager


class ToolController:
    def __init__(self, main_window):
        self.mw = main_window
        # Take over managing these modeless child windows
        self.data_viewer = None
        self.library_manager = None

    def show_data_viewer(self):
        if self.data_viewer and self.data_viewer.isVisible():
            self.data_viewer.raise_()
            self.data_viewer.activateWindow()
            return

        layout_data = self.mw.latest_layout_data
        schematic_data = self.mw.latest_schematic_data

        if not layout_data and not schematic_data:
            self.mw.append_to_tab(
                "General", "Note: No design data extracted yet. Viewer will be empty."
            )

        self.data_viewer = DesignDataBrowser(
            layout_data, schematic_data, None, self.mw.event_bus, self.mw.inspector
        )
        self.data_viewer.finished.connect(self.on_viewer_closed)
        self.data_viewer.show()

    def on_viewer_closed(self):
        self.data_viewer = None

    def show_library_manager(self):
        if self.library_manager is None:
            self.library_manager = LibraryManager(self.mw, self.mw.event_bus)
        self.library_manager.show()
        self.library_manager.raise_()

    def load_project_schematic(self):
        path = self.mw.config_manager.get_design_file("schematic")
        if path:
            self.mw.append_to_tab(
                "General", f"Requesting Xschem load: {os.path.basename(path)}"
            )
            self.mw.event_bus.publish_event(
                "ui", "USER_REQUEST", {"action": "xs_load", "params": {"path": path}}
            )
        else:
            self.mw.append_to_tab("General", "No schematic file configured.")

    def load_project_layout(self):
        path = self.mw.config_manager.get_design_file("layout")
        if path:
            self.mw.append_to_tab(
                "General", f"Requesting KLayout open: {os.path.basename(path)}"
            )
            self.mw.event_bus.publish_event(
                "ui", "USER_REQUEST", {"action": "kl_open", "params": {"path": path}}
            )
        else:
            self.mw.append_to_tab("General", "No layout file configured.")

    def run_lvs_trigger(self):
        lvs_deck = self.mw.config_manager.get_tool_path("lvs_rule_deck")
        layout = self.mw.config_manager.get_design_file("layout")
        netlist = self.mw.config_manager.get_design_file("netlist")

        if not lvs_deck or not layout or not netlist:
            self.mw.append_to_tab("LVS", "Error: Missing LVS configuration paths.")
            return

        self.mw.append_to_tab("LVS", f"Requesting Agnostic LVS Run over Event Bus...")
        # [NEW] Dispatch via standard event request to trigger the new LVS interface
        self.mw.event_bus.publish_event(
            "ui",
            "USER_REQUEST",
            {
                "action": "lvs_run",
                "params": {
                    "layout_path": layout,
                    "netlist_path": netlist,
                    "lvs_deck_path": lvs_deck,
                },
            },
        )

    def open_design_dialog(self):
        dlg = DesignFilesDialog(self.mw.config_manager, self.mw)
        if dlg.exec():
            self.mw.append_to_tab("General", "Project files updated.")
            sch_path = self.mw.config_manager.get_design_file("schematic")
            layout_path = self.mw.config_manager.get_design_file("layout")
            if sch_path:
                self.mw.event_bus.publish_event(
                    "ui",
                    "USER_REQUEST",
                    {"action": "xs_load", "params": {"path": sch_path}},
                )
            if layout_path:
                self.mw.event_bus.publish_event(
                    "ui",
                    "USER_REQUEST",
                    {"action": "kl_open", "params": {"path": layout_path}},
                )

    def open_settings_dialog(self):
        dlg = SettingsDialog(self.mw.config_manager, self.mw)
        if dlg.exec():
            self.mw.append_to_tab("General", "Settings updated.")

    def load_config_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self.mw, "Load Config", "", "JSON Files (*.json)"
        )
        if path and self.mw.config_manager.load_config(path):
            self.mw.append_to_tab("General", f"Config loaded from {path}")

    def save_config_dialog(self):
        path, _ = QFileDialog.getSaveFileName(
            self.mw, "Save Config", "config.json", "JSON Files (*.json)"
        )
        if path:
            self.mw.config_manager.save_config(path)
            self.mw.append_to_tab("General", f"Config saved to {path}")

    def on_lvs_finished(self, success, report_path, message):
        self.mw.append_to_tab("LVS", message)
        if success and report_path and os.path.exists(report_path):
            self.mw.append_to_tab(
                "LVS",
                f"Pushing SDL database to KLayout: {os.path.basename(report_path)}",
            )
            self.mw.event_bus.publish_event(
                "ui",
                "USER_REQUEST",
                {"action": "kl_load_sdl", "params": {"lvsdb_path": report_path}},
            )
