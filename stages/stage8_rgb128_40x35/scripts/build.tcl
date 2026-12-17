# Vivado 2019.2 non-project reproducible flow. Invoke with scripts/build.py.
# No IP catalog, PS, DDR, external bitstream or project-state dependency.
set root [file normalize [file join [file dirname [info script]] ..]]
lassign $argv tag lg mhz gate strategy
if {![regexp {^[A-Za-z0-9_]+$} $tag]} {error "bad run name"}
if {$lg ni {2 3 4} || $mhz ni {100 110 120 125 130 140 150 160 170 175 180 200} || $gate ni {0 1}} {error "bad hardware options"}
set_param general.maxThreads 4
set wd [pwd]
file mkdir $wd
cd $wd
foreach f {mask_16384_rowmajor.mem fista_beta_q15.hex inv2048.hex lane_4.hex lane_8.hex lane_16.hex mask_4.hex mask_8.hex mask_16.hex} {
    file copy -force [file join $root data $f] $f
}
read_verilog [lsort [glob -directory [file join $root rtl] *.v]]
read_verilog -sv [lsort [glob -directory [file join $root rtl] *.sv]]
read_xdc [file join $root constraints ax7020.xdc]
set part xc7z020clg400-2
synth_design -part $part -top rgb128_top -flatten_hierarchy rebuilt -generic [list LG=$lg MHZ=$mhz GATE=$gate BAUD=1000000]
write_checkpoint -force synth.dcp
report_utilization -file synth_util.rpt
report_timing_summary -max_paths 5 -file synth_timing.rpt
report_clocks -file clocks.rpt
source [file join $root scripts impl.tcl]
