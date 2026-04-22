# interfaces/xschem/editor/tcl_startup/01_orchestrator.tcl

# =========================================================
# OpenOrchestrator Client for Xschem (JSON-RPC 2.0)
# =========================================================

namespace eval ::Orchestrator {
    variable host "127.0.0.1"
    variable port 8086
    variable poll_interval 200
    variable socket ""
    variable connected 0
    variable enabled 1
    variable last_state ""

    # --- Heartbeat Tracking ---
    variable last_ping_time 0
    variable last_pong_time [clock seconds]
    variable ping_interval 0.5
    variable pong_timeout_threshold 1.0

    # UI Configuration
    variable status_widget ".oo_status_indicator"

    # --- Logging Helper ---
    proc log {msg} {
        publish_rpc "log" [dict create message $msg]
    }

    # --- UI: Status Indicator ---
    proc setup_ui {} {
        variable status_widget
        if {[winfo exists $status_widget]} { destroy $status_widget }

        label $status_widget -text " OO " -font {Helvetica 10 bold} \
            -bg "#cc0000" -fg "white" -bd 2 -relief raised -padx 4 -pady 2

        bind $status_widget <Enter> { %W configure -text "Click to Connect" }
        bind $status_widget <Leave> { ::Orchestrator::update_ui_text }

        place $status_widget -in . -relx 1.0 -y 30 -x -10 -anchor ne

        bind $status_widget <Button-1> ::Orchestrator::toggle_connection
        update_ui
    }

    proc update_ui {} {
        variable status_widget
        variable connected
        variable enabled

        if {![winfo exists $status_widget]} { return }

        if {$connected} {
            $status_widget configure -bg "#2ecc71" -fg "black" -relief sunken
        } elseif {$enabled} {
            $status_widget configure -bg "#f39c12" -fg "black" -relief raised
        } else {
            $status_widget configure -bg "#e74c3c" -fg "white" -relief raised
        }
        update_ui_text
    }

    proc update_ui_text {} {
        variable status_widget
        if {[winfo exists $status_widget]} {
            $status_widget configure -text " OO "
        }
    }

    proc toggle_connection {} {
        variable connected
        variable enabled

        if {$connected || $enabled} {
            set enabled 0
            ::Orchestrator::log "Manual Disconnect requested."
            disconnect
        } else {
            set enabled 1
            ::Orchestrator::log "Manual Connect requested."
            connect
        }
        update_ui
    }

    # --- Connection ---
    proc connect {} {
        variable host
        variable port
        variable connected
        variable enabled

        if {!$enabled} { return }
        if {$connected} { return }

        update_ui

        if {[catch {socket $host $port} sock]} {
            after 2000 ::Orchestrator::connect
        } else {
            set ::Orchestrator::socket $sock
            set connected 1
            
            # Reset Heartbeat trackers
            set ::Orchestrator::last_pong_time [clock seconds]
            set ::Orchestrator::last_ping_time 0

            fconfigure $sock -buffering line -blocking 0
            fileevent $sock readable [list ::Orchestrator::receive $sock]

            publish_rpc "initialize" [dict create application "xschem" version [xschem get version]]

            update_ui
            loop
        }
    }

    proc disconnect {} {
        variable socket
        variable connected
        variable enabled

        catch {close $socket}
        set socket ""
        set connected 0

        update_ui

        if {$enabled} {
            after 2000 ::Orchestrator::connect
        }
    }

    # --- Communication ---
    proc publish_rpc {method params_dict} {
        set json_params [dict_to_json $params_dict]
        send_raw "{\"jsonrpc\": \"2.0\", \"method\": \"$method\", \"params\": $json_params}"
    }

    proc send_raw {msg} {
        variable socket
        variable connected
        if {!$connected} { return }
        if {[catch {puts $socket $msg; flush $socket} err]} { disconnect }
    }

    proc receive {sock} {
        if {[gets $sock line] < 0} {
            if {[eof $sock]} { ::Orchestrator::disconnect }
            return
        }

        # --- Intercept JSON Pong Silently ---
        if {[regexp {"method"\s*:\s*"pong"} $line]} {
            set ::Orchestrator::last_pong_time [clock seconds]
            return
        }

        if {[catch {uplevel #0 $line} result]} {
            ::Orchestrator::log "Exec Error: $result"
        }
    }

    # --- JSON Helpers ---
    proc json_escape {str} {
        return [string map { "\\" "\\\\" "\"" "\\\"" "\n" "\\n" "\r" "\\r" "\t" "\\t" } $str]
    }

    proc dict_to_json {d} {
        set items {}
        dict for {k v} $d {
            if {$k eq "instances" || $k eq "nets"} {
                lappend items "\"[json_escape $k]\": $v"
            } elseif {[string is double -strict $v] || [string equal $v "true"] || [string equal $v "false"]} {
                lappend items "\"[json_escape $k]\": $v"
            } else {
                lappend items "\"[json_escape $k]\": \"[json_escape $v]\""
            }
        }
        return "{[join $items ,]}"
    }

    # --- DATA GATHERING ---
    proc get_selection_data {} {
        set sel_count [xschem get lastsel]
        if {$sel_count == 0} { return [dict create type "none"] }

        set instances_json_list {}
        set insts [xschem selected_set]
        set first_refdes ""

        foreach obj $insts {
            if {[catch {set refdes [xschem getprop instance $obj name]}]} { continue }
            if {$first_refdes eq ""} { set first_refdes $refdes }

            set val    [xschem getprop instance $obj value]
            set model  [xschem getprop instance $obj model]
            lappend instances_json_list "{\"refdes\": \"[json_escape $refdes]\", \"value\": \"[json_escape $val]\", \"model\": \"[json_escape $model]\"}"
        }

        set nets [xschem selected_wire]
        set net_name ""
        if {[llength $nets] > 0} { set net_name [lindex $nets 0] }

        if {[llength $instances_json_list] > 0} {
            set type "instance"
            if {[llength $instances_json_list] > 1} { set type "multiple" }
            return [dict create type $type count [llength $instances_json_list] instances "\[[join $instances_json_list ,]\]" refdes $first_refdes]
        } elseif {$net_name ne ""} {
            return [dict create type "net" name $net_name]
        } else {
            return [dict create type "geometry" count $sel_count]
        }
    }

    proc dump_design {} {
        ::Orchestrator::log "Starting Design Dump..."
        set inst_list {}
        set count 0
        foreach {n s t} [xschem instance_list] {
            set name [json_escape $n]
            set symbol [json_escape $s]
            set type [json_escape $t]
            lappend inst_list "{\"name\": \"$name\", \"symbol\": \"$symbol\", \"type\": \"$type\"}"
            incr count
        }
        set insts_json "\[[join $inst_list ,]\]"

        set net_list {}
        set net_count 0
        foreach item [xschem list_nets] {
            set n [lindex $item 0]
            lappend net_list "\"[json_escape $n]\""
            incr net_count
        }
        set nets_json "\[[join $net_list ,]\]"

        ::Orchestrator::log "Dumped $count instances and $net_count nets."
        set payload "{\"jsonrpc\": \"2.0\", \"method\": \"design_dump\", \"params\": {\"instances\": $insts_json, \"nets\": $nets_json}}"
        ::Orchestrator::send_raw $payload
    }

    proc generate_netlist {} {
        ::Orchestrator::log "Generating Netlist..."
        set sch_full_path [xschem get current_name]
        if {$sch_full_path eq "" || [file tail $sch_full_path] eq "untitled.sch"} {
            ::Orchestrator::log "Warning: Schematic unsaved. Using default netlist directory."
        } else {
            set sch_dir [file dirname $sch_full_path]
            set ::netlist_dir $sch_dir
        }

        xschem set netlist_type spice

        set old_lvs 0
        if {[info exists ::lvs_netlist]} { set old_lvs $::lvs_netlist }
        set old_subckt 0
        if {[info exists ::top_subckt]} { set old_subckt $::top_subckt }

        set ::lvs_netlist 1
        set ::top_subckt 1

        xschem netlist

        # Restore states
        set ::lvs_netlist $old_lvs
        set ::top_subckt $old_subckt

        set target_dir $::netlist_dir
        set base_name [file rootname [file tail $sch_full_path]]
        if {$base_name eq "" || $base_name eq "untitled"} {
            set base_name "untitled"
        }

        set spice_path [file join $target_dir "${base_name}.spice"]
        set cdl_path [file join $target_dir "${base_name}.cdl"]
        
        if {[file exists $spice_path]} {
            file rename -force $spice_path $cdl_path
        }

        ::Orchestrator::log "Netlist saved to: $cdl_path"
        set payload "{\"jsonrpc\": \"2.0\", \"method\": \"netlist_generated\", \"params\": {\"status\": \"ok\", \"file\": \"[json_escape $cdl_path]\"}}"
        ::Orchestrator::send_raw $payload
    }

    # --- STATE SYNC ---
    proc sync_state_silently {} {
        # Updates the internal memory so the polling loop ignores programmatic changes
        set title [wm title .]
        set is_modified [string match "*\**" $title]
        set clean_title [string trim $title " *"]
        set sel_data [::Orchestrator::get_selection_data]
        set ::Orchestrator::last_state [list $is_modified $clean_title $sel_data]
    }

    # --- ACTIONS ---
    proc highlight_instance {target_name {req_id "0"}} {
        xschem unselect_all
        set prefix "\[ID:$req_id\]"
        ::Orchestrator::log "$prefix Attempting to search/highlight instance: '$target_name'"

        if {[catch {
            xschem search exact 1 name $target_name
        } err]} {
             ::Orchestrator::log "$prefix Error executing search: $err"
             ::Orchestrator::sync_state_silently
             return
        }

        if {[xschem get lastsel] > 0} {
            xschem zoom_selected
            ::Orchestrator::log "$prefix Success: Found and highlighted '$target_name'"
        } else {
            ::Orchestrator::log "$prefix Failure: Instance '$target_name' not found."
        }
        
        # Mute the outgoing broadcast loop
        ::Orchestrator::sync_state_silently
    }

    proc highlight_net {target_name {req_id "0"}} {
        xschem unselect_all
        set prefix "\[ID:$req_id\]"
        ::Orchestrator::log "$prefix Attempting to search/highlight net: '$target_name'"

        if {[catch {
            xschem search exact 1 lab $target_name
        } err]} {
             ::Orchestrator::log "$prefix Error executing search: $err"
             ::Orchestrator::sync_state_silently
             return
        }

        if {[xschem get lastsel] > 0} {
            xschem zoom_selected
            ::Orchestrator::log "$prefix Success: Found and highlighted Net '$target_name'"
        } else {
             xschem search exact 1 name $target_name
             if {[xschem get lastsel] > 0} {
                xschem zoom_selected
                ::Orchestrator::log "$prefix Success: Found and highlighted Net '$target_name' (via name attr)"
             } else {
                ::Orchestrator::log "$prefix Failure: Net label '$target_name' not found."
             }
        }

        # Mute the outgoing broadcast loop
        ::Orchestrator::sync_state_silently
    }

    # --- Main Loop ---
    proc loop {} {
        variable connected
        variable last_state
        variable poll_interval
        variable last_ping_time
        variable last_pong_time
        variable ping_interval
        variable pong_timeout_threshold

        if {!$connected} { return }

        set current_time [clock seconds]

        # --- 1. Dispatch Ping Payload ---
        if {($current_time - $last_ping_time) >= $ping_interval} {
            set intent_id [expr {int(rand() * 10000000)}]
            set payload "{\"jsonrpc\": \"2.0\", \"method\": \"ping\", \"id\": \"$intent_id\"}"
            ::Orchestrator::send_raw $payload
            set last_ping_time $current_time
        }

        # --- 2. Evaluate Pong Threshold ---
        if {($current_time - $last_pong_time) > $pong_timeout_threshold} {
            puts "TCP Watchdog: Server unresponsive (Pong timeout). Forcing disconnect."
            ::Orchestrator::disconnect
            return
        }

        set title [wm title .]
        set is_modified [string match "*\**" $title]
        set clean_title [string trim $title " *"]
        set sel_data [get_selection_data]

        set current_state [list $is_modified $clean_title $sel_data]

        if {$current_state ne $last_state} {
            set params [dict create]
            dict set params modified [expr {$is_modified ? "true" : "false"}]
            dict set params filename $clean_title
            dict set params selection $sel_data

            ::Orchestrator::publish_rpc "state_update" $params
            set last_state $current_state

            set target_type [dict get $sel_data type]
            set intent_id [expr {int(rand() * 10000000)}]

            if {$target_type eq "net"} {
                set identifier [dict get $sel_data name]
                set payload "{\"jsonrpc\": \"2.0\", \"method\": \"cross_probe_selection\", \"intent_id\": \"$intent_id\", \"origin\": {\"tool\": \"xschem\", \"trigger_type\": \"user_interaction\"}, \"params\": {\"type\": \"net\", \"identifier\": \"$identifier\", \"context\": {}}}"
                ::Orchestrator::send_raw $payload

            } elseif {($target_type eq "instance" || $target_type eq "multiple") && [dict exists $sel_data refdes]} {
                set identifier [dict get $sel_data refdes]
                set payload "{\"jsonrpc\": \"2.0\", \"method\": \"cross_probe_selection\", \"intent_id\": \"$intent_id\", \"origin\": {\"tool\": \"xschem\", \"trigger_type\": \"user_interaction\"}, \"params\": {\"type\": \"instance\", \"identifier\": \"$identifier\", \"context\": {}}}"
                ::Orchestrator::send_raw $payload
            }
        }
        after $poll_interval ::Orchestrator::loop
    }
}

# --- STARTUP ---
::Orchestrator::setup_ui
::Orchestrator::connect