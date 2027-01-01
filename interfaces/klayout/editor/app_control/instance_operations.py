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
    LENGTH_PARAMS = {"w", "l"}
    PITCH_UM = 10.0
    COLUMNS = 10
    LIB_NAME = "SG13_dev"
    NAME_KEY = 1
    MARKER_KEY = 2
    UUID_NAME = "uuid"

    def __init__(self, ctx):
        self.ctx = ctx
        self._ignore_warnings = set()
        self._current = ()
       
    def _is_ignored(self, *names):
        return any(str(k).lower() in self._ignore_warnings for k in names if k)

    def _warn(self, msg):
        if self._is_ignored(*self._current):
            return
        self.ctx.log(f"[KLayout] WARNING: {msg}")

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
            v = _si_to_float(value)
            if p.name.lower() in self.LENGTH_PARAMS:
                v *= 1e6
            return v
        if p.type == T.TypeBoolean:
            return str(value).strip().lower() in ("1", "true", "yes")
        return None

    def _create_variant(self, layout, lib, pcell_name, decl, base_params, props, pcell_params = None):
        params = dict(base_params)
        decls = {p.name.lower(): p for p in decl.get_parameters()}
        fixed = self._fixed_for(pcell_name, pcell_params)

        fixed_applied = {}
        for key, val in fixed.items():
            p = decls.get(str(key).lower())
            if p is None:
                self.ctx.log(f"[KLayout] WARNING: pcell_params: '{pcell_name}' has no parameter '{key}'.")
                continue
            try:
                conv = self._convert(p, val)
            except ValueError as e:
                self.ctx.log(f"[KLayout] WARNING: pcell_params '{key}': {e}")
                continue
            params[p.name] = val if conv is None else conv
            fixed_applied[p.name] = params[p.name]

        lower = {str(k).lower(): v for k, v in props.items()}
        applied = {}
        for name_l, p in decls.items():
            if name_l not in lower or p.name in fixed_applied:
                continue
            try:
                conv = self._convert(p, lower[name_l])
            except ValueError as e:
                self.ctx.log(f"[KLayout] WARNING: param '{p.name}': {e}")
                continue
            params[p.name] = lower[name_l] if conv is None else conv
            applied[p.name] = params[p.name]
        
        pid = lib.layout().pcell_id(pcell_name)
        cell = layout.cell(layout.add_pcell_variant(lib, pid, params))
        return cell, applied, fixed_applied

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

    def _property_keymap(self, property_keys):
        keymap, used = {}, {self.NAME_KEY: "name (reserved)", self.MARKER_KEY: "marker (reserved)"}
        for name, key in (property_keys or {}).items():
            n = str(name).lower()
            if n == "name":
                continue
            if isinstance(key, bool) or not isinstance(key, int) or key < 1:
                self.ctx.log(f"[KLayout] WARNING: property_keys '{name}': key {key!r} is not a positive integer.")
                continue
            if key in used:
                self.ctx.log(f"[KLayout] WARNING: property_keys '{name}': key {key} already used by {used[key]}.")
                continue
            used[key] = name
            keymap[n] = key

        return keymap

    def _set_instance_props(self, kl_inst, inst_name, props, keymap):
        kl_inst.set_property(self.NAME_KEY, str(inst_name))
        kl_inst.set_property(self.MARKER_KEY, "1")
        unmapped = set()

        for key, val in props.items():
            n = str(key).lower()
            if n == "name":
                continue

            k = keymap.get(n)
            if k is None:
                unmapped.add(str(key))
                continue
            kl_inst.set_property(k, str(val))
        return unmapped

    def _resolve(self, layout, refs, name, props, pcell_params = None):
        hit = self._find_lib_pcell(name)
        if hit is not None:
            lib, decl = hit
            base = {p.name: p.default for p in decl.get_parameters()}
            cell, applied, fixed = self._create_variant(layout, lib, name, decl, base, props, pcell_params)
            return cell, "library", {**fixed, **applied}

        ref = self._find_ref(refs, name)
        if ref is None:
            return None
        src = ref.cell(name)

        if src.is_pcell_variant() and src.library() is not None:
            base = dict(src.pcell_parameters_by_name())
            cell, applied, fixed = self._create_variant(layout, src.library(), src.basic_name(), src.pcell_declaration(), base, props, pcell_params)
            return cell, "GDS-PCell", {**fixed, **applied}
        
        if src.is_proxy():
            self._warn(f"'{name}' is static; PCell library may not be loaded")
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

    @staticmethod
    def _pin_positions(layout, kl_inst):
        result = {}
        cell = layout.cell(kl_inst.cell_index)
        inst_trans = kl_inst.dcplx_trans

        for li in layout.layer_indexes():
            it = cell.begin_shapes_rec(li)
            while not it.at_end():
                shape = it.shape()
                if shape.is_text():
                    txt = shape.dtext
                    p = inst_trans * (it.dtrans() * pya.DPoint(txt.x, txt.y))
                    result.setdefault(txt.string, []).append(
                        (round(p.x, 4), round(p.y, 4), str(layout.get_info(li)))
                    )
                it.next()
        return result

    def _fixed_for(self, pcell_name, pcell_params):
        for key, val in (pcell_params or {}).items():
            if str(key).lower() == str(pcell_name).lower() and isinstance(val, dict):
                return val
        return {}

    def list_pins(self):
        try:
            view = pya.Application.instance().main_window().current_view()
            if view is None:
                self.ctx.log("[KLayout] ERROR: No active view.")
                return {"error": "No active view"}
            
            cv = view.active_cellview()
            if not cv.is_valid():
                self.ctx.log("[KLayout] ERROR: No valid cellview.")
                return {"error": "No valid cellview"}

            layout = cv.layout()
            count = 0
            for kl_inst in cv.cell.each_inst():
                if kl_inst.property(self.MARKER_KEY) != "1":
                    continue
                count += 1

                name = kl_inst.property(self.NAME_KEY) or "?"
                cell = layout.cell(kl_inst.cell_index)
                pins = self._pin_positions(layout, kl_inst)
                self.ctx.log(f"[KLayout] {name} ({cell.name}): {len(pins)} pin labels")

                for pin, pts in sorted(pins.items()):
                    desc = ", ".join(f"({x}, {y}) [{lay}]" for x, y, lay in pts)
                    self.ctx.log(f"[KLayout] {pin}: {desc}")
            
            if count == 0:
                self.ctx.log("[KLayout] No generated instances found. Run 'Generate Instances' first.")
            return {"instance_count": count}

        except Exception as e:
            self.ctx.log(f"[KLayout] EXCEPTION: {e}\n{traceback.format_exc()}")
            return {"error": str(e)}

    def _find_uuid(self, props):
        for key, val in props.items():
            if str(key).lower() == self.UUID_NAME and val:
                return str(val).strip()
        return None

    def _index_existing(self, top, uuid_key):
        existing, duplicates, legacy = {}, [], []
        for kl_inst in top.each_inst():
            u = kl_inst.property(uuid_key)
            if u:
                u = str(u)
                if u in existing:
                    duplicates.append(u)
                else:
                    existing[u] = kl_inst
            elif kl_inst.property(self.MARKER_KEY) == "1":
                legacy.append(str(kl_inst.property(self.NAME_KEY) or "?"))
        return existing, duplicates, legacy

    @staticmethod
    def _preview(items, limit = 10):
        items = list(items)
        text = ", ".join(items[:limit])
        return text + (f", ... (+{len(items) - limit})" if len(items) > limit else "")

    def notify_instances(self, instances, gds_files = None, cell_mapping = None, pcell_params = None, ignore_warnings = None, property_keys = None):
        self._ignore_warnings = {str(k).lower() for k in (ignore_warnings or [])}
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

            keymap = self._property_keymap(property_keys)
            uuid_key = keymap.get(self.UUID_NAME)

            existing, legacy = {}, []

            if uuid_key is None:
                self.ctx.log(
                    f"[KLaout] WARNING: property_keys has no '{self.UUID_Name}' entry. "
                    "Cannot match instances, all generated instances are recreated." 
                )
                
                for old in [i for i in top.each_inst() if i.property(self.MARKER_KEY) == "1"]:
                    old.delete()
            
            else:
                existing, duplicates, legacy = self._index_existing(top, uuid_key)
                if duplicates:
                    self.ctx.log(
                        f"[KLayout] WARNING: duplicate UUIDs fpund in layout, only the first instance is synchronised: "
                        f"{self._preview(sorted(set(duplicates)))}"
                    )
                
                if legacy:
                    self.ctx.log(
                        f"[KLayout] WARNING: {len(legacy)} generated instance(s) without UUID are left untouched: "
                        f"{self._preview(legacy)}"
                    )
            
            incoming = {self._find_uuid(dict(i.get("properties") or {})) for i in instances}
            incoming.discard(None)
            
            unmapped_all = set()
            updated = 0
            skipped = []
            skipped_names = []
            to_create = []

            for inst in instances:
                stem = self._stem(inst.get("symbol", ""))
                name = self._target_name(inst.get("symbol", ""), cell_mapping)
                inst_name = inst.get("name", "?")
                props = dict(inst.get("properties") or {})

                if self.ONLY and name not in self.ONLY:
                    if not self._is_ignored(stem, name, inst_name):
                        skipped.append(stem if stem == name else f"{stem} -> {name}")
                        skipped_names.append(inst_name)
                    continue
                
                u = self._find_uuid(props) if uuid_key is not None else None
                kl_inst = existing.get(u) if u else None
                if kl_inst is not None:
                    unmapped_all |= self._set_instance_props(kl_inst, inst_name, props, keymap)
                    updated += 1
                    continue
                
                to_create.append((stem, name, inst_name, props))
            
            stale = [str(i.property(self.NAME_KEY) or u) for u, i in existing.items() if u not in incoming]

            if stale:
                self.ctx.log(
                    f"[KLayout] WARNING: {len(stale)} instance(s) in layout no longer exist in Xschem "
                    f"(not deleted): {self._preview(stale)}"
                )
            
            pitch = int(round(self.PITCH_UM / layout.dbu))
            origin_x, origin_y = 0, 0
            if existing or legacy:
                bb = top.bbox()
                if not bb.empty():
                    origin_x, origin_y = bb.left, bb.top + pitch

            placed = 0
            for stem, name, inst_name, props in to_create:
                if name != stem:
                    self.ctx.log(f"[KLayout] Mapping: '{stem}' -> '{name}'")

                self._current = (stem, name, inst_name)

                result = self._resolve(layout, refs, name, props, pcell_params)
                if result is None:
                    if not self._is_ignored(stem, name, inst_name):
                        skipped.append(stem if stem == name else f"{stem} -> {name}")
                    continue
                
                cell, source, applied = result

                self.ctx.log(f"[KLayout] {inst_name}: '{name}' from {source}, params {applied}")

                if cell.bbox().empty():
                    self.ctx.log(f"[KLayout] WARNING: {inst_name}: cell '{cell.name}' has empty geometry.")
                
                x = origin_x + (placed % self.COLUMNS) * pitch
                y = origin_y + (placed // self.COLUMNS) * pitch
                kl_inst = top.insert(pya.CellInstArray(cell.cell_index(), pya.Trans(x, y)))

                unmapped_all |= self._set_instance_props(kl_inst, inst_name, props, keymap)
                placed += 1
            
            if unmapped_all:
                self.ctx.log(
                    "[KLayout] Properties without an integer key (not sorted): "
                    f"{', '.join(sorted(unmapped_all))}. Add them to 'property_keys' to store them in config."
                )
            
            self.ctx.log(
                f"[KLayout] Placed {placed} new, updated {updated}, skipped {len(skipped)}, "
                f"not in Xschem anymore {len(stale)}."
            )
            
            if to_create and placed == 0:
                self.ctx.log(f"[KLayout] Libraries: {list(pya.Library.library_names())}")

                tops = [c.name for r in refs for c in r.top_cells()][:30]
                self.ctx.log(f"[KLayout] Top cells in GDS files: {tops}")
                self.ctx.log(f"[KLayout] Skipped symbols: {sorted(set(skipped))}")

            view.add_missing_layers()
            if placed:
                view.zoom_fit()

            return {"operation": "notify_instances", "placed": placed, "skipped": len(skipped), "skipped_names": skipped_names}

        except Exception as e:
            self.ctx.log(f"[KLayout] EXCEPTION in create: {e}\n{traceback.format_exc()}")
            return {"error": str(e)} 
