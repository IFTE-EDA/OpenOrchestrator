from PySide6.QtCore import QProcess
from interfaces.base_interface import BaseCommModule


class AbstractStdioInterface(BaseCommModule):
    """
    Base class for tools that communicate via Standard I/O (stdin/stdout/stderr)
    rather than TCP sockets.
    """

    def __init__(self, main_window, event_bus, module_name, app_path):
        super().__init__(main_window, event_bus, module_name, app_path)

    def perform_heartbeat_check(self):
        """Checks if the QProcess is still running."""
        proc_ok = self.process.state() == QProcess.ProcessState.Running
        self.event_bus.publish_event(
            self.module_name, "HEARTBEAT_REPORT", {"process": proc_ok, "tcp": False}
        )

    def send_message(self, data):
        """Writes data directly to the tool's standard input."""
        if self.process.state() == QProcess.ProcessState.Running:
            msg_str = (data if isinstance(data, str) else str(data)) + "\n"
            self.process.write(msg_str.encode("utf-8"))
        else:
            self.log_status(f"Cannot send message. {self.module_name} is not running.")

    def _handle_process_output(self):
        """Overrides or extends BaseCommModule to read line-by-line stdio."""
        # Note: BaseCommModule already connects this method to readyReadStandardOutput.
        # We read it line by line to simulate the streaming event behavior.
        while self.process.canReadLine():
            line_bytes = self.process.readLine()
            line_str = line_bytes.data().decode("utf-8").strip()
            if line_str:
                self.on_line_received(line_str)

    def on_line_received(self, line):
        """Hook for subclasses to parse stdout lines."""
        self.event_bus.publish_event(self.module_name, "PROC_OUT", line)
