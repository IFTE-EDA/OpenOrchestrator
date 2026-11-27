import uuid
import os
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QFileDialog

from interfaces.klayout.orchestrator.klayout_interface import KLayoutInterface
from interfaces.xschem.orchestrator.xschem_interface import XschemInterface

# [NEW] Import the standard I/O based LVS interface
from interfaces.klayout.orchestrator.klayout_lvs_interface import KLayoutLVSInterface


class EventInspector(QObject):
    """
    The Orchestrator: Owns interface instances, manages the CLI namespace,
    promotes verifiable events, and manages Tool State (Smart Extraction).
    """

    def __init__(self, main_window, event_bus):
        super().__init__()
        self.main_window = main_window
        self.event_bus = event_bus
        self.command_registry = {}
        self.config_manager = main_window.config_manager

        self.layout_path = ""
        self.schematic_path = ""

        # --- Tool State Management ---
        # Tracks if tools are currently connected (True/False)
        self.tool_state = {"klayout": False, "xschem": False, "klayout_lvs": False}
        self.startup_queue = {"klayout": [], "xschem": []}

        # 0. Connect to the Buses
        self.event_bus.event_signal.connect(self.handle_event)
        self.event_bus.action_signal.connect(self.dispatch_action)

        # 1. Initialize Interfaces
        self.interfaces = {
            "klayout": KLayoutInterface(self.main_window, self.event_bus, self),
            "xschem": XschemInterface(self.main_window, self.event_bus, self),
            # [NEW] The EventInspector now owns and manages the LVS agent
            "klayout_lvs": KLayoutLVSInterface(self.main_window, self.event_bus, self),
        }

        # 2. Register Interface Commands
        for name, interface in self.interfaces.items():
            if hasattr(interface, "register_cli_methods"):
                print(f"Registering commands for {name}...")
                interface.register_cli_methods()

        # 3. Register Global System Commands
        self._register_system_commands()

    def shutdown_interfaces(self):
        """Terminates all managed tool interfaces."""
        for name, interface in self.interfaces.items():
            try:
                if hasattr(interface, "kill"):
                    interface.kill()
            except Exception as e:
                print(f"Error shutting down {name}: {e}")

    def _register_system_commands(self):
        """Registers general orchestrator commands."""
        self.register_command(
            "help", self._show_help, "Show available CLI methods and descriptions."
        )
        self.register_command(
            "clear_log",
            self.main_window.clear_current_tab,
            "Clear the log in the currently active tab.",
        )
        self.register_command(
            "select_schematic",
            self._select_schematic_logic,
            "Open dialog to select a schematic file.",
        )
        self.register_command(
            "select_layout",
            self._select_layout_logic,
            "Open dialog to select a layout file.",
        )
        self.register_command(
            "exit_app",
            self.main_window.close,
            "Close the OpenOrchestrator application.",
        )
        self.register_command(
            "extract_all",
            self._extract_all_logic,
            "Trigger design extraction for both KLayout and Xschem.",
        )
        self.register_command(
            "check_health", self._check_health_logic, "Verify system paths and config."
        )

    def register_command(self, name, callback, description):
        """
        Creates a proxy in the Main Window's namespace.
        Calling the command triggers a USER_REQUEST event.
        """
        self.command_registry[name] = callback
        self.main_window.exec_namespace[name] = (
            lambda n=name, **kwargs: self.event_bus.publish_event(
                "cli", "USER_REQUEST", {"action": n, "params": kwargs}
            )
        )
        self.main_window.exec_namespace_method_descriptions[name] = description

    def handle_event(self, source, event_type, payload):
        """
        The Gatekeeper: Routes traffic, manages state, and promotes Requests.
        """
        # --- State Management ---
        if event_type == "HEARTBEAT_REPORT":
            self._handle_heartbeat(source, payload)

        # --- Filtering Logic ---
        is_heartbeat = event_type in ["HEARTBEAT_REQUEST", "HEARTBEAT_REPORT"]
        if is_heartbeat and self.main_window.is_heartbeat_muted:
            return

        # --- UI ROUTING ---
        tab_map = {
            "klayout": "KLayout",
            "xschem": "Xschem",
            "klayout_lvs": "LVS",
            "system": "System",
            "cli": "General",
            "ui": "General",
        }
        target_tab = tab_map.get(source, "General")

        # 1. FIX: Force all heartbeat checks into the System tab for debugging
        if is_heartbeat:
            target_tab = "System"

        # 2. FIX: Prevent USER_REQUESTs from cluttering the General/Tool tabs
        # (They will still show up in the Action Bus and Event Bus)
        if event_type != "USER_REQUEST":
            self.main_window.append_to_tab(target_tab, f"[{event_type}] {payload}")

        # Always log raw events to the Event Bus tab
        self.main_window.append_to_tab(
            "Event Bus", f"[{source}] {event_type}: {payload}"
        )

        # --- GATEKEEPER / LOOP PREVENTION LOGIC ---
        if event_type == "TOOL_RAW_MESSAGE":
            method = payload.get("method")
            if method == "cross_probe_selection":
                origin = payload.get("origin", {})
                trigger_type = origin.get("trigger_type", "user_interaction")

                if trigger_type == "programmatic":
                    self.main_window.append_to_tab(
                        "Event Bus",
                        f"[{source}] Dropped programmatic echo to prevent loops.",
                    )
                    return  # Break the infinite loop!

                # Promote verified user intent to USER_REQUEST
                params = payload.get("params", {})
                target_type = params.get("type")
                identifier = params.get("identifier")

                if target_type in ["instance", "device", "subcircuit"]:
                    action = (
                        "xs_highlight_inst"
                        if source == "klayout"
                        else "kl_highlight_inst"
                    )
                    self.event_bus.publish_event(
                        source,
                        "USER_REQUEST",
                        {
                            "action": action,
                            "params": {"name": identifier, "refdes": identifier},
                        },
                    )
                elif target_type == "net":
                    action = (
                        "xs_highlight_net" if source == "klayout" else "kl_highlight"
                    )
                    self.event_bus.publish_event(
                        source,
                        "USER_REQUEST",
                        {
                            "action": action,
                            "params": {"name": identifier, "net_name": identifier},
                        },
                    )

        if event_type == "INSTANCE_PROPS" and source == "xschem":
            self.event_bus.publish_event(
                source, "USER_REQUEST",
                {
                    "action": "kl_notify_instances",
                    "params": {"instances": payload.get("instances", [])},
                },
            )

        # --- PROMOTION LOGIC ---
        if event_type == "USER_REQUEST":
            action = payload.get("action")
            params = payload.get("params", {})
            interaction_id = str(uuid.uuid4())[:8]

            self.event_bus.publish_action(source, action, params, interaction_id)

    def dispatch_action(self, origin, action, params, interaction_id):
        """
        The Dispatcher: Executes the actual function associated with a verified Action.
        """
        self.main_window.append_to_tab(
            "Action Bus",
            f"ID:{interaction_id} | {origin} verified intent: {action}({params})",
        )

        if action in self.command_registry:
            try:
                call_params = params.copy()
                call_params["interaction_id"] = interaction_id
                self.command_registry[action](**call_params)
            except Exception as e:
                self.event_bus.publish_event("inspector", "EXECUTION_ERROR", str(e))
        else:
            self.event_bus.publish_event("inspector", "UNKNOWN_ACTION", action)

    def _handle_heartbeat(self, source, payload):
        is_ok = payload.get("process") and payload.get("tcp", True)
        if source in self.tool_state:
            self.tool_state[source] = is_ok

        if is_ok and self.startup_queue.get(source):
            queue = self.startup_queue[source]
            # Changed source from "ui" to "system" so it routes to the System tab cleanly
            self.event_bus.publish_event(
                "system",
                "STATUS_UPDATE",
                f"{source.capitalize()} connected. Executing {len(queue)} queued actions...",
            )
            for act in queue:
                self.event_bus.publish_event("ui", "USER_REQUEST", act)
            self.startup_queue[source] = []

    def perform_smart_extract(self, tool_name):
        if tool_name == "klayout":
            path = self.config_manager.get_design_file("layout")
            load_action, dump_action, launch_action = "kl_open", "kl_dump", "kl_launch"
        elif tool_name == "xschem":
            path = self.config_manager.get_design_file("schematic")
            load_action, dump_action, launch_action = "xs_load", "xs_dump", "xs_launch"
        else:
            return

        target_tab = "KLayout" if tool_name == "klayout" else "Xschem"

        if not path:
            self.main_window.append_to_tab(
                target_tab, f"Error: No {tool_name} file configured. Cannot extract."
            )
            return

        actions = [
            {"action": load_action, "params": {"path": path}},
            {"action": dump_action, "params": {}},
        ]

        if self.tool_state.get(tool_name, False):
            self.main_window.append_to_tab(
                target_tab, "Smart Extract: Tool running. Proceeding..."
            )
            for act in actions:
                self.event_bus.publish_event("ui", "USER_REQUEST", act)
        else:
            self.main_window.append_to_tab(
                target_tab, "Smart Extract: Tool offline. Launching and queuing..."
            )
            self.startup_queue[tool_name] = actions
            self.event_bus.publish_event(
                "ui", "USER_REQUEST", {"action": launch_action, "params": {}}
            )

    def _extract_all_logic(self, **kwargs):
        self.perform_smart_extract("klayout")
        self.perform_smart_extract("xschem")

    def _check_health_logic(self, **kwargs):
        self.main_window.append_to_tab("System", "=== System Health Check ===")
        checks = [
            ("Layout File", "layout"),
            ("Schematic File", "schematic"),
            ("Netlist File", "netlist"),
            ("LVS Rule Deck", "lvs_rule_deck"),
        ]
        for label, key in checks:
            path = self.config_manager.get_design_file(
                key
            ) or self.config_manager.get_tool_path(key)
            if path and os.path.exists(path):
                self.main_window.append_to_tab("System", f"[OK] {label}: {path}")
            else:
                self.main_window.append_to_tab(
                    "System", f"[FAIL] {label}: Path not found or not set ({path})"
                )

        kl = self.config_manager.get_tool_path("klayout")
        xs = self.config_manager.get_tool_path("xschem")
        self.main_window.append_to_tab(
            "System", f"[{'OK' if kl else 'WARN'}] KLayout Exec: {kl}"
        )
        self.main_window.append_to_tab(
            "System", f"[{'OK' if xs else 'WARN'}] Xschem Exec: {xs}"
        )
        self.main_window.append_to_tab("System", "=== End Check ===")

    def _show_help(self, **kwargs):
        self.main_window.append_to_tab("General", "--- Available Commands ---")
        for name, desc in self.main_window.exec_namespace_method_descriptions.items():
            self.main_window.append_to_tab("General", f"{name}: {desc}")

    def _select_schematic_logic(self, **kwargs):
        file_path, _ = QFileDialog.getOpenFileName(
            self.main_window, "Select Schematic", "", "Schematic (*.sch *.cdl);;All (*)"
        )
        if file_path:
            self.schematic_path = file_path
            self.event_bus.publish_event(
                "system", "STATUS", f"Schematic set: {file_path}"
            )

    def _select_layout_logic(self, **kwargs):
        file_path, _ = QFileDialog.getOpenFileName(
            self.main_window, "Select Layout", "", "Layout (*.gds *.oas);;All (*)"
        )
        if file_path:
            self.layout_path = file_path
            self.event_bus.publish_event("system", "STATUS", f"Layout set: {file_path}")
