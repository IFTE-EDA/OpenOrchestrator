import traceback
import pya
import os
import re

_SI = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3,
       "k": 1e3, "meg": 1e6, "g": 1e9}

def _si_to_float(text):
    m = re.fullmatch(r"([+-]?\d*\.?\d+(?:e[+-]?\d+)?)\s*(meg|[fpnumkg])?", str(text).strip().lower())

    if not m:
        raise ValueError(f"not a number: {text!r}")
    return float(m.group(1)) * _SI.get(m.group(2) or "", 1.0)

class InstanceOperations:
    ONLY = set()
    LENGTH_PARAMS = {"w", "1"}
    PITCH_UM = 10.0
    COLUMNS = 10
    MARKER = "oo_generated"
    LIB_NAME = "SG13_dev"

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
    
    @staticmethod
    def _find_lib_pcell(name):
        for lid in pya.Library.library_ids():
            lib = pya.Library.library_by_id(lid)
            if lib is None:
                continue
            
            decl = lib.layout().pcell_declaration(name)
            if decl is not None:
                return lib, decl
        return None

    def _convert(self, p, value):
        T = pya.PCellParameterDeclaration
        if p.type == T.TypeString:
            return str(value)
        if p.type == T.TypeInt:
            return int(round(_si_to_float(value)))
        if p.type == T.TypeDouble:
            return _si_to_float(value) 
        return None

    def _create_variant(self, layout, lib, pcell_name, decl, base_params, props):
        params = dict(base_params)
        lower = {str(k).lower(): v for k, v in props.items()}

        pcell_names = [p.name for p in decl.get_parameters()]
        unmatched = sorted(set(lower) - {n.lower() for n in pcell_names})
        self.ctx.log(f"[KLayout] props received: {sorted(lower)}")
        self.ctx.log(f"[KLayout] PCell params: {pcell_names}")
        self.ctx.log(f"[KLayout] unmatched props: {unmatched}")
        
        applied = {}
        
        for p in decl.get_parameters():
            key = p.name.lower()
            if key not in lower:
                continue
            try:
                val = self._convert(p, lower[key])
            except ValueError as e:
                self.ctx.log(f"[KLayout] WARNING: param '{p.name}': {e}")
                continue
            if val is not None:
                params[p.name] = val
                applied[p.name] = val

        pid = lib.layout().pcell_id(pcell_name)
        cell = layout.cell(layout.add_pcell_variant(lib, pid, params))
        return cell, applied

    @staticmethod
    def _get_static_cell(layout, src, name):
        existing = layout.cell(name)
        if existing is not None:
            return existing
        
        idx = layout.add_cell(name)
        new = layout.cell(idx)
        new.copy_tree(src)
        return new

    @staticmethod
    def _stem(symbol):
        base = os.path.basename(symbol or "")
        return base[:-4] if base.endswith(".sym") else base

    def _target_name(self, symbol, mapping):
        low = {str(k).lower(): v for k, v in (mapping or {}).items()}
        sym = symbol or ""
        base = os.path.basename(sym)

        for key in (sym, base, self._stem(sym)):
            if key.lower() in low:
                return str(low[key.lower()])
        return self._stem(sym)

    def _resolve(self, layout, refs, name, props):
        hit = self._find_lib_pcell(name)
        if hit is not None:
            lib, decl = hit
            base = {p.name: p.default for p in decl.get_parameters()}
            cell, applied = self._create_variant(layout, lib, name, decl, base, props)
            return cell, "library", applied

        ref = self._find_ref(refs, name)
        if ref is None:
            return None
        src = ref.cell(name)

        if src.is_pcell_variant() and src.library() is not None:
            base = dict(src.pcell_parameters_by_name())
            cell, applied = self._create_variant(layout, src.library(), src.basic_name(), src.pcell_declaration(), base, props)
            return cell, "GDS-PCell", applied
        
        if src.is_proxy():
            self.ctx.log(f"[KLayout] WARNING: '{name}' is static; PCell library may not be loaded")
        return self._get_static_cell(layout, src, name), "GDS-static", {}
    
    def ensure_pcell_library(self):
        if self.LIB_NAME in pya.Library.library_names():
            return True
        import importlib
        import sys 

        root = os.environ.get("PDK_ROOT")
        pdk = os.environ.get("PDK", "ihp-sg13g2")
        if not root:
            self.ctx.log("[KLayout] WARNING: PDK_ROOT not set, cannot load PCell library")
            return False

        base = os.path.join(root, pdk, "libs.tech", "klayout", "python")
        for p in (base, os.path.join(base, "pycell4klayout-api", "source", "python")):
            if os.path.isdir(p) and p not in sys.path:
                sys.path.append(p)

        try:
            importlib.import_module("sg13g2_pycell_lib")
        except Exception:
            self.ctx.log(f"[KLayout] ERROR: loading sg13g2_pycell_lib failed:\n{traceback.format_exc()}")   
            return False

        ok = self.LIB_NAME in pya.Library.library_names()
        self.ctx.log(f"[KLayout] PCell library {'loaded' if ok else 'NOT registered'}.")
        return ok

    def notify_instances(self, instances, gds_files = None, cell_mapping = None):
        try:
            view = pya.Application.instance().main_window().current_view()
            if view is None:
                self.ctx.log("[KLayout] ERROR: No active view. Open a layout first.")
                return {"error": "No active view"}

            cv = view.active_cellview()
            if not cv.is_valid():
                self.ctx.log("[KLayout] ERROR: No valid cellview.")
                return {"error": "No valid cellview"}

            self.ensure_pcell_library()

            refs = self._load_refs(gds_files or [])
            
            layout = cv.layout()
            top = cv.cell

            for old in [i for i in top.each_inst() if i.property(self.MARKER) == "1"]:
                old.delete()

            pitch = int(round(self.PITCH_UM / layout.dbu))
            placed, skipped = 0, []
            for inst in instances:
                stem = self._stem(inst.get("symbol", ""))
                name = self._target_name(inst.get("symbol", ""), cell_mapping)
                if name != stem:
                    self.ctx.log(f"[KLayout] Mapping: '{stem}' -> '{name}'")
                inst_name = inst.get("name", "?")
                props = dict(inst.get("properties") or {})

                if self.ONLY and name not in self.ONLY:
                    skipped.append(stem if stem == name else f"{stem} -> {name}")
                    continue

                result = self._resolve(layout, refs, name, props)
                if result is None:
                    skipped.append(stem if stem == name else f"{stem} -> {name}")
                    continue
                cell, source, applied = result
                self.ctx.log(f"[KLayout] {inst_name}: '{name}' from {source}, params {applied}")

                if cell.bbox().empty():
                    self.ctx.log(f"[KLayout] WARNING: {inst_name}: cell '{cell.name}' has empty geometry.")

                x = (placed % self.COLUMNS) * pitch
                y = (placed // self.COLUMNS) * pitch
                kl_inst = top.insert(pya.CellInstArray(cell.cell_index(), pya.Trans(x, y)))

                props.setdefault("name", inst_name)
                for key, val in props.items():
                    kl_inst.set_property(str(key), str(val))
                kl_inst.set_property(self.MARKER, "1")
                placed += 1

            self.ctx.log(f"[KLayout] Placed {placed} devices, skipped {len(skipped)}.")
            if placed == 0:
                self.ctx.log(f"[KLayout] Libraries: {list(pya.Library.library_names())}")
                
                tops = [c.name for r in refs for c in r.top_cells()][:30]
                self.ctx.log(f"[KLayout] Top cells in GDS files: {tops}")
                self.ctx.log(f"[KLayout] Skipped symbols: {sorted(set(skipped))}")
            
            view.add_missing_layers()
            view.zoom_fit()

            return {"operation": "notify_instances", "placed": placed, "skipped": len(skipped)}

        except Exception as e:
            self.ctx.log(f"[KLayout] EXCEPTION in create: {e}\n{traceback.format_exc()}")
            return {"error": str(e)} 
