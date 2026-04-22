import pya
import json


class L2NTreeManager:
    def __init__(self, ctx):
        self.ctx = ctx
        self.view = None
        self.lvs = None
        self.browser = None

    def _get_id(self, obj):
        if hasattr(obj, "id"):
            try:
                return obj.id() if callable(obj.id) else obj.id
            except:
                pass
        if hasattr(obj, "cluster_id"):
            try:
                return obj.cluster_id() if callable(obj.cluster_id) else obj.cluster_id
            except:
                pass
        return None

    def _get_name(self, obj, default_prefix="Unk"):
        """0.30+ Safe property retrieval for object names."""
        name = None
        if hasattr(obj, "expanded_name"):
            try:
                name = (
                    obj.expanded_name()
                    if callable(obj.expanded_name)
                    else obj.expanded_name
                )
            except:
                pass
        if not name and hasattr(obj, "name"):
            try:
                name = obj.name() if callable(obj.name) else obj.name
            except:
                pass

        obj_id = self._get_id(obj)
        return (
            str(name)
            if name
            else f"{default_prefix}_{obj_id if obj_id is not None else 'Unk'}"
        )

    def _format_outgoing_device_name(self, device):
        """
        Inspects a KLayout device and prepends the correct SPICE
        prefix (M, R, C, etc.) if the L2N database stripped it.
        """
        base_name = self._get_name(device, "Dev")

        # We allow $ prefix through so auto-generated names like $4 still get their component prefixes!
        if base_name.startswith("Dev_"):
            return base_name

        # Safely get the device class
        dev_class_attr = getattr(device, "device_class", None)
        dev_class = dev_class_attr() if callable(dev_class_attr) else dev_class_attr

        if not dev_class:
            return base_name

        # Check the class name to determine the component type
        class_name_attr = getattr(dev_class, "name", None)
        class_name = str(
            class_name_attr() if callable(class_name_attr) else class_name_attr
        ).lower()

        prefix = ""
        if "mos" in class_name or "fet" in class_name:
            prefix = "M"
        elif any(x in class_name for x in ["res", "rppd", "rsil"]):
            prefix = "R"
        elif any(x in class_name for x in ["cap", "cmim", "varicap"]):
            prefix = "C"
        elif "dio" in class_name or "dantenna" in class_name:
            prefix = "D"
        elif "ind" in class_name:
            prefix = "L"
        elif any(x in class_name for x in ["bjt", "pnp", "npn"]):
            prefix = "Q"
        elif "subcircuit" in class_name or "sub" in class_name:
            prefix = "X"

        # Re-attach the prefix if KLayout stripped it
        if prefix and not base_name.upper().startswith(prefix):
            return f"{prefix}{base_name}"

        return base_name

    def _get_device_parameters(self, device):
        """Extracts device parameters (e.g., W, L, AS, AD) into a dictionary."""
        params = {}
        if not device:
            return params

        dev_class_attr = getattr(device, "device_class", None)
        dc = dev_class_attr() if callable(dev_class_attr) else dev_class_attr

        if dc and hasattr(dc, "parameter_definitions"):
            try:
                p_defs = (
                    dc.parameter_definitions()
                    if callable(dc.parameter_definitions)
                    else dc.parameter_definitions
                )
                for p_def in p_defs:
                    if hasattr(device, "parameter"):
                        p_val = (
                            device.parameter(p_def.name)
                            if callable(device.parameter)
                            else device.parameter
                        )
                        if p_val is not None:
                            params[p_def.name] = p_val
            except Exception:
                pass
        return params

    def _get_info_string(self, obj):
        """Robustly extract the formatted SPICE string natively or reconstruct it."""
        if hasattr(obj, "to_s"):
            try:
                s = obj.to_s() if callable(obj.to_s) else obj.to_s
                if not str(s).startswith("<klayout") and not str(s).startswith("<pya"):
                    return str(s)
            except:
                pass

        if hasattr(obj, "device_class"):
            name = self._get_name(obj)
            cls_name = "Unknown"

            dev_class_attr = getattr(obj, "device_class", None)
            dc = dev_class_attr() if callable(dev_class_attr) else dev_class_attr

            if dc:
                cls_name_attr = getattr(dc, "name", None)
                cls_name = str(
                    cls_name_attr() if callable(cls_name_attr) else cls_name_attr
                )

            params = []
            if dc and hasattr(dc, "parameter_definitions"):
                try:
                    p_defs = (
                        dc.parameter_definitions()
                        if callable(dc.parameter_definitions)
                        else dc.parameter_definitions
                    )
                    for p_def in p_defs:
                        if hasattr(obj, "parameter"):
                            p_val = (
                                obj.parameter(p_def.name)
                                if callable(obj.parameter)
                                else obj.parameter
                            )
                            if p_val is not None:
                                params.append(f"{p_def.name}={p_val}")
                except:
                    pass

            return (
                f"{name} / {cls_name} [{', '.join(params)}]"
                if params
                else f"{name} / {cls_name}"
            )

        return self._get_name(obj) or str(obj)

    def attach_to_active_database(self):
        self.view = pya.LayoutView.current()
        if not self.view:
            self.ctx.log("[ERROR] L2NTreeManager: No active LayoutView found.")
            return False

        self.lvs = self.view.lvsdb(0)
        if self.lvs:
            self.ctx.log(
                "[INFO] L2NTreeManager: Active LVS database found. XREF mapping enabled."
            )
        else:
            self.lvs = self.view.l2ndb(0)
            if self.lvs:
                self.ctx.log(
                    "[WARNING] L2NTreeManager: Active L2N database found (No LVS XREF available)."
                )
            else:
                self.ctx.log(
                    "[WARNING] L2NTreeManager: No extraction database available in view."
                )
                return False

        # 0.30+ Safe browser fetch
        browser_attr = getattr(self.view, "netlist_browser", None)
        self.browser = browser_attr() if callable(browser_attr) else browser_attr

        if self.browser:
            self.browser.on_selection_changed = self.sync_selection_to_layout
            self.ctx.log(
                "[INFO] L2NTreeManager: Successfully bound to Netlist Browser signals."
            )
            return True

        self.ctx.log("[ERROR] L2NTreeManager: Netlist browser dialog is not open.")
        return False

    def sync_selection_to_layout(self):
        # [THE GATEKEEPER] Silently drop UI events triggered by the Orchestrator
        if getattr(self.ctx, "is_programmatic_highlight", False):
            return

        if not self.browser:
            return

        objects_path_attr = getattr(self.browser, "current_path", None)
        objects_path = (
            objects_path_attr() if callable(objects_path_attr) else objects_path_attr
        )
        if not objects_path:
            return

        # 1. Safely extract BOTH the Layout (first) and Schematic (second) paths
        try:
            path_lay = (
                objects_path.first()
                if callable(objects_path.first)
                else objects_path.first
            )
        except Exception:
            path_lay = None

        try:
            path_sch = (
                objects_path.second()
                if callable(objects_path.second)
                else objects_path.second
            )
        except Exception:
            path_sch = None

        if not path_lay and not path_sch:
            return

        def broadcast(probe_type, lay_id, sch_id, params=None):
            target_type = (
                "instance" if probe_type in ["device", "subcircuit"] else "net"
            )
            identifier = sch_id or lay_id

            context = {"lay_id": lay_id, "sch_id": sch_id}
            if params:
                context["spice_params"] = params

            if hasattr(self.ctx, "send_cross_probe"):
                self.ctx.send_cross_probe(target_type, identifier, context)

        # 2. Extract specific object types safely
        lay_dev = getattr(path_lay, "device", None) if path_lay else None
        lay_net = getattr(path_lay, "net", None) if path_lay else None
        lay_sub = getattr(path_lay, "subcircuit", None) if path_lay else None

        sch_dev = getattr(path_sch, "device", None) if path_sch else None
        sch_net = getattr(path_sch, "net", None) if path_sch else None
        sch_sub = getattr(path_sch, "subcircuit", None) if path_sch else None

        # 3. Route, Enrich, and Broadcast
        if lay_dev or sch_dev:
            lay_name = self._get_name(lay_dev, "Dev") if lay_dev else None
            sch_name = self._format_outgoing_device_name(sch_dev) if sch_dev else None
            primary_ref = lay_name or sch_name

            # Extract parameters (prioritize layout device params, fallback to schematic)
            params = self._get_device_parameters(lay_dev or sch_dev)

            self.ctx.log(
                f"[INFO] Broadcast mapped Device -> Layout: '{lay_name}' | Schem: '{sch_name}' | Params: {params}"
            )
            broadcast("device", primary_ref, sch_name, params)

        elif lay_net or sch_net:
            lay_name = self._get_name(lay_net, "Net") if lay_net else None
            sch_name = self._get_name(sch_net, "Net") if sch_net else None
            primary_ref = lay_name or sch_name

            self.ctx.log(
                f"[INFO] Broadcast mapped Net -> Layout: '{lay_name}' | Schem: '{sch_name}'"
            )
            broadcast("net", primary_ref, sch_name)

        elif lay_sub or sch_sub:
            lay_name = self._get_name(lay_sub, "Sub") if lay_sub else None
            sch_name = self._get_name(sch_sub, "Sub") if sch_sub else None

            if (
                sch_name
                and not sch_name.upper().startswith("X")
                and not sch_name.startswith("Sub_")
            ):
                sch_name = "X" + sch_name

            primary_ref = lay_name or sch_name
            self.ctx.log(
                f"[INFO] Broadcast mapped Subcircuit -> Layout: '{lay_name}' | Schem: '{sch_name}'"
            )
            broadcast("subcircuit", primary_ref, sch_name)

    def export_tree_json(self, top_circuit=None):
        extracted_netlist = None

        if not top_circuit:
            if self.lvs and hasattr(self.lvs, "reference") and self.lvs.reference:
                # 0.30+ Safe fetch
                ref = (
                    self.lvs.reference()
                    if callable(self.lvs.reference)
                    else self.lvs.reference
                )
                extracted_netlist = ref
                self.ctx.log("[INFO] L2NTreeManager: Dumping SCHEMATIC netlist.")
            elif self.lvs and hasattr(self.lvs, "netlist"):
                nl = (
                    self.lvs.netlist()
                    if callable(self.lvs.netlist)
                    else self.lvs.netlist
                )
                extracted_netlist = nl
                self.ctx.log("[INFO] L2NTreeManager: Dumping LAYOUT netlist.")
            elif getattr(self.ctx, "l2n_db", None):
                nl = (
                    self.ctx.l2n_db.netlist()
                    if callable(self.ctx.l2n_db.netlist)
                    else self.ctx.l2n_db.netlist
                )
                extracted_netlist = nl
                self.ctx.log("[INFO] L2NTreeManager: Dumping LAYOUT netlist.")
            else:
                return {"error": "No L2N/LVS database loaded."}

            count_attr = getattr(extracted_netlist, "top_circuit_count", None)
            if not extracted_netlist or (
                count_attr
                and (count_attr() if callable(count_attr) else count_attr) == 0
            ):
                return {"error": "Database contains no top circuits."}

            top_attr = getattr(extracted_netlist, "top_circuit", None)
            top_circuit = top_attr() if callable(top_attr) else top_attr

        def get_xref_id(obj, method_name):
            if self.lvs and hasattr(self.lvs, "cross_reference"):
                try:
                    xref_attr = (
                        self.lvs.cross_reference()
                        if callable(self.lvs.cross_reference)
                        else self.lvs.cross_reference
                    )
                    pair_method = getattr(xref_attr, method_name)
                    pair = pair_method(obj) if callable(pair_method) else pair_method

                    second = getattr(pair, "second", None)
                    if second:
                        return self._get_id(second)
                except:
                    pass
            return None

        def extract_hierarchy(circuit):
            circ_name = circuit.name() if callable(circuit.name) else circuit.name
            circ_data = {
                "name": str(circ_name),
                "nets": [],
                "devices": [],
                "subcircuits": [],
            }

            nets_iter = (
                circuit.each_net() if callable(circuit.each_net) else circuit.each_net
            )
            for net in nets_iter:
                circ_data["nets"].append(
                    {
                        "name": self._get_name(net, "Net"),
                        "kl_id": self._get_id(net),
                        "sch_id": get_xref_id(net, "net_pair"),
                        "info_string": self._get_info_string(net),
                    }
                )

            dev_iter = (
                circuit.each_device()
                if callable(circuit.each_device)
                else circuit.each_device
            )
            for device in dev_iter:
                dev_class_attr = getattr(device, "device_class", None)
                dc = dev_class_attr() if callable(dev_class_attr) else dev_class_attr
                cls_name = "Unknown"
                if dc:
                    name_attr = getattr(dc, "name", None)
                    cls_name = str(name_attr() if callable(name_attr) else name_attr)

                circ_data["devices"].append(
                    {
                        "name": self._format_outgoing_device_name(device),
                        "class_name": cls_name,
                        "kl_id": self._get_id(device),
                        "sch_id": get_xref_id(device, "device_pair"),
                        "info_string": self._get_info_string(device),
                    }
                )

            sub_iter = (
                circuit.each_subcircuit()
                if callable(circuit.each_subcircuit)
                else circuit.each_subcircuit
            )
            for subckt in sub_iter:
                sub_name = self._get_name(subckt, "Sub")
                if not sub_name.upper().startswith("X") and not sub_name.startswith(
                    "Sub_"
                ):
                    sub_name = "X" + sub_name

                ref_circ_attr = getattr(subckt, "circuit", None)
                ref_circ = ref_circ_attr() if callable(ref_circ_attr) else ref_circ_attr

                cell_name = "Unknown"
                if ref_circ:
                    c_name_attr = getattr(ref_circ, "name", None)
                    cell_name = str(
                        c_name_attr() if callable(c_name_attr) else c_name_attr
                    )

                sub_data = {
                    "name": sub_name,
                    "cell_name": cell_name,
                    "kl_id": self._get_id(subckt),
                    "sch_id": get_xref_id(subckt, "subcircuit_pair"),
                    "info_string": self._get_info_string(subckt),
                }

                if ref_circ:
                    sub_data["hierarchy"] = extract_hierarchy(ref_circ)
                circ_data["subcircuits"].append(sub_data)

            return circ_data

        self.ctx.log("[INFO] L2NTreeManager: Exporting JSON hierarchy tree...")
        return extract_hierarchy(top_circuit)
