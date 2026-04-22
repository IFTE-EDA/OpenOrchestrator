import os
import tempfile
import json
from interfaces.stdio_interface import AbstractStdioInterface


class KLayoutLVSInterface(AbstractStdioInterface):
    def __init__(self, main_window, event_bus, inspector):
        self.inspector = inspector
        self.temp_deck_path = None

        # State tracking for post-processing
        self.current_l2n_file = None
        self.current_report_file = None

        app_path = main_window.config_manager.get_tool_path("klayout") or "klayout"
        super().__init__(main_window, event_bus, "klayout_lvs", app_path)

        # Hook into the QProcess finished signal
        self.process.finished.connect(self._on_lvs_finished_hook)

    def register_cli_methods(self):
        self.inspector.register_command(
            "lvs_run", self.request_run_lvs, "Run KLayout LVS in batch mode."
        )
        self.inspector.register_command(
            "lvs_kill", self.kill, "Terminate the running LVS process."
        )

    def request_run_lvs(self, layout_path, netlist_path, lvs_deck_path, **kwargs):
        """Prepares the environment and launches KLayout in headless batch mode."""
        self.log_status(f"Starting LVS Job for {os.path.basename(layout_path)}")

        # Define Output Paths
        base = os.path.splitext(layout_path)[0]
        report_file = base + ".lvsdb"
        extracted_netlist = base + "_extracted.cir"
        l2n_file = base + ".l2n"

        # Determine temp deck location
        deck_dir = os.path.dirname(lvs_deck_path)
        layout_dir = os.path.dirname(layout_path)
        target_dir = deck_dir
        use_include_fallback = False

        if not os.access(deck_dir, os.W_OK):
            target_dir = layout_dir
            use_include_fallback = True

        try:
            self.temp_deck_path = self._create_patched_deck(lvs_deck_path, target_dir)
        except Exception as e:
            self.log_status(f"Failed to patch deck: {e}")
            return

        # CLI Arguments (Restored to match IHP PDK expectations)
        args = [
            "-b",
            "-r",
            self.temp_deck_path,
            "-rd",
            f"input={layout_path}",
            "-rd",
            f"schematic={netlist_path}",
            "-rd",
            f"report={report_file}",
            "-rd",
            f"target_netlist={extracted_netlist}",
            "-rd",
            f"l2n_out={l2n_file}",
            "-rd",
            "run_mode=deep",
            "-rd",
            "verbose=true",
        ]

        if use_include_fallback:
            args.extend(["-I", deck_dir])

        # Store for the post-processing hook
        self.current_l2n_file = l2n_file
        self.current_report_file = report_file

        self.launch(args=args)

    def _create_patched_deck(self, original_deck_path, target_dir):
        """Injects the standard report commands to yield both .l2n and .lvsdb files."""
        ruby_patch = """
# === INJECTED L2N & LVS EXPORTER ===
# Resolve the output paths from KLayout's -rd CLI variables
l2n_path = defined?($l2n_out) ? $l2n_out : (defined?(l2n_out) ? l2n_out : nil)
lvs_path = defined?($report) ? $report : (defined?(report) ? report : nil)

if l2n_path
  puts "[LVSManager] Registering L2N report to: #{l2n_path}"
  report_netlist(l2n_path)
else
  puts "[LVSManager] Warning: l2n_out variable not defined. Skipping L2N export."
end

if lvs_path
  puts "[LVSManager] Registering LVS report to: #{lvs_path}"
  report_lvs(lvs_path)
else
  puts "[LVSManager] Warning: report variable not defined. Skipping LVS export."
end
"""
        with open(original_deck_path, "r") as f:
            content = f.read()

        tf = tempfile.NamedTemporaryFile(
            mode="w", suffix=".lvs", delete=False, dir=target_dir
        )
        tf.write(content + "\n" + ruby_patch)
        tf.close()
        return tf.name

    def _on_lvs_finished_hook(self, exit_code, exit_status):
        """Runs after LVS finishes."""
        self._cleanup_temp_file()

        if exit_code != 0:
            self.event_bus.publish_event(
                "klayout_lvs",
                "LVS_FINISHED",
                {
                    "success": False,
                    "report_path": self.current_report_file,
                    "message": f"LVS failed (Code {exit_code}).",
                },
            )
            return

        # Emit the success event so the UI loads the DBs
        self.event_bus.publish_event(
            "klayout_lvs",
            "LVS_FINISHED",
            {
                "success": True,
                "report_path": self.current_report_file,
                "message": "LVS Completed successfully.",
            },
        )

    def _cleanup_temp_file(self):
        if self.temp_deck_path and os.path.exists(self.temp_deck_path):
            try:
                os.remove(self.temp_deck_path)
            except OSError:
                pass
            self.temp_deck_path = None

    def on_line_received(self, line):
        """Optional: Filter or parse standard output logs if needed."""
        self.event_bus.publish_event(self.module_name, "PROC_OUT", line)

    def _on_action_received(self, origin, action, params, interaction_id):
        if action == "lvs_run":
            layout = params.get("layout_path")
            netlist = params.get("netlist_path")
            deck = params.get("lvs_deck_path")
            if layout and netlist and deck:
                self.request_run_lvs(
                    layout, netlist, deck, interaction_id=interaction_id
                )
