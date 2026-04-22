import pya
import os


class FileOperations:
    def __init__(self, ctx):
        self.ctx = ctx

    def _find_associated_lvsdb(self, layout_file_path):
        """
        Searches for a matching .lvsdb file.
        Scope:
        1. Exact same directory.
        2. One hierarchy level up (Parent directory).
        3. Immediate subdirectories of the Parent directory (Sibling folders).
        """
        base_name = os.path.splitext(os.path.basename(layout_file_path))[0]
        target_name = base_name + ".lvsdb"
        layout_dir = os.path.dirname(layout_file_path)

        # 1. Check exact same directory
        direct_path = os.path.join(layout_dir, target_name)
        if os.path.exists(direct_path):
            return direct_path

        # 2. Go one level up
        parent_dir = os.path.dirname(layout_dir)
        if not parent_dir or parent_dir == layout_dir:
            return None

        # Check the parent directory itself
        parent_path = os.path.join(parent_dir, target_name)
        if os.path.exists(parent_path):
            return parent_path

        # 3. Check all immediate subdirectories of the parent (Siblings to layout_dir)
        try:
            for item in os.listdir(parent_dir):
                item_path = os.path.join(parent_dir, item)
                if os.path.isdir(item_path):
                    candidate = os.path.join(item_path, target_name)
                    if os.path.exists(candidate):
                        return candidate
        except PermissionError:
            pass

        return None

    def open_layout(self, file_path):
        try:
            self.ctx.log(f"[KLayout] Opening layout: {file_path}")
            main_window = pya.Application.instance().main_window()
            if main_window:
                while main_window.current_view():
                    main_window.current_view().close()

                pdk_env_name = os.environ.get("PDK", "ihp-sg13g2")
                tech_obj = self.ctx.sys_ops.register_technology(pdk_env_name)

                if tech_obj:
                    actual_tech_name = tech_obj.name
                    self.ctx.log(
                        f"[KLayout] Using resolved technology name: '{actual_tech_name}'"
                    )
                else:
                    actual_tech_name = pdk_env_name
                    self.ctx.log(
                        f"[KLayout] Warning: Technology load failed. Defaulting to '{actual_tech_name}'"
                    )

                main_window.load_layout(file_path, actual_tech_name, 0)
                self.ctx.sys_ops.setup_view_layers(tech_obj, pdk_env_name)

                if main_window.current_view():
                    main_window.current_view().max_hier()
                    main_window.current_view().zoom_fit()

                # --- AUTO-LOAD LVSDB WITH EXPANDED SCOPE ---
                lvsdb_path = self._find_associated_lvsdb(file_path)

                if lvsdb_path:
                    self.ctx.log(
                        f"[KLayout] Auto-detected matching LVS database: {lvsdb_path}"
                    )

                    if hasattr(self.ctx, "extract_ops"):
                        self.ctx.extract_ops.load_sdl_database(lvsdb_path)
                    else:
                        self.ctx.log(
                            "[KLayout] Error: extract_ops not found on controller context."
                        )
                else:
                    self.ctx.log(
                        "[KLayout] No matching .lvsdb found in local or sibling directories."
                    )
                    # --- NATIVE KLAYOUT WARNING POPUP ---
                    pya.MessageBox.warning(
                        "SDL Binding Operator",
                        "No .lvsdb found.\nPlease run LVS and reload the layout to use SDL.",
                        pya.MessageBox.Ok,
                    )

                return f"Opened {file_path}"
            return "Error: No Main Window"
        except Exception as e:
            raise Exception(f"Failed to open layout: {str(e)}")
