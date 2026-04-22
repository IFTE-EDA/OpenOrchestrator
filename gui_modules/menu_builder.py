from PySide6.QtGui import QAction


class MenuBuilder:
    def __init__(self, main_window):
        self.mw = main_window

    def build_menus(self):
        menubar = self.mw.menuBar()

        # File menu
        file_menu = menubar.addMenu("File")

        project_action = QAction("Project Setup...", self.mw)
        project_action.triggered.connect(self.mw.open_design_dialog)
        file_menu.addAction(project_action)

        file_menu.addSeparator()

        properties_action = QAction("Properties...", self.mw)
        properties_action.triggered.connect(self.mw.open_settings_dialog)
        file_menu.addAction(properties_action)

        load_config_action = QAction("Load Config...", self.mw)
        load_config_action.triggered.connect(self.mw.load_config_dialog)
        file_menu.addAction(load_config_action)

        save_config_action = QAction("Save Config As...", self.mw)
        save_config_action.triggered.connect(self.mw.save_config_dialog)
        file_menu.addAction(save_config_action)

        file_menu.addSeparator()

        exit_action = QAction("Exit", self.mw)
        exit_action.triggered.connect(self.mw.close)
        file_menu.addAction(exit_action)

        # Edit menu
        edit_menu = menubar.addMenu("Edit")

        copy_action = QAction("Copy Current Tab", self.mw)
        copy_action.triggered.connect(self.mw.copy_current_tab)
        edit_menu.addAction(copy_action)

        edit_menu.addSeparator()

        clear_action = QAction("Clear Current Tab", self.mw)
        clear_action.triggered.connect(self.mw.clear_current_tab)
        edit_menu.addAction(clear_action)

        # Tools menu
        tools_menu = menubar.addMenu("Tools")

        # --- The Main Execution Trigger ---
        launch_proj_action = QAction("Launch Current Project", self.mw)
        launch_proj_action.setShortcut("Ctrl+R")
        launch_proj_action.triggered.connect(self.mw.launch_project)
        tools_menu.addAction(launch_proj_action)

        tools_menu.addSeparator()

        lib_mgr_action = QAction("Library Manager", self.mw)
        lib_mgr_action.triggered.connect(self.mw.show_library_manager)
        tools_menu.addAction(lib_mgr_action)

        view_data_action = QAction("View Layout vs Schematic...", self.mw)
        view_data_action.triggered.connect(self.mw.show_data_viewer)
        tools_menu.addAction(view_data_action)

        tools_menu.addSeparator()

        # --- KLayout Submenu ---
        klayout_menu = tools_menu.addMenu("KLayout")

        launch_kl_action = QAction("Launch KLayout", self.mw)
        launch_kl_action.triggered.connect(
            lambda: self.mw.event_bus.publish_event(
                "ui", "USER_REQUEST", {"action": "kl_launch", "params": {}}
            )
        )
        klayout_menu.addAction(launch_kl_action)

        load_lay_action = QAction("Load Project Layout", self.mw)
        load_lay_action.triggered.connect(self.mw.load_project_layout)
        klayout_menu.addAction(load_lay_action)

        extract_kl_action = QAction("Extract Design Data", self.mw)
        extract_kl_action.triggered.connect(
            lambda: self.mw.inspector.perform_smart_extract("klayout")
        )
        klayout_menu.addAction(extract_kl_action)

        # --- Xschem Submenu ---
        xschem_menu = tools_menu.addMenu("Xschem")

        launch_xs_action = QAction("Launch Xschem", self.mw)
        launch_xs_action.triggered.connect(
            lambda: self.mw.event_bus.publish_event(
                "ui", "USER_REQUEST", {"action": "xs_launch", "params": {}}
            )
        )
        xschem_menu.addAction(launch_xs_action)

        load_sch_action = QAction("Load Project Schematic", self.mw)
        load_sch_action.triggered.connect(self.mw.load_project_schematic)
        xschem_menu.addAction(load_sch_action)

        gen_net_action = QAction("Generate Netlist", self.mw)
        gen_net_action.triggered.connect(
            lambda: self.mw.event_bus.publish_event(
                "ui", "USER_REQUEST", {"action": "xs_netlist", "params": {}}
            )
        )
        xschem_menu.addAction(gen_net_action)

        xschem_menu.addSeparator()

        extract_xs_action = QAction("Extract Design Data", self.mw)
        extract_xs_action.triggered.connect(
            lambda: self.mw.inspector.perform_smart_extract("xschem")
        )
        xschem_menu.addAction(extract_xs_action)

        # --- KLayout LVS Submenu ---
        lvs_menu = tools_menu.addMenu("KLayout LVS")

        run_lvs_action = QAction("Run LVS", self.mw)
        run_lvs_action.triggered.connect(self.mw.run_lvs_trigger)
        lvs_menu.addAction(run_lvs_action)

        # View menu
        view_menu = menubar.addMenu("View")
        self.mw.mute_heartbeat_action = QAction("Mute Heartbeat Logging", self.mw)
        self.mw.mute_heartbeat_action.setCheckable(True)
        self.mw.mute_heartbeat_action.setChecked(True)
        view_menu.addAction(self.mw.mute_heartbeat_action)
