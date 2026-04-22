from pya import QTcpSocket, QObject, Action, Application, QTimer
import json
import sys
import os
import uuid
import time

# 1. Ensure we can import local modules
sys.path.append(os.path.dirname(__file__))

try:
    from app_control import control_methods
except ImportError:
    pass

# Global to prevent Garbage Collection
CLIENT_INSTANCE = None


class KLayoutListener(QObject):
    def __init__(self, host="localhost", port=8085):
        super(KLayoutListener, self).__init__()
        self.socket = QTcpSocket()
        self.host = host
        self.port = port
        self.buffer = ""

        # State flags
        self.auto_reconnect_enabled = True

        # [THE GATEKEEPER FLAG] Prevents KLayout from echoing commands
        self.programmatic_action_pending = False

        # [DEBOUNCE FLAG] Prevents double-broadcasts between Netlist Browser and Canvas
        self._browser_handled_selection = False

        # --- Heartbeat Tracking ---
        self.last_pong_time = time.time()
        self.pong_timeout_threshold = 15.0  # seconds

        self.path = os.path.dirname(__file__)
        self.icon_on = os.path.join(self.path, "resources/OpenOrchestrator_green.png")
        self.icon_off = os.path.join(self.path, "resources/OpenOrchestrator_red.png")

        self.action = None
        self.setup_ui_safe()
        self.exec_namespace = {}

        # Instantiate Controller
        self.controller = control_methods.KLayoutControl(self)
        self.controller.register_methods()

        # --- SIGNAL CONNECTIONS ---
        self.socket.connected.connect(self.on_connected)
        self.socket.disconnected.connect(self.on_disconnected)
        self.socket.readyRead.connect(self.on_ready_read)

        try:
            if hasattr(self.socket, "errorOccurred"):
                self.socket.errorOccurred.connect(self.on_error)
            else:
                try:
                    self.socket.error.connect(self.on_error)
                except Exception:
                    print(
                        "TCP Warning: Could not connect 'error' signal. Error logging disabled."
                    )
        except Exception as e:
            print(f"TCP Warning: Signal connection skipped: {e}")

        # --- OBSERVERS ---
        self._setup_native_selection_observer()

        # --- WATCHDOG TIMER ---
        print("[OpenOrchestrator] Initializing TCP Watchdog...")
        self.reconnect_timer = QTimer(self)
        self.reconnect_timer.timeout.connect(self._maintain_connection)
        self.reconnect_timer.start(1000)

    def _setup_native_selection_observer(self):
        """Native pya hook to detect raw layout canvas selections."""
        main_window = Application.instance().main_window()
        if not main_window:
            return

        def hook_view_events(*args):
            view = main_window.current_view()
            if view:
                view.on_selection_changed = self._on_native_selection_changed

        # Re-hook if the user switches layout tabs
        main_window.on_current_view_changed = hook_view_events
        # Hook the current active tab immediately
        hook_view_events()

    def _on_native_selection_changed(self):
        """Fired natively by pya when the layout canvas selection changes."""

        # If l2n_manager.py already enriched and broadcasted this click via the Netlist Browser,
        # ignore this raw canvas event to prevent a double-broadcast.
        if self._browser_handled_selection:
            self._browser_handled_selection = False
            return

        # Otherwise, this was a raw user click directly on the canvas geometry!
        view = Application.instance().main_window().current_view()
        if not view:
            return

        selected_objects = list(view.each_object_selected())
        if not selected_objects:
            return

        first_obj = selected_objects[0]
        context = {"count": len(selected_objects)}

        if first_obj.is_cell_inst():
            target_type = "instance"
            inst = first_obj.inst()
            identifier = (
                inst.cell.name if (hasattr(inst, "cell") and inst.cell) else "Unknown"
            )
        else:
            target_type = "net"
            identifier = "Shape"

        self.send_cross_probe_selection(target_type, identifier, context)

    def _maintain_connection(self):
        if self.auto_reconnect_enabled:
            current_state = self.socket.state()

            if current_state == QTcpSocket.UnconnectedState:
                self.socket.connectToHost(self.host, self.port)
                self.last_pong_time = (
                    time.time()
                )  # Reset threshold upon connection attempt

            elif current_state == QTcpSocket.ConnectedState:
                # 1. Dispatch Ping Payload
                self.send_command("ping", {}, req_id=str(time.time()))

                # 2. Evaluate connection health against the Pong threshold
                if time.time() - self.last_pong_time > self.pong_timeout_threshold:
                    print(
                        "TCP Watchdog: Server unresponsive (Pong timeout). Forcing disconnect."
                    )
                    self.socket.disconnectFromHost()

    def setup_ui_safe(self):
        try:
            mw = Application.instance().main_window()
            if mw is None:
                return
            menu = mw.menu()
            self.action = Action()
            self.action.title = "TCP Client"
            self.action.tool_tip = "TCP Client: Disconnected"
            self.action.icon = self.icon_off
            self.action.on_triggered = self.toggle_connection
            menu.insert_item("@toolbar.end", "tcp_client_status", self.action)
        except Exception:
            pass

    def toggle_connection(self):
        if self.socket.state() == QTcpSocket.ConnectedState:
            self.auto_reconnect_enabled = False
            self.socket.disconnectFromHost()
            self.log("TCP Client Manually Stopped.")
        else:
            self.auto_reconnect_enabled = True
            self.start()

    def start(self):
        self.socket.connectToHost(self.host, self.port)

    def log(self, message):
        if self.socket.state() == QTcpSocket.ConnectedState:
            self.send_command("log", {"message": str(message)})

    def on_connected(self):
        self.send_command(
            "initialize",
            {"application": "klayout", "version": Application.instance().version()},
        )
        self.log("TCP Connected.")
        if self.action:
            self.action.icon = self.icon_on
            self.action.tool_tip = f"TCP Client: Connected to {self.host}:{self.port}"

    def on_disconnected(self):
        if self.action:
            self.action.icon = self.icon_off
            self.action.tool_tip = "TCP Client: Disconnected"

    def on_error(self, socket_error):
        if self.socket.state() != QTcpSocket.ConnectedState:
            print(f"TCP Socket Error: {self.socket.errorString()}")

    def send_command(self, method, params=None, req_id=None):
        cmd = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if req_id:
            cmd["id"] = req_id
        self.socket.write((json.dumps(cmd) + "\n").encode("utf-8"))

    def send_cross_probe_selection(self, target_type, identifier, context=None):
        """
        The Universal Standard Schema Constructor.
        Called by l2n_manager.py (Browser) and _on_native_selection_changed (Canvas).
        """
        # [THE GATEKEEPER] Drop echoes caused by incoming orchestrator commands
        if self.programmatic_action_pending:
            self.log("Dropped programmatic echo to prevent loops.")
            return

        # If this came from the rich l2n_manager, flag the canvas observer to ignore the resulting echo
        if context and ("sch_id" in context or "lay_id" in context):
            self._browser_handled_selection = True

        payload = {
            "jsonrpc": "2.0",
            "method": "cross_probe_selection",
            "intent_id": str(uuid.uuid4())[:8],
            "origin": {"tool": "klayout", "trigger_type": "user_interaction"},
            "params": {
                "type": target_type,
                "identifier": identifier,
                "context": context or {},
            },
        }

        self.socket.write((json.dumps(payload) + "\n").encode("utf-8"))

    def on_ready_read(self):
        data_bytes = self.socket.readAll()
        self.buffer += str(data_bytes, "utf-8")
        while "\n" in self.buffer:
            message_str, self.buffer = self.buffer.split("\n", 1)
            self.handle_message(message_str.strip())

    def handle_message(self, message_str):
        if not message_str:
            return
        try:
            msg = json.loads(message_str)

            # --- Intercept Pong Silently ---
            if msg.get("method") == "pong":
                self.last_pong_time = time.time()
                return

            if "id" not in msg or msg["id"] is None:
                if msg.get("method") == "force_disconnect":
                    self.auto_reconnect_enabled = False
                    self.socket.disconnectFromHost()
            elif "method" in msg:
                method, req_id = msg["method"], msg["id"]

                # [CRITICAL] Wrap highlight execution to mute echoes
                is_programmatic = method in [
                    "highlight_net",
                    "highlight_instance",
                    "highlight_text",
                ]
                if is_programmatic:
                    self.programmatic_action_pending = True

                if method in self.exec_namespace:
                    try:
                        result = self.exec_namespace[method](**msg.get("params", {}))
                        self.socket.write(
                            (
                                json.dumps(
                                    {"jsonrpc": "2.0", "result": result, "id": req_id}
                                )
                                + "\n"
                            ).encode("utf-8")
                        )
                    except Exception as e:
                        self.socket.write(
                            (
                                json.dumps(
                                    {
                                        "jsonrpc": "2.0",
                                        "error": {"code": -32000, "message": str(e)},
                                        "id": req_id,
                                    }
                                )
                                + "\n"
                            ).encode("utf-8")
                        )
                    finally:
                        if is_programmatic:
                            # Process any lagging UI events while the mute flag is still active!
                            Application.instance().process_events()
                            self.programmatic_action_pending = False
                else:
                    self.socket.write(
                        (
                            json.dumps(
                                {
                                    "jsonrpc": "2.0",
                                    "error": {
                                        "code": -32601,
                                        "message": f"Method '{method}' not found.",
                                    },
                                    "id": req_id,
                                }
                            )
                            + "\n"
                        ).encode("utf-8")
                    )
        except json.JSONDecodeError:
            self.log(f"Invalid JSON: {message_str}")


# Instantiate
try:
    CLIENT_INSTANCE = KLayoutListener()
except Exception as e:
    print(f"Startup Error: {e}")
