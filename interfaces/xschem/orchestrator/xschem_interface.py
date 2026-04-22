from interfaces.server_interface import AbstractTCPServer
from PySide6.QtCore import QProcess
import os
import tempfile
import json


class XschemInterface(AbstractTCPServer):
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super(XschemInterface, cls).__new__(cls)
        return cls._instance

    def __init__(self, main_window, event_bus, inspector):
        if hasattr(self, "_initialized") and self._initialized:
            return
        self.inspector = inspector
        app_path = main_window.config_manager.get_tool_path("xschem")
        super().__init__(main_window, event_bus, "xschem", app_path, port=8086)
        self.startup_script_path = None
        self._initialized = True

    def _generate_startup_script(self):
        startup_folder_path = (
            self.main_window.base_dir + "/interfaces/xschem/editor/tcl_startup/"
        )
        script_content = ""
        if os.path.exists(startup_folder_path):
            for file_name in sorted(os.listdir(startup_folder_path)):
                if file_name.endswith(".tcl"):
                    with open(os.path.join(startup_folder_path, file_name), "r") as f:
                        script_content += f.read() + "\n"
        tf = tempfile.NamedTemporaryFile(mode="w", suffix=".tcl", delete=False)
        tf.write(script_content)
        tf.close()
        return tf.name

    def register_cli_methods(self):
        self.inspector.register_command(
            "xs_launch", self.launch_xschem, "Start Xschem."
        )
        self.inspector.register_command("xs_kill", self.kill, "Terminate Xschem.")
        self.inspector.register_command(
            "xs_load", self.request_load, "Load a schematic."
        )
        self.inspector.register_command(
            "xs_dump", self.request_dump_design, "Dump instances/nets."
        )
        self.inspector.register_command(
            "xs_netlist", self.request_generate_netlist, "Generate Netlist."
        )
        self.inspector.register_command(
            "xs_highlight_inst", self.request_highlight_instance, "Highlight Instance."
        )
        self.inspector.register_command(
            "xs_highlight_net", self.request_highlight_net, "Highlight Net."
        )

    def launch_xschem(self, **kwargs):
        current_app_path = self.main_window.config_manager.get_tool_path("xschem")
        if current_app_path:
            self.app_path = current_app_path
        else:
            self.app_path = "xschem"  # Fallback to system PATH

        rc_path = self.main_window.config_manager.get_tool_path("xschem_rc")
        self.startup_script_path = self._generate_startup_script()
        args = ["--script", self.startup_script_path]
        if rc_path:
            args.extend(["--rcfile", rc_path])
        self.launch(args)

    def request_load(self, path, **kwargs):
        if self.process.state() == QProcess.ProcessState.NotRunning:
            self.launch_xschem()
        self.send_message(f'xschem load "{path}"')

    def request_dump_design(self, **kwargs):
        self.send_message("::Orchestrator::dump_design")

    def request_generate_netlist(self, **kwargs):
        self.send_message("::Orchestrator::generate_netlist")
        self.log_status("Requested Netlist Generation from Xschem...")

    def request_highlight_instance(self, name, interaction_id=None, **kwargs):
        # Wrap arguments in {} so TCL treats $11 as a literal string, not a variable.
        self.send_message(
            f"::Orchestrator::highlight_instance {{{name}}} {{{interaction_id or '0'}}}"
        )

    def request_highlight_net(self, name, interaction_id=None, **kwargs):
        self.send_message(
            f"::Orchestrator::highlight_net {{{name}}} {{{interaction_id or '0'}}}"
        )

    def _on_action_received(self, origin, action, params, interaction_id):
        # NOTE: CLI-registered commands are automatically dispatched by EventInspector.
        # We only catch legacy/internal aliases here to prevent double-execution.
        if action == "load_schematic":
            path = params.get("path")
            if path:
                self.request_load(path)

        elif action == "generate_netlist":
            self.request_generate_netlist()

    def handle_tool_specific_message(self, msg):
        method = msg.get("method")
        params = msg.get("params", {})

        if method == "state_update":
            self.event_bus.publish_event("xschem", "STATE_UPDATE", params)

        elif method == "design_dump":
            self.event_bus.publish_event("xschem", "DESIGN_DUMP", params)
            inst_count = len(params.get("instances", []))
            net_count = len(params.get("nets", []))
            self.log_status(f"Dump received: {inst_count} instances, {net_count} nets.")

        elif method == "netlist_generated":
            path = params.get("file")
            self.log_status(f"Netlist generated: {path}")
            if path:
                self.main_window.config_manager.config["design"]["netlist"] = path
                self.main_window.config_manager.save_config()
                self.event_bus.publish_event(
                    "ui",
                    "STATUS_UPDATE",
                    f"Netlist config updated: {os.path.basename(path)}",
                )

    def kill(self, **kwargs):
        self.send_message("exit")
        super().kill()
        if self.startup_script_path and os.path.exists(self.startup_script_path):
            try:
                os.remove(self.startup_script_path)
            except OSError:
                pass
