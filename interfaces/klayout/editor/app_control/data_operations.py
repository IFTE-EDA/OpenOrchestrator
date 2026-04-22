import os
import json
import pya


class DataOperations:
    def __init__(self, ctx):
        self.ctx = ctx

    def load_markers(self, path):
        if not os.path.exists(path):
            return f"Error: Marker file not found: {path}"
        try:
            self.ctx.log(f"[KLayout] Loading markers: {path}")
            pya.MainWindow.instance().create_rdb(path)
            pya.Application.instance().main_window().raise_()
            return f"Loaded markers from {os.path.basename(path)}"
        except Exception as e:
            return f"Failed to load markers: {str(e)}"
