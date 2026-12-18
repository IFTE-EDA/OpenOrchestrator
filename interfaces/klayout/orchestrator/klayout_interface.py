# interfaces/klayout/orchestrator/klayout_interface.py
from interfaces.server_interface import AbstractTCPServer
from PySide6.QtCore import QProcess
import json
import os


class KLayoutInterface(AbstractTCPServer):
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super(KLayoutInterface, cls).__new__(cls)
        return cls._instance

    def __init__(self, main_window, event_bus, inspector):
        if hasattr(self, "_initialized") and self._initialized:
            return

        self.inspector = inspector
        app_path = main_window.config_manager.get_tool_path("klayout")
        super().__init__(main_window, event_bus, "klayout", app_path, port=8085)

        self._initialized = True

    def register_cli_methods(self):
        self.inspector.register_command("kl_launch", self.launch, "Launch KLayout.")
        self.inspector.register_command("kl_kill", self.kill, "Terminate KLayout.")
        self.inspector.register_command(
            "kl_open", self.request_open, "Open a GDS file."
        )
        self.inspector.register_command(
            "kl_python", self.request_python, "Execute Python in KLayout."
        )
        self.inspector.register_command("kl_exit", self.request_exit, "Close KLayout.")
        self.inspector.register_command(
            "kl_dump", self.request_dump_design, "Dump instances and layers."
        )
        self.inspector.register_command(
            "kl_load_sdl", self.request_load_sdl_database, "Load SDL Database (.lvsdb)."
        )
        self.inspector.register_command(
            "kl_highlight", self.request_highlight, "Highlight Net (LVS DB)."
        )
        self.inspector.register_command(
            "kl_highlight_inst", self.request_highlight_instance, "Highlight Instance."
        )
        self.inspector.register_command(
            "kl_highlight_text", self.request_highlight_text, "Highlight Text Label."
        )
        self.inspector.register_command(
            "kl_trace", self.request_trace_net, "Trace Net from Coordinate."
        )
        self.inspector.register_command(
            "kl_notify_instances", self.request_notify_instances, "Send instance list to KLayout."
        )

    def launch(self, args=None, **kwargs):
        current_path = self.main_window.config_manager.get_tool_path("klayout")
        if current_path:
            self.app_path = current_path
        else:
            self.app_path = "klayout"  # Fallback to system PATH

        env_vars = self.main_window.config_manager.get_env_vars()
        pdk_root = env_vars.get("PDK_ROOT")
        pdk_name = env_vars.get("PDK", "ihp-sg13g2")

        lyp_path = ""
        if pdk_root:
            lyp_path = os.path.join(
                pdk_root, pdk_name, "libs.tech/klayout/tech", "sg13g2.lyp"
            )

        script_path = os.path.join(
            self.main_window.base_dir,
            "interfaces",
            "klayout",
            "editor",
            "klayout_tcp.py",
        )

        launch_args = ["-e", "-n", pdk_name]
        if lyp_path and os.path.exists(lyp_path):
            launch_args.extend(["-l", lyp_path])
        else:
            print(f"WARNING: Layer file not found or PDK_ROOT missing: {lyp_path}")

        launch_args.extend(["-rm", script_path])

        if args:
            launch_args.extend(args)

        super().launch(launch_args)

    def request_open(self, path, **kwargs):
        if self.process.state() == QProcess.ProcessState.NotRunning:
            self.launch()
        req_id = kwargs.get("interaction_id", "cli_open")
        self.send_message(
            {
                "jsonrpc": "2.0",
                "method": "open_layout",
                "params": {"file_path": path},
                "id": req_id,
            }
        )

    def request_python(self, code, **kwargs):
        req_id = kwargs.get("interaction_id", "cli_python")
        self.send_message(
            {
                "jsonrpc": "2.0",
                "method": "execute_python",
                "params": {"code_str": code},
                "id": req_id,
            }
        )

    def request_exit(self, **kwargs):
        self.send_message(
            {"jsonrpc": "2.0", "method": "app_exit", "params": {}, "id": "cli_exit"}
        )

    def request_dump_design(self, **kwargs):
        req_id = kwargs.get("interaction_id", "cli_dump")
        self.send_message(
            {"jsonrpc": "2.0", "method": "dump_design", "params": {}, "id": req_id}
        )

    def request_load_sdl_database(self, lvsdb_path, **kwargs):
        req_id = kwargs.get("interaction_id", "cli_load_sdl")
        self.send_message(
            {
                "jsonrpc": "2.0",
                "method": "load_sdl_database",
                "params": {"lvsdb_path": lvsdb_path},
                "id": req_id,
            }
        )

    def request_highlight(self, net_name, interaction_id=None, kl_id=None, **kwargs):
        iid = interaction_id or kwargs.get("interaction_id")
        self.send_message(
            {
                "jsonrpc": "2.0",
                "method": "highlight_net",
                "params": {"net_name": net_name, "interaction_id": iid, "kl_id": kl_id},
                "id": "cli_highlight",
            }
        )

    def request_highlight_instance(
        self, refdes, interaction_id=None, kl_id=None, **kwargs
    ):
        iid = interaction_id or kwargs.get("interaction_id")
        self.send_message(
            {
                "jsonrpc": "2.0",
                "method": "highlight_instance",
                "params": {"refdes": refdes, "interaction_id": iid, "kl_id": kl_id},
                "id": "cli_highlight_inst",
            }
        )

    def request_highlight_text(self, text, x, y, interaction_id=None, **kwargs):
        iid = interaction_id or kwargs.get("interaction_id")
        self.send_message(
            {
                "jsonrpc": "2.0",
                "method": "highlight_text",
                "params": {"text": text, "x": x, "y": y, "interaction_id": iid},
                "id": "cli_highlight_text",
            }
        )

    def request_trace_net(self, x, y, layer, interaction_id=None, **kwargs):
        iid = interaction_id or kwargs.get("interaction_id")
        self.send_message(
            {
                "jsonrpc": "2.0",
                "method": "trace_net",
                "params": {"x": x, "y": y, "layer": layer, "interaction_id": iid},
                "id": "cli_trace_net",
            }
        )

    def _on_action_received(self, origin, action, params, interaction_id):
        # NOTE: CLI-registered commands (kl_open, kl_load_sdl, kl_highlight, etc.)
        # are automatically dispatched by EventInspector.
        # We only catch legacy/internal aliases here to prevent double-execution.

        if action == "open_layout":
            path = params.get("file_path") or params.get("path")
            if path:
                self.request_open(path, interaction_id=interaction_id)

        elif action == "load_markers":
            path = params.get("path")
            if path:
                self.send_message(
                    {
                        "jsonrpc": "2.0",
                        "method": "load_markers",
                        "params": {"path": path},
                        "id": "action_load_markers",
                    }
                )

        elif action == "trace_net":
            x = params.get("x")
            y = params.get("y")
            layer = params.get("layer")
            if x is not None and y is not None and layer is not None:
                self.request_trace_net(x, y, layer, interaction_id)

    def handle_tool_specific_message(self, msg):
        if "error" in msg:
            error_data = msg["error"]
            err_msg = error_data.get("message", "Unknown Error")
            self.event_bus.publish_event("klayout", "REMOTE_ERROR", err_msg)
            self.log_status(f"Error from KLayout: {err_msg}")
            return

        if "result" in msg:
            result = msg["result"]

            if isinstance(result, dict) and (
                "instances" in result or "hierarchy" in result
            ):
                self.event_bus.publish_event("klayout", "DESIGN_DUMP", result)

                # Safely count devices depending on whether it's flat or hierarchical
                count = len(result.get("instances", []))
                if "hierarchy" in result:
                    count = len(result["hierarchy"].get("devices", []))

                self.log_status(
                    f"Design dump received: {count} top-level instances/devices."
                )
            else:
                self.event_bus.publish_event(self.module_name, "CMD_RESULT", result)

    def request_notify_instances(self, instances=None, **kwargs):
        instances = instances or []
        names = [{"name": i.get("name", "?"), "symbol": i.get("symbol", ""), "properties": i.get("properties", {}),} for i in instances]
        
        cfg = self.main_window.config_manager
        self.send_message(
            {
                "jsonrpc": "2.0",
                "method": "notify_instances",
                "params": {
                    "instances": names,
                    "gds_files": cfg.get_gds_files(),
                    "cell_mapping": cfg.get_cell_mapping(),
                    "pcell_params": cfg.get_pcell_params(),
                    "ignore_warnings": cfg.get_ignore_warnings(),
                    "property_keys": cfg.get_property_keys(),
                },
                "id": kwargs.get("interaction_id", "cli_notify")
            }
        )
        


    def kill(self, **kwargs):
        self.request_exit()
        super().kill()
