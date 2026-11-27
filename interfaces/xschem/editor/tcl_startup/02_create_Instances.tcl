# interfaces/xschem/editor/tcl_startup/02_extra_button.tcl

namespace eval ::Orchestrator {
	variable action_widget ".oo_action_button"

	proc setup_action_button {} {
		variable action_widget
		if {[winfo exists $action_widget]} { destroy $action_widget }

		label $action_widget -text " Generate " -font {Helvetica 10 bold} \
			-bg "#3498db" -fg "white" -bd 2 -relief raised -padx 4 -pady 2

		# Direkt unter dem OO-Statusbutton (dieser sitzt bei -y 30)
		place $action_widget -in . -relx 1.0 -y 65 -x -10 -anchor ne

		bind $action_widget <Enter> { %W configure -text "Generate Instances"}
		bind $action_widget <Leave> { ::Orchestrator::update_action_text }

		bind $action_widget <ButtonPress-1> { 
			%W configure -relief sunken 
			::Orchestrator::on_action_button
		}
		bind $action_widget <ButtonRelease-1> { %W configure -relief raised }
	}
	

	proc update_action_text {} {
		variable action_widget
		if {[winfo exists $action_widget]} {
			$action_widget configure -text " Generate "
		}
	}


	proc dump_instance_props {} {
		::Orchestrator::log "Collecting instance properties"

		set inst_list {}
		set count 0
		
		foreach {n s t} [xschem instance_list] {
			set props ""
			catch {set props [xschem getprop instance $n]}
			set name [json_escape $n]
            set symbol [json_escape $s]
			set type [json_escape $t]


			lappend inst_list "{\"name\": \"$name\", \"symbol\": \"$symbol\", \"type\": \"$type\", \"props\": \"[json_escape $props]\"}"
			incr count
		}

		set insts_json "\[[join $inst_list ,]\]"
		set payload "{\"jsonrpc\": \"2.0\", \"method\": \"instance_props\", \"params\": {\"instances\": $insts_json}}"
		::Orchestrator::send_raw $payload
		::Orchestrator::log "Sent properties of $count instances."
	}

	proc on_action_button {} {
		set params [dict create]
		
		::Orchestrator::log "Xschem User Request: Generating Instances"
		::Orchestrator::publish_rpc "link_instances_requested" $params
	}


}

::Orchestrator::setup_action_button