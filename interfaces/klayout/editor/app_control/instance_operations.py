import traceback
import pya

class InstanceOperations:
    PLACEHOLDER = "OO_PLACEHOLDER"
    LAYER = (1,0)
    SIZE_UM = 10.0
    PITCH_UM = 20.0
    COLUMNS = 10

    def __init__(self, ctx):
        self.ctx = ctx

    def notify_instances(self, instances):
        try:
            view = pya.Application.instance().main_window().current_view()
            if view is None:
                self.ctx.log("[KLayout] ERROR: No active view. Open a layout first.")
                return {"error": "No active view"}

            cv = view.active_cellview()
            if not cv.is_valid():
                self.ctx.log("[KLayout] ERROR: No valid cellview.")
                return {"error": "No valid cellview"}

            layout = cv.layout()
            top = cv.cell
            dbu = layout.dbu

            ph = layout.cell(self.PLACEHOLDER)
            if ph is None:
                idx = layout.add_cell(self.PLACEHOLDER)
                ph = layout.cell(idx)
                
                if ph is None:
                    ver = pya.Application.instance().version()
                    self.ctx.log(
                        f"[KLayout] ERROR: Could not create cell '{self.PLACEHOLDER}' "
                        f"(KLayout {ver}, editable={layout.is_editable()}, add_cell index={idx!r})."
                    )
                    return {"error": "Cell creation failed"}
                
                size = int(round(self.SIZE_UM / dbu))
                layer = layout.layer(*self.LAYER)
                ph.shapes(layer).insert(pya.Box(0, 0, size, size))

            old = [i for i in top.each_inst() if i.cell_index == ph.cell_index()]
            for inst in old:
                inst.delete()

            pitch = int(round(self.PITCH_UM / dbu))
            for n, _ in enumerate(instances):
                x = (n % self.COLUMNS) * pitch
                y = (n // self.COLUMNS) * pitch
                top.insert(pya.CellInstArray(ph.cell_index(), pya.Trans(x, y))) 

            view.add_missing_layers()
            view.zoom_fit()
            self.ctx.log(f"[KLayout] Created {len(instances)} instances in '{top.name}'.")
            return {"created": len(instances)}

        except Exception as e:
            self.ctx.log(f"[KLayout] EXCEPTION in create: {e}\n{traceback.format_exc()}")
            return {"error": str(e)}  