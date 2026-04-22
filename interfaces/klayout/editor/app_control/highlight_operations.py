import pya
import traceback


class HighlightOperations:
    def __init__(self, ctx):
        self.ctx = ctx

    def _get_browser_and_circuits(self, prefix):
        """Helper to cleanly extract both native C++ Netlists (Layout and Schematic)."""
        app = pya.Application.instance()
        view = app.main_window().current_view()
        if not view:
            self.ctx.log(f"{prefix} ERROR: No active view found.")
            return None, None, None

        # Handle the Pybind11 method vs. property safely for browser
        browser = getattr(view, "netlist_browser", None)
        if browser:
            browser = browser() if callable(browser) else browser

        if not browser:
            self.ctx.log(
                f"{prefix} ERROR: Netlist browser not active. Please open LVS/L2N database."
            )
            return None, None, None

        try:
            # Safely get db
            db = browser.db() if callable(browser.db) else browser.db
            lay_circ = None
            sch_circ = None

            # 1. First Netlist (Usually Layout)
            lay_nl = None
            if hasattr(db, "netlist"):
                lay_nl = db.netlist() if callable(db.netlist) else db.netlist

            if lay_nl:
                top_circ_attr = getattr(lay_nl, "top_circuit", None)
                lay_circ = top_circ_attr() if callable(top_circ_attr) else top_circ_attr

            # 2. Second Netlist (Usually Schematic / Reference in LVS)
            sch_nl = None
            if hasattr(db, "reference"):
                sch_nl = db.reference() if callable(db.reference) else db.reference

            if sch_nl:
                top_circ_attr = getattr(sch_nl, "top_circuit", None)
                sch_circ = top_circ_attr() if callable(top_circ_attr) else top_circ_attr

            return browser, lay_circ, sch_circ
        except Exception as e:
            self.ctx.log(
                f"{prefix} ERROR: Could not retrieve native netlist databases: {e}"
            )
            return None, None, None

    def _apply_selection(
        self, browser, target_obj, is_schematic, prefix, matched_name="Unknown"
    ):
        """Applies the selection to the Qt UI using the native factory method."""
        try:
            # Mute the L2N Manager from broadcasting echoes to prevent feedback loops
            self.ctx.is_programmatic_highlight = True

            # Use native factory methods to create the selection path
            if is_schematic:
                combined = pya.NetlistObjectsPath.from_second(target_obj)
            else:
                combined = pya.NetlistObjectsPath.from_first(target_obj)

            empty_state = pya.NetlistObjectsPath()

            # Assign selection to the browser UI
            if hasattr(browser, "selected_paths"):
                browser.selected_paths = []
                browser.current_path = empty_state
                browser.selected_paths = [combined]
                browser.current_path = combined
            elif hasattr(browser, "set_current_path"):
                browser.set_current_path(empty_state)
                browser.set_current_path(combined)
            else:
                browser.current_path = empty_state
                browser.current_path = combined

            tag = "Schematic (from_second)" if is_schematic else "Layout (from_first)"
            msg = f"Assigned via {tag}. Matched natively as: '{matched_name}'"
            self.ctx.log(f"{prefix} SUCCESS: {msg}")

            return {"found": True, "matched_name": matched_name, "message": msg}

        except Exception as e:
            error_trace = traceback.format_exc()
            self.ctx.log(f"{prefix} EXCEPTION assigning to browser: {e}\n{error_trace}")
            return {"found": False, "message": str(e)}

        finally:
            # Ensure UI events are processed before unmuting
            pya.Application.instance().process_events()
            self.ctx.is_programmatic_highlight = False

    def highlight_net(self, net_name, interaction_id=None, kl_id=None):
        prefix = f"[ID:{interaction_id}]" if interaction_id else "[KLayout]"
        browser, lay_circ, sch_circ = self._get_browser_and_circuits(prefix)

        if not lay_circ and not sch_circ:
            return {"found": False, "message": "No active netlist databases found."}

        target_net = None
        matched_name = ""
        is_schematic = False
        search_name = str(net_name).lower()

        def search_circuit_for_net(circuit):
            # Try direct exact match using native method
            if hasattr(circuit, "net_by_name"):
                net = circuit.net_by_name(str(net_name))
                if net:
                    name_str = net.name if hasattr(net, "name") else str(net_name)
                    return net, name_str

            # Fallback to case-insensitive iteration
            for net in circuit.each_net():
                if net.name and net.name.lower() == search_name:
                    return net, net.name
            return None, ""

        if sch_circ:
            result = search_circuit_for_net(sch_circ)
            if result[0]:
                target_net, matched_name = result
                is_schematic = True

        if not target_net and lay_circ:
            result = search_circuit_for_net(lay_circ)
            if result[0]:
                target_net, matched_name = result
                is_schematic = False

        if not target_net:
            return {
                "found": False,
                "message": f"Net '{net_name}' not found in native netlists.",
            }

        return self._apply_selection(
            browser, target_net, is_schematic, prefix, matched_name
        )

    def _matches_device_type(self, obj, prefix_letter):
        """Validates that KLayout's native device or subcircuit cell conceptually matches the SPICE prefix."""
        cls_name = ""

        # 1. Check if it's a Primitive Device
        if hasattr(obj, "device_class"):
            dc_attr = getattr(obj, "device_class", None)
            dc = dc_attr() if callable(dc_attr) else dc_attr
            if dc:
                name_attr = getattr(dc, "name", None)
                cls_name = str(
                    name_attr() if callable(name_attr) else name_attr
                ).lower()

        # 2. Check if it's a Subcircuit (Macro wrapper)
        elif hasattr(obj, "circuit"):
            circ_attr = getattr(obj, "circuit", None)
            circ = circ_attr() if callable(circ_attr) else circ_attr
            if circ:
                cname_attr = getattr(circ, "name", None)
                cls_name = str(
                    cname_attr() if callable(cname_attr) else cname_attr
                ).lower()

        if not cls_name:
            return True  # Fallback for unidentified objects

        p = prefix_letter.upper()
        if p == "C" and any(x in cls_name for x in ["cap", "cmim", "varicap"]):
            return True
        if p == "M" and any(x in cls_name for x in ["mos", "fet", "sg13"]):
            return True
        if p == "R" and any(x in cls_name for x in ["res", "rpp", "rsil"]):
            return True
        if p == "D" and any(x in cls_name for x in ["dio", "ant"]):
            return True
        if p == "L" and "ind" in cls_name:
            return True
        if p == "Q" and any(x in cls_name for x in ["bjt", "pnp", "npn"]):
            return True

        return False

    def highlight_instance(self, refdes, interaction_id=None, kl_id=None):
        prefix = f"[ID:{interaction_id}]" if interaction_id else "[KLayout]"
        browser, lay_circ, sch_circ = self._get_browser_and_circuits(prefix)

        if not lay_circ and not sch_circ:
            return {"found": False, "message": "No active netlist databases found."}

        target_inst = None
        matched_name = ""
        is_schematic = False
        base_name = str(refdes).upper()

        # Tiered Search approach to prevent namespace collisions
        primary_names = [base_name.lower()]
        secondary_names = []
        tertiary_names = []

        prefix_letter = (
            base_name[0] if len(base_name) > 1 and base_name[0] in "PMRCDLQX" else ""
        )

        if prefix_letter:
            stripped = base_name[1:]
            secondary_names.extend(
                [
                    f"x{base_name.lower()}",
                    f"x_{base_name.lower()}",
                ]
            )
            tertiary_names.extend(
                [
                    stripped.lower(),  # e.g., '1'
                    f"x{stripped.lower()}",
                ]
            )

        def search_circuit_for_inst(circuit):
            best_secondary = None
            best_tertiary = None

            # Search Native Devices
            for dev in circuit.each_device():
                name = dev.name if hasattr(dev, "name") else ""
                if not name:
                    continue
                n_lower = name.lower()

                if n_lower in primary_names:
                    return dev, name
                if not best_secondary and n_lower in secondary_names:
                    best_secondary = (dev, name)
                if (
                    not best_tertiary
                    and not best_secondary
                    and n_lower in tertiary_names
                ):
                    if prefix_letter and self._matches_device_type(dev, prefix_letter):
                        best_tertiary = (dev, name)

            # Search Subcircuits
            for sub in circuit.each_subcircuit():
                name = sub.name if hasattr(sub, "name") else ""
                if not name:
                    continue
                n_lower = name.lower()

                if n_lower in primary_names:
                    return sub, name
                if not best_secondary and n_lower in secondary_names:
                    best_secondary = (sub, name)
                if (
                    not best_tertiary
                    and not best_secondary
                    and n_lower in tertiary_names
                ):
                    if prefix_letter and self._matches_device_type(sub, prefix_letter):
                        best_tertiary = (sub, name)

            return best_secondary or best_tertiary

        if sch_circ:
            result = search_circuit_for_inst(sch_circ)
            if result:
                target_inst, matched_name = result
                is_schematic = True

        if not target_inst and lay_circ:
            result = search_circuit_for_inst(lay_circ)
            if result:
                target_inst, matched_name = result
                is_schematic = False

        if not target_inst:
            return {
                "found": False,
                "message": f"Instance '{refdes}' not found natively.",
            }

        return self._apply_selection(
            browser, target_inst, is_schematic, prefix, matched_name
        )

    def highlight_text(self, text, x, y, interaction_id=None):
        pass

    def trace_net(self, x, y, layer, interaction_id=None):
        pass
