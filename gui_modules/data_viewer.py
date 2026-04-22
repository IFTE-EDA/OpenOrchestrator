from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QTreeWidget,
    QTreeWidgetItem,
    QDialogButtonBox,
    QHeaderView,
    QSplitter,
    QWidget,
    QLabel,
    QPushButton,
    QHBoxLayout,
    QTabWidget,
    QMessageBox,
    QStyle,
)
from PySide6.QtCore import Qt


class DesignDataBrowser(QDialog):
    """
    Popup window to visualize Layout vs. Schematic Data side-by-side.
    Features:
    - Live Extraction
    - Manual "Point-and-Link" Binding
    - Dual Highlighting
    - Hierarchical NDB Parity (Grouped by Class/Cell)
    """

    def __init__(
        self, layout_data, schematic_data, parent=None, event_bus=None, inspector=None
    ):
        super().__init__(parent)
        self.setWindowFlags(Qt.Window)

        self.setWindowTitle("Design Data Browser (Active Control)")
        self.resize(1300, 800)
        # Stripped hardcoded background colors to follow system standard
        self.event_bus = event_bus
        self.inspector = inspector

        self.layout_data = layout_data or {}
        self.schematic_data = schematic_data or {}

        if self.event_bus:
            self.event_bus.event_signal.connect(self.handle_live_updates)

        main_layout = QVBoxLayout(self)

        # --- Top Control Bar ---
        top_bar = QHBoxLayout()

        refresh_btn = QPushButton("Refresh Data")
        refresh_btn.setStyleSheet("padding: 6px; font-weight: bold;")
        refresh_btn.clicked.connect(self.trigger_refresh)

        self.link_btn = QPushButton("🔗 Link Selected Pair")
        self.link_btn.setToolTip(
            "Select one item from Layout and one from Schematic, then click here to bind them."
        )
        self.link_btn.setStyleSheet("padding: 6px; font-weight: bold;")
        self.link_btn.clicked.connect(self.create_manual_link)

        binding_btn = QPushButton("Load LVS Binding DB")
        binding_btn.setStyleSheet("padding: 6px;")
        binding_btn.clicked.connect(self.trigger_binding_fetch)

        top_bar.addWidget(QLabel("<b>Tools:</b>"))
        top_bar.addWidget(self.link_btn)
        top_bar.addStretch()
        top_bar.addWidget(binding_btn)
        top_bar.addWidget(refresh_btn)
        main_layout.addLayout(top_bar)

        # --- Main Content Area (Tabs) ---
        self.content_tabs = QTabWidget()

        # Tab 1: Design Comparison
        self.comparison_widget = QWidget()
        comp_layout = QVBoxLayout(self.comparison_widget)

        instr = QLabel(
            "<i>Tip: To manually bind, select an item in the Left tree AND the Right tree, then click 'Link Selected Pair'.</i>"
        )
        instr.setStyleSheet("font-size: 11px;")
        comp_layout.addWidget(instr)

        splitter = QSplitter(Qt.Horizontal)

        # KLayout Tree
        self.left_widget = QWidget()
        l_layout = QVBoxLayout(self.left_widget)
        l_layout.setContentsMargins(0, 0, 0, 0)
        l_layout.addWidget(QLabel("<b>KLayout (Layout NDB)</b>"))
        self.left_tree = self._create_tree_widget()
        self.populate_tree(self.left_tree, self.layout_data)
        self.left_tree.itemClicked.connect(self.on_klayout_item_clicked)
        l_layout.addWidget(self.left_tree)
        splitter.addWidget(self.left_widget)

        # Xschem Tree
        self.right_widget = QWidget()
        r_layout = QVBoxLayout(self.right_widget)
        r_layout.setContentsMargins(0, 0, 0, 0)
        r_layout.addWidget(QLabel("<b>Xschem (Schematic)</b>"))
        self.right_tree = self._create_tree_widget()
        self.populate_tree(self.right_tree, self.schematic_data)
        self.right_tree.itemClicked.connect(self.on_xschem_item_clicked)
        r_layout.addWidget(self.right_tree)
        splitter.addWidget(self.right_widget)

        splitter.setSizes([600, 600])
        comp_layout.addWidget(splitter, 1)
        self.content_tabs.addTab(self.comparison_widget, "Design Comparison")

        # Tab 2: Binding DB (Interactive Map)
        self.binding_tree = self._create_tree_widget()
        self.binding_tree.itemClicked.connect(self.on_binding_item_clicked)
        self.content_tabs.addTab(self.binding_tree, "Active Bindings (Cross-Probe)")

        main_layout.addWidget(self.content_tabs)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self.buttons.rejected.connect(self.accept)
        main_layout.addWidget(self.buttons)

        self.manual_root = QTreeWidgetItem(
            self.binding_tree, ["Manually Linked", "", "", "User Defined"]
        )
        self.manual_root.setExpanded(True)

    def trigger_refresh(self):
        if self.inspector:
            self.setWindowTitle("Design Data Browser (Refreshing...)")
            self.inspector.perform_smart_extract("klayout")
            self.inspector.perform_smart_extract("xschem")

    def trigger_binding_fetch(self):
        if self.inspector:
            self.event_bus.publish_event(
                "ui", "USER_REQUEST", {"action": "kl_get_binding", "params": {}}
            )
            self.content_tabs.setCurrentIndex(1)

    def create_manual_link(self):
        l_items = self.left_tree.selectedItems()
        r_items = self.right_tree.selectedItems()

        if not l_items or not r_items:
            QMessageBox.warning(
                self,
                "Selection Error",
                "Please select ONE item from Layout and ONE from Schematic.",
            )
            return

        l_item = l_items[0]
        r_item = r_items[0]

        l_data = l_item.data(0, Qt.UserRole)
        r_data = r_item.data(0, Qt.UserRole)

        if not l_data or not r_data:
            QMessageBox.warning(
                self,
                "Invalid Selection",
                "Selected items are not valid instances or nets.",
            )
            return

        display_text = f"{l_data['name']} ↔ {r_data['name']}"
        detail_text = f"{l_data['type'].upper()} Link"

        bind_item = QTreeWidgetItem(
            self.manual_root, [display_text, "", "", detail_text]
        )
        bind_item.setIcon(0, self.style().standardIcon(QStyle.SP_FileLinkIcon))

        combined_data = {
            "dual": True,
            "kl_type": l_data.get("type", "net"),
            "kl_name": l_data.get("name"),
            "xs_type": r_data.get("type", "net"),
            "xs_name": r_data.get("name"),
        }
        if "x" in l_data and "y" in l_data:
            combined_data["kl_x"] = l_data["x"]
            combined_data["kl_y"] = l_data["y"]
        if "conductor" in l_data:
            combined_data["kl_conductor"] = l_data["conductor"]

        bind_item.setData(0, Qt.UserRole, combined_data)
        self.content_tabs.setCurrentIndex(1)
        self.binding_tree.scrollToItem(bind_item)

    def handle_live_updates(self, source, event_type, payload):
        if event_type == "DESIGN_DUMP":
            self.setWindowTitle("Design Data Browser (Live - Updated)")
            if source == "klayout":
                self.layout_data = payload
                self.populate_tree(self.left_tree, payload)
            elif source == "xschem":
                self.schematic_data = payload
                self.populate_tree(self.right_tree, payload)

        if event_type == "BINDING_DUMP":
            self.populate_binding_tree(payload)

    def populate_binding_tree(self, data):
        root = self._find_root("Mapped Nets (LVS)")
        if root:
            self.binding_tree.invisibleRootItem().removeChild(root)

        if not data:
            return

        nets = data.get("nets", {})
        net_root = QTreeWidgetItem(
            self.binding_tree, [f"Mapped Nets (LVS) ({len(nets)})", "", "", ""]
        )
        net_root.setExpanded(True)

        for net_name, coords in nets.items():
            item = QTreeWidgetItem(net_root, [f"🔗 {net_name}", "", "", str(coords)])
            item.setData(
                0,
                Qt.UserRole,
                {
                    "dual": True,
                    "kl_type": "net",
                    "kl_name": net_name,
                    "xs_type": "net",
                    "xs_name": net_name,
                },
            )

    def _find_root(self, text):
        for i in range(self.binding_tree.topLevelItemCount()):
            item = self.binding_tree.topLevelItem(i)
            if item.text(0).startswith(text.split("(")[0]):
                return item
        return None

    def populate_tree(self, tree_widget, data):
        """Builds either a hierarchical NDB tree (KLayout) or a flat tree (Xschem)."""
        tree_widget.clear()

        if not data or "error" in data:
            err_msg = (
                data.get("error", "No Data") if isinstance(data, dict) else "No Data"
            )
            QTreeWidgetItem(tree_widget, [err_msg, "", "", ""]).setDisabled(True)
            return

        # 1. Hierarchical Mode (KLayout L2N Extraction)
        if "hierarchy" in data:
            top_cell_name = data.get("top_cell", "Unknown Top Circuit")
            top_root = QTreeWidgetItem(
                tree_widget, [f"Circuit: {top_cell_name}", "", "", ""]
            )
            top_root.setExpanded(True)
            self._build_ndb_tree(top_root, data["hierarchy"])
            return

        # 2. Flat Mode (Xschem Schematic Data)
        top_cell_name = data.get("top_cell", "Unknown Top Circuit")
        top_root = QTreeWidgetItem(
            tree_widget, [f"Top Circuit: {top_cell_name}", "", "", ""]
        )
        top_root.setExpanded(True)

        devices, subcircuits = [], []
        for inst in data.get("instances", []):
            if inst.get("type") == "device":
                devices.append(inst)
            else:
                subcircuits.append(inst)

        nets = data.get("nets", [])
        if nets:
            net_root = QTreeWidgetItem(top_root, [f"Nets ({len(nets)})", "", "", ""])
            for net in nets:
                name = net.get("name", "Unknown") if isinstance(net, dict) else net
                item = QTreeWidgetItem(net_root, [name, "", "", ""])
                item.setData(0, Qt.UserRole, {"type": "net", "name": name})

        if devices:
            dev_root = QTreeWidgetItem(
                top_root, [f"Devices ({len(devices)})", "", "", ""]
            )
            for dev in devices:
                refdes = dev.get("refdes", dev.get("raw_name", "Unknown"))
                item = QTreeWidgetItem(
                    dev_root, [refdes, "", "", f"Class: {dev.get('cell_name', '')}"]
                )
                item.setData(0, Qt.UserRole, {"type": "inst", "name": refdes})

        if subcircuits:
            sub_root = QTreeWidgetItem(
                top_root, [f"Subcircuits ({len(subcircuits)})", "", "", ""]
            )
            for sub in subcircuits:
                refdes = sub.get(
                    "refdes", sub.get("raw_name", sub.get("name", "Unknown"))
                )
                item = QTreeWidgetItem(
                    sub_root, [refdes, "", "", f"Cell: {sub.get('cell_name', '')}"]
                )
                item.setData(0, Qt.UserRole, {"type": "inst", "name": refdes})

    def _build_ndb_tree(self, parent_item, circ_data):
        """Recursively builds the KLayout Netlist Database Browser folder structure with exact NDB grouping."""
        nets = circ_data.get("nets", [])
        devices = circ_data.get("devices", [])
        subcircuits = circ_data.get("subcircuits", [])

        # A. Nets Folder
        if nets:
            net_root = QTreeWidgetItem(parent_item, [f"Nets ({len(nets)})", "", "", ""])
            for net in nets:
                item = QTreeWidgetItem(
                    net_root,
                    [
                        net["name"],
                        str(net.get("kl_id", "")),
                        str(net.get("sch_id", "")),
                        net.get("info_string", ""),
                    ],
                )
                # Tag it so the click handler knows what to tell KLayout to highlight
                item.setData(
                    0,
                    Qt.UserRole,
                    {"type": "net", "name": net["name"], "kl_id": net.get("kl_id")},
                )

        # B. Devices Folder (Grouped by Class, mimicking NDB)
        if devices:
            dev_root = QTreeWidgetItem(
                parent_item, [f"Devices ({len(devices)})", "", "", ""]
            )

            # Group devices by their class name
            grouped_devices = {}
            for dev in devices:
                cls_name = dev.get("class_name", "Unknown")
                if cls_name not in grouped_devices:
                    grouped_devices[cls_name] = []
                grouped_devices[cls_name].append(dev)

            for cls_name, devs in grouped_devices.items():
                class_root = QTreeWidgetItem(
                    dev_root, [f"{cls_name} ({len(devs)})", "", "", ""]
                )
                for dev in devs:
                    item = QTreeWidgetItem(
                        class_root,
                        [
                            dev["name"],
                            str(dev.get("kl_id", "")),
                            str(dev.get("sch_id", "")),
                            dev.get("info_string", ""),
                        ],
                    )
                    item.setData(
                        0,
                        Qt.UserRole,
                        {
                            "type": "inst",
                            "name": dev["name"],
                            "kl_id": dev.get("kl_id"),
                        },
                    )

        # C. Subcircuits Folder (Grouped by Cell Name, mimicking NDB)
        if subcircuits:
            sub_root = QTreeWidgetItem(
                parent_item, [f"Subcircuits ({len(subcircuits)})", "", "", ""]
            )

            # Group subcircuits by their cell name
            grouped_subs = {}
            for sub in subcircuits:
                cell_name = sub.get("cell_name", "Unknown")
                if cell_name not in grouped_subs:
                    grouped_subs[cell_name] = []
                grouped_subs[cell_name].append(sub)

            for cell_name, subs in grouped_subs.items():
                cell_root = QTreeWidgetItem(
                    sub_root, [f"{cell_name} ({len(subs)})", "", "", ""]
                )
                for sub in subs:
                    item = QTreeWidgetItem(
                        cell_root,
                        [
                            sub["name"],
                            str(sub.get("kl_id", "")),
                            str(sub.get("sch_id", "")),
                            sub.get("info_string", ""),
                        ],
                    )
                    item.setData(
                        0,
                        Qt.UserRole,
                        {
                            "type": "inst",
                            "name": sub["name"],
                            "kl_id": sub.get("kl_id"),
                        },
                    )

                    # Recursion step: append nested structures
                    if "hierarchy" in sub:
                        self._build_ndb_tree(item, sub["hierarchy"])

    def _create_tree_widget(self):
        tree = QTreeWidget()
        tree.setHeaderLabels(["Object", "KL_id", "Schematic_ID", "Info String"])
        tree.setColumnWidth(0, 200)
        tree.setColumnWidth(1, 80)
        tree.setColumnWidth(2, 100)
        tree.setColumnWidth(3, 400)  # Room to expand info string
        # Stripped custom tree styles
        return tree

    # --- CLICK HANDLERS ---
    def on_binding_item_clicked(self, item, column):
        data = item.data(0, Qt.UserRole)
        if not data or not data.get("dual"):
            return

        if data["kl_type"] == "inst":
            self.event_bus.publish_event(
                "ui",
                "USER_REQUEST",
                {"action": "kl_highlight_inst", "params": {"refdes": data["kl_name"]}},
            )
        elif data["kl_type"] == "text" and "kl_x" in data:
            if "kl_conductor" in data:
                self.event_bus.publish_event(
                    "ui",
                    "USER_REQUEST",
                    {
                        "action": "trace_net",
                        "params": {
                            "x": data["kl_x"],
                            "y": data["kl_y"],
                            "layer": data["kl_conductor"],
                        },
                    },
                )
            else:
                self.event_bus.publish_event(
                    "ui",
                    "USER_REQUEST",
                    {
                        "action": "kl_highlight_text",
                        "params": {
                            "text": data["kl_name"],
                            "x": data["kl_x"],
                            "y": data["kl_y"],
                        },
                    },
                )
        else:
            self.event_bus.publish_event(
                "ui",
                "USER_REQUEST",
                {"action": "kl_highlight", "params": {"net_name": data["kl_name"]}},
            )

        xs_action = (
            "xs_highlight_inst" if data["xs_type"] == "inst" else "xs_highlight_net"
        )
        self.event_bus.publish_event(
            "ui",
            "USER_REQUEST",
            {"action": xs_action, "params": {"name": data["xs_name"]}},
        )

    def on_klayout_item_clicked(self, item, column):
        data = item.data(0, Qt.UserRole)
        if not data:
            return

        name = data["name"]
        kl_id = data.get("kl_id")

        if data["type"] == "inst":
            self.event_bus.publish_event(
                "ui",
                "USER_REQUEST",
                {
                    "action": "kl_highlight_inst",
                    "params": {"refdes": name, "kl_id": kl_id},
                },
            )
        elif data["type"] == "text":
            if "conductor" in data:
                self.event_bus.publish_event(
                    "ui",
                    "USER_REQUEST",
                    {
                        "action": "trace_net",
                        "params": {
                            "x": data["x"],
                            "y": data["y"],
                            "layer": data["conductor"],
                        },
                    },
                )
            else:
                self.event_bus.publish_event(
                    "ui",
                    "USER_REQUEST",
                    {
                        "action": "kl_highlight_text",
                        "params": {"text": name, "x": data["x"], "y": data["y"]},
                    },
                )
        else:
            self.event_bus.publish_event(
                "ui",
                "USER_REQUEST",
                {
                    "action": "kl_highlight",
                    "params": {"net_name": name, "kl_id": kl_id},
                },
            )

    def on_xschem_item_clicked(self, item, column):
        data = item.data(0, Qt.UserRole)
        if not data:
            return

        name = data["name"]
        if data["type"] == "inst":
            self.event_bus.publish_event(
                "ui",
                "USER_REQUEST",
                {"action": "xs_highlight_inst", "params": {"name": name}},
            )
        else:
            self.event_bus.publish_event(
                "ui",
                "USER_REQUEST",
                {"action": "xs_highlight_net", "params": {"name": name}},
            )
