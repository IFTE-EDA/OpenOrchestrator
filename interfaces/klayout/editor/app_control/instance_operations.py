import traceback
import pya
import os

class InstanceOperations:
    ONLY = set()
    PITCH_UM = 10.0
    COLUMNS = 10

    def __init__(self, ctx):
        self.ctx = ctx

    def _load_refs(self, gds_files):
        refs = []
        for path in gds_files:
            if not os.path.isfile(path):
                self.ctx.log(f"[KLayout] WARNING: GDS not found: {path}")
                continue
            
            lay = pya.Layout()
            lay.read(path)
            refs.append(lay)
        return refs

    @staticmethod
    def _find_ref(refs, name):
        for r in refs:
            if r.cell(name) is not None:
                return r
        return None
    
    def _get_cell(self, layout, refs, name):
        existing = layout.cell(name)
        if existing is not None:
            return existing
        
        ref = self._find_ref(refs, name)
        if ref is None:
            return None
        idx = layout.add_cell(name)
        new = layout.cell(idx)
        new.copy_tree(ref.cell(name))
        return new
    
    def notify_instances(self, instances, gds_files = None):
        try:
            view = pya.Application.instance().main_window().current_view()
            if view is None:
                self.ctx.log("[KLayout] ERROR: No active view. Open a layout first.")
                return {"error": "No active view"}

            cv = view.active_cellview()
            if not cv.is_valid():
                self.ctx.log("[KLayout] ERROR: No valid cellview.")
                return {"error": "No valid cellview"}

            refs = self._load_refs(gds_files or [])
            if not refs:
                self.ctx.log("[KLayout] ERROR: No GDS file could be loaded.")
                return {"error": "No GDS loaded"}
            
            layout = cv.layout()
            top = cv.cell

            old = [i for i in top.each_inst() if self._find_ref(refs, layout.cell(i.cell_index).name) is not None]
            for inst in old:
                inst.delete()

            pitch = int(round(self.PITCH_UM / layout.dbu))
            placed, skipped = 0, []
            for inst in instances:
                sym = os.path.basename(inst.get("symbol", ""))
                name = sym[:-4] if sym.endswith(".sym") else sym

                if (self.ONLY and name not in self.ONLY) or self._find_ref(refs, name) is None:
                    skipped.append(name)
                    continue

                cell = self._get_cell(layout, refs, name)
                x = (placed % self.COLUMNS) * pitch
                y = (placed // self.COLUMNS) * pitch
                top.insert(pya.CellInstArray(cell.cell_index(), pya.Trans(x, y)))
                placed += 1

            self.ctx.log(f"[KLayout] Placed {placed} devices, skipped {len(skipped)}.")
            if placed == 0:
                tops = [c.name for r in refs for c in r.top_cells()][:30]
                self.ctx.log(f"[KLayout] Top cells in GDS files: {tops}")
                self.ctx.log(f"[KLayout] Skipped symbols: {sorted(set(skipped))}")
            
            view.add_missing_layers()
            view.zoom_fit()
            return {"placed": placed}

        except Exception as e:
            self.ctx.log(f"[KLayout] EXCEPTION in create: {e}\n{traceback.format_exc()}")
            return {"error": str(e)} 
