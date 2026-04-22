import json
import time
from PySide6.QtNetwork import QTcpServer, QTcpSocket, QHostAddress
from PySide6.QtCore import QByteArray, QProcess
from .base_interface import BaseCommModule


class AbstractTCPServer(BaseCommModule):
    def __init__(self, main_window, event_bus, module_name, app_path, port):
        super().__init__(main_window, event_bus, module_name, app_path)
        self.server = QTcpServer(self)
        self.active_socket = None
        self.buffer = QByteArray()

        self.message_queue = []

        # --- Heartbeat Tracking ---
        self.last_ping_time = time.time()
        self.ping_timeout_threshold = 15.0  # seconds

        if self.server.listen(QHostAddress.LocalHost, port):
            self.log_status(f"Server active on port {port}")
            self.server.newConnection.connect(self._handle_connection)
        else:
            self.log_status(f"Error: Could not listen on port {port}")

    def _handle_connection(self):
        if self.server.hasPendingConnections():
            if self.active_socket:
                self.active_socket.disconnectFromHost()
            self.active_socket = self.server.nextPendingConnection()
            self.active_socket.readyRead.connect(self._read_data)
            self.active_socket.disconnected.connect(self._handle_disconnection)

            # Reset ping tracker on new connection
            self.last_ping_time = time.time()
            self.log_status("Editor connected.")
            self._flush_queue()

    def _handle_disconnection(self):
        self.log_status("Editor disconnected.")
        self.active_socket = None

    def perform_heartbeat_check(self):
        proc_ok = self.process.state() == QProcess.ProcessState.Running
        tcp_ok = (
            self.active_socket is not None
            and self.active_socket.state() == QTcpSocket.SocketState.ConnectedState
        )

        # --- Active Application-Layer Timeout Check ---
        if tcp_ok:
            if time.time() - self.last_ping_time > self.ping_timeout_threshold:
                self.log_status(
                    "Phantom connection detected (Ping timeout). Force dropping socket."
                )
                self.active_socket.disconnectFromHost()
                self.active_socket = None
                tcp_ok = False  # Forces the server into message queueing mode

        self.event_bus.publish_event(
            self.module_name, "HEARTBEAT_REPORT", {"process": proc_ok, "tcp": tcp_ok}
        )

    def _read_data(self):
        """Reads incoming data and handles fragmentation using a buffer."""
        if not self.active_socket:
            return

        self.buffer.append(self.active_socket.readAll())

        while b"\n" in self.buffer:
            idx = self.buffer.indexOf(b"\n")
            line_bytes = self.buffer.left(idx)
            self.buffer.remove(0, idx + 1)

            try:
                line_str = line_bytes.data().decode("utf-8").strip()
                if line_str:
                    self.on_line_received(line_str)
            except Exception as e:
                self.log_status(f"Decode Error: {e}")

    def on_line_received(self, line):
        """Single source of truth for standard JSON parsing."""
        try:
            msg = json.loads(line)
            self.handle_parsed_message(msg)
        except json.JSONDecodeError as e:
            self.log_status(f"JSON parsing failed: {e}")
            self.event_bus.publish_event(self.module_name, "INCOMING_RAW", line)

    def handle_parsed_message(self, msg):
        """Routes standard schemas and delegates specifics to child classes."""
        method = msg.get("method")

        # --- Intercept Ping & Reply Silently ---
        if method == "ping":
            self.last_ping_time = time.time()
            pong_msg = {"jsonrpc": "2.0", "method": "pong", "id": msg.get("id")}
            if (
                self.active_socket
                and self.active_socket.state() == QTcpSocket.SocketState.ConnectedState
            ):
                self.active_socket.write((json.dumps(pong_msg) + "\n").encode("utf-8"))
                self.active_socket.flush()
            return  # Exit early to prevent broadcasting to UI event bus

        # Standard Universal Cross-Probe Schema
        if method == "cross_probe_selection":
            self.event_bus.publish_event(self.module_name, "TOOL_RAW_MESSAGE", msg)

        # Universal lifecycle events
        elif method == "log":
            self.event_bus.publish_event(
                self.module_name, "CLIENT_LOG", msg.get("params", {}).get("message", "")
            )
        elif method == "initialize":
            self.log_status(
                f"{self.module_name.capitalize()} Connected: {msg.get('params')}"
            )
        else:
            # Pass unhandled tool-specific payloads to subclasses
            self.handle_tool_specific_message(msg)

    def handle_tool_specific_message(self, msg):
        """Override in subclasses to handle tool-specific logic."""
        pass

    def send_message(self, data):
        """Sends a message. If client is disconnected, queues it for later."""
        msg_str = (json.dumps(data) if isinstance(data, dict) else str(data)) + "\n"

        if (
            self.active_socket
            and self.active_socket.state() == QTcpSocket.SocketState.ConnectedState
        ):
            self.active_socket.write(msg_str.encode("utf-8"))
            self.active_socket.flush()
        else:
            self.log_status("Client not ready. Queuing message.")
            self.message_queue.append(msg_str)

    def _flush_queue(self):
        """Sends all queued messages."""
        if not self.message_queue:
            return

        self.log_status(f"Flushing {len(self.message_queue)} queued messages...")
        for msg in self.message_queue:
            if self.active_socket and self.active_socket.isOpen():
                self.active_socket.write(msg.encode("utf-8"))

        if self.active_socket:
            self.active_socket.flush()

        self.message_queue.clear()
