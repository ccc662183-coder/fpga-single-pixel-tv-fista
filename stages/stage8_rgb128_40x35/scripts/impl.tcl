# Fail closed: bitgen only when route, setup, hold, pulse width and DRC pass.
opt_design
if {$strategy eq "explore"} {
    place_design -directive Explore
} elseif {$strategy eq "spread"} {
    place_design -directive AltSpreadLogic_high
} else {
    place_design
}
write_checkpoint -force placed.dcp
report_timing_summary -max_paths 5 -file placed_timing.rpt
report_utilization -file placed_util.rpt
phys_opt_design -directive Explore
if {$strategy eq "explore" || $strategy eq "spread"} {
    route_design -directive Explore
} else {
    route_design
}
write_checkpoint -force routed_pre.dcp
set worst [get_timing_paths -delay_type max -max_paths 1 -quiet]
if {[get_property SLACK $worst]<0.100} {
    phys_opt_design -directive AggressiveExplore
}
write_checkpoint -force routed.dcp
report_route_status -file route_status.rpt
report_timing_summary -max_paths 12 -report_unconstrained -file timing.rpt
report_timing -delay_type max -max_paths 30 -nworst 1 -file setup.rpt
report_timing -delay_type min -max_paths 5 -file hold.rpt
report_utilization -file utilization.rpt
report_utilization -hierarchical -file hierarchy.rpt
report_clock_utilization -file clock_utilization.rpt
report_clock_interaction -file clock_interaction.rpt
report_drc -file drc.rpt
report_methodology -file methodology.rpt
report_power -file power.rpt
report_clocks -file routed_clocks.rpt
set summary [open timing.rpt r]
set timing [read $summary]
close $summary
set wns [get_property SLACK [get_timing_paths -delay_type max -max_paths 1]]
set whs [get_property SLACK [get_timing_paths -delay_type min -max_paths 1]]
set drc_errors [get_drc_violations -quiet -filter {SEVERITY == Error}]
set incomplete [get_nets -quiet -hier -filter {ROUTE_STATUS == UNROUTED || ROUTE_STATUS == PARTIAL}]
puts "ROUTE_RESULT $tag WNS=$wns WHS=$whs unrouted=[llength $incomplete] errors=[llength $drc_errors]"
if {($wns < 0.0)||($whs < 0.0)||[llength $drc_errors]||[llength $incomplete]||
    [string first "All user specified timing constraints are met." $timing] < 0} {
    puts "NO_BITSTREAM $tag"
    exit 2
}
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
write_bitstream -force $tag.bit
puts "BUILD_PASS $tag $lg $mhz $gate"
exit
