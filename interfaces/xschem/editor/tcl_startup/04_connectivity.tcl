namespace eval ::Orchestrator {
    proc dump_connectivity {} {
        ::Orchestrator::log "Collecting connectivity..."

        set inst_list {}
        set count 0
        foreach {n s t} [xschem instance_list] {
            if {[catch {set map [lrange [xschem instance_nodemap $n] 1 end]}]} { continue }

            set pairs {}
            foreach {pin net} $map {
                lappend pairs "{\"pin\": \"[json_escape $pin]\", \"net\": \"[json_escape $net]\"}"                
            }

            lappend inst_list "{\"name\": \"[json_escape $n]\", \"symbol\": \"[json_escape $s]\", \"type\": \"[json_escape $t]\", \"pins\": \[[join $pairs ,]\]}"
            incr count
        }

        set insts_json "\[[join $inst_list ,]\]"
        set payload "{\"jsonrpc\": \"2.0\", \"method\": \"connectivity\", \"params\": {\"instances\": $insts_json}}"

        ::Orchestrator::send_raw $payload
        ::Orchestrator::log "Sent connectivity of $count instances."
    }

    proc on_connectivitiy_request {} {
        ::Orchestrator::publish_rpc "connectivity_requested" [dict create]
    }
}