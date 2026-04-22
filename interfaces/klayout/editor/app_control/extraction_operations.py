import pya
import os
import threading
from .l2n_manager import L2NTreeManager


class ExtractionOperations:
    # Class-level lock to prevent concurrent extraction execution
    _extraction_lock = threading.Lock()

    def __init__(self, ctx):
        self.ctx = ctx
        self.l2n_manager = None

    def dump_design(self):
        """
        Loads the .lvsdb or .l2n database, attaches the L2NTreeManager, and dumps
        the hierarchical Netlist Database Browser (NDB) structure.
        """
        with self._extraction_lock:
            self.ctx.log("[KLayout] Starting Hierarchical Design Dump...")

            view = pya.Application.instance().main_window().current_view()
            if view is None:
                return {"error": "No view active"}

            cv = view.active_cellview()
            if not cv.is_valid():
                return {"error": "No valid cellview"}

            layout = cv.layout()
            layout_path = cv.filename()

            if not layout_path:
                msg = "Layout has no associated file path. Save the layout first."
                self.ctx.log(f"[KLayout] Error: {msg}")
                return {"error": msg}

            # 1. Resolve extraction file paths
            base_path = os.path.splitext(layout_path)[0]
            lvs_path = base_path + ".lvsdb"
            l2n_path = base_path + ".l2n"

            has_lvs = os.path.exists(lvs_path)
            has_l2n = os.path.exists(l2n_path)

            if not has_lvs and not has_l2n:
                msg = "No extraction DB found. Please run LVS first."
                self.ctx.log(f"[KLayout] Error: {msg}")
                return {"error": msg}

            # 2. Load the Database (Prefer LVS over L2N)
            try:
                if has_lvs:
                    self.ctx.log(
                        f"[KLayout] Loading LVS database: {os.path.basename(lvs_path)}"
                    )
                    lvs_db = pya.LayoutVsSchematic.new()
                    lvs_db.read(lvs_path)
                    db_index = view.add_lvsdb(lvs_db)
                    # THE FIX: Added cv.index() as the second argument
                    view.show_lvsdb(db_index, cv.index())

                    # Store reference for manager fallback
                    self.ctx.l2n_db = lvs_db
                else:
                    self.ctx.log(
                        f"[KLayout] Falling back to L2N database: {os.path.basename(l2n_path)}"
                    )
                    l2n = pya.LayoutToNetlist()
                    l2n.read(l2n_path)
                    self.ctx.l2n_db = l2n
                    db_index = view.add_l2ndb(l2n)
                    view.show_l2ndb(db_index, cv.index())

            except Exception as e:
                return {"error": f"Failed to load database: {e}"}

            # 3. Attach to KLayout's Native GUI Netlist Browser
            try:
                self.ctx.log("ExtractionOperations: Initializing L2N Tree Manager...")
                self.l2n_manager = L2NTreeManager(self.ctx)
                success = self.l2n_manager.attach_to_active_database()

                if success:
                    self.ctx.log(
                        "ExtractionOperations: L2N Tree Manager successfully attached."
                    )
                else:
                    self.ctx.log(
                        "ExtractionOperations: Failed to attach L2N Tree Manager.",
                        level="error",
                    )
            except Exception as e:
                self.ctx.log(f"[ERROR] GUI attachment failed: {e}")
                pass

            # 4. Extract data hierarchically via the L2N Manager
            dbu = layout.dbu if layout else 0.001

            # DELEGATED TO L2N TREE MANAGER
            hierarchy_data = self.l2n_manager.export_tree_json()
            if "error" in hierarchy_data:
                return hierarchy_data

            self.ctx.log("[KLayout] Hierarchical NDB dump complete.")
            top_cell_name = hierarchy_data.get("name", "Unknown")

            return {
                "top_cell": top_cell_name,
                "dbu": dbu,
                "hierarchy": hierarchy_data,
            }

    def load_sdl_database(self, lvsdb_path):
        """
        Instantly loads a pre-computed LVS database into the GUI without re-running extraction.
        """
        self.ctx.log(f"[KLayout] Loading pre-computed LVS database: {lvsdb_path}")
        view = pya.Application.instance().main_window().current_view()

        if view is None:
            return False

        # THE FIX: We need the active cellview to pass cv.index() to show_lvsdb
        cv = view.active_cellview()
        if not cv.is_valid():
            return False

        try:
            lvs_db = pya.LayoutVsSchematic.new()
            lvs_db.read(lvsdb_path)
            lvs_index = view.add_lvsdb(lvs_db)
            # THE FIX: Added cv.index() as the second argument
            view.show_lvsdb(lvs_index, cv.index())

            self.ctx.l2n_db = lvs_db

            self.ctx.log("ExtractionOperations: Initializing L2N Tree Manager...")
            self.l2n_manager = L2NTreeManager(self.ctx)
            success = self.l2n_manager.attach_to_active_database()

            if success:
                self.ctx.log(
                    "ExtractionOperations: L2N Tree Manager successfully attached."
                )
            else:
                self.ctx.log(
                    "ExtractionOperations: Failed to attach L2N Tree Manager.",
                    level="error",
                )

            self.ctx.log(
                "[KLayout] Successfully loaded LVS database into cross-probing browser."
            )
            return True
        except Exception as e:
            self.ctx.log(f"[KLayout] Failed to load LVS DB: {e}")
            return False
