# interfaces/base_interface.py
from abc import ABC, abstractmethod
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment


class BaseCommModule(QObject):
    def __init__(self, main_window, event_bus, module_name, app_path):
        super().__init__()
        self.main_window = main_window
        self.event_bus = event_bus
        self.module_name = module_name
        self.app_path = app_path

        # Process Management
        self.process = QProcess(self)
        self.process.readyReadStandardError.connect(self._handle_process_error)
        # Connect stdout if needed:
        self.process.readyReadStandardOutput.connect(self._handle_process_output)

        # Event Bus Connections
        self.event_bus.action_signal.connect(self._on_action_received)
        self.event_bus.event_signal.connect(self._on_event_received)

        self.register_cli_methods()

    def _on_event_received(self, source, event_type, payload):
        """Listen for global triggers like HEARTBEAT_REQUEST."""
        if event_type == "HEARTBEAT_REQUEST":
            self.perform_heartbeat_check()

    @abstractmethod
    def perform_heartbeat_check(self):
        """Check process and TCP health and publish a HEARTBEAT_REPORT."""
        pass

    @abstractmethod
    def register_cli_methods(self):
        """Inject tool-specific methods into the main window namespace."""
        pass

    @abstractmethod
    def send_message(self, data):
        """Send data to the connected editor."""
        pass

    @abstractmethod
    def _on_action_received(self, origin, action, params, interaction_id):
        """Handle verified actions (with loop prevention)."""
        pass

    def launch(self, args=None, extra_env=None):
        if self.process.state() == QProcess.ProcessState.NotRunning:

            # 1. Start with System Environment
            env = QProcessEnvironment.systemEnvironment()

            # 2. Merge Global Config Variables
            if hasattr(self.main_window, "config_manager"):
                global_vars = self.main_window.config_manager.get_env_vars()
                for key, value in global_vars.items():
                    env.insert(key, str(value))

            # 3. Merge Specific Overrides (if any)
            if extra_env and isinstance(extra_env, dict):
                for key, value in extra_env.items():
                    env.insert(key, str(value))

            self.process.setProcessEnvironment(env)

            final_args = args if args is not None else []
            self.process.start(self.app_path, final_args)
            self.log_status(f"Launched process: {self.app_path}")
        else:
            self.log_status(f"Process is already running.")

    def kill(self):
        """
        Robustly terminates the process.
        Waits for the process to finish to prevent 'QProcess Destroyed' errors.
        """
        if self.process.state() != QProcess.ProcessState.NotRunning:
            # 1. Soft Kill (SIGTERM)
            self.process.terminate()

            # 2. Wait up to 3 seconds for graceful exit
            if not self.process.waitForFinished(3000):
                self.log_status("Process unresponsive, forcing kill...")
                # 3. Hard Kill (SIGKILL) if it didn't listen
                self.process.kill()
                self.process.waitForFinished()  # Wait indefinitely for OS to clean up

            self.log_status("Process terminated.")

    def _handle_process_error(self):
        err = self.process.readAllStandardError().data().decode().strip()
        self.event_bus.publish_event(self.module_name, "PROC_ERR", err)

    def _handle_process_output(self):
        out = self.process.readAllStandardOutput().data().decode().strip()
        self.event_bus.publish_event(self.module_name, "PROC_OUT", out)

    def log_status(self, message):
        self.event_bus.publish_event(self.module_name, "STATUS", message)
