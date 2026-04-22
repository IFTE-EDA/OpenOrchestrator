# communication_modules/event_bus.py
from PySide6.QtCore import QObject, Signal


class EventBus(QObject):
    """
    Central hub for all communication.
    Distinguishes between raw Events (from editors) and verified Actions.
    """

    # --- GENERAL EVENT BUS ---
    # Raw data, heartbeats, and status logs from any source.
    # Params: source (str), type (str), payload (dict/str)
    event_signal = Signal(str, str, object)

    # --- ACTION BUS ---
    # EXCLUSIVE: Verified user intent (broadcast only by the Event Inspector).
    # Params: origin (str), action (str), params (dict), interaction_id (str)
    action_signal = Signal(str, str, dict, str)

    def publish_event(self, source, event_type, payload):
        self.event_signal.emit(source, event_type, payload)

    def publish_action(self, origin, action, params, interaction_id):
        self.action_signal.emit(origin, action, params, interaction_id)
