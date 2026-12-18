import json
import os
import re

from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QTableWidget,
    QTableWidgetItem,
    QPushButton,
    QHeaderView,
    QDialogButtonBox,
    QTabWidget,
    QWidget,
    QLabel,
    QLineEdit,
    QFileDialog,
    QFormLayout,
)


class ConfigManager:
    def __init__(self, default_path="config.json"):
        self.default_path = default_path
        # Default configuration structure
        self.config = {
            "paths": {
                "klayout": "klayout",
                "xschem": "xschem",
                "xschem_rc": "",
                "lvs_rule_deck": "",  # [NEW] Path to the .lvs rule deck
            },
            "env_vars": {
                "PDK_ROOT": "/home/mpaulenz/thesis_ws/IHP_PDK/IHP-Open-PDK",
                "PDK": "ihp-sg13g2",
            },
            "design": {
                "schematic": "",
                "layout": "",
                "netlist": "",  # [NEW] Path to the SPICE/CDL netlist
            },
            "gds_files": [],
            "cell_mapping": {},
            "pcell_params": {},
            "ignore_warnings": [],
            "property_keys": {},
        }

    def load_config(self, filepath=None):
        path = filepath or self.default_path
        if os.path.exists(path):
            try:
                with open(path, "r") as f:
                    data = json.load(f)
                    if "paths" in data:
                        self.config["paths"].update(data["paths"])
                    if "env_vars" in data:
                        self.config["env_vars"].update(data["env_vars"])
                    if "design" in data:
                        self.config["design"].update(data["design"])
                    if "gds_files" in data:
                        self.config["gds_files"] = data["gds_files"]
                    if "cell_mapping" in data:
                        self.config["cell_mapping"] = data["cell_mapping"]
                    if "pcell_params" in data:
                        self.config["pcell_params"] = data["pcell_params"]
                    if "ignore_warnings" in data:
                        self.config["ignore_warnings"] = data["ignore_warnings"]
                    if "property_keys" in data:
                        self.config["property_keys"] = data["property_keys"]
                return True
            except Exception as e:
                print(f"Error loading config: {e}")
                return False
        return False

    def save_config(self, filepath=None):
        path = filepath or self.default_path
        try:
            with open(path, "w") as f:
                json.dump(self.config, f, indent=4)
            return True
        except Exception as e:
            print(f"Error saving config: {e}")
            return False

    def get_tool_path(self, tool_name):
        return self.config["paths"].get(tool_name, "")

    def get_design_file(self, file_type):
        return self.config["design"].get(file_type, "")

    def expand_vars(self, text):
        env = dict(os.environ)
        env.update({k: str(v) for k, v in self.config.get("env_vars", {}).items()})
    
        def repl(m):
            name = m.group(1) or m.group(2)
            return env.get(name, m.group(0))
        
        return os.path.expanduser(re.sub(r"\$\{(\w+)\}|\$(\w+)", repl, str(text)))

    def get_gds_files(self):
        files = self.config.get("gds_files", [])
        if isinstance(files, str):
            files = [files]
        return [self.expand_vars(p) for p in files if p]

    def get_cell_mapping(self):
        mapping = self.config.get("cell_mapping", {})
        return mapping if isinstance(mapping, dict) else {}
    
    def get_pcell_params(self):
        params = self.config.get("pcell_params", {})
        if not isinstance(params, dict):
            return {}
        return {str(k): v for k, v in params.items() if isinstance(v, dict)}

    def get_ignore_warnings(self):
        names = self.config.get("ignore_warnings", [])
        if isinstance(names, str):
            names = [names]
        return [str(k) for k in names if k]

    def get_property_keys(self):
        keys = self.config.get("property_keys", {})
        if not isinstance(keys, dict):
            return {}
        return {str(k): v for k, v in keys.items() if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 32767}

    def get_env_vars(self):
        return self.config.get("env_vars", {})

    def get_env_var(self, var_name):
        return self.config.get("env_vars", {}).get(var_name, "")


class SettingsDialog(QDialog):
    def __init__(self, config_manager, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Properties & Settings")
        self.resize(600, 450)
        self.config_manager = config_manager

        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        # Tab 1: Paths
        self.paths_tab = QWidget()
        self.setup_paths_tab()
        self.tabs.addTab(self.paths_tab, "Tool Paths")

        # Tab 2: Environment Variables
        self.env_tab = QWidget()
        self.setup_env_tab()
        self.tabs.addTab(self.env_tab, "Environment Variables")

        # Dialog Buttons
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.save_and_accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def setup_paths_tab(self):
        layout = QFormLayout(self.paths_tab)
        layout.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.path_inputs = {}

        path_keys = {
            "klayout": "KLayout Executable:",
            "xschem": "Xschem Executable:",
            "xschem_rc": "Xschem RC File (Optional):",
            "lvs_rule_deck": "LVS Rule Deck (.lvs):",  # [NEW]
        }
        current_paths = self.config_manager.config["paths"]

        for key, label_text in path_keys.items():
            container = QWidget()
            h_layout = QHBoxLayout(container)
            h_layout.setContentsMargins(0, 0, 0, 0)

            line_edit = QLineEdit(current_paths.get(key, ""))
            btn = QPushButton("Browse...")
            btn.clicked.connect(lambda _, k=key, le=line_edit: self.browse_file(k, le))

            h_layout.addWidget(line_edit)
            h_layout.addWidget(btn)

            self.path_inputs[key] = line_edit
            layout.addRow(label_text, container)

    def browse_file(self, key, line_edit):
        start_dir = os.path.dirname(line_edit.text()) if line_edit.text() else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self, f"Select {key}", start_dir, "All Files (*)"
        )
        if file_path:
            line_edit.setText(file_path)

    def setup_env_tab(self):
        layout = QVBoxLayout(self.env_tab)
        self.env_table = QTableWidget(0, 2)
        self.env_table.setHorizontalHeaderLabels(["Variable", "Value"])
        self.env_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.env_table)

        current_vars = self.config_manager.get_env_vars()
        for key, value in current_vars.items():
            self.add_env_row(key, value)

        btn_layout = QHBoxLayout()
        add_btn = QPushButton("Add Variable")
        add_btn.clicked.connect(lambda: self.add_env_row("", ""))
        remove_btn = QPushButton("Remove Selected")
        remove_btn.clicked.connect(self.remove_env_row)
        btn_layout.addWidget(add_btn)
        btn_layout.addWidget(remove_btn)
        layout.addLayout(btn_layout)

    def add_env_row(self, key, val):
        row = self.env_table.rowCount()
        self.env_table.insertRow(row)
        self.env_table.setItem(row, 0, QTableWidgetItem(str(key)))
        self.env_table.setItem(row, 1, QTableWidgetItem(str(val)))

    def remove_env_row(self):
        current_row = self.env_table.currentRow()
        if current_row >= 0:
            self.env_table.removeRow(current_row)

    def save_and_accept(self):
        # Save Paths
        for key, line_edit in self.path_inputs.items():
            self.config_manager.config["paths"][key] = line_edit.text().strip()

        # Save Env Vars
        new_env = {}
        for i in range(self.env_table.rowCount()):
            key_item = self.env_table.item(i, 0)
            val_item = self.env_table.item(i, 1)
            if key_item and val_item and key_item.text().strip():
                new_env[key_item.text().strip()] = val_item.text().strip()
        self.config_manager.config["env_vars"] = new_env

        self.config_manager.save_config()
        self.accept()


class DesignFilesDialog(QDialog):
    def __init__(self, config_manager, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Project & Design Files")
        self.resize(500, 250)
        self.config_manager = config_manager

        layout = QVBoxLayout(self)

        info_label = QLabel("Select the Design files for the current project.")
        info_label.setStyleSheet("color: #888; font-style: italic;")
        layout.addWidget(info_label)

        form_layout = QFormLayout()
        layout.addLayout(form_layout)

        self.inputs = {}
        self.setup_row(
            form_layout, "schematic", "Schematic (.sch):", "Schematic Files (*.sch)"
        )
        self.setup_row(
            form_layout,
            "layout",
            "Layout (.gds/.oas):",
            "Layout Files (*.gds *.oas *.gds.gz)",
        )
        # [NEW] Netlist Selection
        self.setup_row(
            form_layout,
            "netlist",
            "Netlist (.cdl/.spice):",
            "Netlist Files (*.cdl *.spice *.cir)",
        )

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.save_and_accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def setup_row(self, layout, key, label, filter_str):
        container = QWidget()
        h_layout = QHBoxLayout(container)
        h_layout.setContentsMargins(0, 0, 0, 0)

        current_val = self.config_manager.config["design"].get(key, "")
        line_edit = QLineEdit(current_val)

        btn = QPushButton("Browse...")
        btn.clicked.connect(lambda: self.browse_file(line_edit, filter_str))

        h_layout.addWidget(line_edit)
        h_layout.addWidget(btn)

        self.inputs[key] = line_edit
        layout.addRow(label, container)

    def browse_file(self, line_edit, filter_str):
        start_dir = os.path.dirname(line_edit.text()) if line_edit.text() else ""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select File", start_dir, filter_str
        )
        if file_path:
            line_edit.setText(file_path)

    def save_and_accept(self):
        self.config_manager.config["design"]["schematic"] = (
            self.inputs["schematic"].text().strip()
        )
        self.config_manager.config["design"]["layout"] = (
            self.inputs["layout"].text().strip()
        )
        self.config_manager.config["design"]["netlist"] = (
            self.inputs["netlist"].text().strip()
        )

        self.config_manager.save_config()
        self.accept()
