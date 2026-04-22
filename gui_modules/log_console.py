from PySide6.QtWidgets import QWidget, QVBoxLayout, QTabWidget, QTextEdit
from PySide6.QtGui import QTextCursor, QGuiApplication


class LogConsoleWidget(QWidget):
    def __init__(self, tab_names, is_muted_callback, parent=None):
        super().__init__(parent)
        self.is_muted_callback = is_muted_callback
        self.log_widgets = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        for name in tab_names:
            text_edit = QTextEdit()
            text_edit.setReadOnly(True)
            # Stripped hardcoded dark mode colors; kept monospace formatting
            text_edit.setStyleSheet("font-family: 'Monospace'; font-size: 13px;")
            self.tabs.addTab(text_edit, name)
            self.log_widgets[name] = text_edit

    def append_to_tab(self, tab_name, message):
        # Check the mute condition using the callback
        if self.is_muted_callback() and "alive" in str(message).lower():
            return

        widget = self.log_widgets.get(tab_name)
        if widget:
            widget.moveCursor(QTextCursor.End)
            widget.insertPlainText(f"{message}\n")
            widget.moveCursor(QTextCursor.End)

    def copy_current_tab(self, system_log_callback):
        current_widget = self.tabs.currentWidget()
        if isinstance(current_widget, QTextEdit):
            clipboard = QGuiApplication.clipboard()
            clipboard.setText(current_widget.toPlainText())
            system_log_callback("System", "Log content copied to clipboard.")

    def clear_current_tab(self):
        current_widget = self.tabs.currentWidget()
        if isinstance(current_widget, QTextEdit):
            current_widget.clear()
