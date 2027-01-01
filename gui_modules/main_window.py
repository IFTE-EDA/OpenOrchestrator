# gui_modules/main_window.py

# --- Standard Library Imports ---
import sys
import os
import json

# --- Third-Party Imports (PySide6) ---
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QLineEdit,
    QWidget,
    QVBoxLayout,
    QLabel,
    QMessageBox
)
from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon

# --- Local Module Imports ---
from communication_modules.event_bus import EventBus
from communication_modules.event_inspector import EventInspector
from gui_modules.config_manager import ConfigManager
from gui_modules.log_console import LogConsoleWidget
from gui_modules.menu_builder import MenuBuilder
from gui_modules.tool_controller import ToolController


class MainWindow(QMainWindow):
    """
    Central UI Hub for OpenOrchestrator.
    Acts primarily as a view container and event router.
    """

    def __init__(self, event_bus=None):
        super().__init__()

        # ==========================================
        # 1. WINDOW CONFIGURATION
        # ==========================================
        self.setWindowTitle("OpenOrchestrator - Multi-Bus Monitor")
        self.setMinimumSize(1000, 700)
        self.setWindowIcon(QIcon("gui_modules/resources/LogoIFTE_weiss.svg"))
        self._base_dir = sys.path[0]

        # ==========================================
        # 2. CORE STATE & INFRASTRUCTURE
        # ==========================================
        self.config_manager = ConfigManager()
        self.config_manager.load_config()

        # Command Line Execution Namespace
        self.exec_namespace = {}
        self.exec_namespace_method_descriptions = {}

        # Event Bus & Orchestrator Logic
        self.event_bus = event_bus if event_bus else EventBus()

        # Track the latest extracted data for the Data Viewer
        self.latest_schematic_data = None
        self.latest_layout_data = None
        self.last_data_source = None

        # ==========================================
        # 3. UI COMPONENTS
        # ==========================================
        # Menus & Status Bar
        self.menu_builder = MenuBuilder(self)
        self.menu_builder.build_menus()
        self._setup_status_bar()

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)

        # Log Console (Multi-Tab Output)
        tab_names = [
            "General",
            "System",
            "Event Bus",
            "Action Bus",
            "KLayout",
            "Xschem",
            "LVS",
        ]
        self.log_console = LogConsoleWidget(tab_names, lambda: self.is_heartbeat_muted)
        layout.addWidget(self.log_console)

        # CLI Input Field
        self.input_field = QLineEdit()
        self.input_field.setPlaceholderText(
            "Enter command (e.g., kl_launch()) or Python code..."
        )
        self.input_field.returnPressed.connect(self.handle_input)
        layout.addWidget(self.input_field)

        # ==========================================
        # 4. SUB-MANAGERS & CONTROLLERS
        # ==========================================
        self.tool_controller = ToolController(self)

        self.inspector = EventInspector(self, self.event_bus)

        # ==========================================
        # 5. EVENT WIRING & TIMERS
        # ==========================================
        self.event_bus.event_signal.connect(self.central_event_dispatcher)

        # Keep-Alive Heartbeat Timer
        self.heartbeat_timer = QTimer(self)
        self.heartbeat_timer.timeout.connect(
            lambda: self.event_bus.publish_event("ui", "HEARTBEAT_REQUEST", {})
        )
        self.heartbeat_timer.start(1000)

        # Initial Ready Message
        self.append_to_tab(
            "General", "OpenOrchestrator Ready. Use menus or CLI to interact."
        )

    # ==========================================
    # LIFECYCLE OVERRIDES
    # ==========================================
    def closeEvent(self, event):
        """Ensures all child processes and tool interfaces shut down cleanly."""
        if self.tool_controller.library_manager:
            self.tool_controller.library_manager.close()
        if self.inspector:
            self.inspector.shutdown_interfaces()
        if self.tool_controller.data_viewer:
            self.tool_controller.data_viewer.close()
        event.accept()

    # ==========================================
    # EVENT DISPATCHING & DATA HANDLING
    # ==========================================
    def central_event_dispatcher(self, source, event_type, payload):
        """Routes global events to their specific UI handlers."""

        if event_type == "DESIGN_DUMP":
            self.handle_design_data(source, payload)
        if event_type == "HEARTBEAT_REPORT":
            self._update_leds(source, event_type, payload)

        # Intercept LVS structured reports directly from the EventBus
        if event_type == "LVS_FINISHED":
            success = payload.get("success", False)
            report_path = payload.get("report_path")
            message = payload.get("message", "LVS Execution Complete.")
            self.tool_controller.on_lvs_finished(success, report_path, message)

        if (source == "klayout" and event_type == "CMD_RESULT" and isinstance(payload, dict) and payload.get("operation") == "notify_instances"):
            skipped = payload.get("skipped")

            if skipped > 0:
                names = "\n".join(f"- {n}" for n in payload.get("skipped_names", []))
                QMessageBox.warning(self, "WARNING", f"Instances not generated: {skipped}.\n{names}\n\nNAME CONFLICT: Please check config, whether cells are mapped.")

    def handle_design_data(self, origin, payload):
        """Processes and formats incoming JSON design dumps from the tools."""
        self.last_data_source = origin

        # Determine the correct tab based on the origin
        target_tab = (
            "KLayout"
            if origin == "klayout"
            else "Xschem" if origin == "xschem" else "General"
        )

        header = f"=== Received {origin.upper()} Design Data ==="
        self.append_to_tab(target_tab, f"\n{header}")

        if isinstance(payload, dict):
            if "instances" in payload:
                insts = payload["instances"]
                self.append_to_tab(target_tab, f"--- Instances ({len(insts)}) ---")
                for inst in insts:
                    self.append_to_tab(target_tab, json.dumps(inst, sort_keys=True))
            if "nets" in payload:
                nets = payload["nets"]
                self.append_to_tab(target_tab, f"--- Nets ({len(nets)}) ---")
            if "texts" in payload:
                texts = payload["texts"]
                self.append_to_tab(target_tab, f"--- Texts ({len(texts)}) ---")
        else:
            self.append_to_tab(target_tab, str(payload))

        self.append_to_tab(target_tab, "=" * len(header) + "\n")

        if origin == "klayout":
            self.latest_layout_data = payload
        elif origin == "xschem":
            self.latest_schematic_data = payload

    def handle_input(self):
        text = self.input_field.text().strip()
        if text:
            if text in self.exec_namespace_method_descriptions and not text.endswith(
                "()"
            ):
                text += "()"
            try:
                exec(text, self.exec_namespace)
            except Exception as e:
                self.append_to_tab("General", f"CLI Error: {e}")
            self.input_field.clear()

    # ==========================================
    # UI PROXIES: LOG CONSOLE
    # ==========================================
    def append_to_tab(self, tab_name, message):
        self.log_console.append_to_tab(tab_name, message)

    def copy_current_tab(self):
        self.log_console.copy_current_tab(self.append_to_tab)

    def clear_current_tab(self):
        self.log_console.clear_current_tab()

    # ==========================================
    # UI PROXIES: TOOL CONTROLLER & DIALOGS
    # ==========================================
    def launch_project(self):
        """Launches tools and immediately queues the project files to load."""
        self.append_to_tab("General", "Launching Current Project...")

        # 1. Dispatch the launch commands
        self.event_bus.publish_event(
            "ui", "USER_REQUEST", {"action": "kl_launch", "params": {}}
        )
        self.event_bus.publish_event(
            "ui", "USER_REQUEST", {"action": "xs_launch", "params": {}}
        )

        # 2. Immediately queue the load commands.
        # The interfaces will buffer these and flush them the moment the TCP connections drop in.
        self.load_project_layout()
        self.load_project_schematic()

    def show_data_viewer(self):
        self.tool_controller.show_data_viewer()

    def load_project_schematic(self):
        self.tool_controller.load_project_schematic()

    def load_project_layout(self):
        self.tool_controller.load_project_layout()

    def run_lvs_trigger(self):
        self.tool_controller.run_lvs_trigger()

    def load_config_dialog(self):
        self.tool_controller.load_config_dialog()

    def save_config_dialog(self):
        self.tool_controller.save_config_dialog()

    def open_design_dialog(self):
        self.tool_controller.open_design_dialog()

    def open_settings_dialog(self):
        self.tool_controller.open_settings_dialog()

    def show_library_manager(self):
        self.tool_controller.show_library_manager()

    # ==========================================
    # STATUS BAR & VISUAL INDICATORS
    # ==========================================
    def _setup_status_bar(self):
        self.status_bar = self.statusBar()

        self.red_icon = QIcon("gui_modules/resources/OpenOrchestrator_red.png")
        self.green_icon = QIcon("gui_modules/resources/OpenOrchestrator_green.png")

        self.klayout_led = QLabel()
        self.klayout_led.setPixmap(self.red_icon.pixmap(16, 16))
        self.status_bar.addPermanentWidget(QLabel("KLayout:"))
        self.status_bar.addPermanentWidget(self.klayout_led)

        self.xschem_led = QLabel()
        self.xschem_led.setPixmap(self.red_icon.pixmap(16, 16))
        self.status_bar.addPermanentWidget(QLabel("Xschem:"))
        self.status_bar.addPermanentWidget(self.xschem_led)

    def _update_leds(self, source, event_type, payload):
        if event_type == "HEARTBEAT_REPORT":
            # StdIo tools won't have a TCP socket flag to report
            is_ok = payload.get("process") and payload.get("tcp", True)
            icon = self.green_icon if is_ok else self.red_icon

            if source == "klayout":
                self.klayout_led.setPixmap(icon.pixmap(16, 16))
            elif source == "xschem":
                self.xschem_led.setPixmap(icon.pixmap(16, 16))

    @property
    def is_heartbeat_muted(self):
        return self.mute_heartbeat_action.isChecked()

    @property
    def base_dir(self):
        return self._base_dir


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
