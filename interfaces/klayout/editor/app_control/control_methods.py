from .system_operations import SystemOperations
from .file_operations import FileOperations
from .extraction_operations import ExtractionOperations
from .data_operations import DataOperations
from .highlight_operations import HighlightOperations
from .instance_operations import InstanceOperations

class KLayoutControl:
    def __init__(self, main_listener):
        self.main_listener = main_listener

        # Shared state parameters
        self.binding_db = None
        self.l2n_db = None  # <--- NEW: Store the loaded L2N database
        self.active_marker = None
        self._path_cache = {}

        # Initializing delegates
        self.sys_ops = SystemOperations(self)
        self.file_ops = FileOperations(self)
        self.extract_ops = ExtractionOperations(self)
        self.data_ops = DataOperations(self)
        self.high_ops = HighlightOperations(self)
        self.inst_ops = InstanceOperations(self)

    def log(self, message):
        """Helper to send logs back to the Orchestrator UI."""
        if hasattr(self.main_listener, "log"):
            self.main_listener.log(message)
        else:
            print(message)

    def send_cross_probe(self, target_type, identifier, context=None):
        """
        [NEW] Bridge method for delegates (like HighlightOperations) to easily
        dispatch standardized cross-probe events through the main listener.
        """
        if hasattr(self.main_listener, "send_cross_probe_selection"):
            self.main_listener.send_cross_probe_selection(
                target_type, identifier, context
            )

    def register_methods(self):
        """Registers all tool methods into the namespace."""
        ns = self.main_listener.exec_namespace

        # System
        ns["initialize"] = self.sys_ops.initialize
        ns["execute_python"] = self.sys_ops.execute_python
        ns["app_exit"] = self.sys_ops.app_exit
        ns["get_status"] = self.sys_ops.get_status

        # File
        ns["open_layout"] = self.file_ops.open_layout

        # Extraction & L2N Framework
        ns["dump_design"] = self.extract_ops.dump_design
        ns["load_sdl_database"] = self.extract_ops.load_sdl_database

        # Data & Markers
        ns["load_markers"] = self.data_ops.load_markers

        # Highlights & Probing
        ns["highlight_net"] = self.high_ops.highlight_net
        ns["highlight_text"] = self.high_ops.highlight_text
        ns["highlight_instance"] = self.high_ops.highlight_instance
        ns["trace_net"] = self.high_ops.trace_net
        ns["notify_instances"] = self.inst_ops.notify_instances