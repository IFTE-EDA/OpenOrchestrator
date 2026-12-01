namespace eval ::Orchestrator {

    proc setup_scl_menu {} {
        set mb ".menubar"
        if {![winfo exists $mb]} { return }

        set m ".menubar.scl"
        if {[winfo exists $m]} { destroy $m }
        menu $m -tearoff 0 -takefocus 0

        $m add command -label "Generate Instances" \
            -command ::Orchestrator::on_action_button

        if {[catch {$mb insert Help cascade -label "SCL" -menu $m}]} {
            $mb add cascade -label "SCL" -menu $m
        }
    }
}

::Orchestrator::setup_scl_menu