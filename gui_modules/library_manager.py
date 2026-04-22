import os
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QListWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QLabel,
    QFileDialog,
    QPushButton,
    QSplitter,
    QMessageBox,
    QStyle,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont


class LibraryManager(QWidget):
    """
    A 2-column Library Manager:
      1. Cells (List)
      2. Views (Tree) - Explorable folder structure of the selected cell
    """

    def __init__(self, main_window, event_bus):
        super().__init__()
        self.main_window = main_window
        self.event_bus = event_bus
        self.config_manager = main_window.config_manager

        # Path configuration
        self.library_root = self.config_manager.config.get("paths", {}).get(
            "library_root", ""
        )

        self.setWindowTitle("Library Manager")
        self.resize(750, 550)

        # --- Set the Window Icon ---
        icon_path = os.path.join(
            os.path.dirname(__file__), "resources", "OpenOrchestrator.png"
        )
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self.setup_ui()

        if self.library_root and os.path.exists(self.library_root):
            self.populate_cells()

    def setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)

        # --- Top Bar ---
        top_bar = QHBoxLayout()
        self.path_label = QLabel(f"Project Path: {self.library_root or 'Not Set'}")

        # Stripped hardcoded color, kept typography emphasis
        self.path_label.setStyleSheet("font-weight: bold; font-size: 14px;")

        browse_btn = QPushButton(" Set Path...")
        browse_btn.setIcon(self.style().standardIcon(QStyle.SP_DirOpenIcon))
        browse_btn.clicked.connect(self.select_library_root)

        refresh_btn = QPushButton(" Refresh")
        refresh_btn.setIcon(self.style().standardIcon(QStyle.SP_BrowserReload))
        refresh_btn.clicked.connect(self.refresh_all)

        top_bar.addWidget(self.path_label)
        top_bar.addStretch()
        top_bar.addWidget(browse_btn)
        top_bar.addWidget(refresh_btn)
        main_layout.addLayout(top_bar)

        # --- Main Splitter ---
        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(4)

        # 1. Cells Column (List)
        self.cell_list = QListWidget()
        self.cell_list.setAlternatingRowColors(True)  # Visual Enhancement
        self.cell_list.itemClicked.connect(self.on_cell_selected)

        # 2. Views Column (Tree)
        self.view_tree = QTreeWidget()
        self.view_tree.setHeaderHidden(
            True
        )  # Cleaner look since the column title explains it
        self.view_tree.setAlternatingRowColors(True)  # Visual Enhancement
        self.view_tree.setAnimated(True)  # Visual Enhancement (Smooth expanding)
        self.view_tree.itemDoubleClicked.connect(self.on_view_double_clicked)

        # Add to splitter with titles
        splitter.addWidget(self._wrap_in_widget(self.cell_list, "Cells"))
        splitter.addWidget(self._wrap_in_widget(self.view_tree, "Cell Contents"))

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)

        main_layout.addWidget(splitter)

    def _wrap_in_widget(self, widget, title):
        container = QWidget()
        vbox = QVBoxLayout(container)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(4)

        title_label = QLabel(title)
        title_label.setStyleSheet("font-weight: bold; font-size: 13px;")

        vbox.addWidget(title_label)
        vbox.addWidget(widget)
        return container

    def _get_file_icon(self, filename):
        """Generates a dynamic, VS Code-style colored icon based on file extension."""
        _, ext = os.path.splitext(filename)
        ext = ext.lower()

        # Map extensions to colors and short text labels
        if ext in [".sch", ".sym"]:
            bg_color = "#2563eb"  # Blue
            label = "Sch" if ext == ".sch" else "Sym"
        elif ext in [".gds", ".oas", ".gds2", ".gz"]:
            bg_color = "#16a34a"  # Green
            label = "Lay"
        elif ext in [".cdl", ".spice", ".cir"]:
            bg_color = "#ea580c"  # Orange
            label = "Net"
        else:
            # Fallback to the generic OS file icon for unknown types
            return self.style().standardIcon(QStyle.SP_FileIcon)

        # Draw the custom icon badge
        pixmap = QPixmap(22, 22)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)

        # Draw rounded colored box
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(bg_color))
        painter.drawRoundedRect(0, 2, 22, 18, 4, 4)

        # Draw text inside the box
        painter.setPen(QColor("white"))
        font = QFont("Arial", 7, QFont.Bold)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignCenter, label)
        painter.end()

        return QIcon(pixmap)

    # --- Logic ---

    def select_library_root(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Select Project Root")
        if dir_path:
            self.library_root = dir_path
            self.path_label.setText(f"Project Path: {self.library_root}")

            # Save config
            if "paths" not in self.config_manager.config:
                self.config_manager.config["paths"] = {}
            self.config_manager.config["paths"]["library_root"] = dir_path
            self.config_manager.save_config()

            self.refresh_all()

    def refresh_all(self):
        self.cell_list.clear()
        self.view_tree.clear()
        if self.library_root:
            self.populate_cells()

    def populate_cells(self):
        if not os.path.exists(self.library_root):
            return
        try:
            items = sorted(
                [
                    d
                    for d in os.listdir(self.library_root)
                    if os.path.isdir(os.path.join(self.library_root, d))
                    and not d.startswith(".")
                ]
            )
            for item in items:
                self.cell_list.addItem(item)
        except Exception as e:
            self.main_window.append_to_tab("System", f"LibMgr Error: {e}")

    def on_cell_selected(self, item):
        cell_name = item.text()
        self.view_tree.clear()

        # Path to the root of the selected cell
        cell_path = os.path.join(self.library_root, cell_name)

        if os.path.exists(cell_path):
            self._populate_tree_recursive(self.view_tree.invisibleRootItem(), cell_path)
            self.view_tree.expandAll()

    def _populate_tree_recursive(self, parent_item, current_path):
        """Recursively walks directories to build the tree."""
        try:
            items = sorted(os.listdir(current_path))
            for name in items:
                if name.startswith("."):
                    continue

                full_path = os.path.join(current_path, name)
                tree_item = QTreeWidgetItem(parent_item, [name])

                if os.path.isdir(full_path):
                    # It's a folder
                    tree_item.setIcon(0, self.style().standardIcon(QStyle.SP_DirIcon))
                    self._populate_tree_recursive(tree_item, full_path)
                else:
                    # It's a file - USE THE NEW CUSTOM ICON HERE
                    tree_item.setIcon(0, self._get_file_icon(name))
                    # Store full path for the double-click handler
                    tree_item.setData(0, Qt.UserRole, full_path)

        except Exception as e:
            print(f"Error reading {current_path}: {e}")

    def on_view_double_clicked(self, item, column):
        # Retrieve full path stored in UserRole
        full_path = item.data(0, Qt.UserRole)

        # If full_path is None, it's a folder
        if not full_path:
            return

        _, ext = os.path.splitext(full_path)
        self.dispatch_open_request(full_path, ext.lower())

    def dispatch_open_request(self, path, ext):
        action = None
        tool = ""

        if ext in [".sch", ".sym"]:
            action = "xs_load"
            tool = "Xschem"
        elif ext in [".gds", ".oas", ".gds2", ".gz"]:
            action = "kl_open"
            tool = "KLayout"
        elif ext in [".cdl", ".spice", ".cir"]:
            # No direct editor action defined yet, but we log it
            tool = "Netlist"
        else:
            QMessageBox.information(
                self, "Unknown Type", f"No editor configured for {ext}"
            )
            return

        if action:
            self.event_bus.publish_event(
                "ui", "USER_REQUEST", {"action": action, "params": {"path": path}}
            )
            self.main_window.append_to_tab(
                "System", f"Opening {tool}: {os.path.basename(path)}"
            )
