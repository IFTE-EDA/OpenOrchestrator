namespace eval ::Orchestrator {

    proc setup_sdl_menu {} {
        set mb ".menubar"
        if {![winfo exists $mb]} { return }

        set m ".menubar.sdl"
        if {[winfo exists $m]} { destroy $m }
        menu $m -tearoff 0 -takefocus 0

        $m add command -label "Generate Instances" \
            -command ::Orchestrator::on_action_button

        if {[catch {$mb insert Help cascade -label "SDL" -menu $m}]} {
            $mb add cascade -label "SDL" -menu $m
        }
    }
}

::Orchestrator::setup_sdl_menu