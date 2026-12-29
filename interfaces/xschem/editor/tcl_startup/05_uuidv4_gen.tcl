namespace eval ::Orchestrator::UUID {
	variable attr		"uuid"
	variable interval	200
	variable enabled	1
	variable skip_types	{}
	variable signature 	""
	variable use_tcllib	-1
	variable after_id	""
	variable protect	1
	variable shadow 	{}
	variable was_busy	0
	variable ticks		0
	variable verify_every 	25

	proc is_uuid4 {u} {
		return [regexp {^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$} $u]
	}

	proc generate {} {
		variable use_tcllib

		if {$use_tcllib < 0} {
			set use_tcllib [expr {![catch {package require uuid}]}]
			if {!$use_tcllib} {
				::Orchestrator::log "UUID: tcllib package 'uuid' not found, using built-in generator."
			}
	}

		if {$use tcll_lib && ![catch {::uuid::uuid generate} u]} {
			set u [string tolower $u]
			if {[is_uuid4 $u]} { return $u }
		}

		set h ""
		for {set i 0} {$i < 32} {incr i} {
			append h [format %x [expr {int(rand() * 16)}]]
		}
		set h [string replace $h 12 12 4]
		set h [string replace $h 16 16 [lindex {8 9 a b} [expr {int(rand() * 4)}]]]
		
		return "[string range $h 0 7]-[string range $h 8 11]-[string range $h 12 15]-[string range $h 16 19]-[string range $h 20 31]"
	}

	proc ensure_all {} {
		variable attr
		variable skip_types

		variable shadow

		set seen [dict create]
		set changed 0
		set idx 0
		set shadow {}

		foreach {n s t} [xschem instance_list] {
			set i $idx
			incr idx
			if {$t in $skip_types} { lappend shadow "" ;continue }

			set cur ""
			catch {set cur [xschem getprop instance $i $attr]}

			if {$cur eq "" || [dict exists $seen $cur]} {
				set cur [generate]
				xschem setprop instance $i $attr $cur
				incr changed
			}
			dict set seen $cur 1
			lappend shadow $cur
		}
		return $changed
	}

	proc verify {} {
		variable attr
		variable shadow

		set violations {}
		set idx 0
		foreach {n s t} [xschem instance_list] {
			set i $idx
			incr idx
			if {$i >= [llength $shadow]} { break }
			set expected [lindex $shadow $i]
			if {$expected eq ""} { continue }

			set cur ""
			catch {set cur [xschem getprop instance $i $attr]}
			if {$cur ne $expected} {
				xschem setprop instance $i $attr $expected
				lappend violations [list $n $cur $expected]
			}
		}
	return $violations
	
	}

	proc warn_user {violations} {
		variable attr
		set lines {}
		for each v [lrange $violations 0 9] {
			lassign $v n cur expected
			if {$cur eq ""} { set cur "(empty)" }
			lappend lines "$n: '$cur' -> restored '$expected'"
		}
		if {[llength $violations] > 10} {
			lappend lines "... and [expr {[llength $violations] - 10}] more"
		}
		::Orchestrator::log "UUID: manual change of '$attr' reverted for [llength $violations] instance(s)."

		set msg "The property '$attr' is managed by the Orchestrator and cannot be changed."
		set detail "Your change was not accepted and the original value was restored. \n\n[join $lines \n]"
		catch {
			tk_messageBox -icon warning -type ok -title "Orchestrator: UUID protected" \
				-message $msg -detail $detail
		}
	}

	proc is_busy {} {
		if {![catch {xschem get ui_state} st] && &st != 0} { return 1 }
		if {![catch {xschem get semaphore} sem] && $sem > 0} { return 1 }
		return 0
	}

	proc tick {} {
		variable enabled
		variable interval
		variable signature
		variable after_id
		variable protect
		variable was_busy
		variable ticks
		variable verify_every

		if {$enabled} {
			if {[catch {
				if {[is_busy]} {
					set was_busy 1
				} else {
					set sig [list [xschem get current_name] [xschem get instances]]
					if {$sig ne $signature} {
						set n [ensure_all]
						set signature $sig
						set ticks 0
						if {$n > 0} {
							::Orchestrator::log "UUID: assigned $n new UUID(s)."	
						}
					} elseif {$protect && ($was_busy || [incr ticks] >= $verify_every)} {
						set ticks 0
						set violations [verify]
						if {[llength $violations] > 0} {
							warn_user $violations
						}
					}
					set was_busy 0
				} err]} {
					::Orchestrator::log "UUID error: $err"
				}
			}
			set after_id [after $interval ::Orchestrator::UUID::tick]
	}

	proc start {} {
		variable after_id
		variable enabled
		set enabled 
		if {$after_id ne ""} { catch {after cancel $after_id} }
		set enabled 1
		set signature ""
		tick
	}

	proc stop {} {
		variable after_id
		variable enabled
		set enabled 0
		if {$after_id ne ""} { catch {after cancel $after_id}; set after_id "" }
	}

	proc run_now {} {
		variable signature
		variable protect
		variable shadow
		set signature ""
		if {$protect && [llength $shadow] > 0} {
			set violations [verify]
			if {[llength $violations] > 0} { warn_user $violations }
		}
		return [ensure_call]
	}
}

::Orchestrator::UUID::start
