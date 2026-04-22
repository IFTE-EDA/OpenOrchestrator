# communication_modules/client_interface.py
import time
import json
from PySide6.QtNetwork import QTcpSocket, QHostAddress, QAbstractSocket
from PySide6.QtCore import QByteArray, QProcess
from .base_interface import BaseCommModule


class AbstractTCPClient(BaseCommModule):
    def __init__(
        self, main_window, event_bus, module_name, app_path, host="127.0.0.1", port=2021
    ):
        super().__init__(main_window, event_bus, module_name, app_path)
        self.socket = QTcpSocket(self)
        self.host = host
        self.port = port
        self.buffer = QByteArray()

        self.last_pong_time = time.time()
        self.pong_timeout_threshold = 15.0

        self.socket.readyRead.connect(self._read_data)

    def connect_editor(self):
        if self.socket.state() == QAbstractSocket.SocketState.UnconnectedState:
            self.socket.connectToHost(QHostAddress(self.host), self.port)

    def perform_heartbeat_check(self):
        proc_ok = self.process.state() == QProcess.ProcessState.Running
        tcp_ok = self.socket.state() == QTcpSocket.SocketState.ConnectedState

        if tcp_ok:
            # Dispatch Ping
            ping_msg = {"jsonrpc": "2.0", "method": "ping", "id": str(time.time())}
            self.send_message(ping_msg)

            # Verify Pong Threshold
            if time.time() - self.last_pong_time > self.pong_timeout_threshold:
                self.socket.disconnectFromHost()
                tcp_ok = False

        # If the process is active but TCP is not, try to reconnect
        if proc_ok and not tcp_ok:
            self.connect_editor()
            self.last_pong_time = time.time()
            tcp_ok = self.socket.state() == QTcpSocket.SocketState.ConnectedState

        self.event_bus.publish_event(
            self.module_name, "HEARTBEAT_REPORT", {"process": proc_ok, "tcp": tcp_ok}
        )

    def _read_data(self):
        self.buffer.append(self.socket.readAll())
        while b"\n" in self.buffer:
            idx = self.buffer.indexOf(b"\n")
            line = self.buffer.left(idx).data().decode("utf-8").strip()
            self.buffer.remove(0, idx + 1)

            # Silently handle pongs before passing to the event bus
            try:
                msg = json.loads(line)
                if msg.get("method") == "pong":
                    self.last_pong_time = time.time()
                    continue
            except Exception:
                pass

            self.event_bus.publish_event(self.module_name, "INCOMING_RAW", line)

    def send_message(self, data):
        if self.socket.state() == QTcpSocket.SocketState.ConnectedState:
            msg = (json.dumps(data) if isinstance(data, dict) else str(data)) + "\n"
            self.socket.write(msg.encode("utf-8"))
