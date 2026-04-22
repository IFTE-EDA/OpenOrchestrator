import pya
import os
import glob


class SystemOperations:
    def __init__(self, ctx):
        self.ctx = ctx

    def initialize(self, application, version):
        self.ctx.log(f"[KLayout] Handshake received from {application} v{version}")
        pdk_name = os.environ.get("PDK", "ihp-sg13g2")
        self.register_technology(pdk_name)
        return "OK"

    def register_technology(self, pdk_name):
        pdk_root = os.environ.get("PDK_ROOT")
        if not pdk_root:
            self.ctx.log("[KLayout] Error: PDK_ROOT environment variable not set.")
            return None

        tech_dir = os.path.join(pdk_root, pdk_name, "libs.tech/klayout/tech")
        if not os.path.exists(tech_dir):
            self.ctx.log(f"[KLayout] Error: Tech directory not found at {tech_dir}")
            return None

        lyt_path = None
        expected = os.path.join(tech_dir, f"{pdk_name}.lyt")

        if os.path.exists(expected):
            lyt_path = expected
        else:
            lyt_files = glob.glob(os.path.join(tech_dir, "*.lyt"))
            if lyt_files:
                lyt_path = lyt_files[0]
                self.ctx.log(
                    f"[KLayout] Found technology definition: {os.path.basename(lyt_path)}"
                )

        if not lyt_path:
            self.ctx.log(f"[KLayout] Error: No .lyt file found in {tech_dir}")
            return None

        tech = pya.Technology.technology_by_name(pdk_name)
        if tech is None:
            self.ctx.log(
                f"[KLayout] Registering new technology container: '{pdk_name}'"
            )
            tech = pya.Technology.create_technology(pdk_name)

        try:
            tech.load(lyt_path)
            self.ctx.log(
                f"[KLayout] Loaded configuration from {os.path.basename(lyt_path)}"
            )
        except Exception as e:
            self.ctx.log(f"[KLayout] CRITICAL: Failed to load .lyt file: {e}")

        return tech

    def setup_view_layers(self, tech, pdk_name_hint):
        try:
            view = pya.LayoutView.current()
            if not view or not tech:
                return

            lyp_path = tech.eff_layer_properties_file()

            if not lyp_path or not os.path.exists(lyp_path):
                pdk_root = os.environ.get("PDK_ROOT")
                if pdk_root:
                    tech_dir = os.path.join(
                        pdk_root, pdk_name_hint, "libs.tech/klayout/tech"
                    )
                    if os.path.exists(tech_dir):
                        lyp_files = glob.glob(os.path.join(tech_dir, "*.lyp"))
                        if lyp_files:
                            lyp_path = lyp_files[0]
                            self.ctx.log(
                                f"[KLayout] Fallback: Using layer properties {os.path.basename(lyp_path)}"
                            )

            if lyp_path and os.path.exists(lyp_path):
                view.load_layer_props(lyp_path)
                self.ctx.log(f"[KLayout] Layers loaded successfully.")
            else:
                self.ctx.log(
                    f"[KLayout] Warning: Could not find any .lyp file in tech directory."
                )

        except Exception as e:
            self.ctx.log(f"[KLayout] View Setup Warning: {e}")

    def execute_python(self, code_str):
        try:
            self.ctx.log(f"[KLayout] Executing arbitrary Python...")
            exec(
                code_str,
                {"pya": pya, "main_window": pya.Application.instance().main_window()},
            )
            return "Execution successful"
        except Exception as e:
            raise Exception(f"Python Execution Error: {str(e)}")

    def app_exit(self):
        pya.Application.instance().exit(0)
        return "Exiting"

    def get_status(self):
        cv = pya.CellView.active()
        if cv is None:
            return {"file": None, "active": False}
        return {
            "file": cv.filename(),
            "modified": cv.is_modified(),
            "cell_name": cv.cell_name,
        }
