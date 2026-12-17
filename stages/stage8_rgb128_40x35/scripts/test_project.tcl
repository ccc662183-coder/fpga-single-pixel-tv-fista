# Check synth_1 and impl_1 under Vivado's project flow, independently of the release batch flow.
# Invoke in a clean, expendable copy; no reset_run, no bit generation.
if {[llength $argv]!=1} {error "Supply the path to a fresh XPR copy"}
set file [file normalize [lindex $argv 0]]
set out [file normalize [pwd]]
set root [file dirname [file dirname $file]]
if {![file exists $file]} {error "No such project: $file"}
if {[file exists [file rootname $file].runs]} {error "Choose a clean copy without previous runs"}
open_project $file
set_param general.maxThreads 3
set part [get_property PART [current_project]]
set top [get_property top [get_filesets sources_1]]
set s [get_property top [get_filesets sim_1]]
if {$part ne "xc7z020clg400-2" || $top ne "rgb128_top" || $s ne "tb_engine"} {error "incorrect targets"}
set files [get_files -all]
if {[llength $files]!=36} {error "unexpected source count"}
foreach f $files {
    if {[string first "$root/" [file normalize $f]]!=0 || ![file exists $f]} {error "missing or nonlocal source: $f"}
}
puts "PROJECT_INPUTS [llength $files] $part $top $s"
puts "GENERICS [get_property generic [get_filesets sources_1]]"
puts "PHYSOPT [get_property STEPS.PHYS_OPT_DESIGN.IS_ENABLED [get_runs impl_1]] [get_property STEPS.PHYS_OPT_DESIGN.ARGS.DIRECTIVE [get_runs impl_1]]"
foreach f [get_files -compile_order sources -used_in synthesis] {
    if {[file tail $f] in {quality.mem packed_rgb128_meas_12288.mem tb_engine.sv}} {error "test source in synthesis"}
}
launch_runs synth_1 -jobs 1
wait_on_run synth_1
puts "SYNTH_RUN [get_property STATUS [get_runs synth_1]]"
if {[get_property PROGRESS [get_runs synth_1]] ne "100%"} {error "synthesis failed"}
set log [open [file join [get_property DIRECTORY [get_runs synth_1]] runme.log] r]
set slog [read $log]
close $log
foreach f {fista_beta_q15.hex lane_16.hex mask_16.hex inv2048.hex} {
    if {[string first "data file '$f' is read successfully" $slog] < 0} {error "ROM check failed $f"}
    puts "ROM_LOADED $f"
}
if {[regexp -line {^(ERROR|CRITICAL WARNING):} $slog]} {error "synthesis log check"}
launch_runs impl_1 -jobs 1 -to_step route_design
wait_on_run impl_1
puts "IMPL_RUN [get_property STATUS [get_runs impl_1]]"
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} {error "implementation failed"}
open_run impl_1
report_route_status -file [file join $out route_status.rpt]
report_timing_summary -max_paths 5 -report_unconstrained -file [file join $out timing.rpt]
report_utilization -file [file join $out utilization.rpt]
report_drc -file [file join $out drc.rpt]
set wns [get_property SLACK [get_timing_paths -delay_type max -max_paths 1]]
set whs [get_property SLACK [get_timing_paths -delay_type min -max_paths 1]]
set e [get_drc_violations -quiet -filter {SEVERITY == Error}]
set bad [get_nets -hier -quiet -filter {ROUTE_STATUS == UNROUTED || ROUTE_STATUS == PARTIAL}]
set f [open [file join $out timing.rpt] r]
set t [read $f]
close $f
puts "IDE_RESULT wns=$wns whs=$whs drc_errors=[llength $e] unrouted=[llength $bad]"
if {$wns<0 || $whs<0 || [llength $e]>0 || [llength $bad]>0 || [string first "All user specified timing constraints are met." $t] < 0} {error "IDE signoff failed"}
puts "PASS IDE project through route_design, no programming or bitstream generation"
close_project
exit
